"""Shared dataclasses (FROZEN - part of the integration contract, v1)."""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class DocumentRecord:
    """One question + all its answers. Text fields are PLAIN TEXT (HTML already stripped)."""
    doc_id: int                      # original Stack Exchange question Id (dynamic docs: >= 1_000_000_000)
    title: str
    body: str
    answers: list[str]
    score: int
    view_count: int
    answer_count: int
    tags: list[str]
    creation_date: str               # ISO-8601 UTC, e.g. "2010-07-28T19:04:21.300Z"
    author_id: int | None = None
    author_name: str | None = None   # display name only (no private fields)
    author_url: str | None = None
    is_dynamic: bool = False


@dataclass(frozen=True)
class DocMeta:
    """Light-weight per-document metadata kept in RAM by the ranker (no body text)."""
    doc_id: int
    title: str
    score: int
    view_count: int
    answer_count: int
    tags: list[str]
    creation_date: str
    length: int                      # number of indexed tokens (for length normalisation)
    author_name: str | None = None
    is_dynamic: bool = False


@dataclass(frozen=True)
class Posting:
    doc_id: int
    tf: int                          # exact term frequency in the document
    fields: int                      # bit flags: FIELD_TITLE | FIELD_TAGS
    positions: list[int]             # first MAX_POSITIONS_PER_TERM token positions


@dataclass
class SearchHit:
    doc_id: int
    title: str
    snippet: str
    score: float
    tags: list[str]
    creation_date: str
    view_count: int
    answer_count: int
    author_name: str | None = None


@dataclass
class SearchResponse:
    total_hits: int
    page: int
    page_size: int
    hits: list[SearchHit]
    took_ms: float
    barrels_loaded: list[int] = field(default_factory=list)


@dataclass
class NewDocument:
    title: str
    body: str
    tags: list[str] = field(default_factory=list)
    author_name: str | None = None
