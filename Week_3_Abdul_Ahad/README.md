# Week 3: Semantic Search, Autocomplete, API & Web Application (Abdul Ahad Mehmood)

The web application: a FastAPI backend (search, autocomplete, documents, uploads), GloVe-based semantic query
expansion, a Trie autocomplete and a responsive vanilla-JS front end. It uses Week 2's `SearchEngine` and the index from Week 1.

## What you need before starting

| Need                  | Where it comes from                                                                                                                                                                                  |
| --------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Python 3.11+          | you have 3.14.6                                                                                                                                                                                      |
| An index WITH barrels | your full index, e.g. `C:\Users\DELL\Downloads\Week_1_Aisha\Week_1_Aisha\data\index`, after `python -m engine.barrels --index <path> --verify` (Week 2, step 3). The folder must contain `barrels\`. |
| (later) GloVe vectors | `glove.6B.zip` from https://nlp.stanford.edu/data/glove.6B.zip (about 822 MB; contains `glove.6B.100d.txt`). Step 5.                                                                                 |
| (optional) Node.js    | only for the browser-level test, step 3                                                                                                                                                              |

## Step 1: Unzip and open a terminal in the right folder

Unzip `Week_3_Abdul_Ahad.zip` to its OWN folder and open a terminal in the folder that contains `app`, `frontend`, `tests`, `scripts`.

```
dir
```

You must see `app`, `frontend`, `week_deps`, `requirements.txt`. If you only see another `Week_3_Abdul_Ahad` folder, `cd` into it.

## Step 2: Install the dependencies (once)

```
pip install -r requirements-dev.txt
```

If pip fails on Python 3.14 (a package without a prebuilt wheel), run `python -m pip install --upgrade pip` and retry; if it still fails, install Python 3.12 and use it for this project.

## Step 3: Run the tests (no data needed)

```
python -m unittest discover -s tests -v
```

Expected: `Ran 26 tests ... OK`. It prints one line with the Trie speed (`[trie 100k words] avg ... ms`).

Optional browser-level test (needs Node.js; it loads the real page in a simulated browser and clicks through it). Use two terminals.

```
:: terminal A, in the Week 3 folder: build a 20-document sample index and start the server
python -c "import sys; sys.path.insert(0,'tests'); from pathlib import Path; from helpers3 import build_index; build_index(Path('sample_idx'))"
python -m app.main --index sample_idx --port 8765 --no-persist

:: terminal B: run the browser test
cd tests\e2e
npm install
set BASE_URL=http://127.0.0.1:8765
node run_e2e.mjs
```

Expected last line: `ALL FRONTEND CHECKS PASSED` (36 checks). Without a GloVe file the "related words" check fails; that is expected. To include it,
add `--glove <any glove_subset.npz>` to the server command.

## Step 4: Run the application on your real index (without GloVe first)

```
python -m app.main --index "C:\Users\DELL\Downloads\Week_1_Aisha\Week_1_Aisha\data\index" --no-persist
```

Wait until it prints `Open http://127.0.0.1:8000/` (start-up takes a few seconds: it builds the autocomplete Trie). Open that address in your browser.
`--no-persist` means documents you add are NOT saved to the index folder (good for experiments). Remove it when you want them saved.
Stop the server with Ctrl+C.

## Step 5: Add semantic search (GloVe)

1. Download and unzip `glove.6B.zip`; you need `glove.6B.100d.txt`.
2. Reduce it to the words of your index (about a minute):

```
python scripts\prepare_glove.py --glove "C:\path\to\glove.6B.100d.txt" --index "C:\...\data\index" --out data\glove_subset.npz
```

It prints how many index words have a vector (expected: tens of thousands) and the RAM needed. 3. LOOK at the vectors (important, I could not do this for you):

```
python -m app.semantic_search --glove data\glove_subset.npz merge database thread
```

The neighbours should be related words (for "merge": branch, combine, rebase ... something sensible). If they look random, tell me. 4. Start the app with GloVe:

```
python -m app.main --index "C:\...\data\index" --glove data\glove_subset.npz --no-persist
```

## Step 6: What to check in the browser (about 10 minutes)

| Do this                                                                            | Expected                                                                                                        |
| ---------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------- |
| Type `pyth` slowly                                                                 | a dropdown with at most 5 suggestions appears under the box; arrow keys + Enter select one                      |
| Search `git merge`                                                                 | results with highlighted words, count and time, e.g. "33 results (2 ms)"                                        |
| Search `merge` with the checkbox on, then off                                      | with it on, "Also matching related words" chips appear and there are more results                               |
| Search a common word (e.g. `use`)                                                  | page numbers appear; Next/Previous and a page number work; the browser Back button returns to the previous page |
| Click a result title                                                               | the full question and answers, the author link, a link to the original question and "CC BY-SA 4.0"              |
| "Add document" > "Write it"                                                        | after adding, search for a unique word from it: it is found immediately                                         |
| "Upload JSON" with `[{"title":"Test A","body":"hello zzprobe"}]` saved as `t.json` | "Added 1 document"; then search `zzprobe`                                                                       |
| "Upload text file" with a `.txt` file                                              | first line becomes the title                                                                                    |
| Upload a broken JSON file                                                          | a readable red error message, nothing added                                                                     |
| Stop the server, then search                                                       | "Cannot reach the server" with a Retry button                                                                   |
| Shrink the browser window to phone width (or use the developer tools device mode)  | layout stays usable, button full width                                                                          |

## Step 7: Check speed and memory

