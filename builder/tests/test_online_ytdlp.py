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
        self.assertIn("ytsearch20:tavern sound", args)
        self.assertLess(args.index("--"), args.index("ytsearch20:tavern sound"))
        self.assertTrue(call[1]["timeout"])

    def test_search_page_two_keeps_21_to_40(self):
        entries = [{"id": "%011d" % i, "title": "t%d" % i, "duration": 5} for i in range(40)]
        out = json.dumps({"entries": entries})
        res, call = self._search(page=2, out=out)
        self.assertIn("ytsearch40:tavern sound", call[0][0])
        self.assertEqual(len(res), 20)
        self.assertEqual(res[0]["title"], "t20")
        self.assertEqual(res[-1]["title"], "t39")

    def test_youtube_adds_sound_word(self):
        res, call = self._search(q="dragon roar")
        self.assertIn("ytsearch20:dragon roar sound", call[0][0])

    def test_youtube_keeps_query_that_already_says_what_it_is(self):
        for q in ("tavern music", "rain ambience", "sword sfx", "door sounds", "Forest Ambient", "battle sound effect"):
            res, call = self._search(q=q)
            self.assertIn("ytsearch20:" + q, call[0][0], q)

    def test_soundcloud_adds_sound_effect(self):
        res, call = self._search(site="soundcloud", q="dragon")
        self.assertIn("scsearch10:dragon sound effect", call[0][0])

    def test_soundcloud_keeps_query_that_says_what_it_is(self):
        res, call = self._search(site="soundcloud", q="tavern ambience")
        self.assertIn("scsearch10:tavern ambience", call[0][0])

    def test_search_soundcloud_command(self):
        res, call = self._search(site="soundcloud", q="rain")
        self.assertIn("scsearch10:rain sound effect", call[0][0])  # SoundCloud pages are 10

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
            self.assertIn("ytsearch20:tavern sound", call[0][0], bad)

    def test_past_max_page_gives_nothing(self):
        with mock.patch.object(ytdlp.subprocess, "run") as run:
            self.assertEqual(ytdlp.search("/x", "youtube", "tavern", ytdlp.MAX_PAGE + 1), [])
            self.assertEqual(ytdlp.search("/x", "soundcloud", "tavern", 50), [])
        run.assert_not_called()
        res, call = self._search(page=ytdlp.MAX_PAGE)
        self.assertIn("ytsearch%d:tavern sound" % (20 * ytdlp.MAX_PAGE), call[0][0])

    def test_search_timeout_passed(self):
        res, call = self._search()
        self.assertEqual(call[1]["timeout"], ytdlp.SEARCH_TIMEOUT)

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


    def test_search_and_info_run_in_a_temp_folder(self):
        with tempfile.TemporaryDirectory() as d:
            seen = []

            def fake_run(args, **kw):
                cwd = kw.get("cwd")
                seen.append(cwd)
                self.assertTrue(cwd and os.path.isdir(cwd))
                self.assertTrue(os.path.basename(cwd).startswith(".ytsample-"))
                if "--flat-playlist" in args:
                    return done(fixture("yt_flat.json"))
                return done(json.dumps({"license": None, "duration": 5}))
            with mock.patch.object(ytdlp.subprocess, "run", side_effect=fake_run):
                ytdlp.search(d, "youtube", "tavern", 1)
                ytdlp.info(d, "youtube", "vyg5jJrZ42s")
            self.assertEqual(len(seen), 2)
            for cwd in seen:
                self.assertEqual(os.path.dirname(cwd), os.path.join(d, "cache"))
                self.assertFalse(os.path.exists(cwd))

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

    def _fake(self, lines, code=0, make=None, killed=None):
        class FakeProc:
            pid = None

            def __init__(self, args, **kw):
                FakeProc.args, FakeProc.kw = args, kw
                outdir = os.path.dirname(args[args.index("-o") + 1].replace("%%", "%"))
                FakeProc.outdir = outdir
                for n in (make or []):
                    touch(os.path.join(outdir, n))
                self.stdout = iter(lines)

            def wait(self, timeout=None):
                return code

            def poll(self):
                return code

            def kill(self):
                if killed is not None:
                    killed.append(1)
        return FakeProc

    def test_download_runs_and_reports_progress(self):
        info = {"license": "unknown", "free": False, "duration": 600, "embeddable": True}
        with tempfile.TemporaryDirectory() as d:
            dest = os.path.join(d, "a 100%.mp3")
            seen = []
            fp = self._fake(["download: 10.0%\n", "download: 100.0%\n"], make=["audio.mp3", "audio.webm"])
            with mock.patch.object(ytdlp, "info", return_value=info), \
                    mock.patch.object(ytdlp.subprocess, "Popen", fp):
                ytdlp.download(d, "soundcloud", "wolfbravery/tavern-ambience", dest, seen.append)
            args = fp.args
            self.assertIsInstance(args, list)
            self.assertFalse(fp.kw.get("shell"))
            self.assertTrue(fp.kw["start_new_session"])
            self.assertEqual(fp.kw["errors"], "replace")
            self.assertEqual(args[-2:], ["--", "https://soundcloud.com/wolfbravery/tavern-ambience"])
            self.assertIn("mp3", args)
            self.assertEqual(seen[-1], 100.0)
            self.assertEqual(os.listdir(d), ["a 100%.mp3"])

    def test_dest_without_mp3_extension(self):
        info = {"license": "unknown", "free": False, "duration": 600, "embeddable": True}
        with tempfile.TemporaryDirectory() as d:
            dest = os.path.join(d, ".part-job7")
            fp = self._fake([], make=["audio.mp3"])
            with mock.patch.object(ytdlp, "info", return_value=info), \
                    mock.patch.object(ytdlp.subprocess, "Popen", fp):
                ytdlp.download(d, "youtube", "vyg5jJrZ42s", dest, lambda p: None)
            self.assertEqual(os.listdir(d), [".part-job7"])

    def test_neighbour_files_survive(self):
        info = {"license": "unknown", "free": False, "duration": 600, "embeddable": True}
        for ok in (True, False):
            with tempfile.TemporaryDirectory() as d:
                touch(os.path.join(d, "Tavern.wav"))
                touch(os.path.join(d, "Tavern.mp3.bak"))
                dest = os.path.join(d, "Tavern.mp3")
                fp = self._fake(["ERROR: nope\n"] if not ok else [], code=0 if ok else 1,
                                make=["audio.mp3"] if ok else ["audio.webm.part"])
                with mock.patch.object(ytdlp, "info", return_value=info), \
                        mock.patch.object(ytdlp.subprocess, "Popen", fp):
                    if ok:
                        ytdlp.download(d, "youtube", "vyg5jJrZ42s", dest, lambda p: None)
                    else:
                        with self.assertRaises(SourceError):
                            ytdlp.download(d, "youtube", "vyg5jJrZ42s", dest, lambda p: None)
                names = sorted(os.listdir(d))
                self.assertIn("Tavern.wav", names)
                self.assertIn("Tavern.mp3.bak", names)
                self.assertEqual("Tavern.mp3" in names, ok)
                self.assertEqual(len(names), 3 if ok else 2)  # temp folder gone either way
                self.assertFalse(os.path.exists(fp.outdir))

    def test_no_mp3_made_is_failure(self):
        info = {"license": "unknown", "free": False, "duration": 600, "embeddable": True}
        with tempfile.TemporaryDirectory() as d:
            fp = self._fake([], make=[])
            with mock.patch.object(ytdlp, "info", return_value=info), \
                    mock.patch.object(ytdlp.subprocess, "Popen", fp):
                with self.assertRaises(SourceError):
                    ytdlp.download(d, "youtube", "vyg5jJrZ42s", os.path.join(d, "x.mp3"), lambda p: None)
            self.assertEqual(os.listdir(d), [])

    def test_too_big_message(self):
        info = {"license": "unknown", "free": False, "duration": 600, "embeddable": True}
        with tempfile.TemporaryDirectory() as d:
            fp = self._fake(["[download] File is larger than max-filesize (400000000 bytes > 314572800 bytes). Aborting.\n"],
                            code=0)
            with mock.patch.object(ytdlp, "info", return_value=info), \
                    mock.patch.object(ytdlp.subprocess, "Popen", fp):
                with self.assertRaises(SourceError) as cm:
                    ytdlp.download(d, "youtube", "vyg5jJrZ42s", os.path.join(d, "x.mp3"), lambda p: None)
            self.assertEqual(str(cm.exception), "That sound is over 300 MB, too big to save.")
            self.assertEqual(os.listdir(d), [])

    def test_exception_in_read_loop_cleans_up(self):
        info = {"license": "unknown", "free": False, "duration": 600, "embeddable": True}
        with tempfile.TemporaryDirectory() as d:
            fp = self._fake([], make=["audio.mp3"])

            def boom(p):
                raise KeyboardInterrupt

            class Lines:
                def __iter__(self):
                    raise RuntimeError("pipe broke")
            orig = fp.__init__

            def init(self, args, **kw):
                orig(self, args, **kw)
                self.stdout = Lines()
            fp.__init__ = init
            with mock.patch.object(ytdlp, "info", return_value=info), \
                    mock.patch.object(ytdlp.subprocess, "Popen", fp):
                with self.assertRaises(RuntimeError):
                    ytdlp.download(d, "youtube", "vyg5jJrZ42s", os.path.join(d, "x.mp3"), lambda p: None)
            self.assertEqual(os.listdir(d), [])

    def test_watchdog_kills_group(self):
        with mock.patch.object(ytdlp.os, "killpg") as kp:
            proc = mock.Mock(pid=4242)
            ytdlp._kill_group(proc)
        kp.assert_called_once_with(4242, ytdlp.signal.SIGKILL)

    def test_download_timer_is_the_group_killer(self):
        info = {"license": "unknown", "free": False, "duration": 600, "embeddable": True}
        with tempfile.TemporaryDirectory() as d:
            fp = self._fake([], make=["audio.mp3"])
            with mock.patch.object(ytdlp, "info", return_value=info), \
                    mock.patch.object(ytdlp.subprocess, "Popen", fp), \
                    mock.patch.object(ytdlp.threading, "Timer") as tm:
                ytdlp.download(d, "youtube", "vyg5jJrZ42s", os.path.join(d, "x.mp3"), lambda p: None)
            self.assertIs(tm.call_args[0][1], ytdlp._kill_group)
            self.assertEqual(tm.call_args[0][0], ytdlp.DOWNLOAD_TIMEOUT)
            tm.return_value.cancel.assert_called()

    def test_download_missing_binary(self):
        info = {"license": "unknown", "free": False, "duration": 600, "embeddable": True}
        with mock.patch.object(ytdlp, "info", return_value=info), \
                mock.patch.object(ytdlp.subprocess, "Popen", side_effect=FileNotFoundError("yt-dlp")):
            with self.assertRaises(SourceError):
                ytdlp.download("/nonexistent", "youtube", "vyg5jJrZ42s", "/tmp/never.mp3", lambda p: None)


