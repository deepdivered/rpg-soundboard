"""POST /api/import: a board's files (picked drive folder or a zip) become a new build."""
import io
import os
import shutil
import sys
import tempfile
import unittest
import zipfile
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "app"))
_BASE = tempfile.mkdtemp(prefix="sbimp-")
os.environ.setdefault("DATA_DIR", os.path.join(_BASE, "data"))
os.environ.setdefault("BOARD_DIR", os.path.join(_BASE, "board"))
os.environ.setdefault("LIBRARY_DIR", os.path.join(_BASE, "library"))

import server  # noqa: E402

MP3 = b"\xff\xf3\x90\xc0" + b"\x00" * 400
TXT = b"cannon_hit.mp3, RED\npass\nbgm_ship-loop.mp3, PURPLE\n"


def tearDownModule():
    shutil.rmtree(_BASE, True)


class ImportRouteTest(unittest.TestCase):
    def setUp(self):
        self.data = tempfile.mkdtemp(prefix="d-", dir=_BASE)
        for d in ("builds", "library", "cache"):
            os.makedirs(os.path.join(self.data, d))
        for p in (mock.patch.object(server, "DATA", self.data),
                  mock.patch.object(server, "probe_duration", return_value=2.0),
                  mock.patch.object(server, "color_names",
                                    return_value={"RED": 0xFF0000, "PURPLE": 0xA000FF})):
            p.start()
            self.addCleanup(p.stop)
        self.client = server.app.test_client()

    def post(self, files, name="My board"):
        data = {"name": name, "files": [(io.BytesIO(body), path) for path, body in files]}
        return self.client.post("/api/import", data=data, content_type="multipart/form-data")

    def check_build(self, r):
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        out = r.get_json()
        b = out["build"]
        self.assertEqual(out["source"], "soundboard.txt")
        self.assertEqual(b["name"], "My board")
        one = b["banks"][0]["buttons"]["1"]
        self.assertEqual((one["type"], one["color"], one["play"]), ("effect", "RED", "once"))
        self.assertEqual(one["sounds"][0]["name"], "cannon_hit.mp3")
        self.assertTrue(one["sounds"][0]["src"].startswith("lib:"))
        three = b["banks"][0]["buttons"]["3"]
        self.assertEqual((three["type"], three["play"], three["loop"]), ("music", "loop", True))
        self.assertEqual(b["welcome"]["name"], "welcome.wav")
        self.assertEqual(b["options"]["play_mode"], "layer")  # the new options
        lid = one["sounds"][0]["src"][4:]
        self.assertTrue(os.path.exists(os.path.join(self.data, "library", lid + ".mp3")))
        self.assertTrue(os.path.exists(os.path.join(self.data, "builds", b["id"] + ".json")))
        self.assertFalse([n for n in os.listdir(os.path.join(self.data, "cache")) if n.startswith("import")])
        return out

    def test_picked_drive_folder(self):
        self.check_build(self.post([
            ("CIRCUITPY/soundboard.txt", TXT), ("CIRCUITPY/samples/cannon_hit.mp3", MP3),
            ("CIRCUITPY/samples/bgm_ship-loop.mp3", MP3), ("CIRCUITPY/welcome.wav", MP3),
            ("CIRCUITPY/code.py", b"print(1)")]))

    def test_zip(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("soundboard.txt", TXT)
            z.writestr("samples/cannon_hit.mp3", MP3)
            z.writestr("samples/bgm_ship-loop.mp3", MP3)
            z.writestr("welcome.wav", MP3)
            z.writestr("../evil.mp3", MP3)
        self.check_build(self.post([("board.zip", buf.getvalue())]))

    def test_same_sound_twice_is_one_copy(self):
        txt = b"a.mp3, RED\na.mp3, RED\n"
        out = self.post([("soundboard.txt", txt), ("samples/a.mp3", MP3)]).get_json()
        btns = out["build"]["banks"][0]["buttons"]
        self.assertEqual(btns["1"]["sounds"][0]["src"], btns["2"]["sounds"][0]["src"])

    def test_nothing_usable(self):
        r = self.post([("notes.doc", b"x")])
        self.assertEqual(r.status_code, 400)
        self.assertIn("error", r.get_json())


if __name__ == "__main__":
    unittest.main()
