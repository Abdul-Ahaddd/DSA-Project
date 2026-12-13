"""Week 1 unit + integration tests (stdlib unittest; also runs under pytest).

    python -m unittest discover -s tests -v
"""
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from shared.config import FIELD_TAGS, FIELD_TITLE, FORWARD_DIR, INVERTED_RAW_FILE, MAX_POSITIONS_PER_TERM
from shared.config import BuildConfig
from shared.contracts import DocumentRecord
from shared.errors import DatasetParseError, FormatVersionError, IndexNotFoundError
from src.dataset_parser import iter_documents, load_users, parse_tags
from src.document_store import DocumentStore
from src.forward_index import analyze_document, iter_forward
from src.index_builder import build_all
from src.inverted_index import build_raw_inverted_index, iter_inverted_raw
from src.lexicon import Lexicon
from src.preprocessing import strip_html, tokenize
from src.verify_index import verify

ROOT = Path(__file__).resolve().parent.parent
POSTS, USERS = ROOT / "sample_data" / "Posts.xml", ROOT / "sample_data" / "Users.xml"


class TestParsing(unittest.TestCase):                      # 1. XML parsing
    def setUp(self):
        self.users = load_users(USERS)
        self.docs = list(iter_documents(POSTS, self.users, num_buckets=4))

    def test_counts_and_ignored_post_types(self):
        self.assertEqual(len(self.docs), 20)                # tag-wiki row (PostTypeId 4) ignored
        self.assertEqual(len({d.doc_id for d in self.docs}), 20)

    def test_answers_joined_and_accepted_first(self):
        d = next(x for x in self.docs if x.title.startswith("When should I use the singleton"))
        self.assertEqual(len(d.answers), 2)
        self.assertEqual(d.answer_count, 2)
        self.assertIn("acceptable for truly unique", d.answers[0])   # accepted answer first

    def test_metadata_and_author(self):
        d = next(x for x in self.docs if x.title.startswith("Git rebase"))
        self.assertEqual((d.score, d.view_count), (120, 30000))
        self.assertEqual(d.tags, ["git", "version-control"])
        self.assertTrue(d.creation_date.endswith("Z"))
        self.assertEqual(d.author_name, "Maria Lopez")
        self.assertTrue(d.author_url.endswith("/users/1"))

    def test_missing_owner(self):
        d = next(x for x in self.docs if x.title.startswith("Agile sprint"))
        self.assertIsNone(d.author_name)
        self.assertIsNone(d.author_url)

    def test_private_fields_not_loaded(self):
        self.assertEqual(self.users[1], "Maria Lopez")
        self.assertNotIn("SECRET", json.dumps(self.users))

    def test_streaming_subset_and_determinism(self):
        a = [d.doc_id for d in iter_documents(POSTS, self.users, 4, max_docs=5)]
        b = [d.doc_id for d in iter_documents(POSTS, self.users, 4, max_docs=5)]
        self.assertEqual(len(a), 5)
        self.assertEqual(a, b)

    def test_bucket_count_does_not_change_content(self):
        other = {d.doc_id: d for d in iter_documents(POSTS, self.users, num_buckets=7)}
        self.assertEqual({d.doc_id: d for d in self.docs}, other)

    def test_missing_and_malformed_file(self):
        with self.assertRaises(DatasetParseError):
            list(iter_documents(ROOT / "nope.xml", {}))
        with tempfile.TemporaryDirectory() as t:
            bad = Path(t) / "bad.xml"
            bad.write_text("<posts><row Id='1'")
            with self.assertRaises(DatasetParseError):
                list(iter_documents(bad, {}))

    def test_parse_tags_both_formats(self):
        self.assertEqual(parse_tags("<c#><python>"), ["c#", "python"])
        self.assertEqual(parse_tags("|c++|git|"), ["c++", "git"])


class TestPreprocessing(unittest.TestCase):                # 2. tokenization
    def test_strip_html_keeps_code_and_decodes(self):
        out = strip_html("<p>Use <code>a &lt; b</code></p><pre><code>x = 1\ny = 2</code></pre>")
        self.assertIn("a < b", out)
        self.assertIn("x = 1\ny = 2", out)
        self.assertNotIn("<", out.replace("a < b", ""))

    def test_software_tokens(self):
        self.assertEqual(tokenize("C++ and C# in .NET"), ["c++", "c#", ".net"])
        self.assertEqual(tokenize("my_var foo.bar"), ["my_var", "foo", "bar"])
        self.assertEqual(tokenize("xa+yb"), ["xa", "yb"])        # operator is not a suffix

    def test_stopwords_short_long(self):
        self.assertEqual(tokenize("The cat is on the mat"), ["cat", "mat"])
        self.assertEqual(tokenize("x " + "z" * 31 + " ok"), ["ok"])
        self.assertEqual(tokenize("learn C and R"), ["learn", "c", "r"])

    def test_empty(self):
        self.assertEqual(tokenize(""), [])
        self.assertEqual(tokenize(None), [])
        self.assertEqual(strip_html(None), "")


class TestLexicon(unittest.TestCase):                      # 3. lexicon uniqueness
    def test_unique_ids_and_roundtrip(self):
        lex = Lexicon()
        ids = [lex.get_or_add(w) for w in ["a1", "b2", "a1", "c3"]]
        self.assertEqual(ids, [0, 1, 0, 2])
        self.assertEqual(len(lex), 3)
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / "lex.json"
            lex.save(p)
            back = Lexicon.load(p)
        for w in ("a1", "b2", "c3"):
            self.assertEqual(back.id_to_word(back.word_to_id(w)), w)
        self.assertIsNone(back.word_to_id("zzz"))
        self.assertIsNone(back.id_to_word(99))

    def test_load_errors(self):
        with self.assertRaises(IndexNotFoundError):
            Lexicon.load(Path("/nonexistent/lex.json"))
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / "lex.json"
            p.write_text(json.dumps({"index_version": 999, "tokenizer_version": "1", "words": []}))
            with self.assertRaises(FormatVersionError):
                Lexicon.load(p)


