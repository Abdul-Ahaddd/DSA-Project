"""SearchEngine: the single entry point Member 3 (API) calls.  See ARCHITECTURE_AND_INTEGRATION_CONTRACT.md.

    engine = SearchEngine(Path("data/index"))
    resp = engine.search("git merge", page=1, page_size=10)
    doc_id = engine.add_document(NewDocument(title=..., body=..., tags=[...]))

CLI:  python -m engine.search_engine --index data/index "git merge"
"""
from __future__ import annotations

import argparse
import json
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Iterator

import engine  # noqa: F401
from engine.barrel_manager import BarrelManager
from engine.delta_index import DeltaIndex
from engine.memory import process_memory_mb
from engine.query_processor import QueryProcessor, QueryResult
from engine.ranking import Ranker, RankingConfig
from shared.config import BARRELS_DIR, DYNAMIC_DOC_ID_START, INDEX_VERSION, MANIFEST_FILE, TOKENIZER_VERSION, LEXICON_FILE
from shared.contracts import DocumentRecord, NewDocument, SearchHit, SearchResponse
from shared.errors import FormatVersionError, IndexNotFoundError, InvalidQueryError
from src.document_store import DocumentStore
from src.lexicon import Lexicon


@dataclass
class EngineConfig:
    ranking: RankingConfig = field(default_factory=RankingConfig)
    and_min_results: int = 10        # fewer full matches than this -> OR fallback
    rerank_depth: int = 1000         # results are ranked/served up to this depth
    max_page_size: int = 100
    cache_size: int = 64             # cached query results (0 = off); keyed by delta version
    barrel_cache: int = 256          # barrel directories kept in RAM
    snippet_chars: int = 240
    reference_date: datetime | None = None   # fixes "now" for recency (tests / reproducible ranking)
    persist_delta: bool = True


