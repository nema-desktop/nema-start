import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from nema_start import core  # noqa: E402
from nema_start.core import IndexItem, State, calculate, match_score, norm, tokenize  # noqa: E402


class Calculator(unittest.TestCase):
    def test_valid(self):
        cases = {"12*(3+4)": "84", "٣*٤": "12", "۳+۴": "7", "2^10": "1024", "10/4": "2.5",
                 "=5": "5", "1/3": "0.3333333333", "-5+2": "-3", "2.5*2": "5", "7%3": "1",
                 "7//2": None, "(2+3)*(4+5)": "45"}
        for query, expected in cases.items():
            self.assertEqual(calculate(query), expected, query)

    def test_rejects_non_sums(self):
        for query in ("firefox", "10", "abc 1+2", "", None, "(1+2", "1/0", "1+", "()",
                      "__import__('os')", "1;2", "2 3"):
            self.assertIsNone(calculate(query), query)

    def test_cannot_be_abused(self):
        for query in ("9**9**9", "2**5000", "9999999999**99", "(" * 100 + "1" + ")" * 100,
                      "1+" * 150 + "1", "9" * 300 + "+1"):
            self.assertIsNone(calculate(query), query[:30])


class Arabic(unittest.TestCase):
    def test_normalisation(self):
        self.assertEqual(norm("المُتَصَفِّح"), norm("المتصفح"))
        self.assertEqual(norm("أحمد"), norm("احمد"))
        self.assertEqual(norm("إسلام"), norm("اسلام"))
        self.assertEqual(norm("مستشفى"), norm("مستشفي"))
        self.assertEqual(norm("ـــمـتـصـفـح"), norm("متصفح"))

    def test_digits_in_tokens(self):
        self.assertEqual(tokenize("٢٠٢٤ Firefox"), ["2024", "firefox"])


def item(name, **kw):
    return IndexItem(name.lower() + ".desktop", name, **kw)


class Search(unittest.TestCase):
    def score(self, it, query):
        return match_score(it, tokenize(query))

    def test_ranking_order(self):
        exact = self.score(item("Firefox"), "firefox")
        prefix = self.score(item("Firefox Developer"), "fire")
        word = self.score(item("Web Firefox"), "fire")
        inside = self.score(item("Superfirefoxy"), "fire")
        self.assertTrue(exact > prefix > word > inside > 0)

    def test_fields(self):
        it = item("Writer", generic="Word Processor", comment="Edit letters",
                  keywords=["docx"], executable="/usr/bin/lowriter")
        for query in ("processor", "letters", "docx", "lowriter"):
            self.assertTrue(self.score(it, query) > 0, query)
        self.assertEqual(self.score(it, "spreadsheet"), 0)

    def test_every_token_must_match(self):
        it = item("LibreOffice Calc")
        self.assertTrue(self.score(it, "libre calc") > 0)
        self.assertEqual(self.score(it, "libre writer"), 0)

    def test_empty_query_matches_nothing(self):
        self.assertEqual(match_score(item("X"), []), 0)

    def test_arabic_name(self):
        it = item("المتصفح")
        self.assertTrue(self.score(it, "المُتَصَفِّح") > 0)


class Categories(unittest.TestCase):
    def test_mapping(self):
        self.assertEqual(core.category_of("Network;WebBrowser;"), "Internet")
        self.assertEqual(core.category_of("Settings;System;"), "Settings")
        self.assertEqual(core.category_of("Utility;"), "Utilities")
        self.assertEqual(core.category_of(""), "Other")
        self.assertEqual(core.category_of(None), "Other")

    def test_default_favorites(self):
        ids = ["org.gnome.Foo.desktop", "nema-files.desktop", "hel-terminal.desktop", "x.desktop"]
        self.assertEqual(core.resolve_default_favorites(ids),
                         ["hel-terminal.desktop", "nema-files.desktop"])


class StateFile(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.dir.name, "sub", "start.json")

    def tearDown(self):
        self.dir.cleanup()

    def test_missing_file(self):
        state = State(self.path)
        self.assertIsNone(state.favorites)
        self.assertEqual(state.usage, {})

    def test_round_trip(self):
        state = State(self.path)
        self.assertTrue(state.toggle_favorite("a.desktop"))
        state.record_launch("a.desktop", now=100)
        state.record_launch("a.desktop", now=200)
        again = State(self.path)
        self.assertEqual(again.favorite_ids(), ["a.desktop"])
        self.assertEqual(again.count("a.desktop"), 2)
        self.assertFalse(again.toggle_favorite("a.desktop"))

    def test_corrupt_files(self):
        os.makedirs(os.path.dirname(self.path))
        for content in ("", "{not json", "[]", "null", '{"favorites": 5, "usage": []}',
                        '{"favorites": [1, null, "ok.desktop"], "usage": {"a": 3, "b": {"count": "x"}}}'):
            with open(self.path, "w") as handle:
                handle.write(content)
            state = State(self.path)            # must not raise
            self.assertIsInstance(state.usage, dict)
        self.assertEqual(state.favorite_ids(), ["ok.desktop"])
        self.assertEqual(state.usage, {})

    def test_recent_order_and_limits(self):
        state = State(self.path)
        for i, t in enumerate((10, 30, 20)):
            state.record_launch("app%d.desktop" % i, now=t)
        self.assertEqual(state.recent_ids(state.usage), ["app1.desktop", "app2.desktop", "app0.desktop"])
        self.assertEqual(state.recent_ids(["app0.desktop"]), ["app0.desktop"])
        for i in range(core.MAX_USAGE + 50):
            state.usage["bulk%d" % i] = {"count": 1, "last": i}
        state.record_launch("new.desktop", now=10 ** 9)
        self.assertLessEqual(len(state.usage), core.MAX_USAGE)
        self.assertIn("new.desktop", state.usage)

    def test_save_leaves_no_temp_files(self):
        state = State(self.path)
        state.toggle_favorite("a.desktop")
        self.assertEqual(os.listdir(os.path.dirname(self.path)), ["start.json"])

    def test_unwritable_location_does_not_raise(self):
        state = State("/proc/nema-start-test/start.json")
        state.toggle_favorite("a.desktop")       # logs, does not raise
        self.assertEqual(state.favorite_ids(), ["a.desktop"])


if __name__ == "__main__":
    unittest.main()
