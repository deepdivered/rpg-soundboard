"""Board play mode, per-button fades and light shows, run through board_sim.py.

Each test makes a small CIRCUITPY folder (code.py, color_names.py, samples, and
soundboard.json or numbered file names), runs the board program on the fake
board for a few simulated seconds, and checks what played and when.
Fake sounds last 1 second unless they loop.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
BOARD = os.path.join(REPO, "soundboard", "NeoTrellis M4")
SIM = os.path.join(HERE, "board_sim.py")

# One MPEG-2 layer III frame header: 22050 Hz, mono. Enough for the fake decoder.
MP3 = b"\xff\xf3\x90\xc0" + b"\x00" * 400


def music(n, name, loop=True, **extra):
    item = {"button": n, "type": "music", "files": [name], "loop": loop}
    item.update(extra)
    return item


def effect(n, name, **extra):
    item = {"button": n, "type": "effect", "files": [name], "hold": False}
    item.update(extra)
    return item


class BoardCase(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="board_")
        for name in ("code.py", "color_names.py"):
            shutil.copy(os.path.join(BOARD, name), self.root)
        os.mkdir(os.path.join(self.root, "samples"))

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def sample(self, name, where="samples"):
        with open(os.path.join(self.root, where, name), "wb") as f:
            f.write(MP3)

    def text(self, name, body=""):
        with open(os.path.join(self.root, "samples", name), "w") as f:
            f.write(body)

    def setup_json(self, buttons, options=None, settings=None):
        for item in buttons:
            for name in item.get("files", []):
                self.sample(name)
        setup = {"format": 1, "options": dict(options or {}),
                 "settings": dict(settings or {}), "banks": [{"buttons": buttons}]}
        setup["options"].setdefault("welcome", False)
        setup["options"].setdefault("welcome_show", False)
        with open(os.path.join(self.root, "soundboard.json"), "w") as f:
            json.dump(setup, f)

    def run_board(self, presses="", seconds=3.0, extra=()):
        args = [sys.executable, SIM, self.root, "--seconds", str(seconds)]
        if presses:
            args += ["--press", presses]
        out = subprocess.run(args + list(extra), capture_output=True, text=True, timeout=120)
        self.assertEqual(out.returncode, 0, out.stderr)
        report = json.loads(out.stdout)
        self.assertIsNone(report["error"], report["error"])
        return report

    @staticmethod
    def starts(report, name):
        return [p for p in report["played"] if p["file"].endswith(name)]

    @staticmethod
    def shows(report, word):
        return [s["t"] for s in report["said"] if s["text"] == "Light show " + word]


class PlayModeTest(BoardCase):
    BUTTONS = [music(1, "a.mp3"), music(2, "b.mp3"), music(3, "c.mp3"), effect(4, "d.mp3")]
    PRESSES = "0.1:1,0.2:2,0.3:3,0.6:4"

    def test_layer_plays_three_at_once(self):
        self.setup_json(self.BUTTONS, {"play_mode": "layer"})
        r = self.run_board(self.PRESSES, seconds=1.5)
        a, b, c = (self.starts(r, n) for n in ("a.mp3", "b.mp3", "c.mp3"))
        self.assertTrue(a and b and c)
        self.assertLess(max(a[0]["t"], b[0]["t"], c[0]["t"]), 0.4)  # no waiting for a fade
        self.assertEqual(len({a[0]["voice"], b[0]["voice"], c[0]["voice"]}), 3)

    def test_layer_fourth_replaces_oldest(self):
        self.setup_json(self.BUTTONS, {"play_mode": "layer"})
        r = self.run_board(self.PRESSES, seconds=1.5)
        oldest = self.starts(r, "a.mp3")[0]["voice"]
        d = self.starts(r, "d.mp3")
        self.assertEqual(len(d), 1)
        self.assertEqual(d[0]["voice"], oldest)
        self.assertGreaterEqual(d[0]["t"], 0.6)
        self.assertLess(d[0]["t"], 1.0)  # a quick fade, then the new sound
        stops = [s for s in r["stopped"] if s["voice"] == oldest]
        self.assertTrue(stops and 0.6 <= stops[0]["t"] <= d[0]["t"])
        others = {self.starts(r, n)[0]["voice"] for n in ("b.mp3", "c.mp3")}
        self.assertFalse([s for s in r["stopped"] if s["voice"] in others])

    def test_layer_music_press_again_fades_it_out(self):
        self.setup_json(self.BUTTONS, {"play_mode": "layer"})
        r = self.run_board("0.1:1,0.2:2,0.5:1", seconds=2.5)
        v = self.starts(r, "a.mp3")[0]["voice"]
        self.assertTrue([s for s in r["stopped"] if s["voice"] == v and s["t"] > 0.65])  # faded
        self.assertEqual(len(self.starts(r, "a.mp3")), 1)
        self.assertFalse([s for s in r["stopped"] if s["voice"] == self.starts(r, "b.mp3")[0]["voice"]])

    def test_classic_mode_unchanged(self):
        self.setup_json(self.BUTTONS, {"play_mode": "classic"})
        r = self.run_board(self.PRESSES, seconds=4)
        a = self.starts(r, "a.mp3")
        self.assertEqual(a[0]["voice"], 0)
        # music 2 and 3 wait for the crossfade on the one music voice
        music_stops = [s["t"] for s in r["stopped"] if s["voice"] == 0]
        b = self.starts(r, "b.mp3") + self.starts(r, "c.mp3")
        self.assertTrue(b)
        for p in b:
            self.assertEqual(p["voice"], 0)
            self.assertEqual(p["level"], 0)  # fades in
            self.assertTrue([t for t in music_stops if 0.2 < t <= p["t"]])
        d = self.starts(r, "d.mp3")
        self.assertEqual(len(d), 1)
        self.assertNotEqual(d[0]["voice"], 0)
        self.assertLess(d[0]["t"], 0.65)  # effects start at once
        self.assertEqual(r["settings"]["PLAY_MODE"], "classic")

    def test_layer_is_the_default(self):
        self.setup_json(self.BUTTONS)
        r = self.run_board(self.PRESSES, seconds=1.5)
        self.assertEqual(r["settings"]["PLAY_MODE"], "layer")
        self.assertLess(self.starts(r, "b.mp3")[0]["t"], 0.4)

    def test_layer_effect_plays_over_two_musics(self):
        self.setup_json([music(1, "a.mp3"), music(2, "b.mp3"), effect(3, "c.mp3")],
                        {"play_mode": "layer"})
        r = self.run_board("0.1:1,0.2:2,1.5:3", seconds=2.0)
        self.assertEqual(len(self.starts(r, "c.mp3")), 1)
        self.assertFalse([s for s in r["stopped"] if s["t"] < 1.9 and s["voice"] in
                          (self.starts(r, "a.mp3")[0]["voice"], self.starts(r, "b.mp3")[0]["voice"])])


class LayerFixTest(BoardCase):
    """Review fixes: playlists keep their voice, rapid presses, make_room choices, scenes."""

    def test_playlist_next_track_stays_on_its_voice(self):
        playlist = {"button": 2, "type": "music", "files": ["p1.mp3", "p2.mp3"], "loop": False}
        self.setup_json([music(1, "a.mp3"), playlist], {"play_mode": "layer"})
        r = self.run_board("0.1:1,0.2:2", seconds=4)
        a = self.starts(r, "a.mp3")
        self.assertEqual(len(a), 1)  # the loop never restarts
        tracks = [p for p in r["played"] if p["file"].endswith(("p1.mp3", "p2.mp3"))]
        self.assertGreaterEqual(len(tracks), 3)  # the playlist moves on
        self.assertEqual({p["voice"] for p in tracks}, {tracks[0]["voice"]})
        self.assertNotEqual(tracks[0]["voice"], a[0]["voice"])
        self.assertFalse([s for s in r["stopped"] if s["voice"] == a[0]["voice"]])

    def test_classic_playlist_still_on_music_voice(self):
        playlist = {"button": 2, "type": "music", "files": ["p1.mp3", "p2.mp3"], "loop": False}
        self.setup_json([playlist], {"play_mode": "classic"})
        r = self.run_board("0.1:2", seconds=3)
        tracks = [p for p in r["played"] if p["file"].endswith(("p1.mp3", "p2.mp3"))]
        self.assertGreaterEqual(len(tracks), 2)
        self.assertEqual({p["voice"] for p in tracks}, {0})

    def rapid(self, presses):
        buttons = [music(1, "a.mp3"), music(2, "b.mp3"), music(3, "c.mp3")]
        buttons += [effect(n, "e%d.mp3" % n) for n in range(4, 9)]
        self.setup_json(buttons, {"play_mode": "layer"})
        return self.run_board("0.1:1,0.15:2,0.2:3," + presses, seconds=2)

    def test_rapid_presses_last_one_plays(self):
        for count in (4, 5):
            buttons = list(range(4, 4 + count))
            presses = ",".join("%.2f:%d" % (0.5 + 0.02 * i, n) for i, n in enumerate(buttons))
            r = self.rapid(presses)
            self.assertEqual(len(self.starts(r, "e%d.mp3" % buttons[-1])), 1, count)
            self.tearDown()
            self.setUp()

    def test_rapid_presses_fill_every_voice(self):
        r = self.rapid("0.5:4,0.52:5,0.54:6")
        voices = {self.starts(r, "e%d.mp3" % n)[0]["voice"] for n in (4, 5, 6)}
        self.assertEqual(len(voices), 3)  # each took its own voice, none dropped

    def test_make_room_prefers_a_fading_voice(self):
        self.setup_json([music(1, "a.mp3"), music(2, "b.mp3"), music(3, "c.mp3"),
                         effect(4, "d.mp3")], {"play_mode": "layer"})
        r = self.run_board("0.1:1,0.2:2,0.3:3,0.6:2,0.62:4", seconds=1.5)
        b, d = self.starts(r, "b.mp3")[0], self.starts(r, "d.mp3")
        self.assertEqual(len(d), 1)
        self.assertEqual(d[0]["voice"], b["voice"])
        a = self.starts(r, "a.mp3")[0]["voice"]
        self.assertFalse([s for s in r["stopped"] if s["voice"] == a])

    def test_scene_press_clears_queued_sound(self):
        self.sample("rain.mp3")
        scene = {"button": 5, "type": "scene", "label": "storm",
                 "sounds": [{"file": "rain.mp3", "volume": 100, "mode": "loop"}]}
        self.setup_json([music(1, "a.mp3"), music(2, "b.mp3"), music(3, "c.mp3"),
                         effect(4, "d.mp3"), scene], {"play_mode": "layer"})
        r = self.run_board("0.1:1,0.2:2,0.3:3,0.6:4,0.62:5", seconds=3)
        self.assertEqual(self.starts(r, "d.mp3"), [])
        self.assertEqual(len(self.starts(r, "rain.mp3")), 1)

    def test_effect_during_waiting_scene_does_not_block_it(self):
        self.sample("rain.mp3")
        scene = {"button": 5, "type": "scene", "label": "storm",
                 "sounds": [{"file": "rain.mp3", "volume": 100, "mode": "loop"}]}
        self.setup_json([music(1, "a.mp3"), music(2, "b.mp3"), music(3, "c.mp3"),
                         effect(4, "d.mp3", fade=True), scene], {"play_mode": "layer"})
        r = self.run_board("0.1:1,0.2:2,0.3:3,0.6:5,0.62:4:hold", seconds=3)
        self.assertEqual(len(self.starts(r, "rain.mp3")), 1)
        self.assertLess(self.starts(r, "rain.mp3")[0]["t"], 1.6)


class FadeTest(BoardCase):
    def stop_button(self):
        return {"button": 32, "type": "stop"}

    def test_button_fade_false_stops_at_once(self):
        self.setup_json([music(1, "a.mp3", fade=False), self.stop_button()])
        r = self.run_board("0.1:1,0.5:32", seconds=2)
        a = self.starts(r, "a.mp3")[0]
        self.assertGreater(a["level"], 0)  # no fade in
        stop = [s for s in r["stopped"] if s["voice"] == a["voice"]]
        self.assertTrue(stop and stop[0]["t"] <= 0.55)

    def test_button_fade_true_fades(self):
        self.setup_json([music(1, "a.mp3", fade=True), self.stop_button()],
                        {"fades": False})
        r = self.run_board("0.1:1,0.5:32", seconds=3)
        a = self.starts(r, "a.mp3")[0]
        self.assertEqual(a["level"], 0)  # fades in
        stop = [s for s in r["stopped"] if s["voice"] == a["voice"]]
        self.assertTrue(stop and stop[0]["t"] > 0.7)  # faded out

    def test_missing_fade_follows_global_option(self):
        self.setup_json([music(1, "a.mp3"), self.stop_button()], {"fades": False})
        r = self.run_board("0.1:1,0.5:32", seconds=2)
        stop = [s for s in r["stopped"] if s["voice"] == self.starts(r, "a.mp3")[0]["voice"]]
        self.assertTrue(stop and stop[0]["t"] <= 0.55)
        self.assertIsNone(r["banks"][0]["1"]["fade"])

    def test_file_name_words(self):
        self.sample("01 bgm_tavern loop nofade.mp3")
        self.sample("02 bgm_road loop fade.mp3")
        self.sample("03 boom.mp3")
        r = self.run_board("", seconds=0.2)
        self.assertFalse(r["used_json"])
        self.assertIs(r["banks"][0]["1"]["fade"], False)
        self.assertIs(r["banks"][0]["2"]["fade"], True)
        self.assertIsNone(r["banks"][0]["3"]["fade"])

    def test_fade_words_match_whole_words_only(self):
        self.sample("01 fadeout boom.mp3")
        self.sample("02 nofades hit.mp3")
        self.sample("03 bgm_road loop-nofade.mp3")
        r = self.run_board("", seconds=0.2)
        self.assertIsNone(r["banks"][0]["1"]["fade"])
        self.assertIsNone(r["banks"][0]["2"]["fade"])
        self.assertIs(r["banks"][0]["3"]["fade"], False)


class LightShowTest(BoardCase):
    IDLE = {"idle_minutes": 0.02}  # 1.2 seconds, for the test

    def test_idle_show_starts_when_quiet(self):
        self.setup_json([effect(1, "a.mp3")], {"idle_show": True}, self.IDLE)
        r = self.run_board("", seconds=3)
        on = self.shows(r, "on")
        self.assertTrue(on and 1.2 <= on[0] <= 1.4)
        self.assertEqual(r["settings"]["brightness_now"], r["settings"]["BRIGHTNESS"])

    def test_idle_show_waits_while_a_sound_plays(self):
        self.setup_json([music(1, "a.mp3")], {"idle_show": True}, self.IDLE)
        r = self.run_board("0.1:1", seconds=4)
        self.assertEqual(self.shows(r, "on"), [])

    def test_idle_show_waits_while_a_scene_is_on(self):
        self.sample("rain.mp3")
        scene = {"button": 5, "type": "scene", "label": "storm",
                 "sounds": [{"file": "rain.mp3", "volume": 100, "mode": "random",
                             "min": 30, "max": 40}]}
        self.setup_json([scene], {"idle_show": True}, self.IDLE)
        r = self.run_board("0.1:5", seconds=3)
        self.assertEqual(self.shows(r, "on"), [])

    def test_press_during_show_plays_its_sound(self):
        self.setup_json([effect(1, "a.mp3")], {"idle_show": True}, self.IDLE)
        r = self.run_board("2.0:1", seconds=2.5)
        self.assertTrue(self.shows(r, "on"))
        off = self.shows(r, "off")
        self.assertTrue(off and 2.0 <= off[0] <= 2.05)
        a = self.starts(r, "a.mp3")
        self.assertEqual(len(a), 1)
        self.assertLessEqual(a[0]["t"], 2.05)

    def test_idle_show_off_dims_instead(self):
        self.setup_json([effect(1, "a.mp3")], {"idle_show": False, "idle_dim": True}, self.IDLE)
        r = self.run_board("", seconds=2)
        self.assertEqual(self.shows(r, "on"), [])
        self.assertEqual(r["settings"]["brightness_now"], r["settings"]["IDLE_BRIGHTNESS"])

    def test_show_effects_setting(self):
        self.setup_json([effect(1, "a.mp3")], {"idle_show": True,
                                               "show_effects": ["sparkle", "nope", "wipe"]},
                        self.IDLE)
        r = self.run_board("", seconds=2)
        self.assertEqual(r["settings"]["SHOW_EFFECTS"], ["sparkle", "wipe"])

    def test_every_effect_draws(self):
        # run each effect for a few frames on its own
        for name in ("swirl", "rainbow", "sparkle", "wipe", "breathe"):
            self.setup_json([effect(1, "a.mp3")], {"idle_show": True, "show_effects": [name]},
                            self.IDLE)
            r = self.run_board("", seconds=2)
            self.assertTrue(self.shows(r, "on"), name)


class WelcomeTest(BoardCase):
    def test_press_skips_welcome_and_plays_nothing(self):
        self.sample("welcome.mp3", where="")
        self.setup_json([effect(1, "a.mp3")], {"welcome": True, "welcome_show": True})
        r = self.run_board("0.5:1", seconds=3, extra=["--welcome-seconds", "2"])
        intro = [s for s in r["stopped"] if s["voice"] == "out"]
        self.assertTrue(intro and 0.5 <= intro[0]["t"] <= 0.55)
        self.assertEqual(self.starts(r, "a.mp3"), [])
        self.assertTrue(self.shows(r, "on"))

    def test_held_press_after_welcome_is_ignored(self):
        self.sample("welcome.mp3", where="")
        self.setup_json([effect(1, "a.mp3")], {"welcome": True, "welcome_show": True})
        r = self.run_board("0.5:1:hold", seconds=3)
        self.assertEqual(self.starts(r, "a.mp3"), [])

    def test_welcome_show_without_sound_runs_about_5_seconds(self):
        self.setup_json([effect(1, "a.mp3")], {"welcome": True, "welcome_show": True})
        r = self.run_board("", seconds=7)
        on, off = self.shows(r, "on"), self.shows(r, "off")
        self.assertTrue(on and off)
        self.assertAlmostEqual(off[0] - on[0], 5.0, delta=0.3)

    def test_welcome_show_skipped_by_press(self):
        self.setup_json([effect(1, "a.mp3")], {"welcome": True, "welcome_show": True})
        r = self.run_board("1.0:1", seconds=3)
        off = self.shows(r, "off")
        self.assertTrue(off and 1.0 <= off[0] <= 1.05)
        self.assertEqual(self.starts(r, "a.mp3"), [])

    def test_welcome_show_off_keeps_plain_swirl(self):
        self.sample("welcome.mp3", where="")
        self.setup_json([effect(1, "a.mp3")], {"welcome": True, "welcome_show": False})
        r = self.run_board("", seconds=3)
        self.assertEqual(self.shows(r, "on"), [])
        self.assertEqual([p["voice"] for p in r["played"]][:1], ["out"])


if __name__ == "__main__":
    unittest.main()
