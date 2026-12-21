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
        self.sample("01 fadeouts boom.mp3")
        self.sample("02 nofades hit.mp3")
        self.sample("03 bgm_road loop-nofade.mp3")
        r = self.run_board("", seconds=0.2)
        self.assertIsNone(r["banks"][0]["1"]["fade"])
        self.assertIsNone(r["banks"][0]["1"]["fade_out"])
        self.assertIsNone(r["banks"][0]["2"]["fade"])
        self.assertIs(r["banks"][0]["3"]["fade"], False)

    def test_effect_fade_in(self):
        self.setup_json([effect(4, "d.mp3", fade_in=True)])
        r = self.run_board("0.1:4", seconds=1)
        self.assertEqual(self.starts(r, "d.mp3")[0]["level"], 0)  # starts silent, fades up

    def test_effect_starts_at_once_by_default(self):
        self.setup_json([effect(4, "d.mp3")])
        r = self.run_board("0.1:4", seconds=1)
        self.assertGreater(self.starts(r, "d.mp3")[0]["level"], 0)

    def test_music_no_fade_in_but_fade_out(self):
        self.setup_json([music(1, "a.mp3", fade_in=False, fade_out=True), self.stop_button()])
        r = self.run_board("0.1:1,0.5:32", seconds=3)
        a = self.starts(r, "a.mp3")[0]
        self.assertGreater(a["level"], 0)  # starts at full volume
        stop = [x for x in r["stopped"] if x["voice"] == a["voice"]]
        self.assertTrue(stop and stop[0]["t"] > 0.7)  # fades out

    def test_music_fade_in_but_no_fade_out(self):
        self.setup_json([music(1, "a.mp3", fade_in=True, fade_out=False), self.stop_button()])
        r = self.run_board("0.1:1,0.5:32", seconds=3)
        a = self.starts(r, "a.mp3")[0]
        self.assertEqual(a["level"], 0)  # fades in
        stop = [x for x in r["stopped"] if x["voice"] == a["voice"]]
        self.assertTrue(stop and stop[0]["t"] <= 0.55)  # stops at once

    def test_music_neither_fade(self):
        self.setup_json([music(1, "a.mp3", fade_in=False, fade_out=False), self.stop_button()])
        r = self.run_board("0.1:1,0.5:32", seconds=3)
        a = self.starts(r, "a.mp3")[0]
        self.assertGreater(a["level"], 0)
        stop = [x for x in r["stopped"] if x["voice"] == a["voice"]]
        self.assertTrue(stop and stop[0]["t"] <= 0.55)

    def test_fade_in_out_words(self):
        self.sample("01 bgm_tavern loop nofadein.mp3")
        self.sample("02 boom fadein nofadeout.mp3")
        self.sample("03 hit fadeout.mp3")
        r = self.run_board("", seconds=0.2)
        b = r["banks"][0]
        self.assertEqual((b["1"]["fade_in"], b["1"]["fade_out"]), (False, None))
        self.assertEqual((b["2"]["fade_in"], b["2"]["fade_out"]), (True, False))
        self.assertEqual((b["3"]["fade_in"], b["3"]["fade_out"]), (None, True))


