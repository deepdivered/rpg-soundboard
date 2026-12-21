"""Online sounds: save jobs (online/save.py) and the /api/online/* routes.

No network, no real /data or /library: the app points at temp folders and every source,
download and subprocess is patched.
"""
import atexit
import io
import os
import shutil
import stat
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

HERE = os.path.dirname(__file__)
sys.path.insert(0, os.path.join(HERE, "..", "app"))

_BASE = tempfile.mkdtemp(prefix="sbtest-")
atexit.register(shutil.rmtree, _BASE, True)
os.environ["DATA_DIR"] = os.path.join(_BASE, "data")
os.environ["BOARD_DIR"] = os.path.join(_BASE, "board")
os.environ["LIBRARY_DIR"] = os.path.join(_BASE, "library")

import server  # noqa: E402
from online import archive, common, freesound, save, settings, tta, ytdlp  # noqa: E402
from online.common import SourceError, make_result  # noqa: E402

MP3 = b"ID3" + b"\x00" * 997  # 1000 bytes of "sound"


def tta_result(title="X", **kw):
    r = make_result(source="Tabletop Audio", id="12", title=title, creator="Tabletop Audio",
                    duration=600, license="CC BY-NC-ND 4.0", page_url="https://tabletopaudio.com/",
                    sample_url="https://sounds.tabletopaudio.com/x.mp3", ext="mp3", free=True)
    r.update(kw)
    return r


def fs_result(**kw):
    r = make_result(source="Freesound", id="99", title="Bar fight", creator="joe", duration=12,
                    license="CC0", page_url="https://freesound.org/s/99/",
                    sample_url="https://cdn.freesound.org/previews/99-hq.mp3", free=True)
    r.update(kw)
    return r


def fake_dl(data):
    """Patch common.http_download so it 'downloads' data into the part file."""
    def dl(url, dest, timeout=15, headers=None, *, allowed_only=False, max_bytes=None):
        with open(dest, "wb") as f:
            f.write(data)
        return len(data)
    return mock.patch.object(common, "http_download", side_effect=dl)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="sbcase-", dir=_BASE)
        self.data = os.path.join(self.tmp, "data")
        self.lib = os.path.join(self.tmp, "library")
        os.makedirs(os.path.join(self.data, "cache"))
        os.makedirs(os.path.join(self.lib, "Fantasy"))
        os.makedirs(os.path.join(self.lib, "Horror"))
        os.makedirs(os.path.join(self.lib, "_inbox"))
        for p in (mock.patch.object(server, "DATA", self.data),
                  mock.patch.object(server, "LIBRARY", self.lib),
                  mock.patch.object(save, "probe", return_value=600.0)):
            p.start()
            self.addCleanup(p.stop)
        server.clear_search_cache()
        self.client = server.app.test_client()

    def wait_job(self, job, limit=5.0):
        end = time.monotonic() + limit
        while True:
            r = self.client.get("/api/online/job/" + job)
            self.assertEqual(r.status_code, 200)
            st = r.get_json()
            if st["state"] not in ("running", "waiting"):
                return st
            if time.monotonic() > end:
                self.fail("job did not finish: %r" % st)
            time.sleep(0.02)

    def post_save(self, result, setting="Fantasy", kind="Ambience", subfolder=""):
        return self.client.post("/api/online/save", json={
            "result": result, "setting": setting, "type": kind, "subfolder": subfolder})

    def save_ok(self, result, **kw):
        r = self.post_save(result, **kw)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return self.wait_job(r.get_json()["job"])

    def files_in(self, *parts):
        p = os.path.join(self.lib, *parts)
        return sorted(os.listdir(p)) if os.path.isdir(p) else []


