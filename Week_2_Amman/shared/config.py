"""Shared configuration and constants (FROZEN - part of the integration contract, v1).

Changing anything here REQUIRES bumping INDEX_VERSION and a pull request
approved by all three members.
"""
from __future__ import annotations

from dataclasses import dataclass

INDEX_VERSION = 1            # bump on ANY on-disk format change
TOKENIZER_VERSION = "1"      # bump on ANY tokenizer change (index + queries must match)

BARREL_SIZE = 2000           # barrel_id = word_id // BARREL_SIZE   (used from Week 2)
DYNAMIC_DOC_ID_START = 1_000_000_000   # ids for documents added at runtime
MAX_POSITIONS_PER_TERM = 32  # positions stored per (term, doc); tf is always exact

# Bit flags stored in the "fields" value of every posting
FIELD_TITLE = 1
FIELD_TAGS = 2

# File names inside an index directory
MANIFEST_FILE = "manifest.json"
LEXICON_FILE = "lexicon.json"
FORWARD_DIR = "forward"
INVERTED_RAW_FILE = "inverted_raw.jsonl"
DOCUMENTS_FILE = "documents.bin"
DOC_OFFSETS_FILE = "doc_offsets.bin"
DOC_META_FILE = "doc_meta.jsonl"
BARRELS_DIR = "barrels"      # written by Week 2
DELTA_DIR = "delta"          # written by Week 2

SITE_URL = "https://softwareengineering.stackexchange.com"


@dataclass
class BuildConfig:
    """Tunables for the Week 1 offline build (all memory-bounding knobs)."""
    num_buckets: int = 64            # XML question/answer join buckets
    forward_shard_docs: int = 5000   # documents per forward-index shard file
    inverted_chunk_docs: int = 1000  # documents per in-RAM inverted chunk (run file)
    max_docs: int | None = None      # build only the first N documents (testing)
