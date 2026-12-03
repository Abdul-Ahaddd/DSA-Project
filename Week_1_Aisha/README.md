# Week 1: Data Ingestion & Index Generation (Aisha Naeem)

Streaming pipeline: `Posts.xml` / `Users.xml` -> clean + tokenise -> **lexicon**, **forward index**,
**inverted index**, **document store**. Python standard library only. No database.

## Setup (Python 3.11+)
```bash
unzip Week_1_Aisha.zip && cd Week_1_Aisha
python3 --version          # 3.11 or newer
# no pip install needed
```

## Run
```bash
# sample data (20 original docs in Stack Exchange format)
python3 -m src.index_builder --posts sample_data/Posts.xml --users sample_data/Users.xml --out sample_index
python3 -m src.verify_index sample_index              # prints: OK: index is consistent
sh scripts/run_all.sh                                  # all of the above + tests
```
Real dataset (not in the ZIP, ~hundreds of MB):
1. Download the Software Engineering Stack Exchange dump from the Internet Archive (`archive.org`, "Stack Exchange Data Dump", file `softwareengineering.stackexchange.com.7z`), extract `Posts.xml` and `Users.xml`.
2. `python3 -m src.index_builder --posts /path/Posts.xml --users /path/Users.xml --out data/index`
   (`--max-docs N` builds a deterministic subset; `--chunk-docs` trades RAM for speed.)

## Tests
```bash
python3 -m unittest discover -s tests -v     # 26 tests, expected: OK
```
Expected output is stored in `docs/sample_run_output.txt`.

## Module inventory
| File | Purpose |
|---|---|
| `src/dataset_parser.py` | streaming `iterparse` + bucketed question/answer join, `load_users`, `iter_documents` |
| `src/preprocessing.py` | `strip_html`, `tokenize` (single source of truth for indexing AND queries) |
| `src/lexicon.py` | `Lexicon` word<->id, JSON persistence |
| `src/forward_index.py` | `analyze_document` (public contract), sharded forward index writer/reader |
| `src/inverted_index.py` | external-merge-sort inverted index builder |
| `src/document_store.py` | compressed random-access document store + metadata file (added module, approved) |
| `src/index_builder.py` | `build_all()` + CLI, manifest, `BuildReport` |
| `src/verify_index.py` | independent consistency checker (extra) |
| `shared/` | frozen contract: `contracts.py`, `config.py`, `errors.py` |
| `scripts/generate_synthetic.py` | synthetic big-data generator for scale tests |
| `tests/test_week1.py` | unit + integration tests |
| `sample_data/`, `sample_index/` | sample input and generated output |
| `ARCHITECTURE.md`, `DATA_FORMATS.md`, `docs/BENCHMARK.md` | documentation |

## Known limitations
* Not yet run on the real 64,407-question dump; synthetic benchmark only (`docs/BENCHMARK.md`).
* Tokenizer: no stemming; non-ASCII letters are kept by `\w`, but there is no Unicode normalisation.
* `--max-docs` selects by bucket order (deterministic, not "first N by date").
* Forward/inverted indexes are JSON lines (readable, but larger than binary). Week 2 converts the inverted index to binary barrels.
* `verify_index` loads everything into RAM: use on samples/subsets.
* The 8 spec-mandated documents beyond these (API, deployment, report ...) belong to later weeks.

## Integration notes for Member 2 (Amman)
Input you consume from an index directory (see `DATA_FORMATS.md`): `manifest.json`, `lexicon.json`,
`inverted_raw.jsonl` (sorted by word_id, postings sorted by doc_id), `doc_meta.jsonl` / `DocumentStore.iter_meta()`
for ranking metadata (title, score, views, answer count, tags, date, doc length), `documents.bin` for snippets/details.
* Partition with `barrel_id = word_id // BARREL_SIZE` (2000) by streaming `iter_inverted_raw()`.
* For dynamic documents call `analyze_document(doc, lexicon)` so tokenisation is identical.
* `manifest.json["stage"]` is `week1_raw`; set it to `week2_barrels` and bump nothing else unless a format changes.
* Do not edit `shared/`: raise a PR for all three members.


```
