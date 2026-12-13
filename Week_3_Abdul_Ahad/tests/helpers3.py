"""Shared fixtures for Week 3 tests: sample index with barrels + a small synthetic GloVe-format file."""
from pathlib import Path

import numpy as np

import app  # noqa: F401
from engine.barrels import build_barrels
from shared.config import BuildConfig
from src.index_builder import build_all

DATA = Path(__file__).resolve().parent / "data"
CLUSTERS = [["merge", "rebase", "branching", "history", "linear"],
            ["tuples", "immutable", "hashable", "lists", "mutable"],
            ["singleton", "injection", "dependency", "constructor"]]


def build_index(out: Path) -> Path:
    build_all(DATA / "Posts.xml", DATA / "Users.xml", out, BuildConfig(num_buckets=4))
    build_barrels(out, 50)
    return out


def write_fake_glove(path: Path, dim: int = 20, extra_words=()) -> Path:
    """SYNTHETIC vectors in GloVe text format: words of one cluster point in nearly the same direction."""
    rnd = np.random.default_rng(7)
    lines = []
    for cluster in CLUSTERS:
        base = rnd.normal(size=dim)
        for w in cluster:
            v = base + rnd.normal(scale=0.15, size=dim)
            lines.append(w + " " + " ".join(f"{x:.5f}" for x in v))
    for w in ("git", "python", "stack", *extra_words):
        lines.append(w + " " + " ".join(f"{x:.5f}" for x in rnd.normal(size=dim)))
    lines.append("brokenline 1.0 notanumber")
    lines.append("shortvec 1.0 2.0")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path