# ------------------------------------------------------------------ search
class SearchTests(Base):
    def test_search_one_source_fails(self):
        with mock.patch.object(tta, "search", side_effect=SourceError("could not reach the site")), \
                mock.patch.object(freesound, "search", return_value=[fs_result()]), \
                mock.patch.object(settings, "load", return_value={"freesound_key": "abcdefgh12"}):
            r = self.client.get("/api/online/search?q=tavern&sources=tta,freesound")
        self.assertEqual(r.status_code, 200)
        d = r.get_json()
        self.assertEqual(d["results"]["freesound"][0]["title"], "Bar fight")
        self.assertIn("tta", d["errors"])
        self.assertIn("Tabletop Audio", d["errors"]["tta"])
        self.assertNotIn("tta", d["results"])

    def test_search_unexpected_crash_is_one_slot(self):
        with mock.patch.object(tta, "search", side_effect=KeyError("boom")), \
                mock.patch.object(archive, "search", return_value=[]):
            d = self.client.get("/api/online/search?q=tavern&sources=tta,archive").get_json()
        self.assertEqual(d["results"]["archive"], [])
        self.assertIn("can't reach Tabletop Audio right now", d["errors"]["tta"])
        self.assertNotIn("KeyError", d["errors"]["tta"])

    def test_search_timeout(self):
        release = threading.Event()
        self.addCleanup(release.set)

        def slow(*a, **k):
            release.wait(5)
            return []

        with mock.patch.object(server, "SOURCE_TIMEOUT", 0.5), \
                mock.patch.object(tta, "search", side_effect=slow), \
                mock.patch.object(archive, "search", return_value=[tta_result()]):
            t0 = time.monotonic()
            d = self.client.get("/api/online/search?q=rain&sources=tta,archive").get_json()
            took = time.monotonic() - t0
        self.assertLess(took, 2.0)
        self.assertIn("tta", d["errors"])
        self.assertEqual(len(d["results"]["archive"]), 1)

    def test_freesound_key_message_kept(self):
        with mock.patch.object(settings, "load", return_value={}):
            d = self.client.get("/api/online/search?q=x&sources=freesound").get_json()
        self.assertEqual(d["errors"]["freesound"], freesound.KEY_MISSING)

    def test_page_coerced(self):
        seen = []
        with mock.patch.object(archive, "search", side_effect=lambda q, f, p: seen.append(p) or []):
            for raw in ("abc", "-4", "9999999999999999999999", "1e400", "3"):
                self.client.get("/api/online/search?q=x%d&sources=archive&page=%s" % (len(seen), raw))
        self.assertEqual(seen, [1, 1, 50, 1, 3])

    def test_free_flag_passed_and_yt_filtered(self):
        yt = [make_result(source="YouTube", id="a" * 11, free=False),
              make_result(source="YouTube", id="b" * 11, free=True)]
        with mock.patch.object(ytdlp, "search", return_value=yt), \
                mock.patch.object(archive, "search", return_value=[]) as arch:
            d = self.client.get("/api/online/search?q=x&sources=youtube,archive&free=1").get_json()
        self.assertEqual([r["id"] for r in d["results"]["youtube"]], ["b" * 11])
        self.assertEqual(arch.call_args[0][1], True)

    def test_unknown_sources_ignored_and_empty_query(self):
        r = self.client.get("/api/online/search?q=&sources=tta")
        self.assertEqual(r.status_code, 400)
        r = self.client.get("/api/online/search?q=x&sources=evil")
        self.assertEqual(r.status_code, 400)

    def test_results_cached(self):
        with mock.patch.object(archive, "search", return_value=[]) as arch:
            self.client.get("/api/online/search?q=x&sources=archive")
            self.client.get("/api/online/search?q=x&sources=archive")
            self.client.get("/api/online/search?q=x&sources=archive&page=2")
        self.assertEqual(arch.call_count, 2)

    def test_errors_not_cached(self):
        with mock.patch.object(archive, "search", side_effect=SourceError("down")) as arch:
            self.client.get("/api/online/search?q=x&sources=archive")
            self.client.get("/api/online/search?q=x&sources=archive")
        self.assertEqual(arch.call_count, 2)


# ------------------------------------------------------------------ other read routes
class ReadRouteTests(Base):
    def test_tta_browse(self):
        fake = {"results": [], "total": 0, "tags": {}}
        with mock.patch.object(server.tta, "browse", return_value=fake) as b:
            r = self.client.get("/api/online/tta-browse?tags=Fantasy,Music&page=2&kind=light")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json(), fake)
        b.assert_called_once()
        self.assertEqual(b.call_args[0][1:], (["Fantasy", "Music"], 2, "light"))

    def test_tta_browse_site_down(self):
        with mock.patch.object(server.tta, "browse", side_effect=server.online_common.SourceError("down")):
            r = self.client.get("/api/online/tta-browse")
        self.assertEqual(r.status_code, 502)
        self.assertIn("error", r.get_json())

    def test_archive_files(self):
        with mock.patch.object(archive, "files", return_value=[tta_result()]) as f:
            r = self.client.get("/api/online/archive-files?id=some_item")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(r.get_json()), 1)
        f.assert_called_once_with("some_item", "")

    def test_archive_files_error(self):
        with mock.patch.object(archive, "files", side_effect=SourceError("nope")):
            r = self.client.get("/api/online/archive-files?id=some_item")
        self.assertEqual(r.status_code, 502)
        self.assertIn("error", r.get_json())

    def test_info(self):
        meta = {"license": "CC BY", "free": True, "duration": 61, "embeddable": True}
        with mock.patch.object(ytdlp, "info", return_value=meta):
            r = self.client.get("/api/online/info?source=youtube&id=" + "a" * 11)
        self.assertEqual(r.get_json(), meta)

    def test_info_rejects(self):
        self.assertEqual(self.client.get("/api/online/info?source=tta&id=1").status_code, 400)
        self.assertEqual(self.client.get("/api/online/info?source=youtube&id=../x").status_code, 400)

    def test_library_folders(self):
        d = self.client.get("/api/library-folders").get_json()
        self.assertEqual(d["settings"], ["Fantasy", "Horror"])
        self.assertIn("Ambience", d["types"])


