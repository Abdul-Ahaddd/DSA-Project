"""Semantic search by QUERY EXPANSION with GloVe neighbours (no LLM, no transformer).

For every query word that has a GloVe vector we find its nearest words by cosine similarity
(>= min_sim).  Those words become extra OR terms for Week 2's engine with weight = scale * similarity
(scale 0.5: a related word counts at most half as much as a word the user typed).  Documents that
contain the typed words therefore stay on top; documents that only contain related words
("rebase" for "merge") appear below them instead of being missed.

CLI check of the vectors:  python -m app.semantic_search --glove data/glove_subset.npz merge database
"""
from __future__ import annotations

import argparse
from pathlib import Path

import app  # noqa: F401
from app.embeddings_manager import EmbeddingsManager
from shared.contracts import SearchResponse
from src.preprocessing import tokenize

_default: EmbeddingsManager | None = None


def configure(embeddings: EmbeddingsManager | None) -> None:
    """Set the embeddings used by the module-level expand_query() (contract signature)."""
    global _default
    _default = embeddings


def expand_with(emb: EmbeddingsManager | None, tokens: list[str], k: int = 5, min_sim: float = 0.6,
                scale: float = 0.5, max_total: int = 8) -> dict[str, float]:
    if emb is None:
        return {}
    own = set(tokens)
    best: dict[str, float] = {}
    for tok in tokens:
        for word, sim in emb.most_similar(tok, k, min_sim):
            if word not in own and sim > best.get(word, 0.0):
                best[word] = sim
    top = sorted(best.items(), key=lambda kv: (-kv[1], kv[0]))[:max_total]
    return {w: round(max(0.01, min(1.0, scale * s)), 4) for w, s in top}


def expand_query(tokens: list[str], k: int = 5, min_sim: float = 0.6) -> dict[str, float]:
    """Contract function: {related word: weight in (0, 1]} using the configured embeddings."""
    return expand_with(_default, tokens, k, min_sim)


class SemanticSearcher:
    """Glue: engine.search() + expansions.  Works (without expansions) when no embeddings are loaded."""

    def __init__(self, engine, embeddings: EmbeddingsManager | None, k: int = 5, min_sim: float = 0.6,
                 scale: float = 0.5, max_total: int = 8) -> None:
        self.engine, self.embeddings = engine, embeddings
        self.k, self.min_sim, self.scale, self.max_total = k, min_sim, scale, max_total

    @property
    def available(self) -> bool:
        return self.embeddings is not None

    def expansions_for(self, query: str) -> dict[str, float]:
        tokens = list(dict.fromkeys(tokenize(query)))
        return expand_with(self.embeddings, tokens, self.k, self.min_sim, self.scale, self.max_total)

    def search(self, query: str, page: int = 1, page_size: int = 10,
               semantic: bool = True) -> tuple[SearchResponse, dict[str, float]]:
        exp = self.expansions_for(query) if (semantic and self.available) else {}
        return self.engine.search(query, page, page_size, expansions=exp or None), exp


def main() -> None:
    ap = argparse.ArgumentParser(description="Show GloVe neighbours / query expansions")
    ap.add_argument("--glove", required=True, type=Path, help="glove_subset.npz")
    ap.add_argument("words", nargs="+")
    a = ap.parse_args()
    emb = EmbeddingsManager.load(a.glove)
    print(f"{len(emb)} words, {emb.dim} dims, {emb.memory_mb()} MB in RAM")
    for w in a.words:
        print(f"\n{w}: ", "NOT IN VECTORS" if w not in emb else "")
        for n, s in emb.most_similar(w, 8):
            print(f"   {s:.3f}  {n}")
    print("\nexpansion for the whole query:", expand_with(emb, a.words))


if __name__ == "__main__":
    main()