class PressAgainAndOrderTest(BoardCase):
    """Per button: does a second press start it over, and do several sounds go in order or at random."""

    def names(self, report, *names):
        return [n for p in report["played"] for n in names if p["file"].endswith(n)]

    def test_music_restart_plays_from_the_start_again(self):
        self.setup_json([music(1, "a.mp3", restart=True)])
        r = self.run_board("0.1:1,0.6:1", seconds=2)
        a = self.starts(r, "a.mp3")
        self.assertEqual(len(a), 2)
        self.assertLess(a[1]["t"], 0.9)  # starts over right away, no fade-out first

    def test_music_default_press_again_still_stops(self):
        self.setup_json([music(1, "a.mp3")])
        r = self.run_board("0.1:1,0.6:1", seconds=2)
        self.assertEqual(len(self.starts(r, "a.mp3")), 1)

    def test_effect_restart_off_press_again_stops(self):
        self.setup_json([effect(4, "d.mp3", restart=False, fade=False)])
        r = self.run_board("0.1:4,0.4:4", seconds=1.5)
        d = self.starts(r, "d.mp3")
        self.assertEqual(len(d), 1)
        stop = [s for s in r["stopped"] if s["voice"] == d[0]["voice"]]
        self.assertTrue(stop and stop[0]["t"] < 0.5)

    def test_effect_restart_is_the_default(self):
        self.setup_json([effect(4, "d.mp3")])
        r = self.run_board("0.1:4,0.4:4", seconds=1.5)
        self.assertEqual(len(self.starts(r, "d.mp3")), 2)

    def test_order_in_sequence_overrides_shuffle(self):
        self.setup_json([effect(4, "x1.mp3", files=["x1.mp3", "x2.mp3", "x3.mp3"], order="sequence")],
                        {"shuffle": True})
        r = self.run_board("0.1:4,0.4:4,0.7:4,1.0:4,1.3:4", seconds=2)
        self.assertEqual(self.names(r, "x1.mp3", "x2.mp3", "x3.mp3"),
                         ["x1.mp3", "x2.mp3", "x3.mp3", "x1.mp3", "x2.mp3"])

    def test_order_random_overrides_in_order_option(self):
        self.setup_json([effect(4, "x1.mp3", files=["x1.mp3", "x2.mp3", "x3.mp3"], order="random")],
                        {"shuffle": False})
        presses = ",".join("%.1f:4" % (0.1 + 0.3 * i) for i in range(10))
        r = self.run_board(presses, seconds=4)
        got = self.names(r, "x1.mp3", "x2.mp3", "x3.mp3")
        self.assertEqual(len(got), 10)
        self.assertTrue(all(a != b for a, b in zip(got, got[1:])))  # never the same twice running
        cyc = ["x1.mp3", "x2.mp3", "x3.mp3"]
        self.assertNotEqual(got, [cyc[i % 3] for i in range(10)])

    def test_playlist_in_sequence(self):
        playlist = {"button": 2, "type": "music", "files": ["p1.mp3", "p2.mp3", "p3.mp3"],
                    "loop": False, "order": "sequence", "fade": False}
        self.setup_json([playlist], {"shuffle": True})
        r = self.run_board("0.1:2", seconds=4.6)
        self.assertEqual(self.names(r, "p1.mp3", "p2.mp3", "p3.mp3")[:4],
                         ["p1.mp3", "p2.mp3", "p3.mp3", "p1.mp3"])

    def test_missing_settings_are_none(self):
        self.setup_json([effect(4, "d.mp3")])
        r = self.run_board("", seconds=0.2)
        self.assertIsNone(r["banks"][0]["4"]["restart"])
        self.assertIsNone(r["banks"][0]["4"]["order"])

    def test_file_name_words(self):
        self.sample("01 bgm_tavern restart inorder.mp3")
        self.sample("02 boom norestart random.mp3")
        self.sample("03 hit.mp3")
        self.sample("04 bgm_restarted.mp3")
        r = self.run_board("", seconds=0.2)
        b = r["banks"][0]
        self.assertIs(b["1"]["restart"], True)
        self.assertEqual(b["1"]["order"], "sequence")
        self.assertIs(b["2"]["restart"], False)
        self.assertEqual(b["2"]["order"], "random")
        self.assertIsNone(b["3"]["restart"])
        self.assertIsNone(b["3"]["order"])
        self.assertIsNone(b["4"]["restart"])  # whole words only


