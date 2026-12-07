"""Delta index: documents added at run time are searchable immediately.

* New documents are analysed with Week 1's `analyze_document` (identical tokenisation), appended to
  delta/delta_log.jsonl (flush + fsync) and kept in RAM as small posting lists.
* On start-up the log is replayed in order against the base lexicon, so word ids are reproduced exactly.
* Concurrency: ONE writer lock for writers; searches take NO lock.  A document becomes visible only
  when `committed_max` (its id) is published AFTER all of its postings are in place, and readers ignore
  postings above `committed_max` -> a search never sees a half-added document, never blocks.
Not implemented (documented limitation): merging the delta into the barrels (compaction).
"""
from __future__ import annotations

import bisect
import json
import os
import threading
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

import engine  # noqa: F401
from shared.config import DELTA_DIR, DYNAMIC_DOC_ID_START
from shared.contracts import DocMeta, DocumentRecord, NewDocument
from src.forward_index import analyze_document
from src.lexicon import Lexicon

MAX_TITLE = 300
MAX_BODY = 500_000
MAX_TAGS = 10
LOG_NAME = "delta_log.jsonl"


class _Term:
    __slots__ = ("doc_ids", "tfs", "fields", "positions")

    def __init__(self) -> None:
        self.doc_ids, self.tfs, self.fields, self.positions = [], [], [], []


class DeltaIndex:
    def __init__(self, index_dir: Path, lexicon: Lexicon, base_doc_id: int = DYNAMIC_DOC_ID_START,
                 persist: bool = True) -> None:
        self.lexicon = lexicon
        self.persist = persist
        self._dir = Path(index_dir) / DELTA_DIR
        self._lock = threading.Lock()
        self._terms: dict[int, _Term] = {}
        self._docs: dict[int, DocumentRecord] = {}
        self._metas: dict[int, DocMeta] = {}
        self._base = base_doc_id
        self._next_id = base_doc_id
        self.committed_max = base_doc_id - 1      # readers only see doc ids <= this
        self.total_tokens = 0
        self.on_meta = None                       # hook(meta) called BEFORE the doc becomes visible
        self._log = None
        if persist:
            self._dir.mkdir(exist_ok=True)
            self._replay()
            self._log = open(self._dir / LOG_NAME, "a", encoding="utf-8")

    # ---- start-up replay
    def _replay(self) -> None:
        path = self._dir / LOG_NAME
        if not path.exists():
            return
        good = []
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                try:
                    good.append(DocumentRecord(**json.loads(line)))
                except (ValueError, TypeError):
                    break                      # torn last line after a crash: ignore the tail
        with open(path, "w", encoding="utf-8") as fh:   # rewrite without any torn tail
            for d in good:
                fh.write(json.dumps(asdict(d), ensure_ascii=False) + "\n")
        for d in good:
            self._publish(d)

    # ---- writing
    def add_document(self, doc: NewDocument) -> tuple[DocumentRecord, DocMeta]:
        title = (doc.title or "").strip()
        body = (doc.body or "").strip()
        if not title:
            raise ValueError("title must not be empty")
        if not body:
            raise ValueError("body must not be empty")
        if len(title) > MAX_TITLE or len(body) > MAX_BODY:
            raise ValueError(f"title max {MAX_TITLE} chars, body max {MAX_BODY} chars")
        tags = [t.strip().lower() for t in (doc.tags or []) if t and t.strip()][:MAX_TAGS]
        with self._lock:
            rec = DocumentRecord(
                doc_id=self._next_id, title=title, body=body, answers=[], score=0, view_count=0,
                answer_count=0, tags=tags,
                creation_date=datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z"),
                author_name=(doc.author_name or None), is_dynamic=True)
            if self._log is not None:
                self._log.write(json.dumps(asdict(rec), ensure_ascii=False) + "\n")
                self._log.flush()
                os.fsync(self._log.fileno())
            meta = self._publish(rec)
            return rec, meta

    def _publish(self, rec: DocumentRecord) -> DocMeta:
        entry = analyze_document(rec, self.lexicon)
        meta = DocMeta(rec.doc_id, rec.title, rec.score, rec.view_count, rec.answer_count, rec.tags,
                       rec.creation_date, entry.length, rec.author_name, True)
        self._docs[rec.doc_id] = rec
        self._metas[rec.doc_id] = meta
        for wid, tf, fields, pos in entry.terms:
            t = self._terms.get(wid)
            if t is None:
                t = self._terms[wid] = _Term()
            t.doc_ids.append(rec.doc_id); t.tfs.append(tf); t.fields.append(fields); t.positions.append(pos)
        self.total_tokens += entry.length
        if self.on_meta is not None:
            self.on_meta(meta)
        self._next_id = rec.doc_id + 1
        self.committed_max = rec.doc_id           # PUBLISH LAST: the document becomes visible here
        return meta

    # ---- reading (lock-free)
    def get_term(self, word_id: int):
        t = self._terms.get(word_id)
        if t is None:
            return None
        n = len(t.positions)                      # positions is appended last -> all lists have >= n items
        limit = bisect.bisect_right(t.doc_ids, self.committed_max, 0, n)
        if limit == 0:
            return None
        return t.doc_ids[:limit], t.tfs[:limit], t.fields[:limit], t.positions[:limit]

    def doc_freq(self, word_id: int) -> int:
        t = self.get_term(word_id)
        return len(t[0]) if t else 0

    def get_document(self, doc_id: int) -> DocumentRecord | None:
        return self._docs.get(doc_id) if doc_id <= self.committed_max else None

    def get_meta(self, doc_id: int) -> DocMeta | None:
        return self._metas.get(doc_id) if doc_id <= self.committed_max else None

    def n_docs(self) -> int:
        return self.committed_max - self._base + 1

    def iter_word_df(self):
        for wid in list(self._terms):
            df = self.doc_freq(wid)
            if df:
                yield wid, df

    def close(self) -> None:
        if self._log is not None:
            self._log.close()
            self._log = None
