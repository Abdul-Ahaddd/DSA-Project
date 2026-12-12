"""FastAPI application: JSON API + static frontend.  Endpoints are documented in API_DOCUMENTATION.md.

Endpoints are plain `def` functions, so FastAPI runs them in its thread pool and many searches run
concurrently; the Week 2 engine is thread-safe (lock-free reads, one writer lock).
"""
from __future__ import annotations

import json
import logging
import math
from dataclasses import asdict
from pathlib import Path

from fastapi import FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.exceptions import HTTPException as StarletteHTTPException

import app as _app_pkg  # noqa: F401
from app.autocomplete import Autocomplete
from app.embeddings_manager import EmbeddingsManager
from app.semantic_search import SemanticSearcher, configure
from engine.delta_index import MAX_BODY, MAX_TAGS, MAX_TITLE
from engine.search_engine import EngineConfig, SearchEngine
from shared.config import SITE_URL
from shared.contracts import NewDocument
from shared.errors import (DocumentNotFoundError, FormatVersionError, IndexNotFoundError, InvalidQueryError)
from src.preprocessing import tokenize

log = logging.getLogger("searchapp")
LICENSE = {"name": "CC BY-SA 4.0", "url": "https://creativecommons.org/licenses/by-sa/4.0/"}
MAX_UPLOAD_CHARS = 5_000_000
MAX_UPLOAD_DOCS = 200
DEFAULT_FRONTEND = Path(__file__).resolve().parent.parent / "frontend"


# ------------------------------------------------------------------ request models (validation)
class NewDocumentRequest(BaseModel):
    title: str = Field(min_length=1, max_length=MAX_TITLE)
    body: str = Field(min_length=1, max_length=MAX_BODY)
    tags: list[str] = Field(default_factory=list, max_length=MAX_TAGS)
    author_name: str | None = Field(default=None, max_length=100)


class UploadRequest(BaseModel):
    filename: str = Field(min_length=1, max_length=255)
    content: str = Field(min_length=1, max_length=MAX_UPLOAD_CHARS)


# ------------------------------------------------------------------ upload parsing
def _tags(value) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        value = value.split(",")
    if not isinstance(value, list):
        raise ValueError("tags must be a list or a comma separated string")
    return [str(t).strip() for t in value if str(t).strip()][:MAX_TAGS]


def parse_upload(filename: str, content: str) -> list[NewDocument]:
    """.json -> object or list of objects {title, body, tags?, author_name?};  .txt -> first line = title."""
    ext = filename.lower().rsplit(".", 1)[-1] if "." in filename else ""
    docs: list[NewDocument] = []
    if ext == "json":
        try:
            data = json.loads(content)
        except json.JSONDecodeError as exc:
            raise ValueError(f"invalid JSON: {exc.msg} (line {exc.lineno})") from exc
        items = data if isinstance(data, list) else [data]
        for n, item in enumerate(items, 1):
            if not isinstance(item, dict) or not isinstance(item.get("title"), str) or not isinstance(item.get("body"), str):
                raise ValueError(f"item {n}: each document needs string fields 'title' and 'body'")
            docs.append(NewDocument(item["title"], item["body"], _tags(item.get("tags")), item.get("author_name")))
    elif ext in ("txt", "text", "md"):
        lines = content.strip().splitlines()
        title = next((ln.strip() for ln in lines if ln.strip()), "")
        body = content.strip()
        docs.append(NewDocument(title[:MAX_TITLE], body))
    else:
        raise ValueError("unsupported file type: upload a .json or .txt file")
    if not docs:
        raise ValueError("file contains no documents")
    if len(docs) > MAX_UPLOAD_DOCS:
        raise ValueError(f"too many documents in one upload (max {MAX_UPLOAD_DOCS})")
    for n, d in enumerate(docs, 1):                         # validate everything BEFORE adding anything
        if not d.title.strip() or not d.body.strip():
            raise ValueError(f"document {n}: title and body must not be empty")
        if len(d.title) > MAX_TITLE or len(d.body) > MAX_BODY:
            raise ValueError(f"document {n}: title max {MAX_TITLE} chars, body max {MAX_BODY} chars")
    return docs


# ------------------------------------------------------------------ app factory
def _error(status: int, code: str, message: str, details=None) -> JSONResponse:
    body = {"error": code, "message": message}
    if details is not None:
        body["details"] = details
    return JSONResponse(status_code=status, content=body)


