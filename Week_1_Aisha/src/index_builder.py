"""Orchestrates the whole Week 1 pipeline:  Posts.xml/Users.xml -> index directory.

Usage (from the Week_1_Aisha folder):
    python -m src.index_builder --posts sample_data/Posts.xml --users sample_data/Users.xml --out sample_index

Streaming single pass over documents:  parse -> analyse (tokenise, lexicon ids) ->
forward-index shard + document store.  Then the inverted index is generated FROM the
forward index (external merge sort).  Nothing holds the whole dataset in RAM.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

from shared.config import (DYNAMIC_DOC_ID_START, BARREL_SIZE, FORWARD_DIR, INDEX_VERSION,
                           INVERTED_RAW_FILE, LEXICON_FILE, MANIFEST_FILE, TOKENIZER_VERSION,
                           BuildConfig)
from src.dataset_parser import iter_documents, load_users
from src.document_store import DocumentStoreWriter
from src.forward_index import ForwardIndexWriter, analyze_document
from src.inverted_index import build_raw_inverted_index
from src.lexicon import Lexicon


try:                      # 'resource' exists on Linux/macOS only
    import resource
except ImportError:       # Windows
    resource = None


def _peak_rss_mb() -> float:
    if resource is None:
        return -1.0       # not measured on this platform
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return round(peak / (1024 * 1024 if sys.platform == 'darwin' else 1024), 1)


@dataclass
class BuildReport:
    doc_count: int
    vocab_size: int
    total_tokens: int
    inverted_terms: int
    inverted_postings: int
    seconds_total: float
    peak_rss_mb: float
    inverted_sha256: str
    lexicon_sha256: str


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def build_all(posts_xml: Path, users_xml: Path | None, index_dir: Path,
              config: BuildConfig | None = None) -> BuildReport:
    """Build the complete Week 1 index in `index_dir` (existing contents are replaced)."""
    config = config or BuildConfig()
    index_dir = Path(index_dir)
    if index_dir.exists():
        shutil.rmtree(index_dir)
    index_dir.mkdir(parents=True)
    t0 = time.perf_counter()

    users = load_users(users_xml) if users_xml else {}
    lexicon = Lexicon()
    fwd = ForwardIndexWriter(index_dir / FORWARD_DIR, config.forward_shard_docs)
    store = DocumentStoreWriter(index_dir)
    try:
        for doc in iter_documents(posts_xml, users, config.num_buckets, str(index_dir), config.max_docs):
            entry = analyze_document(doc, lexicon)
            fwd.add(entry)
            store.add(doc, entry.length)
    finally:
        fwd.close()
        store.close()
    lexicon.save(index_dir / LEXICON_FILE)

    inv = build_raw_inverted_index(index_dir / FORWARD_DIR, index_dir / INVERTED_RAW_FILE,
                                   config.inverted_chunk_docs, str(index_dir))
    report = BuildReport(
        doc_count=fwd.doc_count, vocab_size=len(lexicon), total_tokens=fwd.total_tokens,
        inverted_terms=inv["terms"], inverted_postings=inv["postings"],
        seconds_total=round(time.perf_counter() - t0, 3),
        peak_rss_mb=_peak_rss_mb(),
        inverted_sha256=_sha256(index_dir / INVERTED_RAW_FILE),
        lexicon_sha256=_sha256(index_dir / LEXICON_FILE))

    manifest = {
        "index_version": INDEX_VERSION, "tokenizer_version": TOKENIZER_VERSION, "stage": "week1_raw",
        "barrel_size": BARREL_SIZE, "doc_count": fwd.doc_count, "vocab_size": len(lexicon),
        "total_tokens": fwd.total_tokens,
        "avg_doc_len": round(fwd.total_tokens / fwd.doc_count, 3) if fwd.doc_count else 0.0,
        "next_dynamic_doc_id": DYNAMIC_DOC_ID_START,
        "checksums": {INVERTED_RAW_FILE: report.inverted_sha256, LEXICON_FILE: report.lexicon_sha256},
        "built_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    (index_dir / MANIFEST_FILE).write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return report


def main() -> None:
    ap = argparse.ArgumentParser(description="Build the search-engine index (Week 1 pipeline)")
    ap.add_argument("--posts", required=True, type=Path)
    ap.add_argument("--users", type=Path, default=None)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--max-docs", type=int, default=None, help="index only the first N documents")
    ap.add_argument("--buckets", type=int, default=BuildConfig.num_buckets)
    ap.add_argument("--chunk-docs", type=int, default=BuildConfig.inverted_chunk_docs)
    args = ap.parse_args()
    cfg = BuildConfig(num_buckets=args.buckets, inverted_chunk_docs=args.chunk_docs, max_docs=args.max_docs)
    report = build_all(args.posts, args.users, args.out, cfg)
    print(json.dumps(asdict(report), indent=2))


if __name__ == "__main__":
    main()