class CrashRouteTests(Base):
    def setUp(self):
        super().setUp()
        p = mock.patch.object(server.app.logger, "exception")  # keep test output quiet
        self.log = p.start()
        self.addCleanup(p.stop)

    def assert_plain_500(self, r):
        self.assertEqual(r.status_code, 500)
        self.assertEqual(r.mimetype, "application/json")
        self.assertIn("error", r.get_json())
        self.assertNotIn("boom", r.get_data(as_text=True))
        self.assertTrue(self.log.called)

    def test_archive_files_crash(self):
        with mock.patch.object(archive, "files", side_effect=KeyError("boom")):
            self.assert_plain_500(self.client.get("/api/online/archive-files?id=x"))

    def test_info_crash(self):
        with mock.patch.object(ytdlp, "info", side_effect=KeyError("boom")):
            self.assert_plain_500(self.client.get("/api/online/info?source=youtube&id=" + "a" * 11))

    def test_settings_crash(self):
        with mock.patch.object(settings, "load", side_effect=KeyError("boom")):
            self.assert_plain_500(self.client.get("/api/online/settings"))
        with mock.patch.object(settings, "save", side_effect=OSError("boom")):
            self.assert_plain_500(self.client.put("/api/online/settings", json={"freesound_key": "k" * 10}))

    def test_update_crash(self):
        with mock.patch.object(ytdlp, "update", side_effect=KeyError("boom")):
            self.assert_plain_500(self.client.post("/api/online/update-ytdlp", json={}))


class SampleAudioTests(Base):
    def test_sample_audio_rejects_other_sources(self):
        for q in ("source=freesound&id=12", "source=archive&id=x", "source=youtube&id=bad", "id=1"):
            r = self.client.get("/api/online/sample-audio?" + q)
            self.assertEqual(r.status_code, 400, q)
            self.assertIn("error", r.get_json())

    def fake_stream(self, data):
        s = mock.Mock()
        s.stdout = io.BytesIO(data)
        return s

    def test_sample_audio_streams_and_closes(self):
        s = self.fake_stream(b"A" * 50000)
        with mock.patch.object(ytdlp, "sample_stream", return_value=s):
            r = self.client.get("/api/online/sample-audio?source=youtube&id=" + "a" * 11)
            self.assertEqual(r.mimetype, "audio/mpeg")
            self.assertEqual(len(r.get_data()), 50000)
            r.close()
        self.assertTrue(s.close.called)

    def test_sample_audio_closes_when_client_leaves(self):
        s = self.fake_stream(b"A" * 500000)
        with mock.patch.object(ytdlp, "sample_stream", return_value=s):
            r = self.client.get("/api/online/sample-audio?source=soundcloud&id=user/track",
                                buffered=False)
            next(iter(r.response))  # read one piece, then hang up
            r.close()
        self.assertTrue(s.close.called)

    def test_sample_audio_start_error(self):
        with mock.patch.object(ytdlp, "sample_stream", side_effect=SourceError("no")):
            r = self.client.get("/api/online/sample-audio?source=youtube&id=" + "a" * 11)
        self.assertEqual(r.status_code, 502)


