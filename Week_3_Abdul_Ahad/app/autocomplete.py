"""Autocomplete on top of the Trie.  Vocabulary comes from SearchEngine.vocabulary() (word, doc_freq).

Memory control: the raw vocabulary of the real dataset has ~300,000 words, most of them one-off code
identifiers.  Only words with doc_freq >= min_df, at least min_len characters and an alphanumeric first
character are put in the Trie, and at most max_words of them (highest document frequency first).
Multi-word input: only the LAST word is completed ("git mer" -> "git merge", "git merging").
"""
from __future__ import annotations

import time

import app  # noqa: F401
from app.trie import Trie


class Autocomplete:
    def __init__(self, k: int = 5, min_df: int = 2, max_words: int = 40000, min_len: int = 2) -> None:
        self.k, self.min_df, self.max_words, self.min_len = k, min_df, max_words, min_len
        self.trie = Trie(k)
        self.build_seconds = 0.0

    @classmethod
    def from_vocabulary(cls, vocabulary, **kw) -> "Autocomplete":
        ac = cls(**kw)
        t0 = time.perf_counter()
        words = [(w, df) for w, df in vocabulary if df >= ac.min_df and len(w) >= ac.min_len and w[0].isalnum()]
        words.sort(key=lambda kv: (-kv[1], kv[0]))
        for w, df in words[: ac.max_words]:
            ac.trie.insert(w, df)
        ac.build_seconds = round(time.perf_counter() - t0, 3)
        return ac

    @classmethod
    def from_engine(cls, engine, **kw) -> "Autocomplete":
        return cls.from_vocabulary(engine.vocabulary(), **kw)

    def suggest(self, text: str, k: int | None = None) -> list[str]:
        text = text.lower().lstrip()
        if not text or text.endswith(" "):
            return []
        head, _, last = text.rpartition(" ")
        return [(head + " " + w) if head else w for w in self.trie.suggest(last, k or self.k)]

    def add_tokens(self, tokens) -> None:
        """Call after a document was added: every distinct token's document frequency grows by one."""
        for tok in set(tokens):
            if len(tok) >= self.min_len and tok[0].isalnum():
                self.trie.insert(tok, self.trie.freq(tok) + 1)
