"""Text cleaning and tokenisation.

The tokenizer is the SINGLE SOURCE OF TRUTH: the exact same function is used when
indexing documents and when processing queries (Week 2), otherwise words would not match.

Design choices (see ARCHITECTURE.md):
  * lowercase, no stemming (no extra dependencies, easy to explain)
  * keeps software tokens: c++, c#, .net, snake_case, std, vector ...
  * code blocks are kept as plain text and tokenised like everything else
"""
from __future__ import annotations

import html
import re

from shared.config import TOKENIZER_VERSION  # noqa: F401  (re-exported for index manifests)

# Block-level tags become newlines (keeps code lines apart); all other tags are removed.
_BLOCK_TAG_RE = re.compile(r"</?(?:p|br|li|ul|ol|pre|blockquote|h[1-6]|div|tr|hr)\b[^>]*>", re.I)
_ANY_TAG_RE = re.compile(r"<[^>]+>")
_BLANK_LINES_RE = re.compile(r"\n\s*\n\s*\n+")

# word characters, optional leading '.' (".net" but not "foo.bar"), optional + ++ # suffix (c++, c#)
_TOKEN_RE = re.compile(r"(?:(?<!\w)\.(?=[^\W\d_]))?\w+(?:(?:\+\+|\+|#)(?!\w))?")

MIN_TOKEN_LEN = 2
MAX_TOKEN_LEN = 30           # drops hashes / base64 blobs that would bloat the lexicon
KEEP_SHORT = frozenset({"c", "r"})   # programming languages that are one letter long

STOPWORDS = frozenset("""
a about above after again all also am an and any are as at be because been before being below
between both but by can could did do does doing down during each few for from further had has
have having he her here hers him his how i if in into is it its itself just me more most my
no nor not of off on once only or other our out over own same she should so some such than
that the their them then there these they this those through to too under until up very was
we were what when where which while who whom why will with would you your yours
""".split())


def strip_html(raw: str | None) -> str:
    """Remove HTML tags and decode entities, keeping all visible text (including code)."""
    if not raw:
        return ""
    text = _BLOCK_TAG_RE.sub("\n", raw)
    text = _ANY_TAG_RE.sub("", text)
    text = html.unescape(text)
    return _BLANK_LINES_RE.sub("\n\n", text).strip()


def tokenize(text: str | None) -> list[str]:
    """Lowercase, split into tokens, drop stopwords / too short / too long tokens.

    The returned list index of a token is its *position* used by the position index.
    """
    if not text:
        return []
    out = []
    for tok in _TOKEN_RE.findall(text.lower()):
        n = len(tok)
        if n > MAX_TOKEN_LEN or tok in STOPWORDS:
            continue
        if n < MIN_TOKEN_LEN and tok not in KEEP_SHORT:
            continue
        out.append(tok)
    return out
