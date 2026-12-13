"""Download and unpack the index bundle at deploy time (used in the Render build command).

    INDEX_URL=https://github.com/<org>/<repo>/releases/download/v1/index_bundle.zip python scripts/fetch_index.py

Creates data/index/ (and data/glove_subset.npz if the bundle contains it).  Does nothing if data/index exists.
"""
import os
import shutil
import sys
import urllib.request
import zipfile
from pathlib import Path

DATA = Path("data")


def main() -> None:
    if (DATA / "index" / "manifest.json").exists():
        print("data/index already present - nothing to download")
        return
    url = os.environ.get("INDEX_URL")
    if not url:
        sys.exit("INDEX_URL is not set (URL of index_bundle.zip)")
    DATA.mkdir(exist_ok=True)
    zpath = DATA / "bundle.zip"
    print("downloading", url)
    urllib.request.urlretrieve(url, zpath)
    with zipfile.ZipFile(zpath) as z:
        for m in z.namelist():                          # refuse path traversal
            if m.startswith("/") or ".." in Path(m).parts:
                sys.exit(f"unsafe path in zip: {m}")
        z.extractall(DATA)
    zpath.unlink()
    if not (DATA / "index" / "manifest.json").exists():
        shutil.rmtree(DATA / "index", ignore_errors=True)
        sys.exit("bundle does not contain index/manifest.json")
    print("index ready:", sum(f.stat().st_size for f in (DATA / "index").rglob("*") if f.is_file()) // 1048576, "MB")


if __name__ == "__main__":
    main()
