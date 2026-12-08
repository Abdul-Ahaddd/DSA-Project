# Performance results (measured; read the "what this does not prove" section)

Command: `python -m engine.benchmark --index <index dir> --queries 150`
(query-result cache OFF, barrel cache starts EMPTY so first-touch disk reads are included; one run, seed 1)

| | **Real data, first 2,000 questions** | **Synthetic, 30,000 documents** |
|---|---|---|
| Files | `benchmarks/results_real_2k.json` | `benchmarks/results_synthetic_30k.json` |
| Documents / vocabulary / barrels | 2,000 / 31,527 / 16 | 30,000 / 30,023 / 16 |
| Hardware | 1 vCPU, 3.9 GB RAM, Linux, Python 3.12.3 | same |
| Start-up (load lexicon, metadata, directories) | 0.02 s | 0.19 s |
| RAM after load / peak during run | 22.8 MB / 27.3 MB | 46.9 MB / 95.7 MB |
| Single-word queries (n) | 120 stratified common/medium/rare: avg 1.0 ms, max 3.9 ms | 150: avg 13.5 ms, p95 63 ms, **max 106 ms** (common words: avg 38.6 ms) |
| Five-word queries, terms from a random document (n) | 120: avg 5.5 ms, max 13.6 ms | 150: avg 63.8 ms, p95 130 ms, **max 223 ms** |
| Five very common words (worst case, n) | 12: max 9.2 ms | 15: avg 138 ms, **max 228 ms** |
| Add document (20 docs, 500 words) | - | avg 0.4 ms, max 0.6 ms; immediately searchable |
| Targets (<500 ms, <1.5 s, <2 GB, <1 min) | all PASS | all PASS |
| Barrel size on disk | 4.0 MB (raw index 10.5 MB) | 74.7 MB (raw index 210 MB) |

## Real dataset: full 64,407-question index (measured 8 Dec 2026)

Command: `python -m engine.benchmark --index data/index --queries 100`
Barrels built first with `python -m engine.barrels --index data/index --verify` (150 barrels, 299,245 words, 14,008,774 postings, 103.7 MB, **19.0 s**, VERIFY OK).
Results file: `benchmarks/results_20261208_150026.json`.

| Metric | Result | Target |
|---|---|---|
| Hardware | 12 logical CPUs, 7.8 GB RAM, Windows 11, Python 3.14 | |
| Documents / vocabulary / barrels | 64,407 / 299,245 / 150 | |
| Start-up | 0.73 s | |
| RAM after load / peak | 114 MB / 178 MB | < 2 GB: PASS |
| Single-word (n=99) | avg 22.8 ms, median 4.1 ms, p95 100 ms, **max 133 ms** | < 500 ms: PASS |
| Single-word, common / medium / rare words | avg 62.7 / 4.7 / 0.9 ms | |
| Five words from a random document (n=100) | avg 102 ms, p95 198 ms, **max 311 ms** | < 1.5 s: PASS |
| Five very common words, worst case (n=10) | avg 157 ms, **max 208 ms** | < 1.5 s: PASS |
| Add document (n=20) | avg 0.6 ms; searchable in 8.8 ms | < 1 min: PASS |

## What this does NOT prove
* Concurrency was tested for correctness (`TestDynamic.test_concurrent_search_and_updates`), not benchmarked for throughput.
* Single run, no repetition, one machine (a 12-core laptop with 7.8 GB RAM). The Render free tier (512 MB RAM) has not been measured.
* The earlier 2,000-question and synthetic 30,000-document tables above are kept for comparison.