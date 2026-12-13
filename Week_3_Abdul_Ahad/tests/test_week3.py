"""Week 3 tests (unittest):  python -m unittest discover -s tests -v   (needs: pip install -r requirements-dev.txt)"""
import random
import shutil
import tempfile
import threading
import time
import unittest
import warnings
from pathlib import Path

import numpy as np

import app  # noqa: F401
from app import semantic_search
from app.api import MAX_UPLOAD_DOCS, create_app, parse_upload
from app.autocomplete import Autocomplete
from app.embeddings_manager import EmbeddingsManager, cosine
from app.semantic_search import SemanticSearcher, expand_with
from app.trie import Trie
from engine.search_engine import EngineConfig, SearchEngine
from helpers3 import CLUSTERS, build_index, write_fake_glove

warnings.filterwarnings("ignore")
from fastapi.testclient import TestClient  # noqa: E402


class TestTrie(unittest.TestCase):                                     # 11. autocomplete
    def test_order_by_frequency_then_alphabet(self):
        t = Trie(5)
        for w, f in [("merge", 10), ("merging", 10), ("memory", 50), ("meta", 3), ("method", 20), ("mesh", 1), ("git", 99)]:
            t.insert(w, f)
        self.assertEqual(t.suggest("me"), ["memory", "method", "merge", "merging", "meta"])   # 5 of 6, ties alphabetical
        self.assertEqual(t.suggest("mer"), ["merge", "merging"])
        self.assertEqual(t.suggest("ME", 2), ["memory", "method"])                           # case-insensitive, k respected
        self.assertEqual(t.suggest("zz"), [])
        self.assertEqual(t.suggest(""), [])
        self.assertEqual(t.suggest("merging"), ["merging"])
        self.assertEqual(t.suggest("mergingx"), [])
        self.assertIn("git", t)
        self.assertEqual(len(t), 7)

    def test_frequency_update_reorders(self):
        t = Trie(3)
        for w, f in [("aa", 5), ("ab", 4), ("ac", 3), ("ad", 2)]:
            t.insert(w, f)
        self.assertEqual(t.suggest("a"), ["aa", "ab", "ac"])
        t.insert("ad", 10)
        self.assertEqual(t.suggest("a"), ["ad", "aa", "ab"])
        self.assertEqual(len(set(t.suggest("a"))), 3)

    def test_matches_brute_force(self):
        rnd = random.Random(1)
        words = {"".join(rnd.choice("abcde") for _ in range(rnd.randint(1, 7))): rnd.randint(1, 50) for _ in range(800)}
        t = Trie(5)
        for w, f in sorted(words.items(), key=lambda kv: rnd.random()):
            t.insert(w, f)
        for _ in range(300):
            p = "".join(rnd.choice("abcde") for _ in range(rnd.randint(1, 4)))
            exp = [w for w, _ in sorted(((w, f) for w, f in words.items() if w.startswith(p)), key=lambda x: (-x[1], x[0]))][:5]
            self.assertEqual(t.suggest(p), exp, p)

    def test_speed_100k_words(self):
        rnd = random.Random(2)
        t = Trie(5)
        words = ["".join(rnd.choice("abcdefghijklmnopqrstuvwxyz") for _ in range(rnd.randint(3, 10))) for _ in range(100_000)]
        for w in words:
            t.insert(w, rnd.randint(1, 1000))
        times = []
        for _ in range(2000):
            p = rnd.choice(words)[: rnd.randint(1, 4)]
            t0 = time.perf_counter()
            t.suggest(p)
            times.append((time.perf_counter() - t0) * 1000)
        self.assertLess(max(times), 100.0)                              # project target: < 100 ms per keystroke
        print(f"\n[trie 100k words] avg {sum(times) / len(times):.4f} ms  max {max(times):.3f} ms over 2000 lookups")


