"""Query processing: tokenise -> fetch postings (barrels + delta) -> intersect / union -> score -> rank.

Single word  : postings of that word.
Multi word   : sorted-list intersection, SHORTEST LIST FIRST; each id of the shortest list is located in the
               other lists with a binary search that only moves forward (galloping style), so the cost is
               about  |shortest| * log(|longest|)  instead of the sum of all list lengths.
               If fewer than `and_min_results` documents contain ALL words, we fall back to OR: every
               document containing at least one word is scored, and the coverage factor
               (matched weight / total weight)^2 pushes full matches to the top.
Semantic     : `expansions` = {related word: weight in (0,1]} are extra OR terms scored at reduced weight.
"""
from __future__ import annotations

import bisect
import heapq
from dataclasses import dataclass, field

import engine  # noqa: F401
from engine.barrel_manager import BarrelManager
from engine.delta_index import DeltaIndex
from engine.ranking import Ranker
from shared.errors import InvalidQueryError
from src.lexicon import Lexicon
from src.preprocessing import tokenize


@dataclass
class QueryPlan:
    tokens: list[str]                       # unique query tokens in order
    expansions: dict[str, float]            # cleaned: only words present in the lexicon, weight in (0,1]

    def key(self, version: int) -> tuple:
        return (tuple(self.tokens), tuple(sorted(self.expansions.items())), version)


@dataclass
class QueryResult:
    total_hits: int
    ranked: list = field(default_factory=list)       # [(doc_id, score)] best first, at most rerank_depth
    barrels: list = field(default_factory=list)      # barrel ids touched by this query
    mode: str = "empty"                              # 'single' | 'and' | 'or' | 'empty'


@dataclass
class _Term:
    word: str
    weight: float
    original: bool
    ids: list
    tfs: list
    fields: list
    positions: list
    df: int


def intersect_sorted(lists: list[list[int]]) -> list[int]:
    """Intersection of sorted int lists, shortest first, forward-moving binary search."""
    lists = sorted(lists, key=len)
    result = lists[0]
    for other in lists[1:]:
        out, lo, n = [], 0, len(other)
        for d in result:
            lo = bisect.bisect_left(other, d, lo)
            if lo == n:
                break
            if other[lo] == d:
                out.append(d)
        result = out
        if not result:
            break
    return list(result)


class QueryProcessor:
    def __init__(self, lexicon: Lexicon, barrels: BarrelManager, delta: DeltaIndex, ranker: Ranker,
                 and_min_results: int = 10, rerank_depth: int = 1000) -> None:
        self.lexicon, self.barrels, self.delta, self.ranker = lexicon, barrels, delta, ranker
        self.and_min_results = and_min_results
        self.rerank_depth = rerank_depth

    # ---- step 1
    def plan(self, query: str, expansions: dict[str, float] | None = None) -> QueryPlan:
        tokens = list(dict.fromkeys(tokenize(query)))
        if not tokens:
            raise InvalidQueryError("query contains no searchable words")
        clean: dict[str, float] = {}
        for w, wt in (expansions or {}).items():
            w = w.lower()
            if w in tokens or self.lexicon.word_to_id(w) is None:
                continue
            if 0 < wt <= 1:
                clean[w] = float(wt)
        return QueryPlan(tokens, clean)

    # ---- step 2
    def _fetch(self, word: str, weight: float, original: bool, touched: set):
        wid = self.lexicon.word_to_id(word)
        if wid is None:
            return None
        base = self.barrels.get_term(wid)
        extra = self.delta.get_term(wid)
        if base is None and extra is None:
            return None
        if base is not None:
            touched.add(self.barrels.barrel_for(wid))
        if base is None:
            ids, tfs, fl, pos = extra
        elif extra is None:
            ids, tfs, fl, pos = base
        else:                                   # delta ids are always larger than base ids -> still sorted
            ids, tfs, fl, pos = (base[0] + extra[0], base[1] + extra[1], base[2] + extra[2], base[3] + extra[3])
        return _Term(word, weight, original, ids, tfs, fl, pos, len(ids))

    # ---- step 3
    def execute(self, plan: QueryPlan) -> QueryResult:
        touched: set[int] = set()
        terms: list[_Term] = []
        for tok in plan.tokens:
            t = self._fetch(tok, 1.0, True, touched)
            if t:
                terms.append(t)
        orig = list(terms)
        for w, wt in plan.expansions.items():
            t = self._fetch(w, wt, False, touched)
            if t:
                terms.append(t)
        if not orig and not terms:
            return QueryResult(0, [], sorted(touched), "empty")

        allowed, mode = None, "single" if len(plan.tokens) == 1 else "or"
        if len(orig) >= 2 and not plan.expansions:
            inter = intersect_sorted([t.ids for t in orig])
            if len(inter) >= self.and_min_results:
                allowed, mode = set(inter), "and"
        r = self.ranker
        cfg = r.cfg
        n_docs, avg = r.n_docs, r.avg_len
        length, prior = r.length, r.prior
        k1, tb, gb = cfg.k1, 1.0 + cfg.title_boost, 1.0 + cfg.tag_boost
        k1b, k1bavg = cfg.k1 * (1 - cfg.b), cfg.k1 * cfg.b / avg
        scores: dict[int, float] = {}
        matched: dict[int, float] = {}
        total_w = 0.0
        for t in terms:
            total_w += t.weight
            num = t.weight * r.idf(n_docs, t.df) * (k1 + 1)
            w = t.weight
            for d, tf, f in zip(t.ids, t.tfs, t.fields):
                if allowed is not None and d not in allowed:
                    continue
                if f:
                    if f & 1:
                        tf *= tb
                    if f & 2:
                        tf *= gb
                scores[d] = scores.get(d, 0.0) + num * tf / (tf + k1b + k1bavg * length.get(d, avg))
                matched[d] = matched.get(d, 0.0) + w
        if not scores:
            return QueryResult(0, [], sorted(touched), mode)
        pre = {d: s * (matched[d] / total_w) ** 2 * prior.get(d, 1.0) for d, s in scores.items()}
        top = heapq.nlargest(self.rerank_depth, pre.items(), key=lambda kv: kv[1])

        if len(orig) >= 2:                                   # proximity re-ranking of the top candidates
            final = []
            for d, s in top:
                plists = []
                for t in orig:
                    i = bisect.bisect_left(t.ids, d)
                    if i < t.df and t.ids[i] == d:
                        plists.append(t.positions[i])
                final.append((d, s * (1.0 + r.proximity_bonus(plists))))
            top = final
        top.sort(key=lambda kv: (-kv[1], kv[0]))
        return QueryResult(len(scores), top, sorted(touched), mode)