class PlayChoiceTest(BoardCase):
    """Per button "play": once (normal), loop or playlist, for music and effects."""

    def names(self, report, *names):
        return [n for p in report["played"] for n in names if p["file"].endswith(n)]

    def test_effect_loop_repeats_until_pressed_again(self):
        self.setup_json([effect(4, "d.mp3", play="loop")])
        r = self.run_board("0.1:4", seconds=3)
        d = self.starts(r, "d.mp3")
        self.assertEqual(len(d), 1)
        self.assertTrue(d[0]["loop"])
        self.assertFalse([s for s in r["stopped"] if s["voice"] == d[0]["voice"]])
        r = self.run_board("0.1:4,1.5:4", seconds=2.5)
        v = self.starts(r, "d.mp3")[0]["voice"]
        self.assertTrue([s for s in r["stopped"] if s["voice"] == v and s["t"] < 1.6])

    def test_effect_playlist_plays_all_in_order(self):
        self.setup_json([effect(4, "e1.mp3", files=["e1.mp3", "e2.mp3", "e3.mp3"],
                                play="playlist", order="sequence")])
        r = self.run_board("0.1:4", seconds=3.6)
        self.assertEqual(self.names(r, "e1.mp3", "e2.mp3", "e3.mp3")[:3], ["e1.mp3", "e2.mp3", "e3.mp3"])

    def test_music_once_plays_one_then_stops(self):
        self.setup_json([music(1, "m1.mp3", files=["m1.mp3", "m2.mp3"], play="once", loop=None, fade=False)])
        r = self.run_board("0.1:1", seconds=3)
        got = self.names(r, "m1.mp3", "m2.mp3")
        self.assertEqual(len(got), 1)
        self.assertFalse(self.starts(r, got[0])[0]["loop"])

    def test_music_loop_choice(self):
        self.setup_json([music(1, "m1.mp3", play="loop", loop=None)])
        r = self.run_board("0.1:1", seconds=2)
        self.assertTrue(self.starts(r, "m1.mp3")[0]["loop"])

    def test_old_builds_unchanged(self):
        playlist = {"button": 2, "type": "music", "files": ["p1.mp3", "p2.mp3"], "loop": False}
        self.setup_json([playlist, effect(4, "d.mp3")])
        r = self.run_board("0.1:2,0.2:4", seconds=3)
        self.assertGreaterEqual(len(self.names(r, "p1.mp3", "p2.mp3")), 2)  # still a playlist
        self.assertEqual(len(self.starts(r, "d.mp3")), 1)
        self.assertFalse(self.starts(r, "d.mp3")[0]["loop"])

    def test_file_name_words(self):
        self.sample("01 bgm_tavern once.mp3")
        self.sample("02 drums loop.mp3")
        self.sample("03 bird playlist 1.mp3")
        self.sample("03 bird playlist 2.mp3")
        self.sample("04 hit.mp3")
        r = self.run_board("", seconds=0.2)
        b = r["banks"][0]
        self.assertEqual(b["1"]["play"], "once")
        self.assertEqual(b["2"]["play"], "loop")
        self.assertEqual(b["3"]["play"], "playlist")
        self.assertIsNone(b["4"]["play"])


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