class TestEmbeddings(unittest.TestCase):
    def test_cosine_values(self):
        self.assertAlmostEqual(cosine(np.array([1.0, 0]), np.array([0, 1.0])), 0.0)
        self.assertAlmostEqual(cosine(np.array([1.0, 2]), np.array([2.0, 4])), 1.0, places=6)
        self.assertAlmostEqual(cosine(np.array([1.0, 0]), np.array([-1.0, 0])), -1.0)
        self.assertEqual(cosine(np.zeros(3), np.ones(3)), 0.0)

    def test_most_similar_matches_brute_force(self):
        rnd = np.random.default_rng(3)
        words = [f"w{i}" for i in range(60)]
        vecs = rnd.normal(size=(60, 8))
        emb = EmbeddingsManager(words, vecs)
        got = emb.most_similar("w5", 7)
        exp = sorted(((w, cosine(vecs[5], vecs[i])) for i, w in enumerate(words) if i != 5), key=lambda x: -x[1])[:7]
        self.assertEqual([w for w, _ in got], [w for w, _ in exp])
        for (_, a), (_, b) in zip(got, exp):
            self.assertAlmostEqual(a, b, places=5)
        self.assertNotIn("w5", [w for w, _ in got])
        self.assertEqual(emb.most_similar("unknown"), [])
        self.assertEqual(len(emb.most_similar("w5", 1000, min_sim=-1.0)), 59)   # k larger than vocabulary
        self.assertTrue(all(s >= 0.3 for _, s in emb.most_similar("w5", 20, min_sim=0.3)))

    def test_save_load_roundtrip(self):
        rnd = np.random.default_rng(4)
        emb = EmbeddingsManager(["a1", "b2", "c3"], rnd.normal(size=(3, 6)))
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / "g.npz"
            emb.save(p)
            back = EmbeddingsManager.load(p)
        self.assertEqual(len(back), 3)
        self.assertEqual(back.dim, 6)
        np.testing.assert_allclose(back.vector("b2"), emb.vector("b2"), atol=2e-3)
        self.assertAlmostEqual(float(np.linalg.norm(back.vector("a1"))), 1.0, places=4)

    def test_from_glove_file_filters_and_skips_bad_lines(self):
        with tempfile.TemporaryDirectory() as t:
            p = write_fake_glove(Path(t) / "g.txt")
            emb = EmbeddingsManager.from_glove_file(p, {"merge", "rebase", "git", "brokenline", "shortvec", "notinfile"})
            self.assertEqual(sorted(emb._words), ["git", "merge", "rebase"])      # broken / short / absent lines dropped
            allw = EmbeddingsManager.from_glove_file(p)
            self.assertGreater(len(allw), 10)
            with self.assertRaises(ValueError):
                EmbeddingsManager.from_glove_file(p, {"nothing"})


class _Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        cls.idx = build_index(cls.tmp / "idx")
        cls.glove = write_fake_glove(cls.tmp / "glove.txt")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def engine(self):
        return SearchEngine(self.idx, EngineConfig(persist_delta=False, cache_size=0))

    def emb(self, eng):
        return EmbeddingsManager.from_glove_file(self.glove, {w for w, _ in eng.vocabulary()})


class TestSemantic(_Base):                                             # 10. semantic matching
    def test_expand_with_rules(self):
        eng = self.engine()
        emb = self.emb(eng)
        ex = expand_with(emb, ["merge"], k=3, min_sim=0.6)
        self.assertTrue(ex and "merge" not in ex)
        self.assertTrue(set(ex) <= set(CLUSTERS[0]))                    # neighbours come from merge's cluster
        for w, v in ex.items():
            self.assertTrue(0 < v <= 1)
        self.assertLessEqual(len(expand_with(emb, ["merge", "tuples"], k=5, min_sim=0.0, max_total=4)), 4)
        self.assertEqual(expand_with(emb, ["zzznovector"]), {})
        self.assertEqual(expand_with(None, ["merge"]), {})
        self.assertEqual(expand_with(emb, ["merge", "rebase"], min_sim=0.6).keys() & {"merge", "rebase"}, set())
        semantic_search.configure(emb)
        self.assertEqual(semantic_search.expand_query(["merge"]), expand_with(emb, ["merge"]))   # contract function
        semantic_search.configure(None)

    def test_semantic_finds_related_docs_below_exact(self):
        eng = self.engine()
        s = SemanticSearcher(eng, self.emb(eng))
        off, e0 = s.search("merge", page_size=50, semantic=False)
        on, e1 = s.search("merge", page_size=50, semantic=True)
        self.assertEqual(e0, {})
        self.assertTrue(e1)
        self.assertGreater(on.total_hits, off.total_hits)               # related words add documents
        exact = {h.doc_id for h in off.hits}
        order = [h.doc_id for h in on.hits]
        extra = [d for d in order if d not in exact]
        self.assertTrue(extra)
        self.assertLess(max(order.index(d) for d in exact), min(order.index(d) for d in extra))   # exact matches first

    def test_without_embeddings_search_still_works(self):
        s = SemanticSearcher(self.engine(), None)
        r, e = s.search("merge", semantic=True)
        self.assertEqual(e, {})
        self.assertFalse(s.available)
        self.assertGreater(r.total_hits, 0)