class SampleStreamTests(unittest.TestCase):
    def _procs(self, fail_second=False):
        procs = []

        class FakeProc:
            def __init__(self, args, **kw):
                if fail_second and procs:
                    raise FileNotFoundError("ffmpeg")
                self.args, self.kw = args, kw
                self.stdout = mock.Mock()
                self.kill = mock.Mock()
                self.wait = mock.Mock()
                procs.append(self)
        return procs, FakeProc

    def test_pipeline(self):
        procs, fp = self._procs()
        with mock.patch.object(ytdlp.subprocess, "Popen", fp):
            s = ytdlp.sample_stream("/nonexistent", "youtube", "vyg5jJrZ42s")
        try:
            yt, fm = procs
            self.assertIs(s.stdout, fm.stdout)
            self.assertEqual(yt.args[yt.args.index("-o") + 1], "-")
            self.assertIn("bestaudio", yt.args)
            self.assertEqual(yt.args[-2:], ["--", "https://www.youtube.com/watch?v=vyg5jJrZ42s"])
            self.assertEqual(fm.args[0], "ffmpeg")
            self.assertIn("128k", fm.args)
            self.assertEqual(fm.args[-1], "pipe:1")
            self.assertIsNot(fm.kw["stdin"], None)
            self.assertFalse(yt.kw.get("shell") or fm.kw.get("shell"))
        finally:
            s.close()

    def test_close_kills_both_and_is_idempotent(self):
        procs, fp = self._procs()
        with mock.patch.object(ytdlp.subprocess, "Popen", fp):
            s = ytdlp.sample_stream("/x", "youtube", "vyg5jJrZ42s")
        s.close()
        s.close()
        for p in procs:
            p.kill.assert_called_once()
            p.wait.assert_called_once()

    def test_watchdog_closes(self):
        procs, fp = self._procs()
        with mock.patch.object(ytdlp.subprocess, "Popen", fp), \
                mock.patch.object(ytdlp, "SAMPLE_WATCHDOG", 0.05):
            s = ytdlp.sample_stream("/x", "youtube", "vyg5jJrZ42s")
            import time
            time.sleep(0.4)
        for p in procs:
            p.kill.assert_called_once()
        s.close()
        for p in procs:
            p.kill.assert_called_once()

    def test_ffmpeg_failure_kills_ytdlp(self):
        procs, fp = self._procs(fail_second=True)
        with mock.patch.object(ytdlp.subprocess, "Popen", fp):
            with self.assertRaises(SourceError):
                ytdlp.sample_stream("/x", "youtube", "vyg5jJrZ42s")
        self.assertEqual(len(procs), 1)
        procs[0].kill.assert_called_once()

    def test_bad_id_starts_nothing(self):
        with mock.patch.object(ytdlp.subprocess, "Popen") as popen:
            with self.assertRaises(SourceError):
                ytdlp.sample_stream("/x", "soundcloud", "a/b/c")
        popen.assert_not_called()


    def _in_data(self, fn):
        """Run fn(data_dir, procs) with fake Popen and a real data folder; returns procs."""
        procs, fp = self._procs()
        with tempfile.TemporaryDirectory() as d, mock.patch.object(ytdlp.subprocess, "Popen", fp):
            fn(d, procs)
        return procs

    def test_runs_in_own_temp_folder_removed_on_close(self):
        def check(d, procs):
            s = ytdlp.sample_stream(d, "soundcloud", "user/track")
            cwd = procs[0].kw.get("cwd")
            self.assertTrue(cwd)
            self.assertEqual(os.path.dirname(cwd), os.path.join(d, "cache"))
            self.assertTrue(os.path.basename(cwd).startswith(".ytsample-"))
            self.assertTrue(os.path.isdir(cwd))
            self.assertEqual(procs[1].kw.get("cwd"), cwd)
            s.close()
            self.assertFalse(os.path.exists(cwd))
            s.close()  # again: no error
        self._in_data(check)

    def test_watchdog_removes_temp_folder(self):
        def check(d, procs):
            with mock.patch.object(ytdlp, "SAMPLE_WATCHDOG", 0.05):
                s = ytdlp.sample_stream(d, "soundcloud", "user/track")
            cwd = procs[0].kw["cwd"]
            import time
            time.sleep(0.4)
            self.assertFalse(os.path.exists(cwd))
            s.close()
        self._in_data(check)

    def test_start_failure_removes_temp_folder(self):
        procs, fp = self._procs(fail_second=True)
        with tempfile.TemporaryDirectory() as d, mock.patch.object(ytdlp.subprocess, "Popen", fp):
            with self.assertRaises(SourceError):
                ytdlp.sample_stream(d, "soundcloud", "user/track")
            self.assertEqual([n for n in os.listdir(os.path.join(d, "cache")) if n.startswith(".ytsample-")], [])

    def test_old_leftovers_swept_on_start(self):
        def check(d, procs):
            old_dir = os.path.join(d, "cache", ".ytsample-left")
            os.makedirs(old_dir)
            t = os.path.getmtime(old_dir) - 2 * 3600
            os.utime(old_dir, (t, t))
            s = ytdlp.sample_stream(d, "soundcloud", "user/track")
            self.assertFalse(os.path.exists(old_dir))
            s.close()
        self._in_data(check)

    def test_unwritable_data_folder_falls_back(self):
        procs, fp = self._procs()
        with mock.patch.object(ytdlp.subprocess, "Popen", fp):
            s = ytdlp.sample_stream("/nonexistent/data", "youtube", "vyg5jJrZ42s")
        cwd = procs[0].kw["cwd"]
        self.assertTrue(os.path.isdir(cwd))
        s.close()
        self.assertFalse(os.path.exists(cwd))

