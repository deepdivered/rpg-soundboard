"""Tabletop Audio SoundPad -> build: reading the page and script, the layout, the save job."""
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))
from online import soundpad as sp  # noqa: E402
from online import save  # noqa: E402

PAGE = """<title>The Tavern - SoundPad - Tabletop Audio</title>
<script src="bootstrap/js/sp_tavern_simple_min.js?d=1"></script>
<div id="bg_1"  class="  col-xs-3 bg gridBox mix backgrounds"  style="display:none">
<div class="scrawl white">Medium Crowd<img src="x.png"></div>
<div id="bg_1_gain" class="vol-slider" value=".2"></div>
<input type="checkbox" name="loop" id="r1" value="bg_1" onchange="loopCheck(this)" checked="checked">
</div>
<div id="bg_2"  class="  col-xs-3 bg gridBox mix characters"  style="display:none">
<div class="scrawl white">Innkeeper &amp; Co X4</div>
<div id="bg_2_gain" class="vol-slider" value=".6"></div>
<input type="checkbox" name="loop" id="r2" value="bg_2" onchange="loopCheck(this)">
</div>
<div id="bg_3"  class="  col-xs-3 bg gridBox mix music"  style="display:none">
<div class="scrawl white">Lute</div>
<div id="bg_3_gain" class="vol-slider" value=".4"></div>
<input type="checkbox" name="loop" id="r3" value="bg_3" checked="checked">
</div>
"""
SCRIPT = ('function init(){var e="https://sounds.tabletopaudio.com/tavern2/",a=['
          '{src:e+"walla.ogg",id:"bg_1",data:1},'
          '{src:e+"inn_x4.ogg",data:{audioSprite:[{id:"bg_2a",startTime:0,duration:2718},'
          '{id:"bg_2b",startTime:2774,duration:2494}]}},'
          '{src:e+"lute.ogg",id:"bg_3",data:1}]}')


def pad(n_bg, n_music, n_events):
    out = []
    for g, n, loop in (("backgrounds", n_bg, True), ("music", n_music, True), ("events", n_events, False)):
        for i in range(n):
            out.append({"id": "bg_%s%d" % (g[0], i), "label": "%s %d" % (g, i), "group": g,
                        "loop": loop, "gain": 0.5,
                        "sounds": [{"src": "dir:L/%s%d.mp3" % (g, i), "name": "x"}]})
    return out


class ParseTest(unittest.TestCase):
    def test_index(self):
        page = '<a href="tavern_sp.html"><a href="custom_sp.html"><a href="dungeon_sp.html"><a href="tavern_sp.html">'
        self.assertEqual(sp.parse_index(page), ["dungeon", "tavern"])

    def test_page(self):
        b = sp.parse_pad(PAGE)
        self.assertEqual([x["label"] for x in b], ["Medium Crowd", "Innkeeper & Co", "Lute"])
        self.assertEqual([x["group"] for x in b], ["backgrounds", "characters", "music"])
        self.assertEqual([x["loop"] for x in b], [True, False, True])
        self.assertEqual(b[1]["gain"], 0.6)
        self.assertEqual(sp.parse_title(PAGE, "tavern"), "The Tavern")
        self.assertEqual(sp.script_url(PAGE), "https://tabletopaudio.com/bootstrap/js/sp_tavern_simple_min.js")

    def test_script(self):
        s = sp.parse_sounds(SCRIPT)
        self.assertEqual(s["bg_1"], [{"url": "https://sounds.tabletopaudio.com/tavern2/walla.ogg",
                                      "start": None, "length": None}])
        self.assertEqual([(p["start"], p["length"]) for p in s["bg_2"]], [(0, 2.718), (2.774, 2.494)])

    def test_slugs(self):
        self.assertTrue(sp.valid_slug("darkforest"))
        for bad in ("custom", "../x", "", "a" * 50, None):
            self.assertFalse(sp.valid_slug(bad))
        self.assertEqual(sp.setting_of("tavern"), "Fantasy")
        self.assertEqual(sp.setting_of("unknown_pad"), "Any setting")


