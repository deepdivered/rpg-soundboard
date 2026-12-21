# SPDX-FileCopyrightText: 2018 Limor Fried for Adafruit Industries
# SPDX-License-Identifier: MIT
# Enhanced by Israel Perez
# MP3 version: buttons set by file name, banks, scenes, playlists,
# music fades and dip, random variants, volume buttons, living lights

import os
import gc
import sys
import math
import time
import random
import board
import audioio
import audiomixer
import audiomp3
import adafruit_fancyled.adafruit_fancyled as fancy
import adafruit_trellism4

import color_names
from color_names import *  # pylint: disable=wildcard-import,unused-wildcard-import

# ===========================================================================
# SETTINGS YOU CAN CHANGE
# Edit the numbers or colors after the = sign, save, and the board restarts.
# Volumes go from 0.0 (silent) to 1.0 (full).
# Colors are names from color_names.py: RED, ORANGE, YELLOW, GREEN, AQUA,
# TEAL, SKY, BLUE, PURPLE, LILAC, PINK, CHERRY, WHITE.
# ===========================================================================

# --- Volume ---
MUSIC_LEVEL = 0.5     # Normal music volume. 1.0 = full, 0.5 = half (try 0.4 to 1.0).
                      # A "vol" word in a file name (like vol80) overrides this.
EFFECT_LEVEL = 1.0    # Normal effect volume (try 0.6 to 1.0).
DUCK_SHARE = 0.4      # How far music dips while an effect plays.
                      # 0.4 = drops to 40% of its volume. 1.0 = no dip. 0.0 = silent.
MASTER_START = 0.8    # Overall volume at power-on, for the volume up/down buttons.
MASTER_STEP = 0.1     # How much one press of volume up/down changes it.
TALK_SHARE = 0.15     # While the push-to-duck button is held, everything drops to
                      # this share of its volume (0.15 = 15%). 0.0 = silent.

# --- Timing ---
FADE_STEP = 0.01      # Fade speed for fades in and out, crossfades and dips.
                      # 0.01 = about 1 second fade. 0.005 = slower, 0.02 = faster.
HOLD_TIME = 0.6       # Seconds to hold an effect button before it loops (try 0.4 to 1.0).
RELEASE_FADE = 0.05   # How fast a "hold" sound fades when you let go (bigger = faster).

# --- How many sounds at once ---
EFFECT_VOICES = 2     # Effects that can play at the same time over the music.
                      # Set 1 if playback stutters. 3 may work but is untested.
                      # A scene can use the music plus all effect voices.

# --- Button lights ---
BRIGHTNESS = 0.1      # Light brightness. 0.05 = dim, 0.3 = bright (higher uses more power).
IDLE_MINUTES = 10     # Dim the lights after this many minutes with no presses. 0 = never.
IDLE_BRIGHTNESS = 0.02  # Brightness while dimmed. Any press brings it back.
PULSE = True          # True = playing buttons gently pulse. False = steady light.
EFFECT_COLOR = ORANGE # Effect buttons with no color word in the file name.
MUSIC_COLOR = PURPLE  # Music buttons with no color word in the file name.
SCENE_COLOR = GREEN   # Scene buttons with no color word in the file name.
STOP_COLOR = RED      # Stop-all button with no color word in the file name.
VOLUME_COLOR = TEAL   # Volume up/down buttons with no color word in the file name.
DUCK_COLOR = SKY      # Push-to-duck button with no color word in the file name.
BANK_COLORS = [GREEN, BLUE, PINK]  # Bank button color for bank 1, 2 and 3.
PLAYING_COLOR = WHITE # A button while its sound plays.
LOOP_COLOR = YELLOW   # An effect button while it loops.
BAD_FILE_COLOR = RED  # Blinks on buttons whose files can't be played.
INTRO_SWIRL = [RED, GREEN, BLUE]  # Colors of the welcome swirl. Use 2 or more.