class ModeTest(BoardCase):
    """One "mode" per button: toggle, loop, hold, instant, playlist; hold_loop is an add-on."""

    def still_playing(self, r, name):
        a = self.starts(r, name)[0]
        return not [x for x in r["stopped"] + r["ended"] if x["voice"] == a["voice"]]

    def test_toggle_second_press_stops(self):
        self.setup_json([effect(1, "a.mp3", mode="toggle", fade_out=False)])
        r = self.run_board("0.1:1,0.5:1", seconds=2)
        self.assertEqual(len(self.starts(r, "a.mp3")), 1)
        self.assertTrue([x for x in r["stopped"] if x["t"] <= 0.55])

    def test_effect_hold_loops_by_default(self):
        self.setup_json([effect(1, "a.mp3", mode="toggle")])
        r = self.run_board("0.1:1:hold", seconds=4)
        self.assertTrue(self.still_playing(r, "a.mp3"))

    def test_loop_mode_has_no_hold_loop(self):
        self.setup_json([effect(1, "a.mp3", mode="loop", hold_loop=True)])
        r = self.run_board("", seconds=0.2)
        self.assertIs(r["banks"][0]["1"]["hold_loop"], False)

    def test_instant_starts_over(self):
        self.setup_json([music(1, "a.mp3", loop=False, mode="instant")])
        r = self.run_board("0.1:1,0.5:1", seconds=2)
        self.assertEqual(len(self.starts(r, "a.mp3")), 2)

    def test_loop_mode(self):
        self.setup_json([effect(1, "a.mp3", mode="loop")])
        r = self.run_board("0.1:1", seconds=3)
        self.assertTrue(self.starts(r, "a.mp3")[0]["loop"])

    def test_hold_loop_on_music(self):
        self.setup_json([music(1, "a.mp3", loop=False, mode="toggle", hold_loop=True)])
        r = self.run_board("0.1:1:hold", seconds=4)
        self.assertFalse(self.starts(r, "a.mp3")[0]["loop"])
        self.assertTrue(self.still_playing(r, "a.mp3"))  # held: now repeats

    def test_hold_loop_tap_plays_once(self):
        self.setup_json([music(1, "a.mp3", loop=False, mode="instant", hold_loop=True)])
        r = self.run_board("0.1:1", seconds=4)
        self.assertFalse(self.still_playing(r, "a.mp3"))

    def test_hold_mode(self):
        self.setup_json([music(1, "a.mp3", mode="hold")])
        r = self.run_board("0.1:1:hold", seconds=3)
        self.assertTrue(r["banks"][0]["1"]["hold"])
        self.assertTrue(self.starts(r, "a.mp3"))
        self.assertFalse(self.still_playing(r, "a.mp3"))  # let go: stops

    def playlist(self, **extra):
        item = effect(1, "a.mp3", mode="playlist", order="sequence", **extra)
        item["files"] = ["a.mp3", "b.mp3"]
        self.setup_json([item])

    def test_playlist_plays_through_once(self):
        self.playlist()
        r = self.run_board("0.1:1", seconds=5)
        self.assertEqual(len(self.starts(r, "a.mp3")), 1)
        self.assertEqual(len(self.starts(r, "b.mp3")), 1)

    def test_held_playlist_repeats_the_list(self):
        self.playlist(hold_loop=True)
        r = self.run_board("0.1:1:hold", seconds=5.5)
        self.assertGreaterEqual(len(self.starts(r, "a.mp3")), 2)
        self.assertGreaterEqual(len(self.starts(r, "b.mp3")), 2)

    def test_held_playlist_stops_on_tap(self):
        self.playlist(hold_loop=True, fade_out=False)
        r = self.run_board("0.1:1:hold,2.5:1", seconds=6)
        self.assertEqual(len([p for p in r["played"] if p["t"] > 2.6]), 0)

    def test_hold_loop_off_for_this_button(self):
        self.setup_json([effect(1, "a.mp3", mode="instant", hold_loop=False)])
        r = self.run_board("0.1:1:hold", seconds=4)
        self.assertFalse(self.still_playing(r, "a.mp3"))

    def test_old_music_playlist_still_endless(self):
        item = music(1, "a.mp3", loop=False)
        item["files"] = ["a.mp3", "b.mp3"]
        self.setup_json([item])
        r = self.run_board("0.1:1", seconds=6)
        self.assertGreaterEqual(len(r["played"]), 4)

    def test_mode_words(self):
        self.sample("01 boom instant holdloop.mp3")
        self.sample("02 bgm_x toggle.mp3")
        self.sample("03 hit instant.mp3")
        r = self.run_board("", seconds=0.2)
        b = r["banks"][0]
        self.assertEqual((b["1"]["hold_loop"], b["1"]["play"], b["1"]["restart"]), (True, "once", True))
        self.assertIsNone(b["2"]["hold_loop"])
        self.assertEqual((b["2"]["play"], b["2"]["restart"]), ("once", False))
        self.assertEqual((b["3"]["play"], b["3"]["restart"]), ("once", True))