class LayoutTest(unittest.TestCase):
    def test_one_bank_uses_button_32(self):
        banks, _ = sp.layout("x", pad(10, 3, 15), None)  # 28 sounds
        self.assertEqual(len(banks), 1)
        b = banks[0]["buttons"]
        self.assertEqual(b["32"]["label"], "events 14")
        self.assertEqual([b[str(n)]["type"] for n in range(28, 32)], ["stop", "voldown", "volup", "duck"])
        self.assertFalse([x for x in b.values() if x["type"] in ("bank", "scene")])

    def test_two_banks_with_bank_button_and_scenes(self):
        banks, notes = sp.layout("x", pad(8, 2, 26), None)  # 36 sounds
        self.assertEqual(len(banks), 2)
        for bank in banks:
            self.assertEqual(bank["buttons"]["32"]["type"], "bank")
            self.assertEqual(bank["buttons"]["31"]["label"], "Hold to dip")
        second = banks[1]["buttons"]
        scenes = [second[str(n)] for n in range(10, 14)]
        self.assertTrue(all(s["type"] == "scene" for s in scenes))
        self.assertNotIn("14", second)  # at most 4 scenes
        modes = [p["mode"] for p in scenes[0]["scene"]]
        self.assertEqual(modes, ["loop", "loop"] + ["random"] * 6)
        events = [p["src"] for p in scenes[0]["scene"][2:]] + [p["src"] for p in scenes[1]["scene"][2:]]
        self.assertEqual(len(set(events)), 12)  # each scene gets different events
        self.assertEqual(scenes[0]["label"], "backgrounds 0 + music 0")
        self.assertIn("4 scenes on spare buttons.", notes)

    def test_scene_events_grouped_by_length(self):
        p = pad(1, 1, 30)
        for i, b in enumerate(b for b in p if b["group"] == "events"):
            b["sounds"][0]["duration"] = 2 if i % 2 else 12
        banks, _ = sp.layout("x", p, None)
        scene = next(x for bank in banks for x in bank["buttons"].values() if x["type"] == "scene")
        waits = {(e["min"], e["max"]) for e in scene["scene"][2:]}
        self.assertEqual(waits, {sp.SHORT_WAIT, sp.LONG_WAIT})

    def test_order_and_modes(self):
        banks, _ = sp.layout("x", pad(2, 1, 2), None)
        b = banks[0]["buttons"]
        self.assertEqual([b[str(n)]["label"] for n in range(1, 6)],
                         ["backgrounds 0", "backgrounds 1", "music 0", "events 0", "events 1"])
        self.assertEqual(b["1"]["mode"], "loop")
        self.assertEqual(b["3"]["type"], "music")
        self.assertEqual(b["4"]["mode"], "instant")

    def test_takes_become_random_variants(self):
        p = pad(0, 0, 1)
        p[0]["sounds"] = p[0]["sounds"] * 4
        b = sp.layout("x", p, None)[0][0]["buttons"]["1"]
        self.assertEqual(b["order"], "random")
        self.assertEqual(len(b["sounds"]), 4)

    def test_no_backgrounds_no_scenes(self):
        banks, _ = sp.layout("x", pad(0, 0, 32), None)
        self.assertFalse([x for bank in banks for x in bank["buttons"].values() if x["type"] == "scene"])


class RunTest(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.jobs = save.JobStore()

    def tearDown(self):
        shutil.rmtree(self.root, True)

    def fake_get(self, url, *a, **k):
        return (PAGE if url.endswith("_sp.html") else SCRIPT).encode()

    def test_saves_sounds_and_makes_build(self):
        made = {}

        def make_build(name, banks, notes):
            made.update(name=name, banks=banks)
            return {"id": "b_1", "name": name}

        cuts = []

        def fake_cut(src, dst, start=None, length=None):
            cuts.append((start, length))
            open(dst, "wb").write(b"mp3")

        jid = self.jobs.new()
        with mock.patch.object(sp.common, "http_get", side_effect=self.fake_get), \
                mock.patch.object(sp.common, "http_download", side_effect=lambda u, d, *a, **k: open(d, "wb").write(b"ogg")) as dl, \
                mock.patch.object(sp, "cut_mp3", side_effect=fake_cut), \
                mock.patch.object(sp.save_mod, "probe", return_value=2.0):
            sp.run(self.jobs, jid, "tavern", self.root, "Sound library", make_build)
        job = self.jobs.get(jid)
        self.assertEqual(job["state"], "done", job["message"])
        self.assertEqual(made["name"], "SoundPad - The Tavern")
        folder = os.path.join(self.root, "Fantasy", "Scene packs", "Tabletop Audio - The Tavern")
        self.assertEqual(sorted(os.listdir(folder)), ["Innkeeper & Co 1.mp3", "Innkeeper & Co 2.mp3",
                                                      "Lute.mp3", "Medium Crowd.mp3", "credits.txt"])
        self.assertEqual(dl.call_count, 3)  # the takes file is downloaded once
        self.assertIn((2.774, 2.494), cuts)
        inn = made["banks"][0]["buttons"]["3"]
        self.assertEqual(inn["sounds"][0]["src"],
                         "dir:Sound library/Fantasy/Scene packs/Tabletop Audio - The Tavern/Innkeeper & Co 1.mp3")
        credits = open(os.path.join(folder, "credits.txt")).read()
        self.assertIn("CC BY-NC-ND 4.0", credits)
        # a second run keeps the files already there
        jid = self.jobs.new()
        with mock.patch.object(sp.common, "http_get", side_effect=self.fake_get), \
                mock.patch.object(sp.common, "http_download") as dl2, \
                mock.patch.object(sp, "cut_mp3") as cut2, \
                mock.patch.object(sp.save_mod, "probe", return_value=2.0):
            sp.run(self.jobs, jid, "tavern", self.root, "Sound library", make_build)
        self.assertEqual(self.jobs.get(jid)["state"], "done")
        dl2.assert_not_called()
        cut2.assert_not_called()

    def test_site_down(self):
        jid = self.jobs.new()
        with mock.patch.object(sp.common, "http_get", side_effect=sp.common.SourceError("site is down")):
            sp.run(self.jobs, jid, "tavern", self.root, "Sound library", None)
        self.assertEqual(self.jobs.get(jid), dict(self.jobs.get(jid), state="error", message="site is down"))


if __name__ == "__main__":
    unittest.main()
