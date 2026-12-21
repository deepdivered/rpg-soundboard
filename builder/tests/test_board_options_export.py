"""boardspec and exporter: play mode, show effects, light show options, per-button settings and file names.

Also checks that every soundboard.json key the builder writes is one code.py reads.
"""
import os
import re
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "app"))
CODE = os.path.join(os.path.dirname(os.path.dirname(HERE)), "soundboard", "NeoTrellis M4", "code.py")

import boardspec  # noqa: E402
import exporter  # noqa: E402

COLORS = {"RED": 0xff0000, "GREEN": 0x00ff00, "BLUE": 0x0000ff}


def sound(name):
    return {"src": "lib/" + name, "name": name}


class BoardspecTest(unittest.TestCase):
    def test_defaults(self):
        b = boardspec.default_build("x")
        self.assertEqual(b["options"]["play_mode"], "layer")
        self.assertEqual(b["options"]["show_effects"],
                         ["swirl", "rainbow", "sparkle", "wipe", "breathe"])
        self.assertIs(b["options"]["welcome_show"], True)
        self.assertIs(b["options"]["idle_show"], True)
        self.assertIs(b["options"]["fades"], True)

    def test_spec_lists_choices_and_effects(self):
        sp = boardspec.spec(COLORS)
        mode = [c for c in sp["choices"] if c["key"] == "play_mode"][0]
        self.assertEqual([v["key"] for v in mode["values"]], ["layer", "classic"])
        self.assertEqual(mode["default"], "layer")
        self.assertEqual(len(sp["show_effects"]), 5)
        keys = [o["key"] for o in sp["options"]]
        self.assertIn("welcome_show", keys)
        self.assertIn("idle_show", keys)

    def test_in_step_with_code_py(self):
        with open(CODE) as f:
            code = f.read()
        for k, *_ in boardspec.OPTIONS:
            self.assertIn('"%s":' % k, code, k)
        for k, *_ in boardspec.CHOICES:
            self.assertIn('"%s"' % k, code, k)
        names = re.search(r"SHOW_NAMES = \(([^)]*)\)", code).group(1)
        self.assertEqual(re.findall(r'"(\w+)"', names), [k for k, _ in boardspec.SHOW_EFFECTS])
        for value in boardspec.PLAY_MODES:
            self.assertIn('"%s"' % value, code)