class TtaSampleTests(Base):
    """Tabletop Audio samples go through the server (the site wants a Referer the browser can't send)."""
    CATALOG = [{"num": 12, "title": "X", "tags": [], "mp3": "https://sounds.tabletopaudio.com/12_X.mp3"},
               {"num": 13, "title": "Y", "tags": [], "mp3": "https://sounds.tabletopaudio.com/13_Y.mp3"}]

    def upstream(self, data, length=None):
        s = mock.Mock()
        s.length = len(data) if length is None else length
        s.chunks = lambda: iter([data[i:i + 1000] for i in range(0, len(data), 1000)])
        return s

    def get(self, q, **kw):
        return self.client.get("/api/online/sample-audio?source=tta&" + q, **kw)

    def test_streams_the_catalog_url(self):
        up = self.upstream(b"M" * 5000)
        with mock.patch.object(tta, "catalog", return_value=self.CATALOG) as cat, \
                mock.patch.object(common, "open_stream", return_value=up) as op:
            r = self.get("id=13&url=https://evil.example/x.mp3")
            self.assertEqual(r.status_code, 200)
            self.assertEqual(r.mimetype, "audio/mpeg")
            self.assertEqual(r.get_data(), b"M" * 5000)
            self.assertEqual(r.headers.get("Content-Length"), "5000")
            r.close()
        self.assertEqual(op.call_args[0][0], "https://sounds.tabletopaudio.com/13_Y.mp3")
        self.assertEqual(cat.call_args[0][0], os.path.join(self.data, "cache"))
        self.assertTrue(up.close.called)

    def test_unknown_id_refused(self):
        with mock.patch.object(tta, "catalog", return_value=self.CATALOG), \
                mock.patch.object(common, "open_stream") as op:
            r = self.get("id=99")
            self.assertEqual(r.status_code, 404)
            self.assertIn("error", r.get_json())
            for bad in ("abc", "12x", "", "1" * 20, "-1"):
                r = self.get("id=" + bad)
                self.assertEqual(r.status_code, 400, bad)
        op.assert_not_called()

    def test_catalog_url_off_the_list_refused(self):
        cat = [{"num": 5, "title": "Z", "tags": [], "mp3": "https://evil.example/5.mp3"}]
        with mock.patch.object(tta, "catalog", return_value=cat), \
                mock.patch.object(common, "open_stream") as op:
            r = self.get("id=5")
        self.assertEqual(r.status_code, 404)
        op.assert_not_called()

    def test_catalog_failure_is_plain_502(self):
        with mock.patch.object(tta, "catalog", side_effect=SourceError("down")):
            r = self.get("id=12")
        self.assertEqual(r.status_code, 502)
        self.assertIn("Tabletop Audio", r.get_json()["error"])

    def test_upstream_error_is_plain_502(self):
        with mock.patch.object(tta, "catalog", return_value=self.CATALOG), \
                mock.patch.object(common, "open_stream",
                                  side_effect=SourceError("the site answered with an error (403)")):
            r = self.get("id=12")
        self.assertEqual(r.status_code, 502)
        self.assertIn("403", r.get_json()["error"])

    def test_closes_upstream_when_client_leaves(self):
        up = self.upstream(b"M" * 500000)
        with mock.patch.object(tta, "catalog", return_value=self.CATALOG), \
                mock.patch.object(common, "open_stream", return_value=up):
            r = self.get("id=12", buffered=False)
            next(iter(r.response))
            r.close()
        self.assertTrue(up.close.called)

    def test_cut_short_upstream_just_ends(self):
        up = self.upstream(b"M" * 3000)

        def broken():
            yield b"M" * 1000
            raise SourceError("the site was too slow")
        up.chunks = broken
        with mock.patch.object(tta, "catalog", return_value=self.CATALOG), \
                mock.patch.object(common, "open_stream", return_value=up):
            r = self.get("id=12")
            self.assertEqual(r.get_data(), b"M" * 1000)
            r.close()
        self.assertTrue(up.close.called)

    def test_limits_passed(self):
        up = self.upstream(b"M")
        with mock.patch.object(tta, "catalog", return_value=self.CATALOG), \
                mock.patch.object(common, "open_stream", return_value=up) as op:
            self.get("id=12").close()
        kw = op.call_args[1]
        self.assertEqual(kw["max_bytes"], server.TTA_SAMPLE_MAX_BYTES)
        self.assertEqual(kw["timeout"], server.TTA_SAMPLE_SECONDS)


class SettingsRouteTests(Base):
    def test_settings_never_returns_key(self):
        key = "SECRETKEY1234"
        r = self.client.put("/api/online/settings", json={"freesound_key": key})
        self.assertEqual(r.status_code, 200)
        self.assertNotIn(key, r.get_data(as_text=True))
        self.assertTrue(r.get_json()["freesound_key_set"])
        r = self.client.get("/api/online/settings")
        self.assertNotIn(key, r.get_data(as_text=True))
        self.assertTrue(r.get_json()["freesound_key_set"])
        self.assertEqual(settings.load(self.data)["freesound_key"], key)
        mode = stat.S_IMODE(os.stat(os.path.join(self.data, "settings.json")).st_mode)
        self.assertEqual(mode, 0o600)

    def test_settings_remove_key(self):
        self.client.put("/api/online/settings", json={"freesound_key": "SECRETKEY1234"})
        r = self.client.put("/api/online/settings", json={"freesound_key": None})
        self.assertFalse(r.get_json()["freesound_key_set"])
        self.assertNotIn("freesound_key", settings.load(self.data))

    def test_settings_bad_body(self):
        r = self.client.put("/api/online/settings", json={"freesound_key": 5})
        self.assertEqual(r.status_code, 400)

    def test_update_ytdlp(self):
        with mock.patch.object(ytdlp, "update", return_value="2026.12.01"):
            r = self.client.post("/api/online/update-ytdlp", json={})
        self.assertEqual(r.get_json(), {"version": "2026.12.01"})
        self.assertEqual(self.client.get("/api/online/settings").get_json()["ytdlp_version"],
                         "2026.12.01")

    def test_update_ytdlp_error(self):
        with mock.patch.object(ytdlp, "update", side_effect=SourceError("pip failed")):
            r = self.client.post("/api/online/update-ytdlp", json={})
        self.assertEqual(r.status_code, 502)

    def test_update_ytdlp_needs_json(self):
        with mock.patch.object(ytdlp, "update", return_value="x") as up:
            for kw in ({}, {"data": "a=1", "content_type": "application/x-www-form-urlencoded"},
                       {"data": "{}", "content_type": "text/plain"}):
                r = self.client.post("/api/online/update-ytdlp", **kw)
                self.assertEqual(r.status_code, 415, kw)
                self.assertIn("error", r.get_json())
        up.assert_not_called()

    def test_ytdlp_search_gives_up_before_the_route(self):
        self.assertLess(ytdlp.SLOT_WAIT + ytdlp.SEARCH_TIMEOUT, server.SOURCE_TIMEOUT + 0.01)