class ButtonWinsTest(BoardCase):
    def test_own_hold_loop_beats_switch_off(self):
        self.setup_json([effect(1, "a.mp3", mode="toggle", hold_loop=True)], {"hold_to_loop": False})
        r = self.run_board("0.1:1:hold", seconds=4)
        a = self.starts(r, "a.mp3")[0]
        self.assertFalse([x for x in r["stopped"] + r["ended"] if x["voice"] == a["voice"]])

    def test_hold_mode_beats_switch_off(self):
        self.setup_json([effect(1, "a.mp3", mode="hold")], {"hold_to_play": False})
        r = self.run_board("", seconds=0.2)
        self.assertTrue(r["banks"][0]["1"]["hold"])

    def test_old_hold_follows_switch(self):
        self.setup_json([effect(1, "a.mp3", hold=True)], {"hold_to_play": False})
        r = self.run_board("", seconds=0.2)
        self.assertFalse(r["banks"][0]["1"]["hold"])

class HoldRepeatTest(BoardCase):
    """Hold to play carries on while held: the same sound again, or the next one."""

    def test_one_sound_repeats_while_held(self):
        self.setup_json([effect(1, "a.mp3", mode="hold")])
        r = self.run_board("0.1:1:hold", seconds=3)
        self.assertTrue(self.starts(r, "a.mp3")[0]["loop"])

    def test_several_sounds_go_to_next_while_held(self):
        item = effect(1, "a.mp3", mode="hold", order="sequence")
        item["files"] = ["a.mp3", "b.mp3"]
        self.setup_json([item])
        r = self.run_board("0.1:1:hold", seconds=3)
        a, b = self.starts(r, "a.mp3"), self.starts(r, "b.mp3")
        self.assertTrue(a and b)
        self.assertFalse(a[0]["loop"])
        self.assertLess(b[0]["t"], 1.6)  # next one while still held
        self.assertEqual(len([p for p in r["played"] if p["t"] > 1.7]), 0)  # let go: no more

    def test_hold_same_repeats_one_of_several(self):
        item = effect(1, "a.mp3", mode="hold", hold_same=True)
        item["files"] = ["a.mp3", "b.mp3"]
        self.setup_json([item])
        r = self.run_board("0.1:1:hold", seconds=3)
        self.assertEqual(len(r["played"]), 1)
        self.assertTrue(r["played"][0]["loop"])

    def test_words(self):
        self.sample("01 growl hold holdsame.mp3")
        r = self.run_board("", seconds=0.2)
        self.assertIs(r["banks"][0]["1"]["hold_same"], True)


if __name__ == "__main__":
    unittest.main()


class SoundVolumeTest(BoardCase):
    """Vol + / Vol - change the last sound pressed, and the board remembers it."""

    def board(self, level=80):
        self.setup_json([effect(1, "a.mp3", volume=level), effect(2, "b.mp3"),
                         {"button": 31, "type": "voldown"}, {"button": 32, "type": "volup"}])

    def test_changes_last_sound_only(self):
        self.board()
        r = self.run_board("0.1:1,0.5:31,0.8:31", seconds=1)
        self.assertEqual(r["banks"][0]["1"]["level"], 0.6)
        self.assertEqual(r["banks"][0]["2"]["level"], 1.0)

    def test_nothing_pressed_yet(self):
        self.board()
        r = self.run_board("0.1:32", seconds=0.5)
        self.assertEqual(r["banks"][0]["1"]["level"], 0.8)

    def test_remembered_after_power_off(self):
        self.board()
        self.run_board("0.1:1,0.5:31", seconds=4)  # saved 3 s after the last press
        r = self.run_board("0.1:1", seconds=0.5)
        self.assertEqual(r["banks"][0]["1"]["level"], 0.7)
        self.assertEqual(self.starts(r, "a.mp3")[0]["level"], round(0.7 * 0.8, 3))

    def test_not_saved_before_it_settles(self):
        self.board()
        self.run_board("0.1:1,0.5:31", seconds=1.5)
        r = self.run_board("", seconds=0.2)
        self.assertEqual(r["banks"][0]["1"]["level"], 0.8)

    def test_new_volume_in_app_drops_saved_one(self):
        self.board()
        self.run_board("0.1:1,0.5:31", seconds=4)
        self.board(level=50)  # changed in the app and exported again
        r = self.run_board("", seconds=0.2)
        self.assertEqual(r["banks"][0]["1"]["level"], 0.5)

    def test_limits(self):
        self.board(level=10)
        r = self.run_board("0.1:1,0.4:31,0.6:31", seconds=1)
        self.assertEqual(r["banks"][0]["1"]["level"], 0.05)
        self.board(level=95)
        r = self.run_board("0.1:1,0.4:32", seconds=1)
        self.assertEqual(r["banks"][0]["1"]["level"], 1.0)

    def test_playing_sound_changes_now(self):
        self.setup_json([effect(1, "a.mp3", volume=80, mode="loop"),
                         {"button": 31, "type": "voldown"}])
        r = self.run_board("0.1:1,0.5:31", seconds=1.5)
        self.assertEqual(r["banks"][0]["1"]["level"], 0.7)


