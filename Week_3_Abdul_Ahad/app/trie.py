"""Trie with a pre-computed top-k list at every node  ->  autocomplete in O(len(prefix)).

Every node stores the k best words (highest frequency, ties alphabetical) that pass through it.
A lookup walks the prefix (one dict lookup per character) and returns the node's stored list:
no search of the subtree is ever needed, so the time does not depend on vocabulary size.
`insert` updates the k-lists along the word's path (O(len(word) * k)).
Assumption: the frequency of a word only ever goes UP (true for adding documents).
"""
from __future__ import annotations

import threading


class _Node:
    __slots__ = ("kids", "top")

    def __init__(self) -> None:
        self.kids: dict[str, "_Node"] | None = None     # None for leaves (saves memory)
        self.top: tuple[str, ...] = ()


class Trie:
    def __init__(self, k: int = 5) -> None:
        self.k = k
        self._root = _Node()
        self._freq: dict[str, int] = {}
        self._lock = threading.Lock()                    # writers only; readers take no lock

    def __len__(self) -> int:
        return len(self._freq)

    def __contains__(self, word: str) -> bool:
        return word in self._freq

    def freq(self, word: str) -> int:
        return self._freq.get(word, 0)

    def insert(self, word: str, freq: int = 1) -> None:
        word = word.lower()
        if not word:
            return
        with self._lock:
            self._freq[word] = freq
            node = self._root
            for ch in word:
                if node.kids is None:
                    node.kids = {}
                nxt = node.kids.get(ch)
                if nxt is None:
                    nxt = node.kids[ch] = _Node()
                node = nxt
                node.top = self._merge(node.top, word, freq)

    def _merge(self, top: tuple[str, ...], word: str, freq: int) -> tuple[str, ...]:
        f = self._freq
        key = (-freq, word)
        lst = [w for w in top if w != word]
        i = 0
        while i < len(lst) and (-f[lst[i]], lst[i]) < key:
            i += 1
        lst.insert(i, word)
        return tuple(lst[: self.k])

    def suggest(self, prefix: str, k: int | None = None) -> list[str]:
        """Up to k most frequent words starting with `prefix` (empty list if none / empty prefix)."""
        prefix = prefix.lower()
        if not prefix:
            return []
        node = self._root
        for ch in prefix:
            kids = node.kids
            if kids is None:
                return []
            node = kids.get(ch)
            if node is None:
                return []
        return list(node.top[: (k or self.k)])
