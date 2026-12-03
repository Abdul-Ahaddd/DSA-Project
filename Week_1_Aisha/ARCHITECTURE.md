# Week 1 Architecture and Algorithms

```
Posts.xml ──iterparse──► question/answer BUCKET files (Id % B / ParentId % B)
                              │ per-bucket join
                              ▼
                     DocumentRecord stream ─► analyze_document ─► ForwardEntry ─► forward shards (JSONL)
                              │                      │ (lexicon.get_or_add)
                              ▼                      ▼
                       DocumentStoreWriter       lexicon.json
                              │
   forward shards ──► chunked inversion ──► sorted run files ──► heap k-way merge ──► inverted_raw.jsonl
```

## Algorithms (viva notes)
**Bucketed join.** Answers come after their questions in the XML, so a join needs random access. We hash both
questions and answers to the same bucket by `question_id % B`, then join one small bucket at a time. Memory
= O(dataset / B). Complexity O(N) time, two sequential passes.

**Tokenizer.** Lowercase, regex `\w+` with an optional leading `.` (".net") and optional `+ ++ #` suffix ("c++", "c#"),
then drop stopwords, tokens <2 chars (except `c`, `r`) and >30 chars. Same function for queries (Week 2).

**Lexicon.** Dict for word->id, list for id->word. IDs assigned in first-seen order, so the build is deterministic.

**Forward entry.** Token stream = title + tags + body + answers. Per word: exact tf, field bit flags (title/tags),
first 32 positions. Position = index in the stream. Capping positions bounds file size; tf stays exact.

**Inverted index by external merge sort.** (1) invert `chunk_docs` documents in RAM, (2) write a run sorted by word_id,
(3) `heapq.merge` all runs by word_id, concatenate postings for equal ids and sort by doc_id. Time O(P log R) for P postings and R runs;
RAM O(chunk). Output is independent of chunk size (tested byte-for-byte).

**Document store.** zlib-compressed JSON per document, fixed-width offset table sorted by doc_id, binary search lookup, one seek per read.

## Consistency guarantees (tested)
* forward and inverted indexes are exact transposes; df = len(postings); cf = sum(tf); postings sorted by doc_id; words sorted by id
* lexicon ids unique and dense; builds are byte-reproducible

## Dependencies
stdlib only (`xml.etree.ElementTree`, `json`, `heapq`, `zlib`, `struct`, `array`, `bisect`).
