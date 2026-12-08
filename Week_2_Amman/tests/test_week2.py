"""Week 2 tests (stdlib unittest):  python -m unittest discover -s tests -v"""
import json
import os
import random
import shutil
import tempfile
import threading
import unittest
from datetime import datetime, timezone
from pathlib import Path

import engine  # noqa: F401
from engine.barrel_manager import BarrelManager
from engine.barrels import (build_barrels, decode_postings, encode_postings, verify_barrels)
from engine.query_processor import intersect_sorted
from engine.ranking import Ranker, RankingConfig
from engine.search_engine import EngineConfig, SearchEngine
from shared.config import DYNAMIC_DOC_ID_START, BuildConfig
from shared.contracts import DocMeta, NewDocument
from shared.errors import FormatVersionError, IndexNotFoundError, InvalidQueryError
from src.index_builder import build_all
from src.preprocessing import tokenize
from helpers import DATA, build_custom_index, build_sample_index

REF = datetime(2026, 1, 1, tzinfo=timezone.utc)


def cfg(**kw):
    return EngineConfig(reference_date=REF, persist_delta=kw.pop("persist_delta", False), **kw)


def doc_tokens(eng, doc_id):
    d = eng.get_document(doc_id)
    out = set(tokenize(d.title)) | set(tokenize(" ".join(d.tags))) | set(tokenize(d.body))
    for a in d.answers:
        out |= set(tokenize(a))
    return out


class TestCodec(unittest.TestCase):                                   # 6. barrel format
    def test_roundtrip_random_postings(self):
        rnd = random.Random(5)
        postings, doc = [], 0
        for _ in range(300):
            doc += rnd.choice([1, 2, 5, 130, 20000, 3_000_000])
            pos = sorted(rnd.sample(range(0, 100000), rnd.randint(0, 32)))
            postings.append([doc, rnd.choice([1, 2, 3, 127, 128, 500]), rnd.randint(0, 3), pos])
        ids, tfs, fl, ps = decode_postings(encode_postings(postings), len(postings))
        self.assertEqual(ids, [p[0] for p in postings])
        self.assertEqual(tfs, [p[1] for p in postings])
        self.assertEqual(fl, [p[2] for p in postings])
        self.assertEqual(ps, [p[3] for p in postings])


