"""On-disk document store (file based, random access, no database).

documents.bin    : concatenated zlib-compressed JSON records (one per document)
doc_offsets.bin  : fixed-size table sorted by doc_id; each row '<IQI' = doc_id, offset, length
doc_meta.jsonl   : one JSON line per document with the ranking metadata (no body text)

get(doc_id) = binary search in the offset table + one seek/read/decompress.
iter_meta() streams doc_meta.jsonl so the ranker can build its in-RAM metadata arrays.
"""
from __future__ import annotations

import bisect
import json
import struct
import zlib
from array import array
from dataclasses import asdict
from pathlib import Path
from typing import Iterator

from shared.config import DOC_META_FILE, DOC_OFFSETS_FILE, DOCUMENTS_FILE
from shared.contracts import DocMeta, DocumentRecord
from shared.errors import IndexNotFoundError

_ROW = struct.Struct("<IQI")


class DocumentStoreWriter:
    def __init__(self, index_dir: Path) -> None:
        self.dir = Path(index_dir)
        self._docs = open(self.dir / DOCUMENTS_FILE, "wb")
        self._meta = open(self.dir / DOC_META_FILE, "w", encoding="utf-8")
        self._rows: list[tuple[int, int, int]] = []
        self._pos = 0

    def add(self, doc: DocumentRecord, length: int) -> None:
        blob = zlib.compress(json.dumps(asdict(doc), ensure_ascii=False).encode("utf-8"), 6)
        self._docs.write(blob)
        self._rows.append((doc.doc_id, self._pos, len(blob)))
        self._pos += len(blob)
        meta = {"d": doc.doc_id, "t": doc.title, "s": doc.score, "v": doc.view_count,
                "a": doc.answer_count, "g": doc.tags, "c": doc.creation_date, "len": length,
                "u": doc.author_name, "x": doc.is_dynamic}
        self._meta.write(json.dumps(meta, ensure_ascii=False, separators=(",", ":")) + "\n")

    def close(self) -> None:
        self._docs.close()
        self._meta.close()
        self._rows.sort()
        with open(self.dir / DOC_OFFSETS_FILE, "wb") as fh:
            for row in self._rows:
                fh.write(_ROW.pack(*row))


class DocumentStore:
    def __init__(self, index_dir: Path) -> None:
        self.dir = Path(index_dir)
        off_path = self.dir / DOC_OFFSETS_FILE
        if not off_path.exists():
            raise IndexNotFoundError(f"document store not found in {self.dir}")
        raw = off_path.read_bytes()
        self._ids, self._offsets, self._lengths = array("I"), array("Q"), array("I")
        for doc_id, off, ln in _ROW.iter_unpack(raw):
            self._ids.append(doc_id)
            self._offsets.append(off)
            self._lengths.append(ln)

    def __len__(self) -> int:
        return len(self._ids)

    def __contains__(self, doc_id: int) -> bool:
        i = bisect.bisect_left(self._ids, doc_id)
        return i < len(self._ids) and self._ids[i] == doc_id

    def get(self, doc_id: int) -> DocumentRecord | None:
        i = bisect.bisect_left(self._ids, doc_id)
        if i >= len(self._ids) or self._ids[i] != doc_id:
            return None
        with open(self.dir / DOCUMENTS_FILE, "rb") as fh:
            fh.seek(self._offsets[i])
            blob = fh.read(self._lengths[i])
        return DocumentRecord(**json.loads(zlib.decompress(blob).decode("utf-8")))

    def iter_meta(self) -> Iterator[DocMeta]:
        with open(self.dir / DOC_META_FILE, encoding="utf-8") as fh:
            for line in fh:
                m = json.loads(line)
                yield DocMeta(doc_id=m["d"], title=m["t"], score=m["s"], view_count=m["v"],
                              answer_count=m["a"], tags=m["g"], creation_date=m["c"],
                              length=m["len"], author_name=m["u"], is_dynamic=m["x"])
