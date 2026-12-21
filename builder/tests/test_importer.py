"""importer: turn a board's files (soundboard.json, numbered file names or soundboard.txt) into a build."""
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "app"))

import importer  # noqa: E402

COLORS = {"RED": 0xFF0000, "AQUA": 0x00FFFF, "PURPLE": 0xA000FF, "ORANGE": 0xFF8000,
          "GREEN": 0x00FF00, "WHITE": 0xFFFFFF}


def plan(names, text=None):
    """names: board paths; text: {path: contents} for text files."""
    text = text or {}
    return importer.read_board(set(names) | set(text), lambda p: text[p], COLORS)


def btn(result, n, bank=0):
    return result["banks"][bank]["buttons"].get(str(n))


class TxtTest(unittest.TestCase):
    TXT = ("cannon_hit.mp3, RED\nsea_monster_1.mp3, AQUA\npass\npass\npass\npass\npass\npass\n\n"
           "bgm_ship storm-loop.mp3, PURPLE\nbgm_mission__fail.wav, PURPLE\nmissing.mp3, RED\n")

    def test_soundboard_txt(self):
        r = plan(["samples/cannon_hit.mp3", "samples/sea_monster_1.mp3",
                  "samples/bgm_ship storm-loop.mp3", "samples/bgm_mission__fail.wav"],
                 {"soundboard.txt": self.TXT})
        self.assertEqual(r["source"], "soundboard.txt")
        b1 = btn(r, 1)
        self.assertEqual((b1["type"], b1["color"], b1["sounds"], b1["label"]),
                         ("effect", "RED", ["samples/cannon_hit.mp3"], "cannon hit"))
        self.assertEqual(btn(r, 2)["color"], "AQUA")
        self.assertIsNone(btn(r, 3))
        b9 = btn(r, 9)  # 8 per row: button 9 starts row 2
        self.assertEqual((b9["type"], b9["play"], b9["label"]), ("music", "loop", "ship storm"))
        b10 = btn(r, 10)
        self.assertEqual((b10["type"], b10["play"]), ("music", "once"))
        self.assertIsNone(btn(r, 11))
        self.assertTrue(any("missing.mp3" in n for n in r["notes"]))


class FileNameTest(unittest.TestCase):
    def test_numbered_names_and_words(self):
        r = plan(["samples/05 RED dragon roar vol80.mp3",
                  "samples/06 growl hold.mp3",
                  "samples/07 hit 1.mp3", "samples/07 hit 2.mp3",
                  "samples/09 bgm_tavern loop nofade.mp3",
                  "samples/10 bgm_road 1.mp3", "samples/10 bgm_road 2.mp3",
                  "samples/11 bgm_x once restart inorder.mp3", "samples/11 bgm_x b.mp3",
                  "samples/12 drums loop.mp3",
                  "samples/13 bell fadein nofadeout.mp3",
                  "samples/notes.mp3", "samples/rain.mp3", "samples/thunder.mp3"],
                 {"samples/32 stop.txt": "", "samples/30 volup.txt": "", "samples/27 duck.txt": "",
                  "samples/31 scene storm.txt": "rain.mp3, 40, loop\nthunder.mp3, 90, random 10-30\n"})
        self.assertEqual(r["source"], "file names")
        b5 = btn(r, 5)
        self.assertEqual((b5["type"], b5["color"], b5["volume"], b5["label"]), ("effect", "RED", 80, "dragon roar"))
        self.assertTrue(btn(r, 6)["hold"])
        b7 = btn(r, 7)
        self.assertEqual((len(b7["sounds"]), b7["play"], b7["order"]), (2, "once", "random"))
        b9 = btn(r, 9)
        self.assertEqual((b9["type"], b9["play"], b9["fade"]), ("music", "loop", False))
        self.assertEqual(btn(r, 10)["play"], "playlist")  # several music files, no loop
        b11 = btn(r, 11)
        self.assertEqual((b11["play"], b11["restart"], b11["order"]), ("once", True, "sequence"))
        self.assertEqual(btn(r, 12)["play"], "loop")
        b13 = btn(r, 13)
        self.assertEqual((b13["fade_in"], b13["fade_out"], b13["label"]), (True, False, "bell"))
        self.assertEqual(btn(r, 32)["type"], "stop")
        self.assertEqual(btn(r, 30)["type"], "volup")
        self.assertEqual(btn(r, 27)["type"], "duck")
        sc = btn(r, 31)
        self.assertEqual((sc["type"], sc["label"]), ("scene", "storm"))
        self.assertEqual(sc["scene"], [{"path": "samples/rain.mp3", "volume": 40, "mode": "loop"},
                                       {"path": "samples/thunder.mp3", "volume": 90, "mode": "random",
                                        "min": 10, "max": 30}])

    def test_banks_share_root_files(self):
        r = plan(["samples/01 boom.mp3", "samples/bank1/02 a.mp3", "samples/bank2/01 b.mp3"],
                 {"samples/32 stop.txt": "", "samples/bank1/28 bank.txt": ""})
        self.assertEqual(len(r["banks"]), 2)
        self.assertEqual(btn(r, 1, 0)["sounds"], ["samples/01 boom.mp3"])
        self.assertEqual(btn(r, 2, 0)["sounds"], ["samples/bank1/02 a.mp3"])
        self.assertEqual(btn(r, 1, 1)["sounds"], ["samples/bank2/01 b.mp3"])  # bank overrides
        self.assertEqual(btn(r, 32, 1)["type"], "stop")
        self.assertEqual(btn(r, 28, 0)["type"], "bank")


