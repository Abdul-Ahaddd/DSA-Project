"""Lexicon: bijective word <-> integer id mapping, persisted as JSON.

Ids are assigned in first-seen order starting at 0, so  words[word_id] == word.
That means the file itself IS the id->word table (list position = id) and the
word->id dict is rebuilt in one pass at load time.
"""
from __future__ import annotations

import json
from pathlib import Path

from shared.config import INDEX_VERSION, TOKENIZER_VERSION
from shared.errors import FormatVersionError, IndexNotFoundError


class Lexicon:
    def __init__(self) -> None:
        self._words: list[str] = []
        self._ids: dict[str, int] = {}

    def __len__(self) -> int:
        return len(self._words)

    def get_or_add(self, word: str) -> int:
        wid = self._ids.get(word)
        if wid is None:
            wid = len(self._words)
            self._ids[word] = wid
            self._words.append(word)
        return wid

    def word_to_id(self, word: str) -> int | None:
        return self._ids.get(word)

    def id_to_word(self, wid: int) -> str | None:
        return self._words[wid] if 0 <= wid < len(self._words) else None

    def words(self) -> list[str]:
        return self._words

    def save(self, path: Path) -> None:
        payload = {"index_version": INDEX_VERSION, "tokenizer_version": TOKENIZER_VERSION,
                   "size": len(self._words), "words": self._words}
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, ensure_ascii=False, separators=(",", ":"))

    @classmethod
    def load(cls, path: Path) -> "Lexicon":
        if not Path(path).exists():
            raise IndexNotFoundError(f"lexicon not found: {path}")
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        if data.get("index_version") != INDEX_VERSION or data.get("tokenizer_version") != TOKENIZER_VERSION:
            raise FormatVersionError("lexicon was built with a different index/tokenizer version")
        lex = cls()
        lex._words = list(data["words"])
        lex._ids = {w: i for i, w in enumerate(lex._words)}
        if len(lex._ids) != len(lex._words):
            raise FormatVersionError("lexicon contains duplicate words")
        return lex
