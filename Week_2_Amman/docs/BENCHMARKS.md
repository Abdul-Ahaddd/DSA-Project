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

## What this does NOT prove
* **The real 64,407-question index has not been benchmarked.** The synthetic set has the right document count order of magnitude and extremely long posting lists (its most common words occur in almost every document, which is harsher than real text after stopword removal), but its vocabulary is 30k words, not 299k. The lexicon and metadata for the real set will use more RAM than shown; the barrel part will not. **Run the command above on your full `data/index` and replace this table with the real numbers.** (Barrels must first be built: `python -m engine.barrels --index data/index --verify`.)
* Concurrency was tested for correctness (`TestDynamic.test_concurrent_search_and_updates`), not benchmarked for throughput.
* Windows memory measurement (`engine/memory.py`, ctypes) was written but could only be run on Linux here; if it prints -1 the benchmark reports RAM as UNMEASURED.
* Single run, no repetition, one machine.