class SlotTests(unittest.TestCase):
    """At most SLOTS yt-dlp runs (search, info, samples) at once; the rest are told to wait."""

    def setUp(self):
        p1 = mock.patch.object(ytdlp, "_SLOTS", ytdlp.threading.BoundedSemaphore(2))
        p2 = mock.patch.object(ytdlp, "SLOT_WAIT", 0.05)
        for p in (p1, p2):
            p.start()
            self.addCleanup(p.stop)

    def free(self):
        n = 0
        while ytdlp._SLOTS.acquire(blocking=False):
            n += 1
        for _ in range(n):
            ytdlp._SLOTS.release()
        return n

    def test_three_slots_by_default(self):
        self.assertEqual(ytdlp.SLOTS, 3)

    def test_busy_when_full(self):
        ytdlp._SLOTS.acquire()
        ytdlp._SLOTS.acquire()
        try:
            with mock.patch.object(ytdlp.subprocess, "run") as run, \
                    mock.patch.object(ytdlp.subprocess, "Popen") as popen:
                for call in (lambda: ytdlp.search("/x", "youtube", "tavern", 1),
                             lambda: ytdlp.info("/x", "youtube", "vyg5jJrZ42s"),
                             lambda: ytdlp.sample_stream("/x", "youtube", "vyg5jJrZ42s")):
                    with self.assertRaises(SourceError) as cm:
                        call()
                    self.assertIn("busy, try again in a moment", str(cm.exception))
            run.assert_not_called()
            popen.assert_not_called()
        finally:
            ytdlp._SLOTS.release()
            ytdlp._SLOTS.release()

    def test_search_and_info_give_slot_back(self):
        with mock.patch.object(ytdlp.subprocess, "run", return_value=done(fixture("yt_flat.json"))):
            ytdlp.search("/x", "youtube", "tavern", 1)
        with mock.patch.object(ytdlp.subprocess, "run", side_effect=subprocess.TimeoutExpired("y", 1)):
            with self.assertRaises(SourceError):
                ytdlp.info("/x", "youtube", "vyg5jJrZ42s")
        self.assertEqual(self.free(), 2)

    def test_sample_holds_slot_until_close_once(self):
        fake = mock.Mock(return_value=mock.Mock(stdout=mock.Mock()))
        with mock.patch.object(ytdlp.subprocess, "Popen", fake):
            s = ytdlp.sample_stream("/x", "youtube", "vyg5jJrZ42s")
        self.assertEqual(self.free(), 1)
        s.close()
        s.close()
        self.assertEqual(self.free(), 2)  # BoundedSemaphore would raise on a double release

    def test_sample_start_failure_gives_slot_back(self):
        with mock.patch.object(ytdlp.subprocess, "Popen", side_effect=FileNotFoundError("x")):
            with self.assertRaises(SourceError):
                ytdlp.sample_stream("/x", "youtube", "vyg5jJrZ42s")
        self.assertEqual(self.free(), 2)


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
