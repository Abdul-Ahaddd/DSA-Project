# Ranking formula and justification

```
final(d, q) = T(d, q) x P(d)
```

## T - text relevance
For each query term t (weight w_t = 1 for typed words, = GloVe similarity for semantic expansions):

```
idf(t)   = ln(1 + (N - df + 0.5) / (df + 0.5))
tf'      = tf x (1 + 0.6 if t in title) x (1 + 0.3 if t in tags)
bm25(t)  = w_t x idf x tf' x (k1 + 1) / (tf' + k1 x (1 - b + b x len/avglen))        k1 = 1.2, b = 0.75
T        = sum_t bm25(t)  x  (matched_weight / total_weight)^2  x  (1 + 0.3 / (1 + gap))
```
* **gap** (only when >= 2 original query words matched): the smallest window of token positions that contains one occurrence of every matched query word, minus the number of words. gap = 0 means the words are adjacent ("git merge" as a phrase). Computed with a sliding window over the sorted positions (<= 32 stored positions per term).
* **coverage^2** matters only when we fall back to OR: documents that contain all words get 1.0, half of them 0.25.

## P - metadata prior (never larger than 1.5)
```
P = min(1.5, 1 + 0.03 ln(1+Score) + 0.02 ln(1+ViewCount) + 0.03 ln(1+AnswerCount) + 0.05 x 0.5^(age_years / 5))
```

## Why (viva answers)
| Choice | Reason |
|---|---|
| BM25 | Standard, explainable: term frequency saturates (10th mention matters less), rare words matter more (idf), long documents are not favoured (length normalisation). |
| Title x1.6, tags x1.3 | A word in the title or tags says what the question is about. Applied to tf before saturation, so it cannot be gamed by repetition. |
| Position proximity | Adjacent query words ("git merge") are a stronger match than the same words 500 tokens apart. The bonus is at most +30%. |
| Multiplicative, capped prior | Popularity only reorders results that are already relevant; a very popular off-topic question cannot beat a relevant one by more than 1.5x. Logarithms stop one viral question dominating. |
| Recency 0.5^(age/5) | Slight, smoothly decaying preference for newer questions (half-life 5 years, max +5%). |
| coverage^2 | OR fallback must rank documents containing all words above documents containing one. |

Each rule is tested in `tests/test_week2.py::TestRanking` (title beats body, tags, tf, length, metadata tie-break, recency, relevance beats popularity, proximity, full match beats partial).

## Honest status of the weights
The numbers above are **starting values chosen for explainability, not tuned**. They were sanity-checked on 10 queries over the real 2,000-document index (`benchmarks/real_2k_demo_queries.txt`): the results are on topic, but no labelled relevance set exists, so no precision/recall claim is made.
Observation worth tuning later on the full index: for "technical debt" a question tagged `technical-debt` ranks below questions that merely repeat the words, which suggests raising `tag_boost`. Every weight lives in `RankingConfig` (`engine/ranking.py`) and can be changed without touching the algorithm.
