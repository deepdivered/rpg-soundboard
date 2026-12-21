import os
import stat
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

from online import common  # noqa: E402


class CleanNameTests(unittest.TestCase):
    def test_clean_name_removes_illegal(self):
        self.assertEqual(
            common.clean_name('Tavern: "Brawl"/2?', "Tabletop Audio", "mp3"),
            "Tavern Brawl2 - Tabletop Audio.mp3",
        )

    def test_clean_name_long(self):
        name = common.clean_name("x" * 300, "Freesound", "mp3")
        stem = name[: -len(".mp3")]
        self.assertTrue(name.endswith(" - Freesound.mp3"))
        self.assertLessEqual(len(stem), 100)

    def test_clean_name_empty(self):
        self.assertEqual(common.clean_name("???", "YouTube", "mp3"), "sound - YouTube.mp3")

    def test_clean_name_control_chars(self):
        self.assertEqual(common.clean_name("a\tb\x00c\n", "Freesound", "mp3"), "abc - Freesound.mp3")


class UniquePathTests(unittest.TestCase):
    def test_unique_path_adds_number(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(common.unique_path(d, "a.mp3"), os.path.join(d, "a.mp3"))
            open(os.path.join(d, "a.mp3"), "w").close()
            p = common.unique_path(d, "a.mp3")
            self.assertEqual(p, os.path.join(d, "a (2).mp3"))
            open(p, "w").close()
            self.assertEqual(common.unique_path(d, "a.mp3"), os.path.join(d, "a (3).mp3"))


class CreditsTests(unittest.TestCase):
    def _r(self):
        return common.make_result(
            source="Freesound", id="1", title="Roar", creator="bob",
            license="CC0", page_url="https://freesound.org/s/1/",
        )

    def test_credits_line(self):
        self.assertEqual(
            common.credits_line(self._r(), "2026-12-20"),
            "Roar | Freesound | bob | CC0 | https://freesound.org/s/1/ | saved 2026-12-20",
        )

    def test_append_credits(self):
        with tempfile.TemporaryDirectory() as d:
            common.append_credits(d, self._r(), "2026-12-20")
            common.append_credits(d, self._r(), "2026-12-21")
            with open(os.path.join(d, "credits.txt"), encoding="utf-8") as f:
                lines = f.read().splitlines()
            self.assertEqual(len(lines), 2)
            self.assertTrue(lines[1].endswith("saved 2026-12-21"))

    def test_make_result_defaults(self):
        r = common.make_result(source="YouTube", id="abc")
        self.assertIsNone(r["sample_url"])
        self.assertIsNone(r["duration"])
        self.assertEqual(r["sample_kind"], "audio")
        self.assertFalse(r["free"])
        self.assertEqual(r["ext"], "mp3")
        for k in ("title", "creator", "license", "license_url", "page_url"):
            self.assertIn(k, r)


class HostTests(unittest.TestCase):
    def test_host_allowed(self):
        for u in ("https://cdn.freesound.org/x.mp3", "https://ia800.us.archive.org/f",
                  "https://sounds.tabletopaudio.com/1_a.mp3", "https://archive.org/x"):
            self.assertTrue(common.host_allowed(u), u)
        for u in ("http://192.168.1.111/", "https://evil.com/archive.org",
                  "file:///etc/passwd", "http://archive.org/x", "https://archive.org.evil.com/"):
            self.assertFalse(common.host_allowed(u), u)


class FolderTests(unittest.TestCase):
    def test_library_folders(self):
        with tempfile.TemporaryDirectory() as d:
            for n in ("Fantasy", "Horror", "_x", ".hid"):
                os.mkdir(os.path.join(d, n))
            open(os.path.join(d, "a.txt"), "w").close()
            out = common.library_folders(d)
            self.assertEqual(out["settings"], ["Fantasy", "Horror"])
            self.assertEqual(out["types"], ["Music", "Ambience", "Effects", "Creatures", "Voices", "Scene packs"])

    def test_make_dirs_mode_and_existing(self):
        with tempfile.TemporaryDirectory() as d:
            os.mkdir(os.path.join(d, "a"))
            target = os.path.join(d, "a", "b", "c")
            common.make_dirs(target)
            self.assertTrue(os.path.isdir(target))
            for p in (os.path.join(d, "a", "b"), target):
                self.assertEqual(stat.S_IMODE(os.stat(p).st_mode), 0o2775)
            common.make_dirs(target)  # again: no error


class _H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        if self.path == "/start":
            self.send_response(302)
            self.send_header("Location", "http://127.0.0.1:%d/evil" % self.server.server_port)
            self.end_headers()
        elif self.path == "/trickle":
            self.send_response(200)
            self.send_header("Content-Length", "100000")
            self.end_headers()
            try:
                for _ in range(100):
                    self.wfile.write(b"x")
                    self.wfile.flush()
                    time.sleep(0.2)
            except OSError:
                pass
        elif self.path == "/short":
            self.send_response(200)
            self.send_header("Content-Length", "1000")
            self.end_headers()
            self.wfile.write(b"abc")
            self.wfile.flush()
            self.close_connection = True
        else:
            body = b"x" * 5000
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)


class HttpGetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = HTTPServer(("127.0.0.1", 0), _H)
        cls.base = "http://127.0.0.1:%d" % cls.srv.server_port
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def test_plain_get(self):
        self.assertEqual(len(common.http_get(self.base + "/ok")), 5000)

    def test_redirect_hook_refuses_lan(self):
        h = common._CheckedRedirects()
        with self.assertRaises(common.SourceError):
            h.redirect_request(None, None, 302, "Found", {}, "http://192.168.1.111/")

    def test_redirect_to_disallowed_host_refused(self):
        only_start = lambda u: u.endswith("/start")
        with mock.patch.object(common, "host_allowed", only_start):
            with self.assertRaises(common.SourceError):
                common.http_get(self.base + "/start", allowed_only=True)

    def test_allowed_only_refuses_first_url(self):
        with self.assertRaises(common.SourceError):
            common.http_get(self.base + "/ok", allowed_only=True)

    def test_max_bytes(self):
        with self.assertRaises(common.SourceError):
            common.http_get(self.base + "/ok", max_bytes=1000)
        self.assertEqual(len(common.http_get(self.base + "/ok", max_bytes=5000)), 5000)

    def test_slow_trickle_hits_deadline(self):
        t0 = time.monotonic()
        with self.assertRaises(common.SourceError):
            common.http_get(self.base + "/trickle", timeout=1)
        self.assertLess(time.monotonic() - t0, 2.5)

    def test_short_body(self):
        with self.assertRaises(common.SourceError):
            common.http_get(self.base + "/short")


class HttpDownloadTests(unittest.TestCase):
    """http_download: same rules as http_get, but the body goes straight into a file."""

    setUpClass = classmethod(HttpGetTests.setUpClass.__func__)
    tearDownClass = classmethod(HttpGetTests.tearDownClass.__func__)

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(self.dir, True))
        self.dest = os.path.join(self.dir, ".part-x")

    def test_lands_on_disk(self):
        n = common.http_download(self.base + "/ok", self.dest, allowed_only=False)
        self.assertEqual(n, 5000)
        with open(self.dest, "rb") as f:
            self.assertEqual(f.read(), b"x" * 5000)

    def test_written_in_pieces_not_joined(self):
        writes = []
        real_open = open

        def spy_open(path, mode="r", *a, **k):
            f = real_open(path, mode, *a, **k)
            if path == self.dest:
                orig = f.write
                f.write = lambda b: writes.append(len(b)) or orig(b)
            return f

        with mock.patch("builtins.open", spy_open):
            common.http_download(self.base + "/ok", self.dest, allowed_only=False)
        self.assertEqual(sum(writes), 5000)
        self.assertLessEqual(max(writes), 65536)

    def test_max_bytes_stops_and_removes(self):
        with self.assertRaises(common.SourceError):
            common.http_download(self.base + "/ok", self.dest, max_bytes=1000, allowed_only=False)
        self.assertFalse(os.path.exists(self.dest))

    def test_short_body_removes(self):
        with self.assertRaises(common.SourceError):
            common.http_download(self.base + "/short", self.dest, allowed_only=False)
        self.assertFalse(os.path.exists(self.dest))

    def test_deadline_removes(self):
        t0 = time.monotonic()
        with self.assertRaises(common.SourceError):
            common.http_download(self.base + "/trickle", self.dest, timeout=1, allowed_only=False)
        self.assertLess(time.monotonic() - t0, 2.5)
        self.assertFalse(os.path.exists(self.dest))

    def test_disallowed_refused_no_file(self):
        with self.assertRaises(common.SourceError):
            common.http_download(self.base + "/ok", self.dest, allowed_only=True)
        self.assertFalse(os.path.exists(self.dest))

    def test_disallowed_redirect_refused(self):
        only_start = lambda u: u.endswith("/start")
        with mock.patch.object(common, "host_allowed", only_start):
            with self.assertRaises(common.SourceError):
                common.http_download(self.base + "/start", self.dest, allowed_only=True)
        self.assertFalse(os.path.exists(self.dest))


if __name__ == "__main__":
    unittest.main()
