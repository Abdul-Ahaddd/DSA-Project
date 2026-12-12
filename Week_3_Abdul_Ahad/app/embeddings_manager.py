"""GloVe word vectors, loaded ONLY for the words that exist in our index (memory limit).

Pipeline:  glove.6B.100d.txt (400k words, ~1 GB RAM if fully loaded)  --prepare-->  glove_subset.npz
(only indexed words, unit-length vectors stored as float16, ~10-20 MB)  --load-->  float32 matrix in RAM.
All vectors are normalised to length 1, so cosine similarity = dot product.  Similarity code is our own
(NumPy only for array maths): no scikit-learn / gensim / FAISS.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np


def cosine(a: np.ndarray, b: np.ndarray) -> float:
    """cosine(a, b) = a.b / (|a| |b|)   (0.0 if either vector is all zeros)."""
    na, nb = float(np.sqrt(np.dot(a, a))), float(np.sqrt(np.dot(b, b)))
    return float(np.dot(a, b) / (na * nb)) if na and nb else 0.0


class EmbeddingsManager:
    def __init__(self, words: list[str], vectors: np.ndarray) -> None:
        if len(words) != len(vectors):
            raise ValueError("words and vectors differ in length")
        v = np.asarray(vectors, dtype=np.float32)
        norms = np.sqrt((v * v).sum(axis=1, keepdims=True))
        norms[norms == 0] = 1.0
        self._matrix = v / norms                          # unit vectors
        self._words = list(words)
        self._index = {w: i for i, w in enumerate(self._words)}

    # ---- construction / persistence
    @classmethod
    def from_glove_file(cls, path: Path, allowed: set[str] | None = None) -> "EmbeddingsManager":
        """Stream a GloVe text file, keeping only `allowed` words (None = all)."""
        words, rows, dim, seen = [], [], None, set()
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                word, _, rest = line.partition(" ")
                if allowed is not None and word not in allowed:
                    continue
                try:
                    vec = np.array(rest.split(), dtype=np.float32)
                except ValueError:
                    continue                              # malformed line
                if dim is None:
                    dim = len(vec)
                if len(vec) != dim or dim == 0 or word in seen:
                    continue
                seen.add(word)
                words.append(word)
                rows.append(vec)
        if not words:
            raise ValueError("no vectors loaded (empty file or no word in the allowed vocabulary)")
        return cls(words, np.vstack(rows))

    def save(self, path: Path) -> None:
        np.savez_compressed(path, words=np.array(self._words, dtype=object).astype(str),
                            vectors=self._matrix.astype(np.float16))

    @classmethod
    def load(cls, path: Path) -> "EmbeddingsManager":
        with np.load(path, allow_pickle=False) as data:
            return cls([str(w) for w in data["words"]], data["vectors"].astype(np.float32))

    # ---- access
    @property
    def dim(self) -> int:
        return self._matrix.shape[1]

    def __len__(self) -> int:
        return len(self._words)

    def __contains__(self, word: str) -> bool:
        return word in self._index

    def vector(self, word: str) -> np.ndarray | None:
        i = self._index.get(word)
        return None if i is None else self._matrix[i]

    def memory_mb(self) -> float:
        return round(self._matrix.nbytes / 1048576, 2)

    def most_similar(self, word: str, k: int = 5, min_sim: float = 0.0) -> list[tuple[str, float]]:
        """The k words with the highest cosine similarity to `word` (never the word itself)."""
        i = self._index.get(word)
        if i is None or k <= 0:
            return []
        sims = self._matrix @ self._matrix[i]             # cosine, because rows are unit length
        sims[i] = -2.0
        k = min(k, len(sims) - 1)
        if k <= 0:
            return []
        top = np.argpartition(-sims, k - 1)[:k]
        top = top[np.argsort(-sims[top])]
        return [(self._words[j], float(sims[j])) for j in top if sims[j] >= min_sim]
