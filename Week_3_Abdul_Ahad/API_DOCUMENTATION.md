# API documentation

Base URL: `http://127.0.0.1:8000` locally, your Render URL when deployed. Interactive docs (Swagger): `/docs`.
Everything is JSON. Every error has the same shape: `{"error": "<code>", "message": "<human readable>", "details": [...optional]}`.

## GET /api/search
| Parameter | Type | Rules | Default |
|---|---|---|---|
| `q` | string | 1-200 characters, required | |
| `page` | int | >= 1 | 1 |
| `page_size` | int | 1-50 | 10 |
| `semantic` | bool | add GloVe related words | true |

```bash
curl "http://127.0.0.1:8000/api/search?q=git%20merge&page=1&page_size=10"
```
```json
{"query": "git merge", "total_hits": 33, "page": 1, "page_size": 10, "total_pages": 4, "took_ms": 2.1,
 "hits": [{"doc_id": 159872, "title": "...", "snippet": "...", "score": 21.75, "tags": ["git"],
           "creation_date": "2016-05-01T10:00:00.000Z", "view_count": 11141, "answer_count": 3, "author_name": "Maria Lopez"}],
 "expansions": {"rebase": 0.41}, "semantic_used": true, "semantic_available": true, "barrels_loaded": [0, 1]}
```
* `total_hits` = number of matching documents; only the best 1000 are pageable (`total_pages` accounts for that).
* Unknown words in the query are ignored; if nothing is known: `total_hits: 0`, `hits: []`.
* Errors: 422 `validation_error` (bad parameter), 422 `invalid_query` (only stopwords, e.g. "the and of").

## GET /api/autocomplete?prefix=...
Completes the LAST word of the text. Returns up to 5 suggestions, most frequent first. `{"prefix": "git me", "suggestions": ["git merge", "git memory"], "took_ms": 0.01}`. Empty or trailing-space prefix gives `[]`.

## GET /api/documents/{doc_id}
Full question, answers and attribution: `doc_id, title, body, answers[], score, view_count, answer_count, tags[], creation_date, author_id, author_name, author_url, is_dynamic, source_url, license{name,url}`.
`source_url` links to the original Stack Exchange question (null for documents added through the site). 404 `not_found` if the id does not exist; 422 if it is not an integer.

## POST /api/documents  (201)
```json
{"title": "required, 1-300 chars", "body": "required, up to 500,000 chars", "tags": ["up to 10"], "author_name": "optional"}
```
Response: `{"doc_ids": [1000000000], "count": 1}`. The document is searchable immediately. 422 on invalid input.

## POST /api/documents/upload  (201)
`{"filename": "docs.json", "content": "<file text>"}` (the web page reads the file in the browser and sends its text; max 5 MB).
* `.json`: one object or a list (max 200) of `{"title", "body", "tags"?, "author_name"?}` (`tags` may be a list or "a, b").
* `.txt`: the first non-empty line is the title; the whole text is the body.
* Everything is validated first: if one item is invalid (422 `invalid_document`) nothing is added.

## GET /api/health and GET /api/stats
`/api/health`: `{"status":"ok","documents":64407,"semantic_available":true}`. `/api/stats`: document/vocabulary counts, barrels cached, directory loads, memory (MB), autocomplete words, GloVe words and matrix size.

## Error codes
| HTTP | `error` | When |
|---|---|---|
| 422 | `validation_error` | wrong/missing/out-of-range parameter or body field |
| 422 | `invalid_query` | query has no searchable words |
| 422 | `invalid_document` | document or upload content rejected |
| 404 | `not_found` / `http_error` | unknown document id / unknown URL |
| 503 | `index_unavailable` | index missing or wrong version |
| 500 | `internal_error` | unexpected failure (details only in the server log) |