# --- Files ---
SAMPLE_FOLDER = "/samples/"  # Folder on the board that holds the MP3s.
SAMPLE_RATE = 22050          # Every MP3 must be this rate. Only change it if you
                             # convert all your files to a new rate too.

# ===========================================================================
# END OF SETTINGS. Nothing below needs editing.
# ===========================================================================

CHANNELS = 2                  # output is stereo: one channel per speaker
# CircuitPython 10 and newer play mono MP3s on both speakers.
# Older versions need stereo MP3s.
MONO_OK = sys.implementation.version[0] >= 10
MUSIC_VOICE = 0
EFFECT_VOICE_LIST = list(range(1, 1 + EFFECT_VOICES))
VOICES = 1 + EFFECT_VOICES
NOT_COLORS = ("BLACK", "WHITE")
CONTROL_WORDS = ("stop", "scene", "volup", "voldown", "bank", "duck")


def key_of(index):
    """Button position (x, y) for a button number 0-31."""
    return (index % 8, index // 8)


trellis = adafruit_trellism4.TrellisM4Express(rotation=0)
trellis.pixels.brightness = BRIGHTNESS
audio = audioio.AudioOut(board.A1, right_channel=board.A0)

# ---------------------------------------------------------------------------
# Which sound goes on which button
#
# Start each file name in /samples with its button number, 01 to 32
# (left to right, top row first). Optional words in the name:
#   a color name (RED, AQUA...)   button color
#   bgm_                          background music
#   loop                          music repeats
#   vol40                         this button's volume (0 to 100)
#   hold                          effect plays only while the button is held
# Several files with the same number: a random one plays each press.
# A music button with several files and no "loop" plays them as a shuffled
# playlist, one after another.
# Text files make control buttons:
#   "32 stop.txt"       stop everything
#   "30 volup.txt"      overall volume up
#   "29 voldown.txt"    overall volume down
#   "25 bank.txt"       switch to the next bank of sounds
#   "27 duck.txt"       hold to drop all sounds low while you talk
#   "31 scene tavern.txt"  a scene: up to 3 sounds at once. One line per
#        sound: file name, volume, then loop, once, or random 20-60
#        (random plays it again every 20 to 60 seconds)
# Banks: folders /samples/bank1, /samples/bank2, /samples/bank3 each hold
# their own numbered files. Files right in /samples show in every bank.
# If no file starts with a number, soundboard.txt is used instead.
# ---------------------------------------------------------------------------
def name_words(name):
    stem = name.rsplit(".", 1)[0]
    return stem.replace("_", " ").replace("-", " ").split()


def folder_buttons(folder):
    """Buttons from files in one folder that start with 01-32, or None."""
    try:
        names = sorted(os.listdir(SAMPLE_FOLDER + folder))
    except OSError:
        return None
    found = [None] * 32
    for name in names:
        if name.startswith(".") or len(name) < 3 or not name[:2].isdigit():
            continue
        number = int(name[:2])
        if not 1 <= number <= 32:
            continue
        words = name_words(name[2:])
        lower = [w.lower() for w in words]
        is_mp3 = name.lower().endswith(".mp3")
        control = None
        if not is_mp3:
            for word in CONTROL_WORDS:
                if word in lower:
                    control = word
                    break
            if control is None:
                continue
        button = found[number - 1]
        if button is None:
            if control:
                kind = control
            elif "bgm_" in name.lower():
                kind = "music"
            else:
                kind = "effect"
            button = {"files": [], "color": None, "level": None, "kind": kind,
                      "folder": folder, "hold": False}
            found[number - 1] = button
        for word in words:
            upper = word.upper()
            if button["color"] is None and upper not in NOT_COLORS:
                color = getattr(color_names, upper, None)
                if isinstance(color, int):
                    button["color"] = color
            if button["level"] is None and upper.startswith("VOL") and upper[3:].isdigit():
                button["level"] = min(100, int(upper[3:])) / 100
        if button["kind"] in ("music", "effect") and is_mp3:
            button["files"].append(folder + name)
            if "hold" in lower:
                button["hold"] = True
        elif button["kind"] == "scene" and control == "scene" and not button["files"]:
            button["files"].append(folder + name)
    if not any(found):
        return None
    return found


def soundboard_txt_buttons():
    """Buttons from soundboard.txt: one line per button, "file.mp3, COLOR" or "pass"."""
    buttons = []
    try:
        with open("soundboard.txt", "r") as layout:
            for line in layout:
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                if line == "pass":
                    buttons.append(None)
                    continue
                name, color = line.split(",", 1)
                name = name.strip()
                buttons.append({"files": [name],
                                "color": eval(color.strip()),  # pylint: disable=eval-used
                                "level": None, "folder": "", "hold": False,
                                "kind": "music" if name.startswith("bgm_") else "effect"})
    except OSError:
        print("No numbered files in", SAMPLE_FOLDER, "and no soundboard.txt")
    return (buttons + [None] * 32)[:32]


shared = folder_buttons("")
BANKS = []
for n in range(1, 4):
    own = folder_buttons("bank%d/" % n)
    if own is not None:
        BANKS.append([own[i] or (shared[i] if shared else None) for i in range(32)])
if not BANKS:
    BANKS = [shared if shared is not None else soundboard_txt_buttons()]

for bank in BANKS:
    for b in bank:
        if b is None:
            continue
        if b["color"] is None:
            b["color"] = {"music": MUSIC_COLOR, "stop": STOP_COLOR, "scene": SCENE_COLOR,
                          "volup": VOLUME_COLOR, "voldown": VOLUME_COLOR,
                          "duck": DUCK_COLOR}.get(b["kind"], EFFECT_COLOR)
        if b["level"] is None:
            b["level"] = MUSIC_LEVEL if b["kind"] == "music" else EFFECT_LEVEL

# ---------------------------------------------------------------------------
# MP3 decoders: one per voice, reused for every press.
# Making a new decoder each time eats memory and can cause stutters.
# ---------------------------------------------------------------------------
decoders = {}
open_files = {}


def load(slot, path):
    """Point the slot's decoder at a new MP3 file and return the decoder."""
    decoder = decoders.get(slot)
    if decoder is None:
        mp3_file = open(path, "rb")
        decoders[slot] = audiomp3.MP3Decoder(mp3_file)
        open_files[slot] = mp3_file
        return decoders[slot]
    if hasattr(decoder, "open"):
        decoder.open(path)  # newer CircuitPython: the decoder opens the file
        old = open_files.pop(slot, None)
    else:
        mp3_file = open(path, "rb")
        decoder.file = mp3_file
        old = open_files.get(slot)
        open_files[slot] = mp3_file
    if old is not None:
        old.close()
    return decoder


def right_format(decoder):
    if decoder.sample_rate != SAMPLE_RATE:
        return False
    return decoder.channel_count == 2 or (decoder.channel_count == 1 and MONO_OK)


# ---------------------------------------------------------------------------
# Welcome sound and light swirl (any MP3 format works here)
# ---------------------------------------------------------------------------
try:
    intro = load(1, "welcome.mp3")
    audio.play(intro)
    swirl = 0
    while audio.playing:
        for i in range(32):
            color = fancy.palette_lookup(INTRO_SWIRL, ((swirl + i) % 32) / 32)
            trellis.pixels[key_of(i)] = color.pack()
        swirl += 1
        if trellis.pressed_keys:  # any button skips the intro
            break
        time.sleep(0.005)
    audio.stop()
    trellis.pixels.fill(0)
    time.sleep(0.5)
except OSError:
    pass  # no welcome.mp3, skip the intro
gc.collect()

# ---------------------------------------------------------------------------
# Check every file: keep good ones, note missing or wrong-format files
# ---------------------------------------------------------------------------
def check_file(path):
    """Return "ok", "missing" or "bad" for an MP3 (path inside the samples folder)."""
    full = SAMPLE_FOLDER + path
    try:
        decoder = load(1, full)
    except OSError:
        return "missing"
    except (ValueError, RuntimeError) as error:
        print("Can't read:", full, error)
        return "bad"
    if right_format(decoder):
        return "ok"
    print("Wrong format: %s is %d Hz, %d channel(s). Needs %d Hz, %s."
          % (full, decoder.sample_rate, decoder.channel_count, SAMPLE_RATE,
             "mono or stereo" if MONO_OK else "stereo"))
    return "bad"


def read_scene(scene_path, folder):
    """Scene lines: "file name, volume 0-100, loop / once / random 20-60"."""
    sounds = []
    problem = False
    steady = 0
    try:
        with open(SAMPLE_FOLDER + scene_path, "r") as scene_file:
            for line in scene_file:
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                parts = [part.strip() for part in line.split(",")]
                volume = parts[1] if len(parts) > 1 else "100"
                level = min(100, int(volume)) / 100 if volume.isdigit() else 1.0
                mode_words = parts[2].lower().replace("-", " ").split() if len(parts) > 2 else []
                mode = mode_words[0] if mode_words else "once"
                low, high = 20, 60
                if mode == "random":
                    numbers = [int(w) for w in mode_words[1:] if w.isdigit()]
                    if numbers:
                        low = numbers[0]
                        high = numbers[1] if len(numbers) > 1 else numbers[0]
                elif mode in ("loop", "yes", "y", "on", "1"):
                    mode = "loop"
                else:
                    mode = "once"
                path = folder + parts[0]
                result = check_file(path)
                if result == "missing" and folder:
                    path = parts[0]  # not in the bank folder: try /samples itself
                    result = check_file(path)
                if result != "ok":
                    if result == "missing":
                        print("Not found:", SAMPLE_FOLDER + path)
                    problem = True
                    continue
                if mode != "random":
                    steady += 1
                    if steady > VOICES:
                        print("Scene %s: only %d sounds can play at once" % (scene_path, VOICES))
                        continue
                sounds.append((path, level, mode, low, max(low, high)))
    except OSError:
        problem = True
    return sounds, problem


bad = set()
for bank_number, bank in enumerate(BANKS):
    for i, b in enumerate(bank):
        if b is None or b.get("checked"):
            continue
        b["checked"] = True  # shared buttons are checked once
        if b["kind"] in ("stop", "volup", "voldown", "bank", "duck"):
            continue
        good = []
        had_problem = False
        if b["kind"] == "scene":
            b["sounds"], had_problem = read_scene(b["files"][0], b["folder"])
            good = b["sounds"]
        else:
            for path in b["files"]:
                result = check_file(path)
                if result == "ok":
                    good.append(path)
                elif result == "missing":
                    print("Not found:", SAMPLE_FOLDER + path)
                else:
                    had_problem = True
            b["files"] = good
        if had_problem and not good:
            b["bad"] = True
        elif not good:
            b["empty"] = True
gc.collect()

cur_bank = 0


def B(slot):
    """The button for a (bank, button number) slot."""
    b = BANKS[slot[0]][slot[1]]
    return None if b is None or b.get("empty") else b


def blink_bad(indexes, times=3):
    """Blink buttons whose files can't be played."""
    for _ in range(times):
        for i in indexes:
            trellis.pixels[key_of(i)] = BAD_FILE_COLOR
        time.sleep(0.25)
        for i in indexes:
            trellis.pixels[key_of(i)] = 0
        time.sleep(0.25)


# ---------------------------------------------------------------------------
# Mixer: voice 0 = background music, the rest = sound effects.
# A scene can use all voices at once.
# ---------------------------------------------------------------------------
mixer = audiomixer.Mixer(voice_count=VOICES,
                         sample_rate=SAMPLE_RATE,
                         channel_count=CHANNELS,
                         bits_per_sample=16,
                         samples_signed=True,
                         buffer_size=2048)
audio.play(mixer)

playing = {}           # voice -> slot (bank, button) playing on it
looping = set()        # voices that loop
started = []           # effect voices, oldest first
fading = set()         # voices fading out, stopped when silent
fast = set()           # voices fading out quickly (hold sounds let go)
held_play = {}         # key -> voice for "hold" sounds playing while held
talk = 1.0             # push-to-duck share, 1.0 = normal
level_now = [0.0] * VOICES   # each voice's current volume (before master)
level_want = [0.0] * VOICES  # each voice's normal volume
level_out = [-1.0] * VOICES  # what the mixer was last told
last_file = {}         # slot -> file played last time (so variants don't repeat)
holds = {}             # key -> (voice, slot, press time) waiting to see if it's held
pending = None         # ("music" or "scene", slot) to start once voices are free
scene_on = None        # slot of the scene that's on
extras = []            # scene random sounds: [due time, path, level, low, high]
master = MASTER_START
last_press = time.monotonic()
dimmed = False
for v in range(VOICES):
    mixer.voice[v].level = 0


def kind_on(voice):
    b = B(playing[voice]) if voice in playing else None
    return b["kind"] if b else None


def scale(color, share):
    return ((int(((color >> 16) & 255) * share) << 16)
            | (int(((color >> 8) & 255) * share) << 8)
            | int((color & 255) * share))


def button_color(index, share=1.0):
    slot = (cur_bank, index)
    b = B(slot)
    if b is None:
        return 0
    if b.get("bad"):
        return 0
    if b["kind"] == "bank":
        return BANK_COLORS[cur_bank % len(BANK_COLORS)]
    voices = [v for v in playing if playing[v] == slot]
    if b["kind"] == "effect" and any(v in looping for v in voices):
        return scale(LOOP_COLOR, share)
    if voices or slot == scene_on:
        return scale(PLAYING_COLOR, share)
    return b["color"]


def light(slot):
    if slot is not None and slot[0] == cur_bank:
        trellis.pixels[key_of(slot[1])] = button_color(slot[1])


def redraw_all():
    for i in range(32):
        trellis.pixels[key_of(i)] = button_color(i)


def pick_file(slot):
    files = B(slot)["files"]
    choices = [f for f in files if f != last_file.get(slot)] or files
    path = random.choice(choices)
    last_file[slot] = path
    return path


def start(voice, slot, loop=None, path=None, level=None, fade_in=False):
    """Play a sound on a voice. Returns True if it started."""
    b = B(slot)
    if path is None:
        path = pick_file(slot)
    if loop is None:
        name = path.rsplit("/", 1)[-1]
        stem = name.rsplit(".", 1)[0].lower()
        loop = stem.endswith("loop") or "loop" in [w.lower() for w in name_words(name)]
    if level is None:
        level = b["level"]
    first = 0.0 if fade_in else level
    mixer.voice[voice].level = first * master * talk  # set before playing: no volume blip
    try:
        decoder = load(voice, SAMPLE_FOLDER + path)
        mixer.play(decoder, voice=voice, loop=loop)
    except OSError:
        return False  # file was removed
    except (ValueError, RuntimeError) as error:
        print("Can't play:", path, error)
        if path in b["files"]:
            b["files"].remove(path)
            if not b["files"]:
                b["bad"] = True
        light(slot)
        return False
    playing[voice] = slot
    fading.discard(voice)
    fast.discard(voice)
    looping.discard(voice)
    level_want[voice] = level
    level_now[voice] = first
    level_out[voice] = first * master * talk
    if voice != MUSIC_VOICE:
        if voice in started:
            started.remove(voice)
        started.append(voice)
    if loop:
        looping.add(voice)
    light(slot)
    return True


def stop(voice):
    mixer.stop_voice(voice)
    slot = playing.pop(voice, None)
    looping.discard(voice)
    fading.discard(voice)
    fast.discard(voice)
    if voice in started:
        started.remove(voice)
    light(slot)


def fade_out(voices):
    for v in voices:
        if v in playing:
            fading.add(v)


def end_scene():
    global scene_on, extras
    old = scene_on
    scene_on = None
    extras = []
    light(old)


def press_music(slot):
    global pending
    if pending == ("music", slot):
        pending = None  # pressed again while waiting: cancel it
    elif playing.get(MUSIC_VOICE) == slot and MUSIC_VOICE not in fading:
        fade_out([MUSIC_VOICE])  # same music again: fade it out
    else:
        fade_out([MUSIC_VOICE])  # fade out what's there, then start this
        pending = ("music", slot)


def press_scene(slot):
    global pending
    if pending == ("scene", slot):
        pending = None
    elif scene_on == slot:
        end_scene()  # scene off
        fade_out([v for v in playing if playing[v] == slot])
    else:
        end_scene()
        fade_out(list(playing))  # crossfade: everything out, then the scene in
        pending = ("scene", slot)


def start_pending(now):
    """Start waiting music or scene once its voices are free."""
    global pending, scene_on, extras
    if pending is None:
        return
    what, slot = pending
    if what == "music" and MUSIC_VOICE not in playing:
        pending = None
        start(MUSIC_VOICE, slot, fade_in=True)
    elif what == "scene" and not playing:
        pending = None
        scene_on = slot
        voice = 0
        for path, level, mode, low, high in B(slot)["sounds"]:
            if mode == "random":
                extras.append([now + random.uniform(low, high), path, level, low, high])
            else:
                start(voice, slot, loop=(mode == "loop"), path=path, level=level, fade_in=True)
                voice += 1
        light(slot)


def play_extras(now):
    """A scene's random sounds: play each when its time comes, if a voice is free."""
    for extra in extras:
        if now >= extra[0]:
            extra[0] = now + random.uniform(extra[3], extra[4])
            free = [v for v in EFFECT_VOICE_LIST if v not in playing]
            if free:
                start(free[0], scene_on, loop=False, path=extra[1], level=extra[2])


def press_effect(key, slot):
    for v in EFFECT_VOICE_LIST:
        if playing.get(v) == slot:
            if v in looping and not B(slot)["hold"]:
                stop(v)       # tap a looping effect to stop it
                return
            voice = v         # same effect again: restart it
            break
    else:
        free = [v for v in EFFECT_VOICE_LIST if v not in playing]
        voice = free[0] if free else started[0]  # all busy: replace the oldest
    if voice in playing:
        stop(voice)
    gc.collect()
    if B(slot)["hold"]:
        if start(voice, slot, loop=True):  # plays only while held
            held_play[key] = voice
    elif start(voice, slot, loop=False):
        holds[key] = (voice, slot, time.monotonic())


def stop_all():
    global pending
    pending = None
    end_scene()
    fade_out(list(playing))


redraw_all()
blink_bad([i for i in range(32) if BANKS[0][i] is not None and BANKS[0][i].get("bad")])
redraw_all()

current_press = set(trellis.pressed_keys)  # ignore a button held from the intro
next_pulse = 0.0
while True:
    pressed = set(trellis.pressed_keys)
    now = time.monotonic()

    new_keys = pressed - current_press
    if new_keys:
        last_press = now
        if dimmed:
            dimmed = False
            trellis.pixels.brightness = BRIGHTNESS
    for key in new_keys:
        index = key[1] * 8 + key[0]
        slot = (cur_bank, index)
        b = B(slot)
        if b is None:
            continue
        kind = b["kind"]
        if b.get("bad"):
            blink_bad([index], times=1)
        elif kind == "stop":
            stop_all()
        elif kind == "bank":
            cur_bank = (cur_bank + 1) % len(BANKS)
            holds.clear()
            redraw_all()
        elif kind == "duck":
            pass  # works while held, see push-to-duck below
        elif kind in ("volup", "voldown"):
            change = MASTER_STEP if kind == "volup" else -MASTER_STEP
            master = min(1.0, max(0.0, master + change))
            print("Volume: %d%%" % round(master * 100))
        elif kind == "scene":
            press_scene(slot)
        elif kind == "music":
            press_music(slot)
        else:
            press_effect(key, slot)

    # "hold" sounds fade out when their button is let go
    for key in list(held_play):
        if key not in pressed:
            voice = held_play.pop(key)
            fading.add(voice)
            fast.add(voice)

    # Push-to-duck: everything drops low while a duck button is held
    talking = any(B((cur_bank, k[1] * 8 + k[0])) is not None
                  and B((cur_bank, k[1] * 8 + k[0]))["kind"] == "duck" for k in pressed)
    talk_target = TALK_SHARE if talking else 1.0
    if talk < talk_target:
        talk = min(talk_target, talk + FADE_STEP * 4)
    elif talk > talk_target:
        talk = max(talk_target, talk - FADE_STEP * 4)

    # Held effect buttons turn into loops
    for key in list(holds):
        voice, slot, pressed_at = holds[key]
        if key not in pressed:
            del holds[key]
        elif now - pressed_at >= HOLD_TIME:
            del holds[key]
            if playing.get(voice) == slot:
                try:
                    mixer.voice[voice].loop = True
                    looping.add(voice)
                    light(slot)
                    continue
                except AttributeError:
                    stop(voice)  # older CircuitPython: restart it as a loop
            elif voice in playing:
                stop(voice)
            start(voice, slot, loop=True)

    # Sounds that ended: put the light back, or play the next playlist track
    for v in list(playing):
        if not mixer.voice[v].playing:
            slot = playing[v]
            b = B(slot)
            next_track = (v == MUSIC_VOICE and v not in fading and pending is None
                          and b is not None and b["kind"] == "music" and len(b["files"]) > 1)
            stop(v)
            if next_track:
                start(MUSIC_VOICE, slot, fade_in=True)

    # Fades, the music dip and overall volume
    dip = any(v in playing and v not in looping and v not in fading
              and kind_on(v) == "effect" for v in EFFECT_VOICE_LIST)
    for v in list(playing):
        step = RELEASE_FADE if v in fast else FADE_STEP
        if v in fading:
            target = 0.0
        else:
            target = level_want[v]
            if v == MUSIC_VOICE and dip:
                target *= DUCK_SHARE
        if level_now[v] < target:
            level_now[v] = min(target, level_now[v] + step)
        elif level_now[v] > target:
            level_now[v] = max(target, level_now[v] - step)
        out = level_now[v] * master * talk
        if out != level_out[v]:
            mixer.voice[v].level = out
            level_out[v] = out
        if v in fading and level_now[v] == 0:
            stop(v)
    start_pending(now)
    if scene_on is not None:
        play_extras(now)

    # Living lights: playing buttons pulse, and the board dims when idle
    if PULSE and now >= next_pulse:
        next_pulse = now + 0.05
        share = 0.55 + 0.45 * math.sin(now * 4)
        for slot in set(playing.values()) | ({scene_on} if scene_on else set()):
            if slot[0] == cur_bank:
                trellis.pixels[key_of(slot[1])] = button_color(slot[1], share)
    if IDLE_MINUTES and not dimmed and now - last_press > IDLE_MINUTES * 60:
        dimmed = True
        trellis.pixels.brightness = IDLE_BRIGHTNESS

    time.sleep(0.01)  # small delay helps with button bounce
    current_press = pressed
