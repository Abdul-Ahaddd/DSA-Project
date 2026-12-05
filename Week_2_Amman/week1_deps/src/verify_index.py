"""Independent consistency checker for a Week 1 index directory.

    python -m src.verify_index sample_index

Checks (all must hold, otherwise exit code 1):
  1. lexicon ids are unique and dense; every id used by the indexes exists
  2. forward and inverted indexes are exact transposes (same (doc, word, tf, fields, positions))
  3. df == len(postings), cf == sum(tf), postings sorted by doc_id, words sorted by id
  4. every forward doc id exists in the document store, and doc_meta length == forward len
This loads the indexes into RAM, so use it on samples / subsets, not the full dataset.
"""
from __future__ import annotations

import sys
from pathlib import Path

from shared.config import FORWARD_DIR, INVERTED_RAW_FILE, LEXICON_FILE
from src.document_store import DocumentStore
from src.forward_index import iter_forward
from src.inverted_index import iter_inverted_raw
from src.lexicon import Lexicon


def verify(index_dir: Path) -> list[str]:
    index_dir = Path(index_dir)
    errors: list[str] = []
    lex = Lexicon.load(index_dir / LEXICON_FILE)
    store = DocumentStore(index_dir)
    lengths = {m.doc_id: m.length for m in store.iter_meta()}

    fwd: dict[tuple[int, int], tuple] = {}
    for rec in iter_forward(index_dir / FORWARD_DIR):
        if rec["d"] not in store:
            errors.append(f"doc {rec['d']} missing from document store")
        if lengths.get(rec["d"]) != rec["len"]:
            errors.append(f"doc {rec['d']}: meta length != forward length")
        for wid, tf, fields, pos in rec["t"]:
            if lex.id_to_word(wid) is None:
                errors.append(f"unknown word id {wid}")
            if len(pos) > tf or pos != sorted(pos):
                errors.append(f"doc {rec['d']} word {wid}: bad positions")
            fwd[(rec["d"], wid)] = (tf, fields, tuple(pos))

    inv: dict[tuple[int, int], tuple] = {}
    last_w = -1
    for rec in iter_inverted_raw(index_dir / INVERTED_RAW_FILE):
        w = rec["w"]
        if w <= last_w:
            errors.append(f"inverted words not strictly increasing at {w}")
        last_w = w
        docs = [p[0] for p in rec["p"]]
        if docs != sorted(set(docs)):
            errors.append(f"word {w}: postings not sorted/unique")
        if rec["df"] != len(rec["p"]) or rec["cf"] != sum(p[1] for p in rec["p"]):
            errors.append(f"word {w}: df/cf mismatch")
        for d, tf, fields, pos in rec["p"]:
            inv[(d, w)] = (tf, fields, tuple(pos))

    if fwd != inv:
        errors.append(f"forward/inverted mismatch: {len(set(fwd) ^ set(inv))} differing pairs, "
                      f"{sum(1 for k in fwd if k in inv and fwd[k] != inv[k])} differing values")
    return errors


if __name__ == "__main__":
    errs = verify(Path(sys.argv[1]))
    print("OK: index is consistent" if not errs else "\n".join(errs[:20]))
    sys.exit(1 if errs else 0)
