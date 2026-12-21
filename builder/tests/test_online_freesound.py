import json
import os
import stat
import sys
import tempfile
import unittest
from unittest import mock
from urllib.parse import unquote

HERE = os.path.dirname(__file__)
sys.path.insert(0, os.path.join(HERE, "..", "app"))

from online import common, freesound, settings  # noqa: E402

with open(os.path.join(HERE, "fixtures", "freesound_search.json"), "rb") as f:
    FIXTURE = f.read()

KEY = "abcDEF123456"


class SearchTests(unittest.TestCase):
    def _search(self, **kw):
        args = dict(key=KEY, q="dragon", free_only=False, page=1)
        args.update(kw)
        with mock.patch.object(freesound.common, "http_get", return_value=FIXTURE) as g:
            res = freesound.search(args["key"], args["q"], args["free_only"], args["page"])
        return res, g

    def test_search_maps_fields(self):
        res, g = self._search()
        self.assertEqual(len(res), 3)
        r = res[0]
        self.assertEqual(r["source"], "Freesound")
        self.assertEqual(r["id"], "123456")
        self.assertEqual(r["title"], "dragon_roar")
        self.assertEqual(r["creator"], "roarmaster")
        self.assertEqual(r["license"], "CC0")
        self.assertTrue(r["free"])
        self.assertEqual(r["sample_url"], "https://cdn.freesound.org/previews/123/123456_555-hq.mp3")
        self.assertEqual(r["ext"], "mp3")
        self.assertEqual(r["page_url"], "https://freesound.org/people/roarmaster/sounds/123456/")
        self.assertEqual(r["duration"], 4.25)
        self.assertEqual(res[1]["license"], "CC BY-NC")
        self.assertTrue(res[1]["free"])
        self.assertEqual(res[2]["license"], "Sampling+")
        self.assertFalse(res[2]["free"])

    def test_request_shape_and_header(self):
        res, g = self._search(page=2)
        url = g.call_args[0][0]
        self.assertTrue(url.startswith("https://freesound.org/apiv2/search/text/?"))
        self.assertIn("query=dragon", url)
        self.assertIn("page=2", url)
        self.assertIn("page_size=20", url)
        self.assertNotIn(KEY, url)
        kw = g.call_args[1]
        self.assertEqual(kw["headers"]["Authorization"], "Token " + KEY)
        self.assertTrue(kw["allowed_only"])
        self.assertTrue(kw["max_bytes"])

    def test_free_only_filter(self):
        _, g = self._search(free_only=True)
        url = unquote(g.call_args[0][0])
        self.assertIn("filter=license:(", url)
        for name in ('"Creative Commons 0"', '"Attribution"', '"Attribution NonCommercial"'):
            self.assertIn(name, url)
        _, g = self._search(free_only=False)
        self.assertNotIn("filter=", g.call_args[0][0])

    def test_no_key(self):
        for key in (None, "", "   "):
            with mock.patch.object(freesound.common, "http_get") as g:
                with self.assertRaises(common.SourceError) as cm:
                    freesound.search(key, "x", False, 1)
            self.assertEqual(str(cm.exception), freesound.KEY_MISSING)
            g.assert_not_called()

    def test_bad_key(self):
        err = common.SourceError("the site answered with an error (401)")
        with mock.patch.object(freesound.common, "http_get", side_effect=err):
            with self.assertRaises(common.SourceError) as cm:
                freesound.search(KEY, "x", False, 1)
        self.assertEqual(str(cm.exception), "Freesound key not accepted")

    def test_other_errors_do_not_leak_key(self):
        err = common.SourceError("could not reach the site (%s)" % KEY)
        with mock.patch.object(freesound.common, "http_get", side_effect=err):
            with self.assertRaises(common.SourceError) as cm:
                freesound.search(KEY, "x", False, 1)
        self.assertNotIn(KEY, str(cm.exception))

    def test_odd_key_refused_without_request(self):
        with mock.patch.object(freesound.common, "http_get") as g:
            with self.assertRaises(common.SourceError) as cm:
                freesound.search("bad\r\nkey", "x", False, 1)
        self.assertEqual(str(cm.exception), "Freesound key not accepted")
        g.assert_not_called()

    def test_bad_json(self):
        with mock.patch.object(freesound.common, "http_get", return_value=b"<html>"):
            with self.assertRaises(common.SourceError):
                freesound.search(KEY, "x", False, 1)

    def test_skips_results_without_preview(self):
        d = json.loads(FIXTURE)
        d["results"][0]["previews"] = {}
        with mock.patch.object(freesound.common, "http_get", return_value=json.dumps(d).encode()):
            res = freesound.search(KEY, "x", False, 1)
        self.assertEqual(len(res), 2)


class SettingsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def test_load_missing_and_broken(self):
        self.assertEqual(settings.load(self.tmp), {})
        with open(os.path.join(self.tmp, "settings.json"), "w") as f:
            f.write("{nope")
        self.assertEqual(settings.load(self.tmp), {})

    def test_roundtrip(self):
        settings.save(self.tmp, {"freesound_key": KEY, "ytdlp_version": "2026.12.01"})
        self.assertEqual(settings.load(self.tmp)["freesound_key"], KEY)

    def test_settings_file_mode_600(self):
        settings.save(self.tmp, {"freesound_key": KEY})
        settings.save(self.tmp, {"freesound_key": KEY, "x": 1})
        mode = stat.S_IMODE(os.stat(os.path.join(self.tmp, "settings.json")).st_mode)
        self.assertEqual(mode, 0o600)

    def test_key_not_in_public(self):
        pub = settings.public({"freesound_key": "abc"})
        self.assertNotIn("abc", json.dumps(pub))
        self.assertEqual(pub, {"freesound_key_set": True, "ytdlp_version": None})
        self.assertEqual(settings.public({}), {"freesound_key_set": False, "ytdlp_version": None})
        self.assertFalse(settings.public({"freesound_key": "  "})["freesound_key_set"])
        self.assertEqual(settings.public({"ytdlp_version": "1.2"})["ytdlp_version"], "1.2")


if __name__ == "__main__":
    unittest.main()