def make_snippet(text: str, terms: list[str], width: int) -> str:
    low = text.lower()
    best = -1
    for t in terms:
        i = low.find(t)
        if i >= 0 and (best < 0 or i < best):
            best = i
    if best < 0:
        best = 0
    start = max(0, best - width // 3)
    end = min(len(text), start + width)
    snippet = " ".join(text[start:end].split())
    return ("..." if start > 0 else "") + snippet + ("..." if end < len(text) else "")


class SearchEngine:
    def __init__(self, index_dir: Path, config: EngineConfig | None = None) -> None:
        self.cfg = config or EngineConfig()
        self.index_dir = Path(index_dir)
        mpath = self.index_dir / MANIFEST_FILE
        if not mpath.exists():
            raise IndexNotFoundError(f"manifest.json not found in {self.index_dir}")
        self.manifest = json.loads(mpath.read_text(encoding="utf-8"))
        if self.manifest.get("index_version") != INDEX_VERSION or self.manifest.get("tokenizer_version") != TOKENIZER_VERSION:
            raise FormatVersionError("index was built with a different index/tokenizer version")
        if self.manifest.get("stage") != "week2_barrels":
            raise IndexNotFoundError("barrels not built yet: run  python -m engine.barrels --index <dir>")
        t0 = time.perf_counter()
        self.lexicon = Lexicon.load(self.index_dir / LEXICON_FILE)
        self.store = DocumentStore(self.index_dir)
        self.barrels = BarrelManager(self.index_dir / BARRELS_DIR, self.manifest["barrel_size"], self.cfg.barrel_cache)
        self.ranker = Ranker(self.store.iter_meta(), self.cfg.ranking, self.cfg.reference_date)
        self.delta = DeltaIndex(self.index_dir, self.lexicon, self.manifest.get("next_dynamic_doc_id", DYNAMIC_DOC_ID_START),
                                persist=self.cfg.persist_delta)
        for m in list(self.delta._metas.values()):           # documents replayed from the delta log
            self.ranker.add_doc(m)
        self.delta.on_meta = self.ranker.add_doc
        self.processor = QueryProcessor(self.lexicon, self.barrels, self.delta, self.ranker,
                                        self.cfg.and_min_results, self.cfg.rerank_depth)
        self._cache: "OrderedDict[tuple, QueryResult]" = OrderedDict()
        self._cache_lock = threading.Lock()
        self.load_seconds = round(time.perf_counter() - t0, 3)

    # ------------------------------------------------------------------ search
    def search(self, query: str, page: int = 1, page_size: int = 10,
               expansions: dict[str, float] | None = None) -> SearchResponse:
        if page < 1 or page_size < 1:
            raise InvalidQueryError("page and page_size must be >= 1")
        page_size = min(page_size, self.cfg.max_page_size)
        t0 = time.perf_counter()
        plan = self.processor.plan(query, expansions)
        key = plan.key(self.delta.committed_max)
        result = None
        if self.cfg.cache_size:
            with self._cache_lock:
                result = self._cache.get(key)
                if result is not None:
                    self._cache.move_to_end(key)
        if result is None:
            result = self.processor.execute(plan)
            if self.cfg.cache_size:
                with self._cache_lock:
                    self._cache[key] = result
                    while len(self._cache) > self.cfg.cache_size:
                        self._cache.popitem(last=False)
        start = (page - 1) * page_size
        hits = [self._make_hit(d, s, plan.tokens) for d, s in result.ranked[start:start + page_size]]
        return SearchResponse(total_hits=result.total_hits, page=page, page_size=page_size, hits=hits,
                              took_ms=round((time.perf_counter() - t0) * 1000, 3), barrels_loaded=result.barrels)

    def _make_hit(self, doc_id: int, score: float, tokens: list[str]) -> SearchHit:
        m = self.ranker.meta[doc_id]
        doc = self.get_document(doc_id)
        text = (doc.body if doc else "") or m.title
        return SearchHit(doc_id=doc_id, title=m.title, snippet=make_snippet(text, tokens, self.cfg.snippet_chars),
                         score=round(score, 5), tags=m.tags, creation_date=m.creation_date,
                         view_count=m.view_count, answer_count=m.answer_count, author_name=m.author_name)

    # ------------------------------------------------------------------ documents
    def get_document(self, doc_id: int) -> DocumentRecord | None:
        doc = self.delta.get_document(doc_id) if doc_id >= DYNAMIC_DOC_ID_START else None
        return doc or self.store.get(doc_id)

    def add_document(self, doc: NewDocument) -> int:
        """Index a new document; it is searchable as soon as this returns. Raises ValueError if invalid."""
        rec, _ = self.delta.add_document(doc)
        return rec.doc_id

    # ------------------------------------------------------------------ views for Member 3
    def vocabulary(self) -> Iterator[tuple[str, int]]:
        """(word, document frequency) for every indexed word - input for the Trie."""
        df: dict[int, int] = dict(self.barrels.iter_word_df())
        for wid, n in self.delta.iter_word_df():
            df[wid] = df.get(wid, 0) + n
        for wid, n in df.items():
            w = self.lexicon.id_to_word(wid)
            if w is not None:
                yield w, n

    def stats(self) -> dict:
        return {"documents": self.ranker.n_docs, "delta_documents": self.delta.n_docs(),
                "vocabulary": len(self.lexicon), "barrel_size": self.barrels.barrel_size,
                "barrels_on_disk": len(self.barrels.barrel_ids()), "barrels_cached": self.barrels.cached_barrels(),
                "barrel_directory_loads": self.barrels.directory_loads, "term_reads": self.barrels.term_reads,
                "load_seconds": self.load_seconds, "memory_mb": process_memory_mb()}

    def close(self) -> None:
        self.delta.close()


def main() -> None:
    ap = argparse.ArgumentParser(description="Search a Week 2 index from the command line")
    ap.add_argument("query")
    ap.add_argument("--index", required=True, type=Path)
    ap.add_argument("--page", type=int, default=1)
    ap.add_argument("--size", type=int, default=10)
    a = ap.parse_args()
    eng = SearchEngine(a.index, EngineConfig(persist_delta=False))
    r = eng.search(a.query, a.page, a.size)
    print(f"{r.total_hits} hits in {r.took_ms} ms (barrels {r.barrels_loaded})")
    for h in r.hits:
        print(f"{h.score:9.4f}  [{h.doc_id}] {h.title}  tags={h.tags} views={h.view_count}")


if __name__ == "__main__":
    main()
