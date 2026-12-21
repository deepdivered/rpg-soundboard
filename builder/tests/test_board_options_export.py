"""boardspec and exporter: play mode, show effects, light show options and per-button fade.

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
        names = [f["zip"] for f in files]
        self.assertTrue(any(n.startswith("samples/01 ") and " nofade" in n for n in names))
        self.assertTrue(any(n.startswith("samples/02 ") and n.endswith(" fade.mp3") for n in names))
        self.assertFalse(any(n.startswith("samples/03 ") and "fade" in n for n in names))

    def test_label_words_fade_are_not_keywords(self):
        buttons = {"4": {"type": "effect", "label": "Fade nofade boom", "sounds": [sound("x.mp3")]}}
        _, files, _ = self.plan(buttons=buttons)
        name = [f["zip"] for f in files if f["zip"].startswith("samples/04")][0]
        self.assertEqual(name, "samples/04 boom.mp3")

    def test_label_words_containing_fade_are_kept(self):
        # the board only reads whole words, so "fadeout" is a plain word
        buttons = {"5": {"type": "effect", "label": "Fadeout boom", "sounds": [sound("x.mp3")]}}
        _, files, _ = self.plan(buttons=buttons)
        name = [f["zip"] for f in files if f["zip"].startswith("samples/05")][0]
        self.assertEqual(name, "samples/05 fadeout boom.mp3")


if __name__ == "__main__":
    unittest.main()