class TestAutocomplete(_Base):
    def test_suggestions_and_incremental_update(self):
        eng = self.engine()
        ac = Autocomplete.from_engine(eng, min_df=1)
        words = dict(eng.vocabulary())
        some = ac.suggest("d")
        self.assertTrue(3 <= len(some) <= 5, some)                       # 3-5 suggestions
        self.assertTrue(all(s.startswith("d") for s in some))
        self.assertEqual(some, sorted(some, key=lambda w: (-words[w], w)))
        self.assertEqual(ac.suggest("git me")[0].split()[0], "git")      # only the last word is completed
        self.assertEqual(ac.suggest("git "), [])
        self.assertEqual(ac.suggest(""), [])
        self.assertEqual(ac.suggest("zzq"), [])
        self.assertEqual(ac.suggest("zzqnew"), [])
        ac.add_tokens(["zzqnew", "zzqnew", "python"])
        self.assertEqual(ac.suggest("zzq"), ["zzqnew"])
        self.assertEqual(ac.trie.freq("zzqnew"), 1)                      # duplicates in one document count once
        self.assertEqual(ac.trie.freq("python"), words["python"] + 1)

    def test_vocabulary_limits(self):
        ac = Autocomplete.from_vocabulary([("aaa", 5), ("aab", 1), ("b", 9), ("+x", 7), ("aac", 3)], min_df=2, max_words=10)
        self.assertEqual(ac.suggest("aa"), ["aaa", "aac"])               # df<2, length<2, non-alnum start dropped
        ac2 = Autocomplete.from_vocabulary([("aaa", 5), ("aac", 3), ("aad", 4)], max_words=2)
        self.assertEqual(sorted(ac2.trie._freq), ["aaa", "aad"])         # top-N by df

    def test_concurrent_reads_and_inserts(self):
        ac = Autocomplete.from_vocabulary([(f"word{i}", i + 2) for i in range(500)])
        errors, stop = [], threading.Event()

        def reader():
            try:
                while not stop.is_set():
                    r = ac.suggest("word1")
                    assert len(r) == len(set(r))
            except Exception as exc:                                     # noqa
                errors.append(repr(exc))
        ts = [threading.Thread(target=reader) for _ in range(4)]
        [t.start() for t in ts]
        for i in range(300):
            ac.add_tokens([f"word1{i}", "word1"])
        stop.set()
        [t.join(5) for t in ts]
        self.assertEqual(errors, [])