class RootsTests(Base):
    def test_library_added_when_sound_roots_misses_it(self):
        other = os.path.join(self.tmp, "other")
        os.makedirs(other)
        with mock.patch.object(server, "ROOTS_ENV", "Sound folder=" + other):
            r = server.roots()
        self.assertEqual(r["Sound folder"], os.path.realpath(other))
        self.assertEqual(r[server.LIBRARY_LABEL], os.path.realpath(self.lib))

    def test_sound_roots_entry_wins(self):
        other = os.path.join(self.tmp, "other")
        os.makedirs(other)
        with mock.patch.object(server, "ROOTS_ENV", server.LIBRARY_LABEL + "=" + other):
            self.assertEqual(server.roots(), {server.LIBRARY_LABEL: os.path.realpath(other)})

    def test_missing_library_not_added(self):
        with mock.patch.object(server, "ROOTS_ENV", ""), \
                mock.patch.object(server, "LIBRARY", os.path.join(self.tmp, "nope")):
            self.assertEqual(server.roots(), {})


# ------------------------------------------------------------------ saving
class SaveTests(Base):
    def test_save_flow(self):
        with fake_dl(MP3) as get:
            st = self.save_ok(tta_result())
        self.assertEqual(st["state"], "done", st)
        self.assertFalse(st["existing"])
        self.assertEqual(st["percent"], 100)
        rel = "Fantasy/Ambience/X - Tabletop Audio.mp3"
        p = os.path.join(self.lib, rel)
        with open(p, "rb") as f:
            self.assertEqual(f.read(), MP3)
        self.assertEqual(stat.S_IMODE(os.stat(p).st_mode), 0o664)
        self.assertEqual(stat.S_IMODE(os.stat(os.path.dirname(p)).st_mode) & 0o7777, 0o2775)
        self.assertEqual(st["saved"], {"src": "dir:Sound library/" + rel,
                                       "name": "X - Tabletop Audio.mp3", "duration": 600.0,
                                       "path": rel})
        with open(os.path.join(self.lib, "Fantasy", "Ambience", "credits.txt")) as f:
            line = f.read()
        self.assertIn("X | Tabletop Audio | Tabletop Audio | CC BY-NC-ND 4.0 | "
                      "https://tabletopaudio.com/ | saved ", line)
        args, kw = get.call_args
        self.assertEqual(args[0], "https://sounds.tabletopaudio.com/x.mp3")
        self.assertTrue(kw["allowed_only"])
        self.assertEqual(kw["max_bytes"], 300 * 1024 * 1024)

    def test_save_into_subfolder(self):
        with fake_dl(MP3):
            st = self.save_ok(tta_result(), subfolder="Taverns")
        self.assertEqual(st["saved"]["path"], "Fantasy/Ambience/Taverns/X - Tabletop Audio.mp3")

    def test_save_twice(self):
        with fake_dl(MP3):
            self.save_ok(tta_result())
            st = self.save_ok(tta_result())
        self.assertEqual(st["state"], "done")
        self.assertTrue(st["existing"])
        self.assertEqual(st["saved"]["path"], "Fantasy/Ambience/X - Tabletop Audio.mp3")
        self.assertEqual(self.files_in("Fantasy", "Ambience"),
                         ["X - Tabletop Audio.mp3", "credits.txt"])
        with open(os.path.join(self.lib, "Fantasy", "Ambience", "credits.txt")) as f:
            self.assertEqual(len(f.read().splitlines()), 1)

    def test_same_title_different_sound_gets_2(self):
        with fake_dl(MP3):
            self.save_ok(tta_result())
        with fake_dl(MP3 + b"more"):
            st = self.save_ok(tta_result(id="13", sample_url="https://sounds.tabletopaudio.com/y.mp3"))
        self.assertFalse(st["existing"])
        self.assertEqual(st["saved"]["name"], "X - Tabletop Audio (2).mp3")
        with open(os.path.join(self.lib, "Fantasy", "Ambience", "X - Tabletop Audio.mp3"), "rb") as f:
            self.assertEqual(f.read(), MP3)

    def test_save_rejects_bad_target(self):
        for setting, kind, sub in (("../etc", "Ambience", ""), ("Nowhere", "Ambience", ""),
                                   ("_inbox", "Ambience", ""), ("Fantasy", "Junk", ""),
                                   ("Fantasy", "Ambience", ".."), ("Fantasy", "Ambience", "a/b"),
                                   ("Fantasy", "Ambience", "/etc"), ("Fantasy", "Ambience", ".hid"),
                                   ("Fantasy", "Ambience", "_x"), ("Fantasy", "Ambience", "a\\b"),
                                   ("", "Ambience", ""), ("Fantasy", "Ambience", "???"),
                                   ("Fantasy", "Ambience", ":_x"), ("Fantasy", "Ambience", "*.x"),
                                   ("Fantasy", "Ambience", ' ". '), ("Fantasy", "Ambience", ":..")):
            r = self.post_save(tta_result(), setting=setting, kind=kind, subfolder=sub)
            self.assertEqual(r.status_code, 400, (setting, kind, sub))
            self.assertIn("error", r.get_json())
        self.assertEqual(self.files_in("Fantasy"), [])

    def test_save_rejects_symlink_setting_outside(self):
        outside = tempfile.mkdtemp(dir=self.tmp)
        os.symlink(outside, os.path.join(self.lib, "Linked"))
        r = self.post_save(tta_result(), setting="Linked")
        self.assertEqual(r.status_code, 400)

    def test_save_rejects_bad_result(self):
        bad = [None, "x", tta_result(source="Evil"),
               tta_result(sample_url="https://evil.example.com/x.mp3"),
               tta_result(sample_url="http://sounds.tabletopaudio.com/x.mp3"),
               make_result(source="Internet Archive", id="item", item=True, sample_url=None),
               make_result(source="YouTube", id="../../x"),
               tta_result(ext="mp3;rm")]
        for res in bad:
            r = self.post_save(res)
            self.assertEqual(r.status_code, 400, res)

    def test_failed_save_leaves_nothing(self):
        with mock.patch.object(common, "http_download", side_effect=SourceError("could not reach the site")):
            st = self.save_ok(tta_result())
        self.assertEqual(st["state"], "error")
        self.assertIn("could not reach the site", st["message"].lower())
        self.assertIsNone(st["saved"])
        names = self.files_in("Fantasy", "Ambience")
        self.assertFalse([n for n in names if n.startswith(".part-")], names)
        self.assertNotIn("credits.txt", names)

    def test_unexpected_crash_is_plain(self):
        with mock.patch.object(common, "http_download", side_effect=ZeroDivisionError("x")):
            st = self.save_ok(tta_result())
        self.assertEqual(st["state"], "error")
        self.assertNotIn("Traceback", st["message"])
        self.assertNotIn("ZeroDivision", st["message"])
        self.assertTrue(st["message"])
        self.assertFalse([n for n in self.files_in("Fantasy", "Ambience") if n.startswith(".part-")])

    def test_refuses_long_known_duration_without_download(self):
        with mock.patch.object(common, "http_download") as get:
            st = self.save_ok(tta_result(duration=3 * 3600 + 1))
        self.assertEqual(st["state"], "error")
        self.assertIn("3 hours", st["message"])
        get.assert_not_called()

    def test_bad_duration_counts_as_unknown_then_measured(self):
        for dur in (float("nan"), float("inf"), -5, "long", True):
            with self.subTest(dur=dur), fake_dl(MP3), \
                    mock.patch.object(save, "probe", return_value=4 * 3600.0):
                st = self.save_ok(tta_result(duration=dur, title="T%s" % dur))
            self.assertEqual(st["state"], "error")
            self.assertIn("3 hours", st["message"])
        self.assertEqual([n for n in self.files_in("Fantasy", "Ambience") if n != "credits.txt"], [])

    def test_unreadable_file_refused(self):
        with fake_dl(b"<html>"), \
                mock.patch.object(save, "probe", return_value=None):
            st = self.save_ok(tta_result())
        self.assertEqual(st["state"], "error")
        self.assertEqual(self.files_in("Fantasy", "Ambience"), [])

    def test_too_big_refused(self):
        with mock.patch.object(save, "MAX_BYTES", 10), \
                fake_dl(MP3):
            st = self.save_ok(tta_result())
        self.assertEqual(st["state"], "error")
        self.assertIn("300 MB", st["message"])
        self.assertEqual(self.files_in("Fantasy", "Ambience"), [])

    def test_non_mp3_converted(self):
        calls = []

        def fake_convert(src, dst):
            calls.append((os.path.basename(src), os.path.basename(dst)))
            with open(dst, "wb") as f:
                f.write(MP3)

        res = make_result(source="Internet Archive", id="item/a.ogg", title="Wind", creator="c",
                          duration=30, license="CC BY", page_url="https://archive.org/details/item",
                          sample_url="https://ia800.us.archive.org/item/a.ogg", ext="ogg", free=True)
        with fake_dl(b"OggS"), \
                mock.patch.object(save, "to_mp3", side_effect=fake_convert):
            st = self.save_ok(res)
        self.assertEqual(st["state"], "done", st)
        self.assertEqual(st["saved"]["name"], "Wind - Internet Archive.mp3")
        self.assertTrue(calls[0][0].startswith(".part-") and calls[0][1].startswith(".part-"))
        self.assertEqual(self.files_in("Fantasy", "Ambience"),
                         ["Wind - Internet Archive.mp3", "credits.txt"])

    def test_convert_failure_cleans_up(self):
        def bad_convert(src, dst):
            with open(dst, "wb") as f:
                f.write(b"half")
            raise SourceError("ffmpeg could not read that file")

        res = fs_result(ext="wav", sample_url="https://cdn.freesound.org/x.wav")
        with fake_dl(b"RIFF"), \
                mock.patch.object(save, "to_mp3", side_effect=bad_convert):
            st = self.save_ok(res)
        self.assertEqual(st["state"], "error")
        self.assertEqual(self.files_in("Fantasy", "Ambience"), [])

    def test_youtube_save_uses_ytdlp(self):
        seen = {}

        def fake_download(data_dir, site, ident, dest, progress):
            seen.update(site=site, ident=ident, dest=dest, data=data_dir)
            self.assertTrue(os.path.isdir(os.path.dirname(dest)))
            progress(50.0)
            with open(dest, "wb") as f:
                f.write(MP3)

        res = make_result(source="YouTube", id="a" * 11, title="Tavern music", creator="chan",
                          duration=None, license="unknown", page_url="https://evil.example/")
        with mock.patch.object(ytdlp, "download", side_effect=fake_download), \
                mock.patch.object(common, "http_download") as get:
            st = self.save_ok(res, kind="Music")
        self.assertEqual(st["state"], "done", st)
        get.assert_not_called()
        self.assertEqual(seen["site"], "youtube")
        self.assertEqual(seen["data"], self.data)
        self.assertTrue(os.path.basename(seen["dest"]).startswith(".part-"))
        self.assertEqual(os.path.dirname(seen["dest"]), os.path.join(self.lib, "Fantasy", "Music"))
        with open(os.path.join(self.lib, "Fantasy", "Music", "credits.txt")) as f:
            self.assertIn("https://www.youtube.com/watch?v=" + "a" * 11, f.read())

    def test_youtube_failure_leaves_nothing(self):
        def fake_download(data_dir, site, ident, dest, progress):
            with open(dest, "wb") as f:
                f.write(b"partial")
            raise SourceError("That sound is longer than 3 hours, so it was not saved")

        res = make_result(source="SoundCloud", id="user/track", title="Song")
        with mock.patch.object(ytdlp, "download", side_effect=fake_download):
            st = self.save_ok(res)
        self.assertEqual(st["state"], "error")
        self.assertIn("3 hours", st["message"])
        self.assertEqual(self.files_in("Fantasy", "Ambience"), [])

    def test_download_writes_then_fails_leaves_nothing(self):
        def dl(url, dest, **kw):
            with open(dest, "wb") as f:
                f.write(b"half")
            raise SourceError("the download was cut short")

        with mock.patch.object(common, "http_download", side_effect=dl):
            st = self.save_ok(tta_result())
        self.assertEqual(st["state"], "error")
        self.assertEqual(self.files_in("Fantasy", "Ambience"), [])

    def test_two_jobs_run_one_at_a_time(self):
        entered = threading.Event()
        release = threading.Event()
        self.addCleanup(release.set)
        lock = threading.Lock()
        running = [0, 0]  # now, most at once

        def dl(url, dest, **kw):
            with lock:
                running[0] += 1
                running[1] = max(running[1], running[0])
            entered.set()
            release.wait(5)
            with open(dest, "wb") as f:
                f.write(url.encode())
            with lock:
                running[0] -= 1
            return 1

        with mock.patch.object(common, "http_download", side_effect=dl):
            a = self.post_save(tta_result(title="A")).get_json()["job"]
            self.assertTrue(entered.wait(5))
            b = self.post_save(tta_result(title="B", sample_url="https://sounds.tabletopaudio.com/b.mp3")
                               ).get_json()["job"]
            end = time.monotonic() + 5
            while True:
                st = self.client.get("/api/online/job/" + b).get_json()
                if st["state"] == "waiting" or time.monotonic() > end:
                    break
                time.sleep(0.02)
            self.assertEqual(st["state"], "waiting")
            self.assertEqual(st["message"], "Waiting for another save to finish…")
            self.assertEqual(self.client.get("/api/online/job/" + a).get_json()["state"], "running")
            release.set()
            self.assertEqual(self.wait_job(a)["state"], "done")
            self.assertEqual(self.wait_job(b)["state"], "done")
        self.assertEqual(running[1], 1)

    def test_double_click_gives_existing(self):
        with fake_dl(MP3):
            j1 = self.post_save(tta_result()).get_json()["job"]
            j2 = self.post_save(tta_result()).get_json()["job"]
            s1, s2 = self.wait_job(j1), self.wait_job(j2)
        self.assertEqual(sorted([s1["existing"], s2["existing"]]), [False, True])
        self.assertEqual(self.files_in("Fantasy", "Ambience"),
                         ["X - Tabletop Audio.mp3", "credits.txt"])

    def test_sweep_runs_off_the_request(self):
        threads = []
        done = threading.Event()

        def rec(root):
            threads.append(threading.current_thread().name)
            done.set()
            return 0

        with mock.patch.object(save, "sweep_once", side_effect=rec), fake_dl(MP3):
            st = self.save_ok(tta_result())
            self.assertTrue(done.wait(5))
        self.assertEqual(st["state"], "done")
        self.assertNotEqual(threads[0], threading.current_thread().name)

    def test_unknown_job(self):
        r = self.client.get("/api/online/job/nope")
        self.assertEqual(r.status_code, 404)