class ExporterTest(unittest.TestCase):
    def plan(self, options=None, buttons=None):
        build = boardspec.default_build("t")
        build["options"].update(options or {})
        build["banks"] = [{"buttons": buttons or {}}]
        return exporter.build_plan(build, COLORS)

    def test_writes_new_options(self):
        setup, _, _ = self.plan()
        o = setup["options"]
        self.assertEqual(o["play_mode"], "layer")
        self.assertEqual(o["show_effects"], ["swirl", "rainbow", "sparkle", "wipe", "breathe"])
        self.assertIs(o["welcome_show"], True)
        self.assertIs(o["idle_show"], True)

    def test_classic_and_chosen_effects(self):
        setup, _, _ = self.plan({"play_mode": "classic", "show_effects": ["wipe", "bogus", "swirl"],
                                 "idle_show": False})
        o = setup["options"]
        self.assertEqual(o["play_mode"], "classic")
        self.assertEqual(o["show_effects"], ["swirl", "wipe"])
        self.assertIs(o["idle_show"], False)

    def test_bad_or_missing_values_fall_back(self):
        build = boardspec.default_build("old")
        for k in ("play_mode", "show_effects", "welcome_show", "idle_show"):
            del build["options"][k]  # a build saved before these existed
        setup, _, _ = exporter.build_plan(build, COLORS)
        self.assertEqual(setup["options"]["play_mode"], "layer")
        self.assertEqual(len(setup["options"]["show_effects"]), 5)
        setup, _, _ = self.plan({"play_mode": "loud"})
        self.assertEqual(setup["options"]["play_mode"], "layer")

    def test_button_fade_only_when_set(self):
        buttons = {
            "1": {"type": "music", "sounds": [sound("a.mp3")], "loop": True, "fade": False},
            "2": {"type": "effect", "sounds": [sound("b.mp3")], "fade": True},
            "3": {"type": "effect", "sounds": [sound("c.mp3")]},
        }
        setup, files, _ = self.plan(buttons=buttons)
        items = {i["button"]: i for i in setup["banks"][0]["buttons"]}
        self.assertIs(items[1]["fade"], False)
        self.assertIs(items[2]["fade"], True)
        self.assertNotIn("fade", items[3])

    def test_mode_and_hold_loop_written(self):
        buttons = {"1": {"type": "music", "sounds": [sound("a.mp3"), sound("b.mp3")], "mode": "playlist",
                         "play": "playlist", "restart": False, "hold": False, "hold_loop": True},
                   "2": {"type": "effect", "sounds": [sound("c.mp3")]}}
        setup, files, _ = self.plan(buttons=buttons)
        items = {i["button"]: i for i in setup["banks"][0]["buttons"]}
        self.assertEqual((items[1]["mode"], items[1]["hold_loop"]), ("playlist", True))
        self.assertNotIn("mode", items[2])
        self.assertNotIn("hold_loop", items[2])

    def test_hold_same_written_only_when_on(self):
        two = [sound("a.mp3"), sound("b.mp3")]
        buttons = {"1": {"type": "effect", "sounds": two, "mode": "hold", "hold": True, "hold_same": True},
                   "2": {"type": "effect", "sounds": [sound("c.mp3"), sound("d.mp3")], "mode": "hold", "hold": True}}
        setup, files, _ = self.plan(buttons=buttons)
        items = {i["button"]: i for i in setup["banks"][0]["buttons"]}
        self.assertIs(items[1]["hold_same"], True)
        self.assertNotIn("hold_same", items[2])

    def test_fade_in_and_out_only_when_set(self):
        buttons = {
            "1": {"type": "music", "sounds": [sound("a.mp3")], "fade_in": False, "fade_out": True},
            "2": {"type": "effect", "sounds": [sound("b.mp3")], "fade_in": True},
            "3": {"type": "effect", "sounds": [sound("c.mp3")]},
        }
        setup, files, _ = self.plan(buttons=buttons)
        items = {i["button"]: i for i in setup["banks"][0]["buttons"]}
        self.assertEqual((items[1]["fade_in"], items[1]["fade_out"]), (False, True))
        self.assertEqual(items[2]["fade_in"], True)
        self.assertNotIn("fade_out", items[2])
        self.assertNotIn("fade_in", items[3])

    def test_button_play_order_restart_only_when_set(self):
        two = [sound("a.mp3"), sound("b.mp3")]
        buttons = {
            "1": {"type": "music", "sounds": two, "play": "playlist", "order": "sequence", "restart": True},
            "2": {"type": "effect", "sounds": [sound("c.mp3")], "play": "loop", "restart": False},
            "3": {"type": "music", "sounds": [sound("f.mp3"), sound("g.mp3")], "play": "once", "order": "random"},
            "4": {"type": "effect", "sounds": [sound("d.mp3")]},
            "5": {"type": "music", "sounds": [sound("e.mp3")], "play": "loop"},
        }
        setup, files, _ = self.plan(buttons=buttons)
        items = {i["button"]: i for i in setup["banks"][0]["buttons"]}
        self.assertEqual((items[1]["play"], items[1]["order"], items[1]["restart"]), ("playlist", "sequence", True))
        self.assertIs(items[1]["loop"], False)
        self.assertEqual((items[2]["play"], items[2]["restart"]), ("loop", False))
        self.assertEqual((items[3]["play"], items[3]["order"]), ("once", "random"))
        self.assertIs(items[5]["loop"], True)
        for k in ("play", "order", "restart"):
            self.assertNotIn(k, items[4])

    def test_files_named_by_their_sound_only(self):
        buttons = {
            "1": {"type": "music", "label": "Tavern", "color": "RED", "volume": 80, "loop": True,
                  "fade": False, "sounds": [sound("Busy Tavern - Tabletop Audio.wav")]},
            "2": {"type": "effect", "sounds": [sound("roar 1.mp3"), sound("roar 2.mp3")], "order": "sequence"},
            "3": {"type": "effect", "sounds": [sound("roar 1.mp3")]},  # same sound: one copy
            "4": {"type": "effect", "sounds": [{"src": "other/roar 1.mp3", "name": "roar 1.mp3"}]},
            "5": {"type": "effect", "sounds": [sound("bad:name?*.mp3")]},
            "32": {"type": "stop"},
        }
        setup, files, notes = self.plan(buttons=buttons)
        names = sorted(f["zip"] for f in files)
        self.assertEqual(names, ["samples/Busy Tavern - Tabletop Audio.mp3", "samples/bad name.mp3",
                                 "samples/roar 1 2.mp3", "samples/roar 1.mp3", "samples/roar 2.mp3"])
        items = {i["button"]: i for i in setup["banks"][0]["buttons"]}
        self.assertEqual(items[1]["files"], ["Busy Tavern - Tabletop Audio.mp3"])
        self.assertEqual(items[3]["files"], ["roar 1.mp3"])
        self.assertEqual(items[4]["files"], ["roar 1 2.mp3"])
        self.assertEqual(items[32]["type"], "stop")  # control buttons live in soundboard.json only
        self.assertFalse([n for n in notes if "reuses" in n])

    def test_banks_get_their_own_folders_and_scenes_no_text_file(self):
        build = boardspec.default_build("b")
        scene = {"type": "scene", "label": "Storm",
                 "scene": [{"src": "lib/rain.mp3", "name": "rain.mp3", "mode": "loop", "volume": 70}]}
        build["banks"] = [{"buttons": {"1": scene}}, {"buttons": {"1": {"type": "effect", "sounds": [sound("hit.mp3")]}}}]
        setup, files, _ = exporter.build_plan(build, COLORS)
        self.assertEqual(sorted(f["zip"] for f in files), ["samples/bank1/rain.mp3", "samples/bank2/hit.mp3"])
        self.assertEqual(setup["banks"][0]["buttons"][0]["sounds"][0]["file"], "bank1/rain.mp3")


if __name__ == "__main__":
    unittest.main()


class OneCopyPerSoundTest(unittest.TestCase):
    def test_sound_in_two_banks_is_exported_once(self):
        snd = {"src": "lib:aaa", "name": "Action.mp3", "duration": 60}
        b = boardspec.default_build("x")
        b["banks"] = [{"buttons": {"1": {"type": "music", "sounds": [snd]}}},
                      {"buttons": {"1": {"type": "scene", "label": "S",
                                         "scene": [dict(snd, mode="loop", volume=50)]}}}]
        setup, files, _ = exporter.build_plan(b, {})
        mp3s = [f["zip"] for f in files if "src" in f]
        self.assertEqual(mp3s, ["samples/bank1/Action.mp3"])
        self.assertEqual(setup["banks"][1]["buttons"][0]["sounds"][0]["file"], "bank1/Action.mp3")
