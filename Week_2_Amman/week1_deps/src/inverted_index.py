"""Raw inverted index built from the forward index with an external merge sort.

Algorithm (never holds the whole index in RAM):
  1. Read the forward index sequentially, `chunk_docs` documents at a time, and invert that
     chunk in memory:  word_id -> [[doc_id, tf, fields, positions], ...]
  2. Write each chunk to a sorted "run" file (sorted by word_id).
  3. k-way merge all run files with a heap (heapq.merge); postings of the same word from
     different runs are concatenated and sorted by doc_id.
Output (inverted_raw.jsonl), one line per word, sorted by word_id:
     {"w": word_id, "df": n_docs, "cf": total_tf, "p": [[doc_id, tf, fields, [pos..]], ...]}
Week 2 partitions this file into barrels.
"""
from __future__ import annotations

import heapq
import json
import os
import shutil
import tempfile
from pathlib import Path
from typing import Iterator

from src.forward_index import iter_forward


def _write_run(chunk: dict[int, list], path: str) -> None:
    with open(path, "w", encoding="utf-8") as fh:
        for wid in sorted(chunk):
            fh.write(json.dumps({"w": wid, "p": chunk[wid]}, separators=(",", ":")) + "\n")


def _iter_run(path: str) -> Iterator[tuple[int, list]]:
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            rec = json.loads(line)
            yield rec["w"], rec["p"]


def build_raw_inverted_index(forward_dir: Path, out_path: Path, chunk_docs: int = 5000,
                             work_dir: str | None = None) -> dict:
    """Build inverted_raw.jsonl. Returns {'terms': int, 'postings': int, 'runs': int}."""
    tmp = tempfile.mkdtemp(prefix="se_runs_", dir=work_dir)
    runs: list[str] = []
    try:
        chunk: dict[int, list] = {}
        n_in_chunk = 0
        for rec in iter_forward(forward_dir):                       # step 1 + 2
            for wid, tf, fields, pos in rec["t"]:
                chunk.setdefault(wid, []).append([rec["d"], tf, fields, pos])
            n_in_chunk += 1
            if n_in_chunk >= chunk_docs:
                path = os.path.join(tmp, f"run_{len(runs):05d}.jsonl")
                _write_run(chunk, path)
                runs.append(path)
                chunk, n_in_chunk = {}, 0
        if chunk:
            path = os.path.join(tmp, f"run_{len(runs):05d}.jsonl")
            _write_run(chunk, path)
            runs.append(path)
        chunk = {}

        terms = postings = 0                                         # step 3
        with open(out_path, "w", encoding="utf-8") as out:
            def flush(wid: int, acc: list) -> None:
                nonlocal terms, postings
                acc.sort(key=lambda p: p[0])
                out.write(json.dumps({"w": wid, "df": len(acc), "cf": sum(p[1] for p in acc), "p": acc},
                                     separators=(",", ":")) + "\n")
                terms += 1
                postings += len(acc)

            current, acc = None, []
            for wid, plist in heapq.merge(*[_iter_run(r) for r in runs], key=lambda x: x[0]):
                if wid != current:
                    if current is not None:
                        flush(current, acc)
                    current, acc = wid, []
                acc.extend(plist)
            if current is not None:
                flush(current, acc)
        return {"terms": terms, "postings": postings, "runs": len(runs)}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def iter_inverted_raw(path: Path) -> Iterator[dict]:
    """Stream inverted_raw.jsonl records (used by Week 2's barrel partitioner)."""
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            yield json.loads(line)