class JsonTest(unittest.TestCase):
    def test_soundboard_json(self):
        setup = {"format": 1, "options": {"fades": False, "play_mode": "classic", "bogus": 1},
                 "settings": {"music_level": 0.3}, "colors": {"effect": "RED"},
                 "banks": [{"buttons": [
                     {"button": 1, "type": "effect", "files": ["boom.mp3"], "color": "#112233",
                      "volume": 70, "label": "Boom", "play": "loop", "order": "random", "restart": False},
                     {"button": 2, "type": "music", "files": ["a.mp3", "b.mp3"], "loop": False},
                     {"button": 3, "type": "scene", "label": "Rain",
                      "sounds": [{"file": "rain.mp3", "volume": 50, "mode": "random", "min": 5, "max": 9}]},
                     {"button": 32, "type": "stop"}]}]}
        r = plan(["samples/boom.mp3", "samples/a.mp3", "samples/b.mp3", "samples/rain.mp3"],
                 {"soundboard.json": json.dumps(setup), "soundboard.txt": "x.mp3, RED\n"})
        self.assertEqual(r["source"], "soundboard.json")
        b1 = btn(r, 1)
        self.assertEqual((b1["color"], b1["volume"], b1["label"], b1["play"], b1["restart"]),
                         ("#112233", 70, "Boom", "loop", False))
        self.assertEqual(btn(r, 2)["play"], "playlist")
        self.assertEqual(btn(r, 3)["scene"][0], {"path": "samples/rain.mp3", "volume": 50, "mode": "random",
                                                 "min": 5, "max": 9})
        self.assertEqual(r["options"], {"fades": False, "play_mode": "classic"})
        self.assertEqual(r["settings"], {"music_level": 0.3})
        self.assertEqual(r["colors"], {"effect": "RED"})

    def test_broken_json_falls_back(self):
        r = plan(["samples/01 a.mp3"], {"soundboard.json": "{nope"})
        self.assertEqual(r["source"], "file names")
        self.assertTrue(any("soundboard.json" in n for n in r["notes"]))


class OtherTest(unittest.TestCase):
    def test_welcome_and_top_folder(self):
        names = ["CIRCUITPY/samples/01 a.mp3", "CIRCUITPY/welcome.wav", "CIRCUITPY/code.py"]
        self.assertEqual(importer.strip_top(names), {"CIRCUITPY/samples/01 a.mp3": "samples/01 a.mp3",
                                                     "CIRCUITPY/welcome.wav": "welcome.wav",
                                                     "CIRCUITPY/code.py": "code.py"})
        r = plan(["samples/01 a.mp3", "welcome.wav"])
        self.assertEqual(r["welcome"], "welcome.wav")

    def test_nothing_found(self):
        r = plan(["code.py"])
        self.assertEqual(r["banks"], [{"buttons": {}}])
        self.assertTrue(r["notes"])


if __name__ == "__main__":
    unittest.main()
