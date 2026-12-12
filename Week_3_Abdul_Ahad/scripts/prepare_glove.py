"""Reduce a GloVe text file to the words of OUR index (memory limit).

    python scripts/prepare_glove.py --glove glove.6B.100d.txt --index data/index --out data/glove_subset.npz

Download (not in the ZIP, ~822 MB):  https://nlp.stanford.edu/data/glove.6B.zip  -> contains glove.6B.100d.txt
Only words that exist in the index lexicon are kept; vectors are unit-normalised and stored as float16.
"""
import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import app  # noqa: E402,F401
from app.embeddings_manager import EmbeddingsManager  # noqa: E402
from shared.config import LEXICON_FILE  # noqa: E402
from src.lexicon import Lexicon  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--glove", required=True, type=Path)
    ap.add_argument("--index", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    a = ap.parse_args()
    lex = Lexicon.load(a.index / LEXICON_FILE)
    allowed = set(lex.words())
    t0 = time.perf_counter()
    emb = EmbeddingsManager.from_glove_file(a.glove, allowed)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    emb.save(a.out)
    print(f"index words: {len(allowed):,}   kept GloVe vectors: {len(emb):,} ({100 * len(emb) / len(allowed):.1f}% of index words)")
    print(f"dimensions: {emb.dim}   RAM when loaded: {emb.memory_mb()} MB   file: {a.out.stat().st_size / 1048576:.1f} MB   "
          f"time: {time.perf_counter() - t0:.1f}s")


if __name__ == "__main__":
    main()
