"""Create the small index bundle needed to SERVE the site (no forward index, no raw inverted index).

    python scripts/package_index.py --index data/index --out deploy/index_bundle.zip [--glove data/glove_subset.npz]

Keeps: manifest.json lexicon.json doc_meta.jsonl doc_offsets.bin documents.bin barrels/
Drops: forward/ inverted_raw.jsonl delta/ (build-time / runtime-only files).  The zip contains a folder `index/`.
"""
import argparse
import zipfile
from pathlib import Path

KEEP_FILES = ["manifest.json", "lexicon.json", "doc_meta.jsonl", "doc_offsets.bin", "documents.bin"]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--index", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--glove", type=Path, help="optionally include glove_subset.npz as glove_subset.npz")
    a = ap.parse_args()
    if not (a.index / "barrels").is_dir():
        raise SystemExit("barrels/ missing: run  python -m engine.barrels --index <dir>  first")
    a.out.parent.mkdir(parents=True, exist_ok=True)
    total = 0
    with zipfile.ZipFile(a.out, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for name in KEEP_FILES:
            z.write(a.index / name, f"index/{name}")
            total += (a.index / name).stat().st_size
        for f in sorted((a.index / "barrels").glob("barrel_*.bin")):
            z.write(f, f"index/barrels/{f.name}")
            total += f.stat().st_size
        if a.glove:
            z.write(a.glove, "glove_subset.npz")
    print(f"bundle: {a.out}  uncompressed index files: {total / 1048576:.1f} MB   zip: {a.out.stat().st_size / 1048576:.1f} MB")


if __name__ == "__main__":
    main()
