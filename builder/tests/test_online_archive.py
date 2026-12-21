import json
import os
import sys
import unittest
from unittest import mock
from urllib.parse import unquote

HERE = os.path.dirname(__file__)
sys.path.insert(0, os.path.join(HERE, "..", "app"))

from online import archive, common  # noqa: E402
from online.common import SourceError  # noqa: E402

with open(os.path.join(HERE, "fixtures", "ia_search.json"), "rb") as f:
    SEARCH = f.read()
with open(os.path.join(HERE, "fixtures", "ia_metadata.json"), "rb") as f:
    META = f.read()


def meta(files, **md):
    m = {"title": "Test item", "creator": "Somebody", "licenseurl": "http://creativecommons.org/licenses/by/4.0/"}
    m.update(md)
    return json.dumps({"metadata": m, "files": files}).encode()


class SearchTests(unittest.TestCase):
    def _search(self, q="tavern", free_only=False, page=1, body=SEARCH):
        with mock.patch.object(archive.common, "http_get", return_value=body) as g:
            res = archive.search(q, free_only, page)
        return res, g

    def test_search_only_sound_effects_and_ambience(self):
        res, g = self._search()
        url = unquote(g.call_args[0][0].replace("+", " "))
        self.assertIn('subject:"sound effects"', url)
        self.assertIn("subject:ambience", url)
        self.assertIn('subject:"field recording"', url)

    def test_search_query(self):
        res, g = self._search(free_only=True, page=2)
        url = unquote(g.call_args[0][0].replace("+", " "))
        self.assertTrue(url.startswith("https://archive.org/advancedsearch.php?"))
        self.assertIn("tavern", url)
        self.assertIn("mediatype:audio", url)
        self.assertIn("licenseurl:*creativecommons*", url)
        self.assertIn("page=2", url)
        self.assertIn("rows=20", url)
        self.assertIn("output=json", url)
        kw = g.call_args[1]
        self.assertTrue(kw["allowed_only"])
        self.assertTrue(kw["max_bytes"])

    def test_not_free_only_has_no_license_filter(self):
        res, g = self._search(free_only=False)
        self.assertNotIn("licenseurl:*creativecommons*", unquote(g.call_args[0][0]))

    def test_search_maps_item(self):
        res, g = self._search()
        self.assertEqual(len(res), 5)
        r = res[0]
        self.assertEqual(r["source"], "Internet Archive")
        self.assertEqual(r["id"], "jamendo-194878")
        self.assertEqual(r["title"], "Marco Modonesi - Merlin's Tavern")
        self.assertEqual(r["creator"], "Marco Modonesi")
        self.assertEqual(r["license"], "CC BY-NC-ND")
        self.assertEqual(r["license_url"], "http://creativecommons.org/licenses/by-nc-nd/3.0/")
        self.assertTrue(r["free"])
        self.assertEqual(r["page_url"], "https://archive.org/details/jamendo-194878")
        self.assertIsNone(r["sample_kind"])
        self.assertIsNone(r["sample_url"])
        self.assertTrue(r["item"])

    def test_item_without_license_is_not_free(self):
        body = json.dumps({"response": {"docs": [
            {"identifier": "abc", "title": "T", "creator": ["A", "B"]}]}}).encode()
        res, _ = self._search(body=body)
        self.assertFalse(res[0]["free"])
        self.assertEqual(res[0]["creator"], "A, B")
        self.assertIsNone(res[0]["license_url"])

    def test_bad_page_falls_back_to_1(self):
        for bad in ("abc", None, 0, -3, "", [], 2.7):
            res, g = self._search(page=bad)
            want = "page=2" if bad == 2.7 else "page=1"
            self.assertIn(want, g.call_args[0][0])

    def test_skips_items_with_bad_identifier(self):
        body = json.dumps({"response": {"docs": [
            {"identifier": "../evil", "title": "x"}, {"identifier": "ok-1", "title": "y"}]}}).encode()
        res, _ = self._search(body=body)
        self.assertEqual([r["id"] for r in res], ["ok-1"])

    def test_garbage_answer(self):
        for body in (b"not json", b"{}", b'{"response": {"docs": 5}}'):
            with self.assertRaises(SourceError):
                self._search(body=body)

    def test_blank_query_makes_no_request(self):
        with mock.patch.object(archive.common, "http_get") as g:
            self.assertEqual(archive.search("  ", False, 1), [])
        g.assert_not_called()