While the app runs, open http://127.0.0.1:8000/api/stats : look at `memory_mb`, `autocomplete_words`, `semantic_matrix_mb`.
Worst-case search speed (five most frequent words) on your real index:

```
python scripts\worst_case_queries.py --index "C:\...\data\index"
```

Send me the output of both (it must say PASS for the 1.5 s target).

## Step 8: Deploy

See `DEPLOYMENT.md` (Render, with the index bundle hosted as a GitHub release file).

## Module inventory

| File                                                                                      | Purpose                                                                                 |
| ----------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------- |
| `app/trie.py`                                                                             | Trie with top-k lists per node                                                          |
| `app/autocomplete.py`                                                                     | Trie built from the engine vocabulary, multi-word input, incremental updates            |
| `app/embeddings_manager.py`                                                               | GloVe loading (streamed, filtered), cosine, nearest words                               |
| `app/semantic_search.py`                                                                  | query expansion, `SemanticSearcher`, CLI to inspect neighbours                          |
| `app/api.py`                                                                              | FastAPI app factory, endpoints, validation, error handling, upload parsing              |
| `app/main.py`                                                                             | entry point (`python -m app.main`, or `uvicorn app.main:create_app_from_env --factory`) |
| `frontend/`                                                                               | `index.html`, `style.css`, `app.js`                                                     |
| `scripts/prepare_glove.py`, `package_index.py`, `fetch_index.py`, `worst_case_queries.py` | GloVe reduction, deploy bundle, deploy download, worst-case timing                      |
| `tests/test_week3.py`, `tests/e2e/`                                                       | 26 Python tests; 36 browser-level checks                                                |
| `API_DOCUMENTATION.md`, `DEPLOYMENT.md`, `ARCHITECTURE.md`, `render.yaml`                 | documentation and deploy config                                                         |
| `week_deps/`, `shared/`                                                                   | unmodified Week 1 + Week 2 code (used when this ZIP is alone); frozen contract          |

## Known limitations

See `ARCHITECTURE.md`. Most important: semantic quality with real GloVe not verified; real browsers not tested (jsdom only); no authentication; added documents are lost on hosts with a temporary disk; Trie RAM.

## Troubleshooting

| Message                                              | Meaning / fix                                                                              |
| ---------------------------------------------------- | ------------------------------------------------------------------------------------------ |
| `No module named 'app'`                              | wrong folder: `cd` into the folder containing `app\`                                       |
| `No module named 'fastapi'`                          | step 2 not done                                                                            |
| `IndexNotFoundError: barrels not built`              | run `python -m engine.barrels --index <path> --verify` first                               |
| `manifest.json not found`                            | `--index` must point to the folder that contains `manifest.json`                           |
| page shows but search says "Cannot reach the server" | the server stopped or another program uses port 8000: add `--port 8001` and open that port |
| `semantic_available: false`                          | the `--glove` file path is wrong or missing (the app still works without it)               |

## Git commands (Abdul Ahad, YOUR OWN account)

```bash
git clone https://github.com/<team-org>/advanced-search-engine.git && cd advanced-search-engine
git config user.name "Abdul Ahad Mehmood" && git config user.email "<your GitHub e-mail>"
git checkout -b feat/abdul-app
# copy the unzipped Week_3_Abdul_Ahad/ folder into the repo, then commit in logical steps:
git add Week_3_Abdul_Ahad/app/trie.py && git commit -m "Implement Trie autocomplete with cached top-k"
git add Week_3_Abdul_Ahad/app/autocomplete.py && git commit -m "Add autocomplete service with multi-word and incremental updates"
git add Week_3_Abdul_Ahad/app/embeddings_manager.py Week_3_Abdul_Ahad/scripts/prepare_glove.py && git commit -m "Add GloVe embeddings manager with cosine similarity"
git add Week_3_Abdul_Ahad/app/semantic_search.py && git commit -m "Add GloVe semantic matching by query expansion"
git add Week_3_Abdul_Ahad/app/api.py Week_3_Abdul_Ahad/app/main.py Week_3_Abdul_Ahad/app/__init__.py && git commit -m "Create FastAPI endpoints with validation and error handling"
git add Week_3_Abdul_Ahad/frontend/index.html Week_3_Abdul_Ahad/frontend/style.css && git commit -m "Build responsive search page layout"
git add Week_3_Abdul_Ahad/frontend/app.js && git commit -m "Add search, autocomplete, pagination and document view to the frontend"
git add Week_3_Abdul_Ahad/tests && git commit -m "Add API, Trie, embeddings and frontend integration tests"
git add Week_3_Abdul_Ahad/scripts Week_3_Abdul_Ahad/render.yaml Week_3_Abdul_Ahad/requirements.txt Week_3_Abdul_Ahad/requirements-dev.txt && git commit -m "Add deployment scripts and Render configuration"
git add Week_3_Abdul_Ahad/README.md Week_3_Abdul_Ahad/ARCHITECTURE.md Week_3_Abdul_Ahad/API_DOCUMENTATION.md Week_3_Abdul_Ahad/DEPLOYMENT.md Week_3_Abdul_Ahad/docs Week_3_Abdul_Ahad/week_deps Week_3_Abdul_Ahad/shared && git commit -m "Document API, architecture and deployment"
git push -u origin feat/abdul-app      # open a Pull Request; Aisha or Amman reviews/merge
```

Live demo: https://se-search-engine.onrender.com

Live URL: https://se-search-engine.onrender.com
Plan: Render Free (512 MB)
Documents: 64,407
GloVe file: glove.6B.100d.txt, with the neighbours from Step 2
The /api/health and /api/stats text, with the credit for GloVe