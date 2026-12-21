import os
import stat
import sys
import tempfile
import unittest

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


if __name__ == "__main__":
    unittest.main()
