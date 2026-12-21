import json
import os
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(__file__)
sys.path.insert(0, os.path.join(HERE, "..", "app"))

from online import common, tta  # noqa: E402


def _read(name):
    with open(os.path.join(HERE, "fixtures", name), encoding="utf-8") as f:
        return f.read()


PAGE = _read("tta_page.html")
JS = _read("tta_player.js")


class ParseTests(unittest.TestCase):
    def test_parse_songlist(self):
        entries = tta.parse(PAGE, JS)
        by = {e["num"]: e for e in entries}
        self.assertEqual(sorted(by), [1, 2, 3, 13, 14])
        self.assertEqual(by[1]["title"], "The Inner Core")
        self.assertEqual(by[1]["mp3"], "https://sounds.tabletopaudio.com/1_The_Inner_Core.mp3")

    def test_parse_tags(self):
        by = {e["num"]: e for e in tta.parse(PAGE, JS)}
        self.assertIn("Fantasy", by[2]["tags"])
        self.assertIn("Nature", by[2]["tags"])
        self.assertIn("Ambience", by[1]["tags"])
        self.assertNotIn("Mix", by[1]["tags"])

    def test_parse_without_page_cards_still_lists_songs(self):
        entries = tta.parse("<html></html>", JS)
        self.assertEqual(len(entries), 5)
        self.assertEqual(entries[0]["tags"], [])

    def test_parse_changed_js_raises(self):
        with self.assertRaises(common.SourceError):
            tta.parse(PAGE, "var nothing=1;")

    def test_find_player_url(self):
        self.assertEqual(
            tta.find_player_url(PAGE),
            "https://tabletopaudio.com/bootstrap/js/tta4XFADE4_min.js?d=12162026",
        )


class SearchTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.entries = tta.parse(PAGE, JS)

    def _search(self, q, page=1):
        with mock.patch.object(tta, "catalog", return_value=self.entries):
            return tta.search(self.tmp, q, page)

    def test_search_matches_title_and_tags(self):
        res = self._search("inner")
        self.assertEqual([r["title"] for r in res], ["The Inner Core"])
        r = res[0]
        self.assertEqual(r["source"], "Tabletop Audio")
        self.assertEqual(r["license"], "CC BY-NC-ND 4.0")
        self.assertTrue(r["free"])
        self.assertEqual(r["sample_kind"], "server")  # the site needs a Referer: server plays it
        self.assertEqual(r["sample_url"], "https://sounds.tabletopaudio.com/1_The_Inner_Core.mp3")
        self.assertEqual(r["ext"], "mp3")
        self.assertTrue(r["page_url"].startswith("https://tabletopaudio.com"))
        by_tag = self._search("fantasy nature")
        self.assertEqual({r["title"] for r in by_tag}, {"Bubbling Pools", "Cave of Time"})

    def test_search_matches_word_starts_only(self):
        entries = [{"num": n, "title": t, "tags": tags, "mp3": "https://sounds.tabletopaudio.com/%d.mp3" % n}
                   for n, t, tags in ((1, "The Long Rain", []), (2, "Strangers on a Train", []),
                                      (3, "Training Grounds", []), (4, "Rainy Village", []),
                                      (5, "Forest: Night", ["Sci-Fi"]))]
        with mock.patch.object(tta, "catalog", return_value=entries):
            self.assertEqual([r["title"] for r in tta.search(self.tmp, "rain", 1)], ["The Long Rain", "Rainy Village"])
            self.assertEqual([r["title"] for r in tta.search(self.tmp, "sci-fi", 1)], ["Forest: Night"])
            self.assertEqual([r["title"] for r in tta.search(self.tmp, "Forest:", 1)], ["Forest: Night"])

    def _browse_entries(self):
        return [{"num": n, "title": t, "tags": tags, "mp3": "https://sounds.tabletopaudio.com/%d.mp3" % n}
                for n, t, tags in ((1, "Old Keep", ["Fantasy", "Ambience"]),
                                   (2, "Space Bar", ["Sci-Fi", "Music"]),
                                   (3, "Elf Song", ["Fantasy", "Music"]),
                                   (4, "Odd One", ["Ambience,", "Scif"]))]

    def test_browse_newest_first_with_tag_counts(self):
        with mock.patch.object(tta, "catalog", return_value=self._browse_entries()):
            b = tta.browse(self.tmp, [], 1)
        self.assertEqual([r["title"] for r in b["results"]], ["Odd One", "Elf Song", "Space Bar", "Old Keep"])
        self.assertEqual(b["total"], 4)
        # stray tag spellings on the site are tidied up
        self.assertEqual(b["tags"], {"Fantasy": 2, "Sci-Fi": 2, "Ambience": 2, "Music": 2})

    def test_browse_by_tags_needs_all_of_them(self):
        with mock.patch.object(tta, "catalog", return_value=self._browse_entries()):
            self.assertEqual([r["title"] for r in tta.browse(self.tmp, ["Fantasy"], 1)["results"]], ["Elf Song", "Old Keep"])
            self.assertEqual([r["title"] for r in tta.browse(self.tmp, ["fantasy", "music"], 1)["results"]], ["Elf Song"])
            self.assertEqual([r["title"] for r in tta.browse(self.tmp, ["Sci-Fi"], 1)["results"]], ["Odd One", "Space Bar"])
            self.assertEqual(tta.browse(self.tmp, ["Nope"], 1)["results"], [])

    def test_browse_by_kind(self):
        entries = [{"num": n, "title": t, "tags": tags, "mp3": "https://sounds.tabletopaudio.com/%d.mp3" % n}
                   for n, t, tags in ((1, "Quiet Cave", ["Fantasy", "Ambience"]),
                                      (2, "Soft Inn", ["Fantasy", "Ambience", "Minimal music"]),
                                      (3, "Big Battle", ["Fantasy", "Ambience", "Music"]),
                                      (4, "Theme", ["Sci-Fi", "Music"]),
                                      (5, "Odd", ["Ambience,"]))]
        with mock.patch.object(tta, "catalog", return_value=entries):
            got = lambda tags, kind: [r["title"] for r in tta.browse(self.tmp, tags, 1, kind)["results"]]
            self.assertEqual(got([], "nomusic"), ["Odd", "Quiet Cave"])
            self.assertEqual(got([], "light"), ["Soft Inn"])
            self.assertEqual(got([], "both"), ["Big Battle"])
            self.assertEqual(got([], "music"), ["Theme"])
            self.assertEqual(got(["Fantasy"], "nomusic"), ["Quiet Cave"])
            b = tta.browse(self.tmp, ["Fantasy"], 1, "")
            self.assertEqual(b["kinds"], {"nomusic": 1, "light": 1, "both": 1, "music": 0})  # within Fantasy
            b = tta.browse(self.tmp, [], 1, "music")
            self.assertEqual(b["tags"], {"Sci-Fi": 1, "Music": 1})  # settings counted within the kind

    def test_browse_pages_of_20(self):
        many = [{"num": n, "title": "T%d" % n, "tags": ["Music"], "mp3": "https://sounds.tabletopaudio.com/%d.mp3" % n}
                for n in range(1, 46)]
        with mock.patch.object(tta, "catalog", return_value=many):
            self.assertEqual(len(tta.browse(self.tmp, [], 1)["results"]), 20)
            self.assertEqual(len(tta.browse(self.tmp, [], 3)["results"]), 5)
            self.assertEqual(tta.browse(self.tmp, [], "x")["results"][0]["title"], "T45")

    def test_search_all_words_needed_and_empty(self):
        self.assertEqual(self._search("inner dragon"), [])
        self.assertEqual(len(self._search("")), 5)

    def test_search_bad_page_is_page_one(self):
        self.assertEqual(len(self._search("", "abc")), 5)
        self.assertEqual(len(self._search("", None)), 5)

    def test_search_pages_of_20(self):
        many = [{"num": n, "title": "Cave %d" % n, "tags": [], "mp3": "https://sounds.tabletopaudio.com/%d.mp3" % n}
                for n in range(1, 46)]
        with mock.patch.object(tta, "catalog", return_value=many):
            self.assertEqual(len(tta.search(self.tmp, "cave", 1)), 20)
            self.assertEqual(len(tta.search(self.tmp, "cave", 3)), 5)
            self.assertEqual(tta.search(self.tmp, "cave", 4), [])


    def test_mp3_for(self):
        with mock.patch.object(tta, "catalog", return_value=self.entries):
            self.assertEqual(tta.mp3_for(self.tmp, "1"),
                             "https://sounds.tabletopaudio.com/1_The_Inner_Core.mp3")
            self.assertIsNone(tta.mp3_for(self.tmp, "999999"))
            for bad in ("", "x", "1 ", " 1", "01x", "1" * 7, None, 5, "１"):
                self.assertIsNone(tta.mp3_for(self.tmp, bad), repr(bad))

class CatalogTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def _fake(self, calls):
        def fake(url, *a, **kw):
            calls.append((url, kw))
            if url.endswith(".js") or ".js?" in url:
                return JS.encode()
            return PAGE.encode()
        return fake

    def test_catalog_uses_cache_within_a_day(self):
        calls = []
        with mock.patch.object(common, "http_get", self._fake(calls)):
            first = tta.catalog(self.tmp, 1000.0)
            n = len(calls)
            self.assertEqual(n, 2)
            second = tta.catalog(self.tmp, 1000.0 + 3600)
        self.assertEqual(len(calls), n)
        self.assertEqual(first, second)
        for url, kw in calls:
            self.assertTrue(kw.get("allowed_only"))
            self.assertTrue(kw.get("max_bytes"))
        self.assertTrue(os.path.exists(os.path.join(self.tmp, "tta.json")))

    def test_catalog_refetches_after_a_day(self):
        calls = []
        with mock.patch.object(common, "http_get", self._fake(calls)):
            tta.catalog(self.tmp, 1000.0)
            tta.catalog(self.tmp, 1000.0 + 86400 + 1)
        self.assertEqual(len(calls), 4)

    def test_catalog_stale_cache_on_failure(self):
        with mock.patch.object(common, "http_get", self._fake([])):
            good = tta.catalog(self.tmp, 1000.0)
        with mock.patch.object(common, "http_get", side_effect=common.SourceError("down")):
            stale = tta.catalog(self.tmp, 1000.0 + 5 * 86400)
        self.assertEqual(stale, good)

    def test_catalog_failure_without_cache_raises(self):
        with mock.patch.object(common, "http_get", side_effect=common.SourceError("down")):
            with self.assertRaises(common.SourceError):
                tta.catalog(self.tmp, 1000.0)

    def test_catalog_broken_page_uses_stale_or_raises(self):
        with mock.patch.object(common, "http_get", return_value=b"<html>changed</html>"):
            with self.assertRaises(common.SourceError):
                tta.catalog(self.tmp, 1000.0)
        with mock.patch.object(common, "http_get", self._fake([])):
            good = tta.catalog(self.tmp, 5000.0)
        with mock.patch.object(common, "http_get", return_value=b"<html>changed</html>"):
            self.assertEqual(tta.catalog(self.tmp, 5000.0 + 2 * 86400), good)

    def test_failed_refresh_backs_off_with_stale_cache(self):
        with mock.patch.object(common, "http_get", self._fake([])):
            good = tta.catalog(self.tmp, 1000.0)
        t0 = 1000.0 + 2 * 86400
        failing = mock.Mock(side_effect=common.SourceError("down"))
        with mock.patch.object(common, "http_get", failing):
            self.assertEqual(tta.catalog(self.tmp, t0), good)
            self.assertEqual(failing.call_count, 1)
            self.assertEqual(tta.catalog(self.tmp, t0 + 60), good)
            self.assertEqual(failing.call_count, 1)
            self.assertEqual(tta.catalog(self.tmp, t0 + tta.RETRY_AFTER + 1), good)
            self.assertEqual(failing.call_count, 2)

    def test_failed_refresh_backs_off_without_cache(self):
        failing = mock.Mock(side_effect=common.SourceError("down"))
        with mock.patch.object(common, "http_get", failing):
            for dt in (0, 60):
                with self.assertRaises(common.SourceError):
                    tta.catalog(self.tmp, 1000.0 + dt)
            self.assertEqual(failing.call_count, 1)
            with self.assertRaises(common.SourceError):
                tta.catalog(self.tmp, 1000.0 + tta.RETRY_AFTER + 1)
            self.assertEqual(failing.call_count, 2)

    def test_corrupt_cache_file_is_ignored(self):
        with open(os.path.join(self.tmp, "tta.json"), "w") as f:
            f.write("{not json")
        with mock.patch.object(common, "http_get", self._fake([])):
            self.assertEqual(len(tta.catalog(self.tmp, 1000.0)), 5)


if __name__ == "__main__":
    unittest.main()
