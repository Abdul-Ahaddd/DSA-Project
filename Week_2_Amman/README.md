# Week 2: Search Engine, Barrels & Ranking (Amman Tahir)

Takes the Week 1 index and builds the retrieval engine: **barrels**, **single/multi-word search**, **ranking**,
**pagination-ready results** and a **delta index** for documents added at run time. Python standard library only, no database.

## Setup (Python 3.11+)
```bash
unzip Week_2_Amman.zip && cd Week_2_Amman        # make sure you are in the folder that contains engine/ and tests/
python --version
```
Week 1 code is bundled unmodified in `week1_deps/` (or used from `../Week_1_Aisha` when both folders sit side by side).

## 1. Tests (no data needed)
```bash
python -m unittest discover -s tests -v          # expected: Ran 32 tests ... OK (skipped=1)
```
The skipped test runs against real data when `SE_REAL_INDEX` points to an index with barrels
(`set SE_REAL_INDEX=data\index` on Windows, `export SE_REAL_INDEX=data/index` on Mac/Linux).

## 2. Build barrels for YOUR real index (made by Week 1)
```bash
python -m engine.barrels --index C:\path\to\Week_1_Aisha\data\index --verify
```
Reads `inverted_raw.jsonl`, writes `barrels/` into the same index folder and sets `"stage": "week2_barrels"` in `manifest.json`.
`--verify` re-reads every barrel and compares it with the raw index (should print `VERIFY OK`). Expect a few minutes for the full dataset (30k synthetic docs took 8 s to build).
Do the same on the 2,000-document index first if you want a quick check.

## 3. Try searches
```bash
python -m engine.search_engine --index C:\path\to\data\index "git merge"
python scripts/demo_queries.py C:\path\to\data\index "singleton pattern" "microservices" "unit testing legacy code"
```

## 4. Benchmark on the full index and send me the JSON
```bash
python -m engine.benchmark --index C:\path\to\data\index --queries 200
```
Writes `benchmarks/results_<time>.json` and prints PASS/FAIL per project target. **Only these real-data numbers count**; the numbers in `docs/BENCHMARKS.md` are from a 2,000-document real index and a 30,000-document synthetic index.

## Use from Python (this is the interface Week 3 calls)
```python
from pathlib import Path
from engine.search_engine import SearchEngine
from shared.contracts import NewDocument
eng = SearchEngine(Path("data/index"))
resp = eng.search("git merge", page=1, page_size=10)        # SearchResponse
doc_id = eng.add_document(NewDocument(title="...", body="...", tags=["git"]))
```

## Module inventory
| File | Purpose |
|---|---|
| `engine/barrels.py` | barrel format, varint codec, partitioner CLI (`python -m engine.barrels`), verifier |
| `engine/barrel_manager.py` | selective loading, LRU directory cache, `get_term`, `get_postings`, `doc_freq` |
| `engine/query_processor.py` | tokenise, fetch, intersect, score, rank |
| `engine/ranking.py` | BM25 + field boost + proximity + metadata prior |
| `engine/delta_index.py` | runtime document addition (**approved extra module**) |
| `engine/search_engine.py` | `SearchEngine` facade, snippets, result cache |
| `engine/memory.py`, `engine/benchmark.py` | RAM measurement, benchmark |
| `scripts/build_barrels.py`, `scripts/demo_queries.py` | wrappers / demo |
| `tests/` | 32 tests; `tests/data/` = copy of the Week 1 sample XML |
| `benchmarks/` | measured results + demo query output on real data |
| `docs/RANKING.md`, `ARCHITECTURE.md`, `docs/BENCHMARKS.md` | formula, design, results |
| `week1_deps/`, `shared/` | unmodified Week 1 modules; frozen shared contract |

## Known limitations
See `ARCHITECTURE.md`. The important ones: no compaction of dynamic documents into barrels; weights untuned; full-dataset benchmark not yet run (needs your index); Windows RAM measurement untested.

## Integration notes for Member 3 (Abdul Ahad)
* Import: put Week 2 and Week 1 folders on `sys.path` (`import engine` does this for Week 1 automatically) and use `SearchEngine`.
* `search(query, page, page_size, expansions)` raises `InvalidQueryError` (HTTP 422) for empty/stopword-only queries and `page < 1`; unknown words are ignored; `page_size` is capped at 100.
* `get_document(id)` returns `DocumentRecord | None` (HTTP 404 when None). `add_document(NewDocument)` returns the new id (>= 1,000,000,000) and raises `ValueError` for empty title/body, title > 300 or body > 500,000 chars (HTTP 422).
* `vocabulary()` yields `(word, document_frequency)` for the Trie, including words from added documents. Rebuild the Trie after bulk additions.
* `expansions` = `{word: weight in (0,1]}`; words not in the vocabulary and the query's own words are ignored; expansions switch the query to OR mode.
* `SearchEngine` is thread-safe for concurrent `search` plus `add_document` (create ONE instance per process).
* Index folder must contain `barrels/` (run step 2). Dynamic documents are stored in `<index>/delta/delta_log.jsonl`; keep that folder on persistent disk when deploying.

## Git commands (Amman, YOUR OWN account)
```bash
git clone https://github.com/<team-org>/advanced-search-engine.git && cd advanced-search-engine
git config user.name "Amman Tahir" && git config user.email "<your GitHub e-mail>"
git checkout -b feat/amman-search-engine
# copy the unzipped Week_2_Amman/ folder into the repo, then commit in logical steps:
git add Week_2_Amman/engine/barrels.py Week_2_Amman/scripts/build_barrels.py && git commit -m "Implement barrel partitioning and binary barrel format"
git add Week_2_Amman/engine/barrel_manager.py && git commit -m "Add selective barrel loading with LRU directory cache"
git add Week_2_Amman/engine/query_processor.py && git commit -m "Implement single and multi-word retrieval with sorted-list intersection"
git add Week_2_Amman/engine/ranking.py Week_2_Amman/docs/RANKING.md && git commit -m "Add BM25 ranking with field, proximity and metadata prior"
git add Week_2_Amman/engine/delta_index.py && git commit -m "Add delta index for dynamic document addition"
git add Week_2_Amman/engine/search_engine.py Week_2_Amman/engine/__init__.py && git commit -m "Add SearchEngine facade with pagination and snippets"
git add Week_2_Amman/engine/memory.py Week_2_Amman/engine/benchmark.py Week_2_Amman/benchmarks && git commit -m "Add benchmark and cross-platform memory measurement"
git add Week_2_Amman/tests Week_2_Amman/scripts && git commit -m "Add Week 2 unit, integration and concurrency tests"
git add Week_2_Amman/README.md Week_2_Amman/ARCHITECTURE.md Week_2_Amman/docs Week_2_Amman/requirements.txt Week_2_Amman/week1_deps Week_2_Amman/shared && git commit -m "Document Week 2 architecture, ranking and benchmarks"
git push -u origin feat/amman-search-engine      # open a Pull Request; Aisha or Abdul Ahad reviews/merges
```
