"""Forward index: for every document, the words it contains.

One JSON line per document, written in shards of N documents (sequential access only):
    {"d": doc_id, "len": n_tokens, "t": [[word_id, tf, fields, [pos, ...]], ...]}
`t` is sorted by word_id.  `fields` = FIELD_TITLE | FIELD_TAGS bit flags.
Token stream order = title, tags, question body, answers; position = index in that stream.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator

from shared.config import FIELD_TAGS, FIELD_TITLE, MAX_POSITIONS_PER_TERM
from shared.contracts import DocumentRecord
from src.lexicon import Lexicon
from src.preprocessing import tokenize


@dataclass
class ForwardEntry:
    doc_id: int
    length: int
    terms: list[list]          # [word_id, tf, fields, positions] sorted by word_id


def analyze_document(doc: DocumentRecord, lexicon: Lexicon) -> ForwardEntry:
    """Tokenise a document and build its forward entry.

    PUBLIC CONTRACT: Week 2's delta index calls this for dynamically added documents so
    that live and bulk-built documents are analysed identically.
    """
    title = tokenize(doc.title)
    tags = tokenize(" ".join(doc.tags))
    body = tokenize(doc.body)
    answers: list[str] = []
    for a in doc.answers:
        answers.extend(tokenize(a))

    stream = title + tags + body + answers
    t_end = len(title)
    g_end = t_end + len(tags)

    table: dict[int, list] = {}          # word_id -> [tf, fields, positions]
    for pos, tok in enumerate(stream):
        wid = lexicon.get_or_add(tok)
        row = table.get(wid)
        if row is None:
            row = table[wid] = [0, 0, []]
        row[0] += 1
        if pos < t_end:
            row[1] |= FIELD_TITLE
        elif pos < g_end:
            row[1] |= FIELD_TAGS
        if len(row[2]) < MAX_POSITIONS_PER_TERM:
            row[2].append(pos)
    terms = [[wid, r[0], r[1], r[2]] for wid, r in sorted(table.items())]
    return ForwardEntry(doc.doc_id, len(stream), terms)


class ForwardIndexWriter:
    def __init__(self, out_dir: Path, shard_docs: int = 5000) -> None:
        self.out_dir = Path(out_dir)
        self.out_dir.mkdir(parents=True, exist_ok=True)
        self.shard_docs = shard_docs
        self._shard = -1
        self._in_shard = 0
        self._fh = None
        self.doc_count = 0
        self.total_tokens = 0

    def add(self, entry: ForwardEntry) -> None:
        if self._fh is None or self._in_shard >= self.shard_docs:
            self._rotate()
        self._fh.write(json.dumps({"d": entry.doc_id, "len": entry.length, "t": entry.terms},
                                  separators=(",", ":")) + "\n")
        self._in_shard += 1
        self.doc_count += 1
        self.total_tokens += entry.length

    def _rotate(self) -> None:
        self.close()
        self._shard += 1
        self._in_shard = 0
        self._fh = open(self.out_dir / f"fwd_{self._shard:04d}.jsonl", "w", encoding="utf-8")

    def close(self) -> None:
        if self._fh is not None:
            self._fh.close()
            self._fh = None


def iter_forward(forward_dir: Path) -> Iterator[dict]:
    """Stream forward-index records in shard order."""
    for shard in sorted(Path(forward_dir).glob("fwd_*.jsonl")):
        with open(shard, encoding="utf-8") as fh:
            for line in fh:
                yield json.loads(line)