class SceneRandomWaitTest(BoardCase):
    """A scene's random sound waits min-max seconds between plays (blank: 20-60)."""

    def scene(self, **wait):
        self.sample("bed.mp3")
        self.sample("drip.mp3")
        drip = dict({"file": "drip.mp3", "mode": "random", "volume": 80}, **wait)
        self.setup_json([{"button": 1, "type": "scene", "label": "Cave",
                          "sounds": [{"file": "bed.mp3", "mode": "loop", "volume": 50}, drip]}])

    def test_every_second(self):
        self.scene(min=1, max=1)
        r = self.run_board("0.1:1", seconds=8)
        self.assertGreaterEqual(len(self.starts(r, "drip.mp3")), 4)

    def test_blank_is_20_to_60(self):
        self.scene()
        r = self.run_board("0.1:1", seconds=15)
        self.assertEqual(len(self.starts(r, "drip.mp3")), 0)


class SceneManyRandomTest(BoardCase):
    """Random sounds with the same wait are one group, like one button pressed again and
    again: all its sounds in turn, never the same twice in a row; 3 sounds at once in all."""

    def scene(self, groups):
        sounds = [{"file": "bed.mp3", "mode": "loop", "volume": 50}]
        self.sample("bed.mp3")
        for names, lo, hi in groups:
            for n in names:
                self.sample(n)
                sounds.append({"file": n, "mode": "random", "min": lo, "max": hi})
        self.setup_json([{"button": 1, "type": "scene", "label": "Busy", "sounds": sounds}])

    @staticmethod
    def seq(r, prefix):
        return [p["file"].split("/")[-1] for p in r["played"] if p["file"].split("/")[-1].startswith(prefix)]

    def test_one_group_goes_through_all(self):
        names = ["a%d.mp3" % i for i in range(5)]
        self.scene([(names, 2, 2)])
        r = self.run_board("0.1:1", seconds=31)
        seq = self.seq(r, "a")
        self.assertGreaterEqual(len(seq), 10)
        for k in range(0, 10, 5):
            self.assertEqual(sorted(seq[k:k + 5]), sorted(names))  # every one, then again
        self.assertFalse([a for a, b in zip(seq, seq[1:]) if a == b])
        # one group = one sound at a time, about every 2 s
        times = [p["t"] for p in r["played"] if p["file"].split("/")[-1].startswith("a")]
        self.assertTrue(all(b - a >= 1.9 for a, b in zip(times, times[1:])))

    def test_two_groups_keep_their_own_timing(self):
        self.scene([(["f1.mp3", "f2.mp3"], 1, 1), (["s1.mp3", "s2.mp3"], 5, 5)])
        r = self.run_board("0.1:1", seconds=21)
        self.assertGreaterEqual(len(self.seq(r, "f")), 6)
        self.assertTrue(3 <= len(self.seq(r, "s")) <= 4)
        self.assertTrue(all(p["voice"] in (1, 2) for p in r["played"] if not p["file"].endswith("bed.mp3")))
