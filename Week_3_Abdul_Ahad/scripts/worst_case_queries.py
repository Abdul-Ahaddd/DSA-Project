"""Time the WORST-CASE queries on a real index: five words taken from the MOST frequent words.

    python scripts/worst_case_queries.py --index data/index

The Week 2 benchmark samples 'common' words from the top 100; this script uses the very top (the longest
posting lists), which is the slowest possible query.  Project target: five-word search < 1.5 s.
"""
import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import app  # noqa: E402,F401
from engine.search_engine import EngineConfig, SearchEngine  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--index", required=True, type=Path)
    a = ap.parse_args()
    eng = SearchEngine(a.index, EngineConfig(cache_size=0, persist_delta=False))
    top = [w for w, _ in sorted(eng.vocabulary(), key=lambda kv: (-kv[1], kv[0]))[:25]]
    df = dict(eng.vocabulary())
    print(f"documents: {eng.ranker.n_docs:,}   most frequent words: " + ", ".join(f"{w}({df[w]:,})" for w in top[:8]))
    worst, rows = 0.0, []
    for start in (0, 1, 2, 5, 10, 15, 20):
        q = " ".join(top[start:start + 5])
        t0 = time.perf_counter()
        r = eng.search(q)
        ms = (time.perf_counter() - t0) * 1000
        worst = max(worst, ms)
        rows.append((ms, r.total_hits, q))
    for ms, hits, q in rows:
        print(f"{ms:9.1f} ms  {hits:>8,} hits   {q}")
    print(f"\nworst: {worst:.0f} ms   target < 1500 ms   ->  {'PASS' if worst < 1500 else 'FAIL'}")


if __name__ == "__main__":
    main()
