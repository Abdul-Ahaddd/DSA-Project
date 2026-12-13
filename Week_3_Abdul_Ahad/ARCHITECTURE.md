# Week 3 Architecture (Abdul Ahad Mehmood): semantic search, autocomplete, API, UI

```
Browser (frontend/: HTML + CSS + vanilla JS + fetch)
   |  JSON over HTTP
FastAPI (app/api.py)  --pydantic validation, unified error handler--
   |-- /api/autocomplete --> Autocomplete --> Trie (top-5 stored in every node)
   |-- /api/search -------> SemanticSearcher --> EmbeddingsManager (GloVe subset, cosine)  --expansions-->
   |                                         \--> Week 2 SearchEngine.search(query, page, size, expansions)
   |-- /api/documents* ---> SearchEngine.add_document (+ Trie update)  /  get_document
   '-- static files for /
```
## Algorithms (viva notes)
**Trie with cached top-k.** Each node stores the 5 best words (document frequency, then alphabetical) that pass through it. A lookup walks the prefix (one dict lookup per character) and returns the stored tuple: O(len(prefix)), independent of vocabulary size. Inserting updates the lists on the word's path, O(len x k). Measured on 100,000 random words: avg 0.001 ms, max 0.03 ms per lookup (target: < 100 ms). HTTP round trip about 1 ms locally.
*Why not a plain trie + DFS?* A DFS of the subtree below a short prefix visits thousands of nodes; the cached lists make the cost constant.
**Memory control.** A Trie node costs memory. 60,000 random words used 79 MB (1,381 bytes/word, a pessimistic case because random words share few prefixes). Therefore only words with document frequency >= 2 are inserted, at most `max_words` (default 40,000, env `SE_AUTOCOMPLETE_MAX_WORDS`), highest frequency first.
**GloVe subset.** The 400k-word GloVe file is streamed once; only words that exist in our lexicon are kept, unit-normalised, saved as float16 (`glove_subset.npz`), loaded as float32. 60,000 words x 100 dims = 22.9 MB RAM (10.7 MB file). Cosine similarity of unit vectors = dot product: `matrix @ vector`, then `argpartition` for the top k. Measured: 1.3 ms per word at 60,000 vectors.
**Semantic search = query expansion.** For each query word with a vector: its k=5 nearest words with cosine >= 0.6 become extra OR terms for the engine, weight = 0.5 x cosine (at most 8 terms). Typed words always weigh more than related ones, and Week 2's coverage rule keeps documents containing the typed words above documents containing only related words. The related words are returned in the response and shown to the user, so the effect is transparent. No LLM or transformer embedding is used.
**API.** Plain `def` endpoints run in FastAPI's thread pool, so searches are concurrent; Week 2's engine is thread-safe. Pydantic validates request bodies; query parameters are validated by FastAPI. One error format for every failure.
**Frontend.** No framework. All server text is inserted with `textContent`, never `innerHTML` (documents cannot inject HTML/JS; tested). Autocomplete is debounced (80 ms) and ignores out-of-date responses; searches ignore out-of-date responses too. The URL (`?q=&page=` / `?doc=`) reflects the state, so the back button works.

## Dependencies
Python: fastapi, uvicorn, pydantic, numpy (test only: httpx). Front end: none. Node + jsdom only for the optional browser-level test.

## Known limitations
1. **Semantic quality with real GloVe has not been verified here** (the GloVe download is not reachable from the build environment). The mechanics are tested with a synthetic GloVe-format file; run `python -m app.semantic_search` on your real subset and look at the neighbours.
2. Related words are per-word neighbours; there is no word-sense disambiguation ("python" the snake vs the language), and tokens absent from GloVe (code identifiers) get no expansions.
3. Autocomplete suggests words, not past queries or titles; only the last word is completed.
4. Trie memory is high per word (see above) and is bounded by `max_words`.
5. Documents added through the site are stored in `<index>/delta/delta_log.jsonl`. On hosts with an ephemeral disk (Render free) they are lost on restart/redeploy.
6. No authentication or rate limiting: anyone with the URL can add documents. Acceptable for a course demo; do not expose publicly for long.
7. Browser testing was done with jsdom (a simulated DOM), not in real Chrome/Firefox/Safari: layout, CSS and mobile appearance are NOT verified. Open the site in a browser and in the phone-size view before the presentation.
8. Worst-case latency (five most frequent words) is slow-ish on small CPUs, see README step 7.