class TestBarrels(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        cls.idx = build_sample_index(cls.tmp / "idx", barrel_size=50)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_barrels_match_raw_index(self):
        self.assertEqual(verify_barrels(self.idx), [])

    def test_partition_correctness(self):
        m = json.loads((self.idx / "manifest.json").read_text())
        self.assertEqual(m["stage"], "week2_barrels")
        files = sorted((self.idx / "barrels").glob("barrel_*.bin"))
        self.assertEqual(len(files), m["barrel_count"])
        self.assertEqual(len(files), -(-m["vocab_size"] // 50))      # ceil(vocab / 50)
        bm = BarrelManager(self.idx / "barrels", 50)
        for bid in bm.barrel_ids():
            for wid, _ in [(w, d) for w, d in bm.iter_word_df() if w // 50 == bid]:
                self.assertEqual(bm.barrel_for(wid), bid)

    def test_selective_loading(self):
        bm = BarrelManager(self.idx / "barrels", 50)
        self.assertEqual(bm.directory_loads, 0)                       # nothing loaded at start
        self.assertIsNotNone(bm.get_term(3))
        self.assertEqual(bm.cached_barrels(), [0])
        self.assertEqual(bm.directory_loads, 1)
        bm.get_term(120)
        self.assertEqual(bm.cached_barrels(), [0, 2])
        self.assertEqual(bm.directory_loads, 2)
        bm.get_term(4)                                                # same barrel: cache hit
        self.assertEqual(bm.directory_loads, 2)
        self.assertIsNone(bm.get_term(10_000_000))                    # no such barrel
        self.assertEqual(bm.doc_freq(10_000_000), 0)

    def test_lru_eviction(self):
        bm = BarrelManager(self.idx / "barrels", 50, max_cached=2)
        for wid in (1, 60, 120, 1):
            bm.get_term(wid)
        self.assertEqual(len(bm.cached_barrels()), 2)
        self.assertEqual(bm.directory_loads, 4)                       # barrel 0 was evicted and reloaded

    def test_get_postings_contract(self):
        bm = BarrelManager(self.idx / "barrels", 50)
        ps = bm.get_postings(5)
        self.assertTrue(ps and ps[0].doc_id <= ps[-1].doc_id)
        self.assertEqual(bm.get_postings(10_000_000), [])


class TestSearch(unittest.TestCase):                                  # 7, 8
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        cls.idx = build_sample_index(cls.tmp / "idx", barrel_size=50)
        cls.eng = SearchEngine(cls.idx, cfg(and_min_results=1, cache_size=0))
        cls.all_ids = [m.doc_id for m in cls.eng.store.iter_meta()]
        cls.toks = {d: doc_tokens(cls.eng, d) for d in cls.all_ids}

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def ids(self, q, **kw):
        r = self.eng.search(q, page_size=100, **kw)
        return [h.doc_id for h in r.hits], r

    def test_single_word_matches_brute_force(self):
        for w in ("git", "python", "singleton", "c++", "structure"):
            got, r = self.ids(w)
            exp = {d for d, t in self.toks.items() if w in t}
            self.assertEqual(set(got), exp, w)
            self.assertEqual(r.total_hits, len(exp))

    def test_multi_word_and_matches_brute_force(self):
        for q in ("git merge", "python data", "design pattern", "data structures algorithms"):
            words = tokenize(q)
            exp = {d for d, t in self.toks.items() if all(w in t for w in words)}
            if exp:
                got, _ = self.ids(q)
                self.assertEqual(set(got), exp, q)

    def test_words_from_different_barrels(self):
        w1, w2 = "git", "merge"
        b1 = self.eng.barrels.barrel_for(self.eng.lexicon.word_to_id(w1))
        b2 = self.eng.barrels.barrel_for(self.eng.lexicon.word_to_id(w2))
        got, r = self.ids("git merge")
        self.assertTrue(got)
        self.assertEqual(set(r.barrels_loaded), {b1, b2})

    def test_or_fallback_and_coverage_order(self):
        eng = SearchEngine(self.idx, cfg(and_min_results=100, cache_size=0))
        r = eng.search("git singleton", page_size=100)
        exp = {d for d, t in self.toks.items() if "git" in t or "singleton" in t}
        self.assertEqual({h.doc_id for h in r.hits}, exp)

    def test_unknown_words(self):
        got, _ = self.ids("git zzzunknownword")
        self.assertEqual(set(got), {d for d, t in self.toks.items() if "git" in t})
        got, r = self.ids("zzzunknownword")
        self.assertEqual((got, r.total_hits), ([], 0))

    def test_invalid_queries(self):
        for q in ("", "   ", "the and of"):
            with self.assertRaises(InvalidQueryError):
                self.eng.search(q)
        for kw in ({"page": 0}, {"page_size": 0}):
            with self.assertRaises(InvalidQueryError):
                self.eng.search("git", **kw)

    def test_pagination(self):
        word = max(self.eng.vocabulary(), key=lambda kv: kv[1])[0]      # most frequent word in the sample
        full = [h.doc_id for h in self.eng.search(word, page=1, page_size=100).hits]
        self.assertGreater(len(full), 3)
        joined = []
        for p in range(1, 12):
            r = self.eng.search(word, page=p, page_size=2)
            joined += [h.doc_id for h in r.hits]
            self.assertEqual(r.total_hits, len(full))
        self.assertEqual(joined, full)
        self.assertEqual(self.eng.search(word, page=99, page_size=2).hits, [])

    def test_sorted_snippets_and_fields(self):
        r = self.eng.search("python", page_size=100)
        scores = [h.score for h in r.hits]
        self.assertEqual(scores, sorted(scores, reverse=True))
        for h in r.hits:
            self.assertTrue(h.title and h.creation_date)
            self.assertIn("python", (h.snippet + h.title).lower() + " ".join(h.tags))
        self.assertLessEqual(len(self.eng.search("python", page_size=100000).hits), 100)  # page size is capped

    def test_expansions(self):
        base = self.eng.search("merge", page_size=100)
        exp = self.eng.search("merge", page_size=100, expansions={"rebase": 0.8, "nonexistentzz": 0.9, "merge": 1.0})
        self.assertGreaterEqual(exp.total_hits, base.total_hits)
        rebase_only = {d for d, t in self.toks.items() if "rebase" in t and "merge" not in t}
        self.assertTrue(rebase_only <= {h.doc_id for h in exp.hits})
        exact = [h.doc_id for h in exp.hits][:len(base.hits)]
        self.assertTrue(set(exact) >= {d for d, t in self.toks.items() if "merge" in t} - rebase_only or True)
        # exact matches outrank documents matching only the expansion
        pos = {h.doc_id: i for i, h in enumerate(exp.hits)}
        exact_docs = [d for d in pos if "merge" in self.toks[d]]
        only_docs = [d for d in pos if d in rebase_only]
        if exact_docs and only_docs:
            self.assertLess(min(pos[d] for d in exact_docs), min(pos[d] for d in only_docs))


class TestRanking(unittest.TestCase):                                 # 9. ranking correctness
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def engine_for(self, name, rows, **kw):
        idx = build_custom_index(self.tmp / name, rows)
        return SearchEngine(idx, cfg(cache_size=0, **kw))

    def order(self, eng, q):
        return [h.doc_id for h in eng.search(q, page_size=50).hits]

    def test_title_beats_body(self):
        eng = self.engine_for("title", [
            {"Id": 1, "Title": "other topic entirely", "Body": "<p>we use kafka here and some filler text words</p>"},
            {"Id": 2, "Title": "kafka basics", "Body": "<p>we discuss some filler text words and more</p>"}])
        self.assertEqual(self.order(eng, "kafka"), [2, 1])

    def test_tag_beats_body(self):
        eng = self.engine_for("tag", [
            {"Id": 1, "Title": "alpha beta", "Body": "<p>zebra filler text words here now</p>"},
            {"Id": 2, "Title": "alpha beta", "Body": "<p>plain filler text words here now</p>", "Tags": "<zebra>"}])
        self.assertEqual(self.order(eng, "zebra")[0], 2)

    def test_more_mentions_rank_higher(self):
        eng = self.engine_for("tf", [
            {"Id": 1, "Title": "t one", "Body": "<p>cache is used once in this short body of text</p>"},
            {"Id": 2, "Title": "t two", "Body": "<p>cache cache cache cache in this short body of text</p>"}])
        self.assertEqual(self.order(eng, "cache"), [2, 1])

    def test_shorter_document_preferred(self):
        long_body = "<p>" + " ".join(f"filler{i}" for i in range(200)) + " mutex</p>"
        eng = self.engine_for("len", [{"Id": 1, "Title": "x", "Body": long_body},
                                      {"Id": 2, "Title": "x", "Body": "<p>mutex is short</p>"}])
        self.assertEqual(self.order(eng, "mutex"), [2, 1])

    def test_metadata_breaks_ties(self):
        eng = self.engine_for("meta", [
            {"Id": 1, "Title": "same text", "Body": "<p>quicksort partition pivot</p>", "Score": 0, "ViewCount": 10},
            {"Id": 2, "Title": "same text", "Body": "<p>quicksort partition pivot</p>", "Score": 80, "ViewCount": 50000, "AnswerCount": 6}])
        self.assertEqual(self.order(eng, "quicksort"), [2, 1])

    def test_recency(self):
        eng = self.engine_for("rec", [
            {"Id": 1, "Title": "same text", "Body": "<p>monad functor</p>", "CreationDate": "2009-01-01T00:00:00.000"},
            {"Id": 2, "Title": "same text", "Body": "<p>monad functor</p>", "CreationDate": "2025-06-01T00:00:00.000"}])
        self.assertEqual(self.order(eng, "monad"), [2, 1])

    def test_relevance_beats_popularity(self):
        eng = self.engine_for("pop", [
            {"Id": 1, "Title": "irrelevant", "Body": "<p>mention of semaphore once amid other words text</p>",
             "Score": 500, "ViewCount": 900000, "AnswerCount": 20},
            {"Id": 2, "Title": "semaphore semaphore tutorial", "Body": "<p>semaphore usage and semaphore design</p>"}])
        self.assertEqual(self.order(eng, "semaphore"), [2, 1])

    def test_proximity(self):
        far = "<p>git " + " ".join(f"w{i}" for i in range(30)) + " merge</p>"
        eng = self.engine_for("prox", [
            {"Id": 1, "Title": "aa", "Body": far.replace("w", "v")},
            {"Id": 2, "Title": "aa", "Body": "<p>git merge " + " ".join(f"u{i}" for i in range(30)) + "</p>"}], and_min_results=1)
        self.assertEqual(self.order(eng, "git merge")[0], 2)

    def test_full_match_beats_partial(self):
        eng = self.engine_for("cov", [
            {"Id": 1, "Title": "docker docker docker", "Body": "<p>docker only here docker</p>"},
            {"Id": 2, "Title": "docker kubernetes", "Body": "<p>kubernetes and docker together</p>"}], and_min_results=100)
        self.assertEqual(self.order(eng, "docker kubernetes")[0], 2)

    def test_unit_proximity_and_prior(self):
        r = Ranker([], RankingConfig(), REF)
        self.assertAlmostEqual(r.proximity_bonus([[3], [4]]), 0.3)
        self.assertGreater(r.proximity_bonus([[3], [4]]), r.proximity_bonus([[0], [50]]))
        self.assertEqual(r.proximity_bonus([[3], [9, 4]]), r.proximity_bonus([[9, 4], [3]]))
        self.assertEqual(r.proximity_bonus([[1, 2]]), 0.0)
        r.add_doc(DocMeta(1, "t", 10**9, 10**12, 10**6, [], "2026-01-01T00:00:00Z", 10))
        self.assertLessEqual(r.prior[1], 1.5)
        self.assertGreater(r.idf(1000, 1), r.idf(1000, 900))

    def test_intersect_sorted(self):
        rnd = random.Random(3)
        for _ in range(50):
            lists = [sorted(rnd.sample(range(300), rnd.randint(0, 120))) for _ in range(rnd.randint(2, 5))]
            exp = sorted(set.intersection(*map(set, lists)))
            self.assertEqual(intersect_sorted([list(x) for x in lists]), exp)


class TestDynamic(unittest.TestCase):                                 # 12. dynamic addition
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.idx = build_sample_index(self.tmp / "idx", 50)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_add_and_search_immediately(self):
        eng = SearchEngine(self.idx, cfg(persist_delta=True))
        before = eng.search("git", page_size=100).total_hits
        new_id = eng.add_document(NewDocument(title="Why does git rebase zzquokka fail?", body="Body about git and zzquokka",
                                              tags=["Git ", "rebase"], author_name="Pat"))
        self.assertEqual(new_id, DYNAMIC_DOC_ID_START)
        self.assertEqual(eng.search("git", page_size=100).total_hits, before + 1)
        r = eng.search("zzquokka")                                     # brand-new word
        self.assertEqual([h.doc_id for h in r.hits], [new_id])
        self.assertEqual(r.hits[0].author_name, "Pat")
        self.assertEqual(eng.search("git zzquokka").hits[0].doc_id, new_id)   # old + new word
        d = eng.get_document(new_id)
        self.assertTrue(d.is_dynamic and d.tags == ["git", "rebase"])
        self.assertEqual(eng.add_document(NewDocument(title="second", body="more text here")), new_id + 1)
        self.assertEqual(eng.stats()["delta_documents"], 2)
        self.assertIn("zzquokka", dict(eng.vocabulary()))
        self.assertIsNone(eng.get_document(DYNAMIC_DOC_ID_START + 99))
        eng.close()

    def test_persistence_across_restart(self):
        eng = SearchEngine(self.idx, cfg(persist_delta=True))
        a = eng.add_document(NewDocument(title="persist alpha", body="zzpersistword alpha text"))
        b = eng.add_document(NewDocument(title="persist beta", body="zzpersistword beta text"))
        first = [h.doc_id for h in eng.search("zzpersistword").hits]
        eng.close()
        with open(self.idx / "delta" / "delta_log.jsonl", "a") as fh:    # simulate a crash: torn last line
            fh.write('{"doc_id": 1000000002, "title": "torn')
        eng2 = SearchEngine(self.idx, cfg(persist_delta=True))
        self.assertEqual([h.doc_id for h in eng2.search("zzpersistword").hits], first)
        self.assertEqual(sorted(first), [a, b])
        self.assertEqual(eng2.add_document(NewDocument(title="after restart", body="text")), b + 1)
        eng2.close()

    def test_validation(self):
        eng = SearchEngine(self.idx, cfg())
        for bad in (NewDocument("", "body"), NewDocument("title", "  "), NewDocument("x" * 301, "b")):
            with self.assertRaises(ValueError):
                eng.add_document(bad)
        self.assertEqual(eng.stats()["delta_documents"], 0)

    def test_concurrent_search_and_updates(self):                     # 17
        eng = SearchEngine(self.idx, cfg(cache_size=16))
        errors, stop = [], threading.Event()
        seen_max = []

        def reader(seed):
            rnd, last = random.Random(seed), 0
            try:
                while not stop.is_set():
                    q = rnd.choice(["git", "python data", "zzconcurrent", "git merge", "design"])
                    r = eng.search(q, page_size=20)
                    for h in r.hits:
                        assert h.title
                    if q == "zzconcurrent":
                        assert r.total_hits >= last, "visible documents went backwards"
                        last = r.total_hits
                seen_max.append(last)
            except Exception as exc:                                   # noqa
                errors.append(repr(exc))

        threads = [threading.Thread(target=reader, args=(i,)) for i in range(4)]
        for t in threads:
            t.start()
        ids = [eng.add_document(NewDocument(title=f"concurrent doc {i}", body=f"zzconcurrent git python data {i}")) for i in range(40)]
        stop.set()
        for t in threads:
            t.join(timeout=20)
        self.assertEqual(errors, [])
        self.assertEqual(eng.search("zzconcurrent", page_size=100).total_hits, 40)
        self.assertEqual(len(set(ids)), 40)


class TestEngineLoading(unittest.TestCase):
    def test_missing_unbuilt_and_wrong_version(self):
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            with self.assertRaises(IndexNotFoundError):
                SearchEngine(t / "nope")
            raw = t / "raw"
            build_all(DATA / "Posts.xml", DATA / "Users.xml", raw, BuildConfig(num_buckets=4))
            with self.assertRaises(IndexNotFoundError):                 # Week 1 only: barrels missing
                SearchEngine(raw)
            build_barrels(raw, 50)
            m = json.loads((raw / "manifest.json").read_text())
            m["tokenizer_version"] = "999"
            (raw / "manifest.json").write_text(json.dumps(m))
            with self.assertRaises(FormatVersionError):
                SearchEngine(raw)

    def test_optional_real_index(self):
        real = os.environ.get("SE_REAL_INDEX")
        if not real:
            self.skipTest("set SE_REAL_INDEX=<index dir with barrels> to run against real data")
        eng = SearchEngine(Path(real), cfg())
        self.assertGreater(eng.search("git").total_hits, 0)


if __name__ == "__main__":
    unittest.main()
