# Week 2 Architecture (Amman Tahir): barrels, retrieval, ranking

```
data/index (Week 1)            python -m engine.barrels              runtime
inverted_raw.jsonl ──stream──► barrels/barrel_NNNN.bin  ──┐
doc_meta.jsonl ───────────────────────────────────────────┤► Ranker (RAM: len, prior, meta per doc)
lexicon.json ─────────────────────────────────────────────┤► Lexicon
documents.bin ────────────────────────────────────────────┘► DocumentStore (snippets / details)
                                                              BarrelManager (LRU of barrel directories)
 query ─► tokenize (Week 1) ─► QueryPlan ─► fetch postings: barrel (1 seek) + DeltaIndex (RAM)
       ─► intersect (shortest first) or OR ─► BM25 accumulate ─► top-K ─► proximity rerank ─► page
```

## Modules
| Module | Role |
|---|---|
| `barrels.py` | binary format, varint codec, `build_barrels()` (streaming partitioner), `verify_barrels()` |
| `barrel_manager.py` | `barrel_for()`, LRU cache of barrel *directories*, one-seek term reads, `doc_freq()`, vocabulary scan |
| `query_processor.py` | query plan, `intersect_sorted()`, scoring pipeline, AND / OR fallback |
| `ranking.py` | `Ranker` (BM25 parts, prior, proximity), `RankingConfig` |
| `delta_index.py` | **approved addition**: runtime document addition (append-only log + RAM postings), lock-free reads |
| `search_engine.py` | `SearchEngine` facade used by Week 3: `search`, `get_document`, `add_document`, `vocabulary`, `stats`; result cache; snippets |
| `memory.py`, `benchmark.py` | cross-platform RAM measurement; benchmark CLI |

## Barrel partitioning (viva)
`barrel_id = word_id // 2000`. Alternatives: hash (`id % N`) forces a rehash when N grows; by-frequency needs a global sort and moves words when counts change. Range partitioning on dense, first-seen ids means **new words get new, larger ids, so a new barrel simply appears and old barrels never change** (future expansion). `barrel_size` is stored in `manifest.json` (authoritative over the constant).
Binary layout (little endian): header `BRL1|version|barrel_id|term_count` (14 B), directory rows `word_id u32 | offset u64 | length u32 | df u32` (20 B, sorted), then per-term postings as varints (doc-id deltas, tf, fields, position count, position deltas).
**Selective loading:** at query time only the 40 KB directory of each needed barrel is cached (LRU, 64 by default); the term's postings are fetched with a binary search in the directory and one `seek + read`. Postings of the other ~2000 terms are never read. A query with words from several barrels simply touches several barrels (`SearchResponse.barrels_loaded` reports which). The inverted index is never loaded into RAM.
Measured: barrels are about 2.6-2.9x smaller than the JSON inverted index.

## Retrieval
* **Single word:** decode the term's postings, score, take top K = 1000.
* **Multi word:** intersect doc-id lists starting from the shortest; each id is searched in the other list with a forward-only binary search: about `|shortest| x log |longest|`. If fewer than `and_min_results` (10) documents contain all words, the engine switches to OR: all documents containing any word are scored; `coverage^2` keeps full matches on top.
* **Semantic expansions** (`expansions={word: weight}`, from Week 3) are OR terms with weight < 1; unknown words and the query's own words are dropped; they force OR mode so synonym-only documents can appear below exact matches.
* **Unknown query words** are ignored (lenient); if no word is known the result is empty (not an error). Empty / stopword-only queries raise `InvalidQueryError`.
* **Pagination:** the top 1000 are ranked once (cached per query, keyed by the delta version), pages slice that list. `total_hits` is the number of matching documents; pages beyond rank 1000 are empty.

## Dynamic documents (delta index)
`add_document()` validates, appends the record to `delta/delta_log.jsonl` (flush + fsync), analyses it with Week 1's `analyze_document` (new words get new ids appended to the in-memory lexicon), adds postings to RAM lists and **publishes `committed_max` last**. Readers take no lock and ignore postings above `committed_max`, so a search never blocks and never sees a half-added document. Dynamic ids start at 1,000,000,000, so a delta posting list can simply be appended to the barrel list and stays sorted. On start-up the log is replayed in order, which reproduces the same word ids (torn last line after a crash is dropped).
Writers are serialised by one lock; searches are lock-free. Tested with 4 reader threads + a writer.

## Dependencies
stdlib only. Week 1 modules used: `preprocessing.tokenize`, `Lexicon`, `analyze_document`, `DocumentStore`, `iter_inverted_raw`. They are found next to this folder (`../Week_1_Aisha`) or in the bundled unmodified copy `week1_deps/`.

## Known limitations
1. **No compaction:** dynamic documents stay in the delta log/RAM and are never merged into barrels (fine for hundreds or a few thousand added documents; startup replay time and RAM grow with them). Planned for Week 4 if time permits.
2. Dynamic documents have no ViewCount/Score, so their metadata prior is about 1.0-1.05.
3. Only the first 32 positions per term are stored, so proximity is approximate for very frequent terms.
4. No stemming: "merge" does not match "merging" (semantic expansion in Week 3 partly compensates).
5. Ranking weights are untuned starting values (see `docs/RANKING.md`).
6. Benchmarks are on a 2,000-document real index and a 30,000-document synthetic index, not the full dataset (see `docs/BENCHMARKS.md`).
