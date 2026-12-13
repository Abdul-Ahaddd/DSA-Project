"""Ranking.  final_score = T(d, q) x P(d)     (formula and justification: docs/RANKING.md)

T = sum over query terms of  w_t * idf(t) * tf'(t,d)(k1+1) / (tf'(t,d) + k1(1-b+b*len/avglen))   [BM25]
      x coverage^2  x (1 + prox_weight / (1 + gap))                                         [multi-word]
    tf' = tf * (1 + title_boost if in title) * (1 + tag_boost if in tags)
P = min(cap, 1 + a*ln(1+score) + b*ln(1+views) + c*ln(1+answers) + d*0.5^(age_years/half_life))
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Iterable

import engine  # noqa: F401
from shared.config import FIELD_TAGS, FIELD_TITLE
from shared.contracts import DocMeta


@dataclass
class RankingConfig:
    k1: float = 1.2
    b: float = 0.75
    title_boost: float = 0.6
    tag_boost: float = 0.3
    prox_weight: float = 0.3
    prior_score_w: float = 0.03
    prior_views_w: float = 0.02
    prior_answers_w: float = 0.03
    prior_recency_w: float = 0.05
    recency_half_life_years: float = 5.0
    prior_cap: float = 1.5


def _age_years(iso: str, now: datetime) -> float:
    try:
        dt = datetime.fromisoformat(iso.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return max(0.0, (now - dt).total_seconds() / (365.25 * 86400))
    except ValueError:
        return 10.0


class Ranker:
    """Holds per-document length / prior / metadata in RAM (about 600 bytes per document)."""

    def __init__(self, metas: Iterable[DocMeta], cfg: RankingConfig | None = None,
                 reference_date: datetime | None = None) -> None:
        self.cfg = cfg or RankingConfig()
        self.now = reference_date or datetime.now(timezone.utc)
        self.meta: dict[int, DocMeta] = {}
        self.length: dict[int, int] = {}
        self.prior: dict[int, float] = {}
        self.n_docs = 0
        self.total_tokens = 0
        for m in metas:
            self.add_doc(m)

    @property
    def avg_len(self) -> float:
        return (self.total_tokens / self.n_docs) if self.n_docs else 1.0

    def add_doc(self, m: DocMeta) -> None:
        c = self.cfg
        p = (1 + c.prior_score_w * math.log1p(max(m.score, 0)) + c.prior_views_w * math.log1p(max(m.view_count, 0))
             + c.prior_answers_w * math.log1p(max(m.answer_count, 0))
             + c.prior_recency_w * 0.5 ** (_age_years(m.creation_date, self.now) / c.recency_half_life_years))
        self.meta[m.doc_id] = m
        self.length[m.doc_id] = max(1, m.length)
        self.prior[m.doc_id] = min(c.prior_cap, p)
        self.n_docs += 1
        self.total_tokens += m.length

    @staticmethod
    def idf(n_docs: int, df: int) -> float:
        return math.log(1.0 + (n_docs - df + 0.5) / (df + 0.5))

    def proximity_bonus(self, term_positions: list[list[int]]) -> float:
        """Smallest window containing one position of every matched term; gap = window - k (0 = adjacent)."""
        k = len(term_positions)
        if k < 2:
            return 0.0
        items = sorted((p, t) for t, pl in enumerate(term_positions) for p in pl)
        need, have, covered, left, best = k, [0] * k, 0, 0, None
        for right in range(len(items)):
            t = items[right][1]
            have[t] += 1
            if have[t] == 1:
                covered += 1
            while covered == need:
                w = items[right][0] - items[left][0] + 1
                if best is None or w < best:
                    best = w
                tl = items[left][1]
                have[tl] -= 1
                if have[tl] == 0:
                    covered -= 1
                left += 1
        gap = max(0, (best or k) - k)
        return self.cfg.prox_weight / (1.0 + gap)