class TestUploadParsing(unittest.TestCase):
    def test_json_and_text(self):
        docs = parse_upload("a.json", '[{"title":"T1","body":"B1","tags":"x, y"},{"title":"T2","body":"B2","tags":["z"],"author_name":"Ann"}]')
        self.assertEqual([d.title for d in docs], ["T1", "T2"])
        self.assertEqual(docs[0].tags, ["x", "y"])
        self.assertEqual(docs[1].author_name, "Ann")
        self.assertEqual(len(parse_upload("one.JSON", '{"title":"T","body":"B"}')), 1)
        t = parse_upload("note.txt", "\n  First line title \nsecond line\nthird")[0]
        self.assertEqual(t.title, "First line title")
        self.assertIn("third", t.body)

    def test_rejections(self):
        bad = [("a.json", "{not json"), ("a.json", '[{"title":"x"}]'), ("a.json", '[1,2]'), ("a.json", "[]"),
               ("a.json", '{"title":"  ","body":"b"}'), ("a.exe", "hello"), ("noext", "hello"),
               ("a.json", '{"title":"' + "x" * 301 + '","body":"b"}'),
               ("a.json", "[" + ",".join(['{"title":"t","body":"b"}'] * (MAX_UPLOAD_DOCS + 1)) + "]")]
        for name, content in bad:
            with self.assertRaises(ValueError, msg=name):
                parse_upload(name, content)