class SweepTests(unittest.TestCase):
    def test_sweep_only_old_part_and_ytdl(self):
        with tempfile.TemporaryDirectory() as root:
            d = os.path.join(root, "Fantasy", "Ambience")
            os.makedirs(os.path.join(d, ".ytdl-old"))
            os.makedirs(os.path.join(d, ".ytdl-new"))
            os.makedirs(os.path.join(d, ".other"))
            for n in (".part-old", ".part-new", "keep.mp3", ".partial", "x.part-old"):
                with open(os.path.join(d, n), "w") as f:
                    f.write("x")
            with open(os.path.join(d, ".ytdl-old", "audio.mp3"), "w") as f:
                f.write("x")
            old = time.time() - 2 * 3600
            for n in (".part-old", ".ytdl-old", "keep.mp3", ".partial", "x.part-old", ".other"):
                os.utime(os.path.join(d, n), (old, old))
            removed = save.sweep(root)
            self.assertEqual(sorted(os.listdir(d)),
                             [".other", ".part-new", ".partial", ".ytdl-new", "keep.mp3", "x.part-old"])
            self.assertEqual(removed, 2)


    def test_sweep_scratch_old_ytsample_only(self):
        with tempfile.TemporaryDirectory() as cache:
            for n in (".ytsample-old", ".ytsample-new", ".ytsampleX", "other", ".ytdl-old"):
                os.makedirs(os.path.join(cache, n))
            with open(os.path.join(cache, ".ytsample-file"), "w") as f:
                f.write("x")
            with open(os.path.join(cache, ".ytsample-old", "frag"), "w") as f:
                f.write("x")
            outside = tempfile.mkdtemp(dir=_BASE)
            with open(os.path.join(outside, "keep"), "w") as f:
                f.write("x")
            os.symlink(outside, os.path.join(cache, ".ytsample-link"))
            old = time.time() - 2 * 3600
            for n in (".ytsample-old", ".ytsampleX", "other", ".ytdl-old", ".ytsample-file", outside):
                os.utime(os.path.join(cache, n), (old, old))
            os.utime(os.path.join(cache, ".ytsample-link"), (old, old), follow_symlinks=False)
            self.assertEqual(ytdlp.sweep_scratch(cache), 1)
            self.assertEqual(sorted(os.listdir(cache)),
                             [".ytdl-old", ".ytsample-file", ".ytsample-link", ".ytsample-new",
                              ".ytsampleX", "other"])
            self.assertTrue(os.path.exists(os.path.join(outside, "keep")))
        self.assertEqual(ytdlp.sweep_scratch("/nonexistent/for/sure"), 0)

    def test_sweep_missing_root(self):
        self.assertEqual(save.sweep("/nonexistent/for/sure"), 0)


class JobStoreTests(unittest.TestCase):
    def test_get_returns_copy(self):
        js = save.JobStore()
        jid = js.new()
        st = js.get(jid)
        st["state"] = "done"
        self.assertEqual(js.get(jid)["state"], "running")
        self.assertIsNone(js.get("missing"))


if __name__ == "__main__":
    unittest.main()