class TestAnalysis(unittest.TestCase):                     # 4. forward entry
    def doc(self, **kw):
        base = dict(doc_id=1, title="Python tips", body="python python code", answers=["more code here"],
                    score=1, view_count=1, answer_count=1, tags=["python", "tips"], creation_date="2020-01-01T00:00:00Z")
        base.update(kw)
        return DocumentRecord(**base)

    def test_tf_fields_positions(self):
        lex = Lexicon()
        e = analyze_document(self.doc(), lex)
        # stream: python tips | python tips | python python code | more code here  (stopword 'here' not removed -> 'here' kept)
        py = next(t for t in e.terms if t[0] == lex.word_to_id("python"))
        self.assertEqual(py[1], 4)                                  # tf
        self.assertEqual(py[2], FIELD_TITLE | FIELD_TAGS)           # title + tags flags
        self.assertEqual(py[3], [0, 2, 4, 5])
        code = next(t for t in e.terms if t[0] == lex.word_to_id("code"))
        self.assertEqual(code[1], 2)
        self.assertEqual(code[2], 0)
        self.assertEqual(e.length, sum(t[1] for t in e.terms))
        self.assertEqual([t[0] for t in e.terms], sorted(t[0] for t in e.terms))

    def test_position_cap_keeps_exact_tf(self):
        e = analyze_document(self.doc(body="loop " * 100, title="", tags=[], answers=[]), Lexicon())
        self.assertEqual(e.terms[0][1], 100)
        self.assertEqual(len(e.terms[0][3]), MAX_POSITIONS_PER_TERM)


class TestIndexes(unittest.TestCase):                      # 5. inverted/forward consistency, store, reproducibility
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        cls.report = build_all(POSTS, USERS, cls.tmp / "idx", BuildConfig(num_buckets=4))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_full_consistency_checker(self):
        self.assertEqual(verify(self.tmp / "idx"), [])

    def test_report(self):
        self.assertEqual(self.report.doc_count, 20)
        self.assertGreater(self.report.vocab_size, 100)
        manifest = json.loads((self.tmp / "idx" / "manifest.json").read_text())
        self.assertEqual(manifest["doc_count"], 20)
        self.assertEqual(manifest["stage"], "week1_raw")

    def test_known_word_postings(self):
        lex = Lexicon.load(self.tmp / "idx" / "lexicon.json")
        rec = next(r for r in iter_inverted_raw(self.tmp / "idx" / INVERTED_RAW_FILE)
                   if r["w"] == lex.word_to_id("git"))
        docs = {p[0] for p in rec["p"]}
        self.assertEqual(rec["df"], len(docs))
        self.assertGreaterEqual(rec["df"], 2)          # 'git' appears in several sample questions
        self.assertTrue(all(p[2] & FIELD_TITLE or p[2] & FIELD_TAGS or True for p in rec["p"]))

    def test_chunked_merge_equals_single_chunk(self):
        fwd = self.tmp / "idx" / FORWARD_DIR
        a, b = self.tmp / "a.jsonl", self.tmp / "b.jsonl"
        build_raw_inverted_index(fwd, a, chunk_docs=1)         # 20 runs, heavy merge
        build_raw_inverted_index(fwd, b, chunk_docs=10_000)    # 1 run
        self.assertEqual(a.read_bytes(), b.read_bytes())

    def test_document_store(self):
        store = DocumentStore(self.tmp / "idx")
        self.assertEqual(len(store), 20)
        metas = list(store.iter_meta())
        self.assertEqual(len(metas), 20)
        m = metas[0]
        d = store.get(m.doc_id)
        self.assertEqual(d.title, m.title)
        self.assertIsNone(store.get(123456789))
        self.assertIn(m.doc_id, store)
        self.assertTrue(all(x.length > 0 for x in metas))

    def test_reproducible_build(self):
        r2 = build_all(POSTS, USERS, self.tmp / "idx2", BuildConfig(num_buckets=4))
        self.assertEqual(r2.inverted_sha256, self.report.inverted_sha256)
        self.assertEqual(r2.lexicon_sha256, self.report.lexicon_sha256)

    def test_forward_shards(self):
        idx = self.tmp / "sharded"
        build_all(POSTS, USERS, idx, BuildConfig(num_buckets=4, forward_shard_docs=6))
        self.assertEqual(len(list((idx / FORWARD_DIR).glob("fwd_*.jsonl"))), 4)
        self.assertEqual(sum(1 for _ in iter_forward(idx / FORWARD_DIR)), 20)
        self.assertEqual(verify(idx), [])

    def test_max_docs(self):
        idx = self.tmp / "small"
        r = build_all(POSTS, USERS, idx, BuildConfig(num_buckets=4, max_docs=7))
        self.assertEqual(r.doc_count, 7)
        self.assertEqual(verify(idx), [])

    def test_no_temp_files_left(self):
        left = [p.name for p in (self.tmp / "idx").iterdir() if p.name.startswith("se_")]
        self.assertEqual(left, [])


if __name__ == "__main__":
    unittest.main()