class TestAPI(_Base):                                                  # 13. API responses
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.client = TestClient(create_app(cls.idx, cls.glove, persist_delta=False))

    def test_health_stats_and_frontend(self):
        h = self.client.get("/api/health").json()
        self.assertEqual((h["status"], h["semantic_available"]), ("ok", True))
        self.assertGreaterEqual(h["documents"], 20)               # other tests may have added documents
        s = self.client.get("/api/stats").json()
        self.assertGreater(s["autocomplete_words"], 0)
        self.assertTrue(s["semantic_available"])
        page = self.client.get("/")
        self.assertEqual(page.status_code, 200)
        for needle in ('id="q"', 'id="suggestions"', 'id="pagination"', 'id="form-manual"', 'id="form-json"', 'id="form-text"', "CC BY-SA 4.0"):
            self.assertIn(needle, page.text)
        self.assertEqual(self.client.get("/app.js").status_code, 200)
        self.assertEqual(self.client.get("/style.css").status_code, 200)

    def test_search_shape_and_pagination(self):
        r = self.client.get("/api/search", params={"q": "python", "page_size": 2}).json()
        for k in ("query", "total_hits", "page", "page_size", "total_pages", "took_ms", "hits", "expansions", "semantic_used", "barrels_loaded"):
            self.assertIn(k, r)
        self.assertEqual(len(r["hits"]), 2)
        self.assertEqual(r["total_pages"], -(-r["total_hits"] // 2))
        ids = []
        for p in range(1, r["total_pages"] + 1):
            ids += [h["doc_id"] for h in self.client.get("/api/search", params={"q": "python", "page_size": 2, "page": p}).json()["hits"]]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(len(ids), r["total_hits"])
        for h in r["hits"]:
            for k in ("doc_id", "title", "snippet", "score", "tags", "creation_date", "view_count", "answer_count", "author_name"):
                self.assertIn(k, h)

    def test_semantic_flag(self):
        on = self.client.get("/api/search", params={"q": "merge", "semantic": "true"}).json()
        off = self.client.get("/api/search", params={"q": "merge", "semantic": "false"}).json()
        self.assertTrue(on["semantic_used"] and on["expansions"])
        self.assertFalse(off["semantic_used"])
        self.assertGreater(on["total_hits"], off["total_hits"])

    def test_validation_errors_are_json(self):
        for params in ({"q": ""}, {}, {"q": "x", "page": 0}, {"q": "x", "page_size": 51}, {"q": "x" * 201}, {"q": "x", "page": "abc"}):
            r = self.client.get("/api/search", params=params)
            self.assertEqual(r.status_code, 422, params)
            self.assertEqual(r.json()["error"], "validation_error")
        r = self.client.get("/api/search", params={"q": "the and of"})            # only stopwords
        self.assertEqual((r.status_code, r.json()["error"]), (422, "invalid_query"))
        r = self.client.get("/api/search", params={"q": "zzzunknownword"})
        self.assertEqual((r.status_code, r.json()["total_hits"]), (200, 0))
        self.assertEqual(self.client.get("/api/nonexistent").json()["error"], "http_error")

    def test_document_details_and_attribution(self):
        hit = self.client.get("/api/search", params={"q": "git rebase"}).json()["hits"][0]
        d = self.client.get(f"/api/documents/{hit['doc_id']}").json()
        self.assertEqual(d["license"]["name"], "CC BY-SA 4.0")
        self.assertTrue(d["source_url"].endswith(f"/q/{hit['doc_id']}"))
        self.assertTrue(d["answers"] and d["author_name"] and d["author_url"])
        self.assertEqual(self.client.get("/api/documents/999999").status_code, 404)
        self.assertEqual(self.client.get("/api/documents/999999").json()["error"], "not_found")
        self.assertEqual(self.client.get("/api/documents/abc").status_code, 422)

    def test_autocomplete_endpoint(self):
        r = self.client.get("/api/autocomplete", params={"prefix": "pyth"}).json()
        self.assertIn("python", r["suggestions"])
        self.assertLess(r["took_ms"], 100)
        self.assertEqual(self.client.get("/api/autocomplete", params={"prefix": ""}).json()["suggestions"], [])

    def test_add_manual_json_text_and_find_them(self):                  # 12. dynamic addition via API
        c = self.client
        r = c.post("/api/documents", json={"title": "Manual zzmanualword", "body": "Body text zzmanualword here", "tags": ["Git"], "author_name": "Zed"})
        self.assertEqual(r.status_code, 201)
        did = r.json()["doc_ids"][0]
        found = c.get("/api/search", params={"q": "zzmanualword"}).json()
        self.assertEqual([h["doc_id"] for h in found["hits"]], [did])
        self.assertEqual(found["hits"][0]["author_name"], "Zed")
        self.assertIn("zzmanualword", c.get("/api/autocomplete", params={"prefix": "zzmanual"}).json()["suggestions"])
        d = c.get(f"/api/documents/{did}").json()
        self.assertTrue(d["is_dynamic"] and d["source_url"] is None)
        u = c.post("/api/documents/upload", json={"filename": "d.json", "content": '[{"title":"J1 zzjsonword","body":"b"},{"title":"J2","body":"zzjsonword b"}]'})
        self.assertEqual((u.status_code, u.json()["count"]), (201, 2))
        self.assertEqual(c.get("/api/search", params={"q": "zzjsonword"}).json()["total_hits"], 2)
        t = c.post("/api/documents/upload", json={"filename": "n.txt", "content": "Title zztextword\nmore lines of zztextword text"})
        self.assertEqual(t.status_code, 201)
        self.assertEqual(c.get("/api/search", params={"q": "zztextword"}).json()["total_hits"], 1)

    def test_add_errors(self):
        c = self.client
        before = c.get("/api/health").json()["documents"]
        for body in ({}, {"title": "", "body": "x"}, {"title": "x", "body": ""}, {"title": "x" * 301, "body": "b"},
                     {"title": "t", "body": "b", "tags": ["a"] * 11}):
            self.assertEqual(c.post("/api/documents", json=body).status_code, 422, body)
        for payload in ({"filename": "x.json", "content": "{bad"}, {"filename": "x.pdf", "content": "hi"},
                        {"filename": "x.json", "content": '[{"title":"ok","body":"ok"},{"title":"bad"}]'}):
            r = c.post("/api/documents/upload", json=payload)
            self.assertEqual((r.status_code, r.json()["error"]), (422, "invalid_document"), payload)
        self.assertEqual(c.get("/api/health").json()["documents"], before)          # nothing was half-added

    def test_without_glove(self):
        c = TestClient(create_app(self.idx, self.tmp / "missing.npz", persist_delta=False))
        self.assertFalse(c.get("/api/health").json()["semantic_available"])
        r = c.get("/api/search", params={"q": "merge", "semantic": "true"}).json()
        self.assertEqual((r["expansions"], r["semantic_used"]), ({}, False))
        self.assertGreater(r["total_hits"], 0)

    def test_npz_glove_path(self):
        emb = EmbeddingsManager.from_glove_file(self.glove, None)
        p = self.tmp / "g.npz"
        emb.save(p)
        c = TestClient(create_app(self.idx, p, persist_delta=False))
        self.assertTrue(c.get("/api/health").json()["semantic_available"])


if __name__ == "__main__":
    unittest.main()
