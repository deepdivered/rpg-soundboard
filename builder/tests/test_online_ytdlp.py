import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(__file__)
sys.path.insert(0, os.path.join(HERE, "..", "app"))

from online import ytdlp  # noqa: E402
from online.common import SourceError  # noqa: E402


def fixture(name):
    with open(os.path.join(HERE, "fixtures", name), "r", encoding="utf-8") as f:
        return f.read()


def touch(path):
    with open(path, "wb") as f:
        f.write(b"x")


def done(stdout="", returncode=0, stderr=""):
    return subprocess.CompletedProcess(["yt-dlp"], returncode, stdout, stderr)


class BinaryTests(unittest.TestCase):
    def test_image_copy_when_no_tools_folder(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(ytdlp.binary(d), ["yt-dlp"])

    def test_newer_copy_in_data_folder(self):
        with tempfile.TemporaryDirectory() as d:
            tools = os.path.join(d, "tools", "yt-dlp")
            os.makedirs(os.path.join(tools, "yt_dlp"))
            cmd = ytdlp.binary(d)
            self.assertIn("PYTHONPATH=" + tools, cmd)
            self.assertEqual(cmd[-2:], ["-m", "yt_dlp"])


class SearchTests(unittest.TestCase):
    def _search(self, site="youtube", q="tavern", page=1, out=None):
        if out is None:
            out = fixture("yt_flat.json" if site == "youtube" else "sc_flat.json")
        with mock.patch.object(ytdlp.subprocess, "run", return_value=done(out)) as run:
            res = ytdlp.search("/nonexistent", site, q, page)
        return res, run.call_args

    def test_search_command(self):
        res, call = self._search(q="tavern")
        args = call[0][0]
        self.assertIsInstance(args, list)
        self.assertNotIn("shell", call[1] or {})
        self.assertIn("--flat-playlist", args)
        self.assertIn("-J", args)
        self.assertIn("ytsearch20:tavern", args)
        self.assertLess(args.index("--"), args.index("ytsearch20:tavern"))
        self.assertTrue(call[1]["timeout"])

    def test_search_page_two_keeps_21_to_40(self):
        entries = [{"id": "%011d" % i, "title": "t%d" % i, "duration": 5} for i in range(40)]
        out = json.dumps({"entries": entries})
        res, call = self._search(page=2, out=out)
        self.assertIn("ytsearch40:tavern", call[0][0])
        self.assertEqual(len(res), 20)
        self.assertEqual(res[0]["title"], "t20")
        self.assertEqual(res[-1]["title"], "t39")

    def test_search_soundcloud_command(self):
        res, call = self._search(site="soundcloud", q="rain")
        self.assertIn("scsearch20:rain", call[0][0])

    def test_search_maps_youtube(self):
        res, call = self._search()
        self.assertEqual(len(res), 5)
        r = res[0]
        self.assertEqual(r["source"], "YouTube")
        self.assertEqual(r["id"], "vyg5jJrZ42s")
        self.assertEqual(r["sample_kind"], "youtube")
        self.assertEqual(r["page_url"], "https://www.youtube.com/watch?v=vyg5jJrZ42s")
        self.assertEqual(r["license"], "unknown")
        self.assertFalse(r["free"])
        self.assertEqual(r["duration"], 4132)
        self.assertEqual(r["creator"], "Daydreaming of Persephone")
        self.assertIn("Tavern", r["title"])
        self.assertEqual(r["ext"], "mp3")

    def test_search_maps_soundcloud(self):
        res, call = self._search(site="soundcloud")
        self.assertEqual(len(res), 5)
        r = res[1]
        self.assertEqual(r["source"], "SoundCloud")
        self.assertEqual(r["id"], "wolfbravery/tavern-ambience")
        self.assertEqual(r["sample_kind"], "server")
        self.assertEqual(r["page_url"], "https://soundcloud.com/wolfbravery/tavern-ambience")
        self.assertFalse(r["free"])
        self.assertEqual(r["license"], "unknown")

    def test_search_skips_entries_with_odd_ids(self):
        out = json.dumps({"entries": [{"id": "abc;rm -rf /", "title": "x"},
                                      {"id": "abcdefghijk", "title": "ok"}]})
        res, call = self._search(out=out)
        self.assertEqual([r["id"] for r in res], ["abcdefghijk"])

    def test_page_coerced(self):
        for bad in ("x", None, 0, -4, float("inf"), float("nan"), [1]):
            res, call = self._search(page=bad)
            self.assertIn("ytsearch20:tavern", call[0][0], bad)

    def test_empty_query_gives_nothing(self):
        with mock.patch.object(ytdlp.subprocess, "run") as run:
            self.assertEqual(ytdlp.search("/x", "youtube", "   ", 1), [])
        run.assert_not_called()

    def test_query_cannot_become_a_second_argument(self):
        res, call = self._search(q="--exec evil\nx")
        args = call[0][0]
        self.assertEqual(sum(1 for a in args if "evil" in a), 1)
        self.assertTrue(any(a.startswith("ytsearch20:") and "evil" in a for a in args))
        self.assertNotIn("\n", "".join(args))

    def test_bad_site(self):
        with self.assertRaises(SourceError):
            ytdlp.search("/x", "vimeo", "a", 1)

    def test_failures_become_source_error(self):
        cases = [
            mock.Mock(side_effect=FileNotFoundError("yt-dlp")),
            mock.Mock(side_effect=subprocess.TimeoutExpired("yt-dlp", 60)),
            mock.Mock(return_value=done("", 1, "ERROR: boom")),
            mock.Mock(return_value=done("not json")),
            mock.Mock(return_value=done("[1, 2]")),
        ]
        for m in cases:
            with mock.patch.object(ytdlp.subprocess, "run", m):
                with self.assertRaises(SourceError):
                    ytdlp.search("/x", "youtube", "a", 1)


class PageUrlTests(unittest.TestCase):
    def test_good(self):
        self.assertEqual(ytdlp.page_url("youtube", "vyg5jJrZ42s"), "https://www.youtube.com/watch?v=vyg5jJrZ42s")
        self.assertEqual(ytdlp.page_url("soundcloud", "wolf-bravery_1/tavern-ambience"),
                         "https://soundcloud.com/wolf-bravery_1/tavern-ambience")

    def test_page_url_rejects_bad_id(self):
        bad = [
            ("youtube", "abc;rm -rf /"), ("youtube", "vyg5jJrZ42s\n"), ("youtube", "short"),
            ("youtube", "vyg5jJrZ42sx"), ("youtube", None), ("youtube", 12345678901),
            ("soundcloud", "a/b/c"), ("soundcloud", "a"), ("soundcloud", "a/b\n"), ("soundcloud", "a//b"),
            ("soundcloud", "../x"), ("soundcloud", "a/b c"), ("soundcloud", "-x/y;z"),
            ("vimeo", "vyg5jJrZ42s"),
        ]
        for site, ident in bad:
            with self.assertRaises(SourceError, msg=repr((site, ident))):
                ytdlp.page_url(site, ident)


class LicenseTests(unittest.TestCase):
    def test_license_badge(self):
        self.assertEqual(ytdlp.license_badge("Creative Commons Attribution license (reuse allowed)"), ("CC BY", True))
        self.assertEqual(ytdlp.license_badge("cc-by-nc-sa"), ("CC BY-NC-SA", True))
        self.assertEqual(ytdlp.license_badge("all-rights-reserved"), ("unknown", False))
        self.assertEqual(ytdlp.license_badge("Standard YouTube License"), ("unknown", False))
        self.assertEqual(ytdlp.license_badge(None), ("unknown", False))

    def test_info_license_and_fields(self):
        raw = json.dumps({"license": "Creative Commons Attribution license (reuse allowed)",
                          "duration": 61, "playable_in_embed": True})
        with mock.patch.object(ytdlp.subprocess, "run", return_value=done(raw)) as run:
            info = ytdlp.info("/x", "youtube", "vyg5jJrZ42s")
        self.assertEqual(info["license"], "CC BY")
        self.assertTrue(info["free"])
        self.assertEqual(info["duration"], 61)
        self.assertTrue(info["embeddable"])
        args = run.call_args[0][0]
        self.assertEqual(args[-2:], ["--", "https://www.youtube.com/watch?v=vyg5jJrZ42s"])
        self.assertTrue(run.call_args[1]["timeout"])

    def test_info_not_embeddable(self):
        raw = json.dumps({"duration": 5, "playable_in_embed": False})
        with mock.patch.object(ytdlp.subprocess, "run", return_value=done(raw)):
            self.assertFalse(ytdlp.info("/x", "youtube", "vyg5jJrZ42s")["embeddable"])

    def test_info_bad_id_runs_nothing(self):
        with mock.patch.object(ytdlp.subprocess, "run") as run:
            with self.assertRaises(SourceError):
                ytdlp.info("/x", "youtube", "abc;rm -rf /")
        run.assert_not_called()


class DownloadTests(unittest.TestCase):
    def test_save_refuses_long(self):
        info = {"license": "unknown", "free": False, "duration": 3 * 3600 + 1, "embeddable": True}
        with mock.patch.object(ytdlp, "info", return_value=info), \
                mock.patch.object(ytdlp.subprocess, "run") as run, \
                mock.patch.object(ytdlp.subprocess, "Popen") as popen:
            with self.assertRaises(SourceError) as cm:
                ytdlp.download("/x", "youtube", "vyg5jJrZ42s", "/tmp/never.mp3", lambda p: None)
        self.assertIn("longer than 3 hours", str(cm.exception))
        run.assert_not_called()
        popen.assert_not_called()

    def test_save_refuses_unknown_length(self):
        info = {"license": "unknown", "free": False, "duration": None, "embeddable": True}
        with mock.patch.object(ytdlp, "info", return_value=info), \
                mock.patch.object(ytdlp.subprocess, "Popen") as popen:
            with self.assertRaises(SourceError):
                ytdlp.download("/x", "youtube", "vyg5jJrZ42s", "/tmp/never.mp3", lambda p: None)
        popen.assert_not_called()

    def test_download_runs_and_reports_progress(self):
        info = {"license": "unknown", "free": False, "duration": 600, "embeddable": True}
        with tempfile.TemporaryDirectory() as d:
            dest = os.path.join(d, "a 100%.mp3")

            class FakeProc:
                def __init__(self, args, **kw):
                    FakeProc.args = args
                    FakeProc.kw = kw
                    self.stdout = iter(["download: 10.0%\n", "download: 100.0%\n"])
                    self.returncode = 0

                def wait(self, timeout=None):
                    touch(dest)
                    return 0

                def kill(self):
                    pass

            seen = []
            with mock.patch.object(ytdlp, "info", return_value=info), \
                    mock.patch.object(ytdlp.subprocess, "Popen", FakeProc):
                ytdlp.download(d, "soundcloud", "wolfbravery/tavern-ambience", dest, seen.append)
            args = FakeProc.args
            self.assertIsInstance(args, list)
            self.assertFalse(FakeProc.kw.get("shell"))
            self.assertLess(args.index("--"), len(args) - 1)
            self.assertEqual(args[-1], "https://soundcloud.com/wolfbravery/tavern-ambience")
            self.assertIn("mp3", args)
            self.assertIn("a 100%%.%(ext)s", " ".join(args))
            self.assertEqual(seen[-1], 100.0)
            self.assertTrue(os.path.exists(dest))

    def test_download_failure_leaves_nothing(self):
        info = {"license": "unknown", "free": False, "duration": 600, "embeddable": True}
        with tempfile.TemporaryDirectory() as d:
            dest = os.path.join(d, "x.mp3")

            class FakeProc:
                def __init__(self, args, **kw):
                    touch(os.path.join(d, "x.webm.part"))
                    touch(os.path.join(d, "x.webm"))
                    self.stdout = iter(["ERROR: Video unavailable\n"])

                def wait(self, timeout=None):
                    return 1

                def kill(self):
                    pass

            with mock.patch.object(ytdlp, "info", return_value=info), \
                    mock.patch.object(ytdlp.subprocess, "Popen", FakeProc):
                with self.assertRaises(SourceError):
                    ytdlp.download(d, "youtube", "vyg5jJrZ42s", dest, lambda p: None)
            self.assertEqual(os.listdir(d), [])

    def test_download_missing_binary(self):
        info = {"license": "unknown", "free": False, "duration": 600, "embeddable": True}
        with mock.patch.object(ytdlp, "info", return_value=info), \
                mock.patch.object(ytdlp.subprocess, "Popen", side_effect=FileNotFoundError("yt-dlp")):
            with self.assertRaises(SourceError):
                ytdlp.download("/nonexistent", "youtube", "vyg5jJrZ42s", "/tmp/never.mp3", lambda p: None)


class SampleStreamTests(unittest.TestCase):
    def test_pipeline(self):
        procs = []

        class FakeProc:
            def __init__(self, args, **kw):
                self.args, self.kw = args, kw
                self.stdout = mock.Mock()
                procs.append(self)

        with mock.patch.object(ytdlp.subprocess, "Popen", FakeProc):
            ff = ytdlp.sample_stream("/nonexistent", "youtube", "vyg5jJrZ42s")
        yt, fm = procs
        self.assertIs(ff, fm)
        self.assertIn("-o", yt.args)
        self.assertEqual(yt.args[yt.args.index("-o") + 1], "-")
        self.assertIn("bestaudio", yt.args)
        self.assertEqual(yt.args[-2:], ["--", "https://www.youtube.com/watch?v=vyg5jJrZ42s"])
        self.assertEqual(fm.args[0], "ffmpeg")
        self.assertIn("mp3", fm.args)
        self.assertIn("128k", fm.args)
        self.assertEqual(fm.args[-1], "pipe:1")
        self.assertIs(fm.kw["stdin"], yt.stdout)
        self.assertFalse(yt.kw.get("shell") or fm.kw.get("shell"))

    def test_bad_id_starts_nothing(self):
        with mock.patch.object(ytdlp.subprocess, "Popen") as popen:
            with self.assertRaises(SourceError):
                ytdlp.sample_stream("/x", "soundcloud", "a/b/c")
        popen.assert_not_called()


class UpdateTests(unittest.TestCase):
    def test_update(self):
        with tempfile.TemporaryDirectory() as d:
            calls = []

            def fake_run(args, **kw):
                calls.append(args)
                return done("2026.12.01\n" if "--version" in args else "")

            with mock.patch.object(ytdlp.subprocess, "run", fake_run):
                v = ytdlp.update(d)
        self.assertEqual(v, "2026.12.01")
        pip = calls[0]
        self.assertEqual(pip[:4], [sys.executable, "-m", "pip", "install"])
        self.assertIn("--target", pip)
        self.assertEqual(pip[pip.index("--target") + 1], os.path.join(d, "tools", "yt-dlp"))
        self.assertIn("-U", pip)
        self.assertEqual(pip[-1], "yt-dlp")

    def test_update_failure(self):
        with mock.patch.object(ytdlp.subprocess, "run", return_value=done("", 1, "no network")):
            with self.assertRaises(SourceError):
                ytdlp.update("/nonexistent")


if __name__ == "__main__":
    unittest.main()