def create_app(index_dir: Path, glove_path: Path | None = None, frontend_dir: Path | None = None,
               persist_delta: bool = True, engine_config: EngineConfig | None = None,
               autocomplete_max_words: int = 40000) -> FastAPI:
    engine = SearchEngine(Path(index_dir), engine_config or EngineConfig(persist_delta=persist_delta))
    embeddings = None
    if glove_path and Path(glove_path).exists():
        gp = Path(glove_path)
        embeddings = (EmbeddingsManager.load(gp) if gp.suffix == ".npz" else
                      EmbeddingsManager.from_glove_file(gp, {w for w, _ in engine.vocabulary()}))
    elif glove_path:
        log.warning("GloVe file %s not found: semantic search disabled", glove_path)
    configure(embeddings)
    semantic = SemanticSearcher(engine, embeddings)
    autocomplete = Autocomplete.from_engine(engine, max_words=autocomplete_max_words)

    api = FastAPI(title="Software Engineering Search", version="1.0",
                  description="Custom search engine over Software Engineering Stack Exchange (CC BY-SA 4.0).")
    api.state.engine, api.state.autocomplete, api.state.semantic = engine, autocomplete, semantic

    # ---- error handling: one JSON shape for every error
    @api.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError):
        details = [{"field": ".".join(str(p) for p in e["loc"] if p != "query"), "problem": e["msg"]} for e in exc.errors()]
        return _error(422, "validation_error", "invalid request: " + "; ".join(f"{d['field']}: {d['problem']}" for d in details), details)

    @api.exception_handler(StarletteHTTPException)
    async def _http(_: Request, exc: StarletteHTTPException):
        return _error(exc.status_code, "http_error", str(exc.detail))

    @api.exception_handler(InvalidQueryError)
    async def _bad_query(_: Request, exc: InvalidQueryError):
        return _error(422, "invalid_query", str(exc))

    @api.exception_handler(DocumentNotFoundError)
    async def _not_found(_: Request, exc: DocumentNotFoundError):
        return _error(404, "not_found", str(exc))

    @api.exception_handler(ValueError)
    async def _value(_: Request, exc: ValueError):
        return _error(422, "invalid_document", str(exc))

    @api.exception_handler(IndexNotFoundError)
    @api.exception_handler(FormatVersionError)
    async def _index(_: Request, exc: Exception):
        return _error(503, "index_unavailable", str(exc))

    @api.exception_handler(Exception)
    async def _unexpected(_: Request, exc: Exception):
        log.exception("unhandled error")
        return _error(500, "internal_error", "internal server error")

    # ---- endpoints
    @api.get("/api/health")
    def health():
        return {"status": "ok", "documents": engine.ranker.n_docs, "semantic_available": semantic.available}

    @api.get("/api/search")
    def search(q: str = Query(..., min_length=1, max_length=200), page: int = Query(1, ge=1, le=100000),
               page_size: int = Query(10, ge=1, le=50), semantic_on: bool = Query(True, alias="semantic")):
        resp, expansions = semantic.search(q, page, page_size, semantic_on)
        reachable = min(resp.total_hits, engine.cfg.rerank_depth)
        return {"query": q, "total_hits": resp.total_hits, "page": resp.page, "page_size": resp.page_size,
                "total_pages": math.ceil(reachable / resp.page_size), "took_ms": resp.took_ms,
                "hits": [asdict(h) for h in resp.hits], "expansions": expansions,
                "semantic_used": bool(expansions), "semantic_available": semantic.available,
                "barrels_loaded": resp.barrels_loaded}

    @api.get("/api/autocomplete")
    def autocomplete_endpoint(prefix: str = Query("", max_length=100)):
        import time
        t0 = time.perf_counter()
        s = autocomplete.suggest(prefix)
        return {"prefix": prefix, "suggestions": s, "took_ms": round((time.perf_counter() - t0) * 1000, 3)}

    @api.get("/api/documents/{doc_id}")
    def get_document(doc_id: int):
        d = engine.get_document(doc_id)
        if d is None:
            raise DocumentNotFoundError(f"document {doc_id} does not exist")
        out = asdict(d)
        out["source_url"] = None if d.is_dynamic else f"{SITE_URL}/q/{d.doc_id}"
        out["license"] = LICENSE
        return out

    def _add(docs: list[NewDocument]) -> dict:
        ids = []
        for d in docs:
            ids.append(engine.add_document(d))
            autocomplete.add_tokens(tokenize(f"{d.title} {d.body} {' '.join(d.tags)}"))
        return {"doc_ids": ids, "count": len(ids)}

    @api.post("/api/documents", status_code=201)
    def add_document(req: NewDocumentRequest):
        return _add([NewDocument(req.title, req.body, req.tags, req.author_name)])

    @api.post("/api/documents/upload", status_code=201)
    def upload(req: UploadRequest):
        return _add(parse_upload(req.filename, req.content))

    @api.get("/api/stats")
    def stats():
        s = engine.stats()
        s.update({"autocomplete_words": len(autocomplete.trie), "autocomplete_build_seconds": autocomplete.build_seconds,
                  "semantic_available": semantic.available,
                  "semantic_words": len(embeddings) if embeddings else 0,
                  "semantic_matrix_mb": embeddings.memory_mb() if embeddings else 0})
        return s

    fe = Path(frontend_dir) if frontend_dir else DEFAULT_FRONTEND
    if fe.is_dir():
        api.mount("/", StaticFiles(directory=str(fe), html=True), name="frontend")
    return api
