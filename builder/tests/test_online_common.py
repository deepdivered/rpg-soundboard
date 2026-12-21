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

    def test_host_allowed_refuses_tricky_host_parts(self):
        for u in ("https://evil.com@archive.org/x", "https://archive.org@evil.com/x",
                  "https://user:pw@archive.org/x", "https://evil.com\\@archive.org/x",
                  "https://archive.org\\evil.com/x", "https://archive%2eorg/x",
                  "https://evil.com%40archive.org/x"):
            self.assertFalse(common.host_allowed(u), u)
        # the same characters later in the address are fine
        self.assertTrue(common.host_allowed("https://archive.org/download/a%20b/c@d.mp3"))

    def test_http_get_uses_allow_list_by_default(self):
        with self.assertRaises(common.SourceError):
            common.http_get("http://127.0.0.1:1/x")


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
        self.assertEqual(len(common.http_get(self.base + "/ok", allowed_only=False)), 5000)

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
            common.http_get(self.base + "/ok", max_bytes=1000, allowed_only=False)
        self.assertEqual(len(common.http_get(self.base + "/ok", max_bytes=5000, allowed_only=False)), 5000)

    def test_slow_trickle_hits_deadline(self):
        t0 = time.monotonic()
        with self.assertRaises(common.SourceError):
            common.http_get(self.base + "/trickle", timeout=1, allowed_only=False)
        self.assertLess(time.monotonic() - t0, 2.5)

    def test_short_body(self):
        with self.assertRaises(common.SourceError):
            common.http_get(self.base + "/short", allowed_only=False)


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


class _RefH(BaseHTTPRequestHandler):
    """Echoes the Referer it got; /hop-127 and /hop-local redirect to /echo on the other host name."""

    def log_message(self, *a):
        pass

    def do_GET(self):
        port = self.server.server_port
        if self.path in ("/hop-127", "/hop-local"):
            host = "127.0.0.1" if self.path == "/hop-127" else "localhost"
            self.send_response(302)
            self.send_header("Location", "http://%s:%d/echo" % (host, port))
            self.end_headers()
            return
        if self.path in ("/hop-auth-local", "/hop-auth-same"):
            host = "localhost" if self.path == "/hop-auth-local" else "127.0.0.1"
            self.send_response(302)
            self.send_header("Location", "http://%s:%d/echo-auth" % (host, port))
            self.end_headers()
            return
        if self.path == "/echo-auth":
            body = (self.headers.get("Authorization") or "").encode()
        elif self.path == "/big":
            body = b"y" * 300000
        else:
            body = (self.headers.get("Referer") or "").encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


REF = "https://tabletopaudio.com/"


class HostHeaderTests(unittest.TestCase):
    """Some sites (Tabletop Audio) answer 403 without a Referer: sent per host, on redirects too."""

    @classmethod
    def setUpClass(cls):
        cls.srv = HTTPServer(("127.0.0.1", 0), _RefH)
        cls.port = cls.srv.server_port
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def setUp(self):
        self.real = common.HOST_HEADERS
        p = mock.patch.object(common, "HOST_HEADERS", {"127.0.0.1": {"Referer": REF}})
        p.start()
        self.addCleanup(p.stop)

    def url(self, host, path):
        return "http://%s:%d%s" % (host, self.port, path)

    def test_tabletop_audio_gets_referer(self):
        self.assertEqual(self.real["sounds.tabletopaudio.com"], {"Referer": REF})
        with mock.patch.object(common, "HOST_HEADERS", self.real):
            self.assertEqual(common.host_headers("https://sounds.tabletopaudio.com/1_X.mp3"),
                             {"Referer": REF})
            self.assertEqual(common.host_headers("https://cdn.freesound.org/x.mp3"), {})

    def test_http_get_sends_referer(self):
        self.assertEqual(common.http_get(self.url("127.0.0.1", "/echo"), allowed_only=False), REF.encode())

    def test_other_host_gets_none(self):
        self.assertEqual(common.http_get(self.url("localhost", "/echo"), allowed_only=False), b"")

    def test_redirect_onto_host_adds_referer(self):
        self.assertEqual(common.http_get(self.url("localhost", "/hop-127"), allowed_only=False), REF.encode())

    def test_redirect_off_host_drops_referer(self):
        self.assertEqual(common.http_get(self.url("127.0.0.1", "/hop-local"), allowed_only=False), b"")

    def test_checked_redirect_adds_referer(self):
        with mock.patch.object(common, "host_allowed", lambda u: True):
            self.assertEqual(common.http_get(self.url("localhost", "/hop-127"), allowed_only=True),
                             REF.encode())

    def test_http_download_sends_referer(self):
        with tempfile.TemporaryDirectory() as d:
            dest = os.path.join(d, ".part-x")
            common.http_download(self.url("localhost", "/hop-127"), dest, allowed_only=False)
            with open(dest, "rb") as f:
                self.assertEqual(f.read(), REF.encode())

    def test_open_stream_sends_referer_and_streams(self):
        with mock.patch.object(common, "host_allowed", lambda u: True):
            s = common.open_stream(self.url("localhost", "/hop-127"), timeout=10, max_bytes=1000)
            try:
                self.assertEqual(s.length, len(REF))
                self.assertEqual(b"".join(s.chunks()), REF.encode())
            finally:
                s.close()
            s.close()  # twice is fine

    def test_authorization_dropped_on_cross_host_redirect(self):
        auth = {"Authorization": "Token SECRET"}
        self.assertEqual(common.http_get(self.url("127.0.0.1", "/echo-auth"), headers=auth,
                                         allowed_only=False), b"Token SECRET")
        self.assertEqual(common.http_get(self.url("127.0.0.1", "/hop-auth-same"), headers=auth,
                                         allowed_only=False), b"Token SECRET")
        self.assertEqual(common.http_get(self.url("127.0.0.1", "/hop-auth-local"), headers=auth,
                                         allowed_only=False), b"")
        with mock.patch.object(common, "host_allowed", lambda u: True):
            self.assertEqual(common.http_get(self.url("127.0.0.1", "/hop-auth-local"), headers=auth),
                             b"")

    def test_open_stream_refuses_unlisted_host(self):
        with self.assertRaises(common.SourceError):
            common.open_stream(self.url("127.0.0.1", "/echo"), timeout=10, max_bytes=1000)

    def test_open_stream_refuses_too_big_before_reading(self):
        with mock.patch.object(common, "host_allowed", lambda u: True):
            with self.assertRaises(common.SourceError):
                common.open_stream(self.url("127.0.0.1", "/big"), timeout=10, max_bytes=1000)

    def test_open_stream_http_error_is_source_error(self):
        with mock.patch.object(common, "host_allowed", lambda u: True):
            with self.assertRaises(common.SourceError) as cm:
                common.open_stream("http://127.0.0.1:1/nothing", timeout=5, max_bytes=1000)
        self.assertIn("could not reach", str(cm.exception))


if __name__ == "__main__":
    unittest.main()
