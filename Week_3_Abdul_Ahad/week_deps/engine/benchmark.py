"""Performance benchmark.   python -m engine.benchmark --index data/index --queries 200

Measures (with the query-result cache OFF, barrel cache starting EMPTY, so first-touch disk reads count):
  * start-up time and RAM after loading
  * single-word queries (stratified: common / medium / rare words)       target < 500 ms
  * five-word queries (5 random distinct words from a random document)  target < 1500 ms
  * indexing a new document                                                target < 60 s
  * peak RAM of the whole run                                              target < 2 GB (< 100k docs) / 4 GB
Prints a table and writes benchmarks/results_<timestamp>.json.  Nothing is "met" unless this prints PASS.
"""
from __future__ import annotations

import argparse
import json
import platform
import random
import statistics
import time
from datetime import datetime
from pathlib import Path

import engine  # noqa: F401
from engine.memory import process_memory_mb, total_ram_gb
from engine.search_engine import EngineConfig, SearchEngine
from shared.contracts import NewDocument
from src.preprocessing import tokenize


def stats_ms(xs: list[float]) -> dict:
    xs = sorted(xs)
    return {"n": len(xs), "avg_ms": round(statistics.fmean(xs), 2), "median_ms": round(statistics.median(xs), 2),
            "p95_ms": round(xs[min(len(xs) - 1, int(0.95 * len(xs)))], 2), "max_ms": round(xs[-1], 2)}


def timed(eng: SearchEngine, query: str) -> float:
    t0 = time.perf_counter()
    eng.search(query, page=1, page_size=10)
    return (time.perf_counter() - t0) * 1000


def run(index_dir: Path, n_queries: int, seed: int) -> dict:
    rnd = random.Random(seed)
    t0 = time.perf_counter()
    eng = SearchEngine(index_dir, EngineConfig(cache_size=0, persist_delta=False))
    load_s = time.perf_counter() - t0
    mem_after_load = process_memory_mb()
    vocab = sorted(eng.vocabulary(), key=lambda kv: -kv[1])
    third = max(1, n_queries // 3)
    common = [w for w, _ in vocab[:100]]
    mid = [w for w, _ in vocab[len(vocab) // 20: len(vocab) // 5]] or common
    rare = [w for w, _ in vocab[-max(1, len(vocab) // 3):]] or common
    bands = {"common": [rnd.choice(common) for _ in range(third)],
             "medium": [rnd.choice(mid) for _ in range(third)],
             "rare": [rnd.choice(rare) for _ in range(third)]}
    single = {k: [timed(eng, q) for q in v] for k, v in bands.items()}
    doc_ids = list(eng.ranker.meta)
    five_queries = []
    while len(five_queries) < n_queries:
        d = eng.get_document(rnd.choice(doc_ids))
        toks = list(dict.fromkeys(tokenize(d.title + " " + d.body)))
        if len(toks) >= 5:
            five_queries.append(" ".join(rnd.sample(toks, 5)))
    five = [timed(eng, q) for q in five_queries]
    mixed_common5 = [" ".join(rnd.sample(common, 5)) for _ in range(max(10, n_queries // 10))]
    five_common = [timed(eng, q) for q in mixed_common5]       # worst case: five very common words
    add_s = []
    for i in range(20):
        t = time.perf_counter()
        eng.add_document(NewDocument(title=f"benchmark document {i}", body=" ".join(rnd.choice(common) for _ in range(500)),
                                     tags=["benchmark"]))
        add_s.append(time.perf_counter() - t)
    after_add = timed(eng, "benchmark document")
    mem_peak = process_memory_mb()
    all_single = [x for v in single.values() for x in v]
    docs = eng.ranker.n_docs - eng.delta.n_docs()
    ram_limit_mb = 2048 if docs < 100_000 else 4096
    rep = {
        "timestamp": datetime.now().isoformat(timespec="seconds"), "index_dir": str(index_dir),
        "dataset_documents": docs, "vocabulary": len(eng.lexicon), "barrels": len(eng.barrels.barrel_ids()),
        "hardware": {"platform": platform.platform(), "processor": platform.processor() or platform.machine(),
                     "cpu_count": __import__("os").cpu_count(), "ram_gb": total_ram_gb(), "python": platform.python_version()},
        "startup_seconds": round(load_s, 3), "ram_after_load_mb": mem_after_load, "ram_peak_mb": mem_peak,
        "single_word": {**stats_ms(all_single), **{f"band_{k}": stats_ms(v) for k, v in single.items()}},
        "five_word_random_doc_terms": stats_ms(five), "five_word_all_common": stats_ms(five_common),
        "add_document": {"n": 20, "avg_s": round(statistics.fmean(add_s), 4), "max_s": round(max(add_s), 4),
                         "searchable_query_ms": round(after_add, 2)},
        "barrel_directory_loads": eng.barrels.directory_loads, "term_reads": eng.barrels.term_reads,
    }
    rep["targets"] = {
        "single_word_<500ms (max)": "PASS" if rep["single_word"]["max_ms"] < 500 else "FAIL",
        "five_word_<1500ms (max, random)": "PASS" if rep["five_word_random_doc_terms"]["max_ms"] < 1500 else "FAIL",
        "five_word_<1500ms (max, all common)": "PASS" if rep["five_word_all_common"]["max_ms"] < 1500 else "FAIL",
        "add_document_<60s": "PASS" if rep["add_document"]["max_s"] < 60 else "FAIL",
        f"ram_<{ram_limit_mb}MB (peak)": ("PASS" if 0 < mem_peak["peak"] < ram_limit_mb else
                                         "UNMEASURED" if mem_peak["peak"] < 0 else "FAIL"),
    }
    return rep


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--index", required=True, type=Path)
    ap.add_argument("--queries", type=int, default=200)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--out", type=Path, default=Path("benchmarks"))
    a = ap.parse_args()
    rep = run(a.index, a.queries, a.seed)
    a.out.mkdir(exist_ok=True)
    path = a.out / f"results_{datetime.now():%Y%m%d_%H%M%S}.json"
    path.write_text(json.dumps(rep, indent=2), encoding="utf-8")
    print(json.dumps(rep, indent=2))
    print(f"\nsaved: {path}")


if __name__ == "__main__":
    main()