class FilesTests(unittest.TestCase):
    def _files(self, body, ident="item-1"):
        with mock.patch.object(archive.common, "http_get", return_value=body) as g:
            res = archive.files(ident)
        return res, g

    def test_files_real_item(self):
        res, g = self._files(META, "jamendo-194878")
        self.assertEqual(g.call_args[0][0], "https://archive.org/metadata/jamendo-194878")
        self.assertTrue(g.call_args[1]["allowed_only"])
        self.assertEqual(len(res), 7)
        r = res[0]
        self.assertEqual(r["id"], "jamendo-194878/01-1774993-Marco Modonesi-The Castle.mp3")
        self.assertEqual(r["sample_url"],
                         "https://archive.org/download/jamendo-194878/01-1774993-Marco%20Modonesi-The%20Castle.mp3")
        self.assertEqual(r["sample_kind"], "audio")
        self.assertEqual(r["ext"], "mp3")
        self.assertEqual(r["duration"], 157.78)
        self.assertEqual(r["source"], "Internet Archive")
        self.assertEqual(r["license"], "CC BY-NC-ND")
        self.assertEqual(r["page_url"], "https://archive.org/details/jamendo-194878")
        self.assertNotIn("item", r)

    def test_download_url_is_quoted(self):
        res, _ = self._files(meta([{"name": "a b#1?.mp3", "format": "VBR MP3"}]))
        self.assertEqual(res[0]["sample_url"], "https://archive.org/download/item-1/a%20b%231%3F.mp3")

    def test_files_prefers_mp3(self):
        res, _ = self._files(meta([
            {"name": "song.wav", "format": "WAVE", "source": "original"},
            {"name": "song.mp3", "format": "VBR MP3", "source": "derivative"},
            {"name": "song.ogg", "format": "Ogg Vorbis", "source": "derivative"},
            {"name": "only.flac", "format": "Flac", "source": "original"},
            {"name": "other.ogg", "format": "Ogg Vorbis", "source": "original"},
        ]))
        names = sorted(r["id"].split("/", 1)[1] for r in res)
        self.assertEqual(names, ["only.flac", "other.ogg", "song.mp3"])

    def test_files_skips_non_audio(self):
        res, _ = self._files(meta([
            {"name": "cover.jpg"}, {"name": "notes.txt"}, {"name": "x_files.xml"},
            {"name": "item_archive.torrent"}, {"name": "real.WAV"}, {"name": "noext"}]))
        self.assertEqual([r["id"] for r in res], ["item-1/real.WAV"])
        self.assertEqual(res[0]["ext"], "wav")

    def test_files_include_opus_and_m4a(self):
        res, _ = self._files(meta([{"name": "roar.opus"}, {"name": "rain.m4a"}, {"name": "x.oga"}]))
        self.assertEqual(sorted(r["ext"] for r in res), ["m4a", "oga", "opus"])

    def test_files_matching_the_search_come_first(self):
        body = meta([{"name": "a/door creak.mp3"}, {"name": "b/cat meow.mp3"},
                     {"name": "c/Dragon Roar 2.mp3"}, {"name": "d/roar of crowd.mp3"}])
        with mock.patch.object(archive.common, "http_get", return_value=body):
            res = archive.files("item-1", "dragon roar")
        names = [r["id"].split("/", 1)[1] for r in res]
        self.assertEqual(names[:2], ["c/Dragon Roar 2.mp3", "d/roar of crowd.mp3"])
        self.assertEqual(sorted(names[2:]), ["a/door creak.mp3", "b/cat meow.mp3"])

    def test_files_ranking_happens_before_the_cap(self):
        many = [{"name": "f%04d.opus" % i} for i in range(archive.MAX_FILES + 50)]
        many.append({"name": "zz dragon.opus"})
        with mock.patch.object(archive.common, "http_get", return_value=meta(many)):
            res = archive.files("item-1", "dragon")
        self.assertEqual(res[0]["id"], "item-1/zz dragon.opus")
        self.assertEqual(len(res), archive.MAX_FILES)

    def test_file_duration(self):
        res, _ = self._files(meta([
            {"name": "a.mp3", "length": "3:05"}, {"name": "b.mp3", "length": "185.4"},
            {"name": "c.mp3", "length": "1:02:03"}, {"name": "d.mp3", "length": "junk"},
            {"name": "e.mp3"}]))
        self.assertEqual([r["duration"] for r in res], [185.0, 185.4, 3723.0, None, None])

    def test_bad_identifier_refused(self):
        for bad in ("", "../x", "a/b", "a b", "a?b", "a#b", "x\n", None, "é"):
            with mock.patch.object(archive.common, "http_get") as g:
                with self.assertRaises(SourceError):
                    archive.files(bad)
            g.assert_not_called()

    def test_garbage_metadata(self):
        for body in (b"nope", b"{}", b'{"files": 3}', b'[]'):
            with self.assertRaises(SourceError):
                self._files(body)


if __name__ == "__main__":
    unittest.main()
