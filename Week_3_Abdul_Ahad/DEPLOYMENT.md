# Deployment guide (Render; Railway notes at the end)

**I could not deploy for you: it needs your GitHub and Render accounts. These steps are untested end-to-end; the pieces (packaging script, download script, start command) were tested locally.**

## What gets deployed
The Week 3 folder (code + frontend + bundled Week 1/2 code in `week_deps/`) plus the data:
`index/` (manifest, lexicon, doc_meta, doc_offsets, documents.bin, barrels/) and `glove_subset.npz`.
The data is NOT in Git (too big). It is packaged into one zip, attached to a GitHub Release, and downloaded during the Render build.
The forward index and `inverted_raw.jsonl` are NOT needed to serve searches (they are build-time files), so the bundle is much smaller than your 707 MB index folder.

## Step 1: Build the data bundle on your computer
```
python scripts\prepare_glove.py --glove "C:\path\to\glove.6B.100d.txt" --index "C:\...\data\index" --out data\glove_subset.npz
python scripts\package_index.py --index "C:\...\data\index" --glove data\glove_subset.npz --out deploy\index_bundle.zip
```
It prints the bundle size. (GitHub release files may be up to 2 GB each.)

## Step 2: Publish the bundle
1. On GitHub open your repository > Releases > Draft a new release > tag `data-v1`.
2. Attach `index_bundle.zip` and publish.
3. Right-click the attached file > copy link address. Example: `https://github.com/<org>/<repo>/releases/download/data-v1/index_bundle.zip`. The repository must be PUBLIC (or host the zip elsewhere with a public link).

## Step 3: Get the code into GitHub
Commit the Week 3 folder (see the Git commands in README). The repo's `.gitignore` already excludes `data/` and `*.zip`.

## Step 4: Create the Render service
1. render.com > New > Web Service > connect your GitHub repo.
2. Enter:
| Field | Value |
|---|---|
| Root Directory | `Week_3_Abdul_Ahad` |
| Runtime | Python 3 |
| Build Command | `pip install -r requirements.txt && python scripts/fetch_index.py` |
| Start Command | `uvicorn app.main:create_app_from_env --factory --host 0.0.0.0 --port $PORT` |
| Health Check Path | `/api/health` |
| Instance type | Free to try; Starter if it is too slow or runs out of memory |
3. Environment variables:
| Key | Value |
|---|---|
| `PYTHON_VERSION` | `3.12.7` |
| `INDEX_URL` | the release link from step 2 |
| `SE_INDEX_DIR` | `data/index` |
| `SE_GLOVE_PATH` | `data/glove_subset.npz` |
| `SE_AUTOCOMPLETE_MAX_WORDS` | `30000` (lower it if memory is tight) |
(`render.yaml` contains the same values as an optional Blueprint.)
4. Create. The first build downloads the bundle and takes several minutes. When it says "Live", open the `https://<name>.onrender.com` URL.

## Step 5: Verify the deployment (this is the evidence for the report)
1. `https://<name>.onrender.com/api/health` returns `{"status":"ok","documents":64407,...}`.
2. Search, autocomplete, document view, add document: repeat the checklist in README step 6 on the public URL, also from a phone.
3. `https://<name>.onrender.com/api/stats`: note `memory_mb` (the free instance has 512 MB).
4. Time a five-word search from your browser's developer tools (Network tab). Write the numbers in `docs/TESTING_AND_PERFORMANCE.md`. Do not claim the performance targets on the host without this.

## Known deployment limits (free tier)
* **Memory:** 512 MB. My estimate is 250-300 MB (engine 115 MB measured on the full index + Trie + GloVe + web server) but that is NOT measured on Render. If the service is killed for memory, lower `SE_AUTOCOMPLETE_MAX_WORDS`, or use a paid instance.
* **CPU:** a free instance has a fraction of a CPU: searches will be slower than on your laptop. Re-measure.
* **Temporary disk:** documents added on the live site are lost on restart/redeploy (they are written to `data/index/delta/`). A paid instance with a persistent disk keeps them.
* **Sleep:** free services spin down after inactivity; the first request afterwards takes a while (the index is loaded at start). Open the site a few minutes before the demonstration.
* Anyone with the URL can add documents (no authentication).

## Re-syncing the bundled code
`week_deps/` is a copy of `Week_2_Amman/engine` and `Week_1_Aisha/src`. If those folders change, copy them again:
`xcopy /E /I /Y ..\Week_2_Amman\engine week_deps\engine` and `xcopy /E /I /Y ..\Week_1_Aisha\src week_deps\src`.

## Railway
New project > Deploy from GitHub repo > set the service root directory to `Week_3_Abdul_Ahad`; same build and start commands (use `$PORT`), same environment variables (Railway reads `requirements.txt` automatically).
