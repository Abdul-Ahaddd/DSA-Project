"""Streaming parser for Stack Exchange Posts.xml / Users.xml.

Memory strategy
---------------
Answers appear in Posts.xml *after* (and far from) their questions, so a naive join would
need the whole file in RAM.  Instead we do a two-pass **bucketed join**:

  pass 1: stream Posts.xml once; write every question to bucket (Id % B) and every answer to
          bucket (ParentId % B) as JSON lines in a temp directory;
  pass 2: for each bucket, load only that bucket (about 1/B of the data), join answers to
          questions, yield DocumentRecords, delete the bucket.

Peak memory is therefore ~ (dataset size / B) rather than the dataset size.
Only the user's public display name is ever read from Users.xml (no e-mail, no IP, etc.).
"""
from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
import xml.etree.ElementTree as ET
from collections import defaultdict
from pathlib import Path
from typing import Iterator

from shared.config import SITE_URL
from shared.contracts import DocumentRecord
from shared.errors import DatasetParseError
from src.preprocessing import strip_html

_TAG_SPLIT_RE = re.compile(r"[^<>|]+")


def _iter_rows(xml_path: Path) -> Iterator[dict]:
    """Yield the attribute dict of every <row>, clearing the tree as we go (O(1) memory)."""
    if not Path(xml_path).exists():
        raise DatasetParseError(f"file not found: {xml_path}")
    root = None
    try:
        for event, el in ET.iterparse(str(xml_path), events=("start", "end")):
            if event == "start":
                if root is None:
                    root = el
                continue
            if el.tag == "row":
                yield dict(el.attrib)
                root.clear()          # drop processed rows so memory stays flat
    except ET.ParseError as exc:
        raise DatasetParseError(f"malformed XML in {xml_path}: {exc}") from exc


def _int(value: str | None, default: int = 0) -> int:
    try:
        return int(value) if value is not None else default
    except ValueError:
        return default


def parse_tags(raw: str | None) -> list[str]:
    """Handles both '<c#><python>' (older dumps) and '|c#|python|' (newer dumps)."""
    return _TAG_SPLIT_RE.findall(raw) if raw else []


def _iso_utc(date: str | None) -> str:
    if not date:
        return ""
    return date if date.endswith("Z") else date + "Z"


def load_users(users_xml: Path) -> dict[int, str]:
    """Map user Id -> DisplayName. Nothing else is retained (privacy)."""
    users: dict[int, str] = {}
    for row in _iter_rows(users_xml):
        uid = _int(row.get("Id"), -1)
        if uid >= 0 and row.get("DisplayName"):
            users[uid] = row["DisplayName"]
    return users


def iter_documents(posts_xml: Path, users: dict[int, str], num_buckets: int = 64,
                   work_dir: str | None = None, max_docs: int | None = None) -> Iterator[DocumentRecord]:
    """Stream joined question+answers documents. Deterministic order (bucket, then Id)."""
    tmp = tempfile.mkdtemp(prefix="se_join_", dir=work_dir)
    try:
        q_files = [open(os.path.join(tmp, f"q{b}.jsonl"), "w", encoding="utf-8") for b in range(num_buckets)]
        a_files = [open(os.path.join(tmp, f"a{b}.jsonl"), "w", encoding="utf-8") for b in range(num_buckets)]
        try:
            for row in _iter_rows(posts_xml):                       # ---- pass 1
                ptype = row.get("PostTypeId")
                if ptype == "1":
                    qid = _int(row.get("Id"), -1)
                    if qid < 0:
                        continue
                    rec = {"id": qid, "title": row.get("Title", ""), "body": row.get("Body", ""),
                           "score": _int(row.get("Score")), "views": _int(row.get("ViewCount")),
                           "ans": _int(row.get("AnswerCount")), "tags": row.get("Tags", ""),
                           "date": row.get("CreationDate", ""), "owner": _int(row.get("OwnerUserId"), -1),
                           "acc": _int(row.get("AcceptedAnswerId"), -1)}
                    q_files[qid % num_buckets].write(json.dumps(rec) + "\n")
                elif ptype == "2":
                    parent = _int(row.get("ParentId"), -1)
                    if parent < 0:
                        continue
                    rec = {"id": _int(row.get("Id")), "p": parent, "body": row.get("Body", ""),
                           "score": _int(row.get("Score"))}
                    a_files[parent % num_buckets].write(json.dumps(rec) + "\n")
        finally:
            for f in q_files + a_files:
                f.close()

        emitted = 0
        for b in range(num_buckets):                                 # ---- pass 2
            answers: dict[int, list[dict]] = defaultdict(list)
            with open(os.path.join(tmp, f"a{b}.jsonl"), encoding="utf-8") as fh:
                for line in fh:
                    rec = json.loads(line)
                    answers[rec["p"]].append(rec)
            with open(os.path.join(tmp, f"q{b}.jsonl"), encoding="utf-8") as fh:
                questions = sorted((json.loads(line) for line in fh), key=lambda r: r["id"])
            for q in questions:
                # accepted answer first, then highest score, then oldest
                ans = sorted(answers.get(q["id"], []),
                             key=lambda a: (a["id"] != q["acc"], -a["score"], a["id"]))
                owner = q["owner"]
                yield DocumentRecord(
                    doc_id=q["id"], title=strip_html(q["title"]), body=strip_html(q["body"]),
                    answers=[strip_html(a["body"]) for a in ans],
                    score=q["score"], view_count=q["views"], answer_count=q["ans"],
                    tags=parse_tags(q["tags"]), creation_date=_iso_utc(q["date"]),
                    author_id=owner if owner >= 0 else None,
                    author_name=users.get(owner) if owner >= 0 else None,
                    author_url=f"{SITE_URL}/users/{owner}" if owner >= 0 else None)
                emitted += 1
                if max_docs is not None and emitted >= max_docs:
                    return
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
