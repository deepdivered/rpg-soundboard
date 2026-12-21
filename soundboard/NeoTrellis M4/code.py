# SPDX-FileCopyrightText: 2018 Limor Fried for Adafruit Industries
# SPDX-License-Identifier: MIT
# Enhanced by Israel Perez
# MP3 version: buttons set by file name, music fades and ducking,
# random variants, stop-all button, hold to loop

import os
import gc
import sys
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

# --- Timing ---
FADE_STEP = 0.01      # Fade speed for music fade in, fade out and dips.
                      # 0.01 = about 1 second fade. 0.005 = slower, 0.02 = faster.
HOLD_TIME = 0.6       # Seconds to hold an effect button before it loops (try 0.4 to 1.0).

# --- How many sounds at once ---
EFFECT_VOICES = 2     # Effects that can play at the same time over the music.
                      # Set 1 if playback stutters. 3 may work but is untested.

# --- Button lights ---
BRIGHTNESS = 0.1      # Light brightness. 0.05 = dim, 0.3 = bright (higher uses more power).
EFFECT_COLOR = ORANGE # Effect buttons with no color word in the file name.
MUSIC_COLOR = PURPLE  # Music buttons with no color word in the file name.
STOP_COLOR = RED      # Stop-all button with no color word in the file name.
SCENE_COLOR = GREEN   # Scene buttons with no color word in the file name.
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
NOT_COLORS = ("BLACK", "WHITE")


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
# Several files with the same number: a random one plays each press.
# A file like "32 stop.txt" makes that button stop everything.
# A file like "31 scene tavern.txt" makes that button a scene: it starts up
# to 3 sounds at once. One line per sound: file name, volume, loop or once
#   29 bgm_tavern loop.mp3, 60, loop
#   crowd.mp3, 40, loop
#   door.mp3, 90, once
# If no file starts with a number, soundboard.txt is used instead.
# ---------------------------------------------------------------------------
def name_words(name):
    stem = name.rsplit(".", 1)[0]
    return stem.replace("_", " ").replace("-", " ").split()


def numbered_buttons():
    """Buttons from file names that start with 01-32, or None if there are none."""
    try:
        names = sorted(os.listdir(SAMPLE_FOLDER))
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
        if not is_mp3 and "stop" not in lower and "scene" not in lower:
            continue
        button = found[number - 1]
        if button is None:
            if not is_mp3:
                kind = "scene" if "scene" in lower else "stop"
            elif "bgm_" in name.lower():
                kind = "music"
            else:
                kind = "effect"
            button = {"files": [], "color": None, "level": None, "kind": kind}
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
            button["files"].append(name)
        elif button["kind"] == "scene" and "scene" in lower and not button["files"]:
            button["files"].append(name)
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
                                "level": None,
                                "kind": "music" if name.startswith("bgm_") else "effect"})
    except OSError:
        print("No numbered files in", SAMPLE_FOLDER, "and no soundboard.txt")
    return buttons


BUTTONS = numbered_buttons()
if BUTTONS is None:
    BUTTONS = soundboard_txt_buttons()
BUTTONS = (BUTTONS + [None] * 32)[:32]

for b in BUTTONS:
    if b is None:
        continue
    if b["color"] is None:
        b["color"] = {"music": MUSIC_COLOR, "stop": STOP_COLOR,
                      "scene": SCENE_COLOR}.get(b["kind"], EFFECT_COLOR)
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
# Check every file: light good buttons, note missing or wrong-format files
# ---------------------------------------------------------------------------
def check_file(name):
    """Return "ok", "missing" or "bad" for an MP3 in the samples folder."""
    path = SAMPLE_FOLDER + name
    try:
        decoder = load(1, path)
    except OSError:
        print("Not found:", path)
        return "missing"
    except (ValueError, RuntimeError) as error:
        print("Can't read:", path, error)
        return "bad"
    if right_format(decoder):
        return "ok"
    print("Wrong format: %s is %d Hz, %d channel(s). Needs %d Hz, %s."
          % (path, decoder.sample_rate, decoder.channel_count, SAMPLE_RATE,
             "mono or stereo" if MONO_OK else "stereo"))
    return "bad"


def read_scene(name):
    """Scene file lines: "file name, volume 0-100, loop or once"."""
    sounds = []
    problem = False
    try:
        with open(SAMPLE_FOLDER + name, "r") as scene_file:
            for line in scene_file:
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                parts = [part.strip() for part in line.split(",")]
                volume = parts[1] if len(parts) > 1 else "100"
                level = min(100, int(volume)) / 100 if volume.isdigit() else 1.0
                loop = len(parts) > 2 and parts[2].lower() in ("loop", "yes", "y", "on", "1")
                result = check_file(parts[0])
                if result == "ok":
                    sounds.append((parts[0], level, loop))
                else:
                    problem = True
    except OSError:
        problem = True
    voices = 1 + EFFECT_VOICES
    if len(sounds) > voices:
        print("Scene %s has %d sounds, only the first %d play" % (name, len(sounds), voices))
    return sounds[:voices], problem


bad = []
for i, b in enumerate(BUTTONS):
    if b is None:
        continue
    if b["kind"] == "stop":
        trellis.pixels[key_of(i)] = b["color"]
        continue
    good = []
    had_problem = False
    if b["kind"] == "scene":
        b["sounds"], had_problem = read_scene(b["files"][0])
        good = b["sounds"]
    else:
        for name in b["files"]:
            result = check_file(name)
            if result == "ok":
                good.append(name)
            elif result == "bad":
                had_problem = True
        b["files"] = good
    if good:
        trellis.pixels[key_of(i)] = b["color"]
    elif had_problem:
        bad.append(i)
    else:
        BUTTONS[i] = None  # nothing found for this button
gc.collect()


def blink_bad(indexes, times=3):
    """Blink buttons whose files can't be played."""
    for _ in range(times):
        for i in indexes:
            trellis.pixels[key_of(i)] = BAD_FILE_COLOR
        time.sleep(0.25)
        for i in indexes:
            trellis.pixels[key_of(i)] = 0
        time.sleep(0.25)


if bad:
    blink_bad(bad)

# ---------------------------------------------------------------------------
# Mixer: voice 0 = background music, the rest = sound effects.
# A scene uses all voices at once.
# ---------------------------------------------------------------------------
VOICES = 1 + EFFECT_VOICES
mixer = audiomixer.Mixer(voice_count=VOICES,
                         sample_rate=SAMPLE_RATE,
                         channel_count=CHANNELS,
                         bits_per_sample=16,
                         samples_signed=True,
                         buffer_size=2048)
audio.play(mixer)

playing = {}           # voice -> button playing on it
looping = set()        # effect voices that loop (held buttons or scene loops)
started = []           # effect voices, oldest first
fading = set()         # voices fading out, stopped when silent
level_now = [0.0] * VOICES   # each voice's current volume
level_want = [0.0] * VOICES  # each voice's normal volume
last_file = {}         # button -> file played last time (so variants don't repeat)
holds = {}             # key -> (voice, button, press time) waiting to see if it's held
pending = None         # ("music" or "scene", button) to start once voices are free
for v in range(VOICES):
    mixer.voice[v].level = 0


def kind_on(voice):
    return BUTTONS[playing[voice]]["kind"] if voice in playing else None


def light(index):
    """Show a button's state: playing, looping or its own color."""
    if index is None or BUTTONS[index] is None:
        return
    voices = [v for v in playing if playing[v] == index]
    if BUTTONS[index]["kind"] == "effect" and any(v in looping for v in voices):
        color = LOOP_COLOR
    elif voices:
        color = PLAYING_COLOR
    else:
        color = BUTTONS[index]["color"]
    trellis.pixels[key_of(index)] = color


def pick_file(index):
    files = BUTTONS[index]["files"]
    choices = [f for f in files if f != last_file.get(index)] or files
    name = random.choice(choices)
    last_file[index] = name
    return name


def start(voice, index, loop=None, name=None, level=None, fade_in=False):
    """Play a sound on a voice. Returns True if it started."""
    if name is None:
        name = pick_file(index)
    if loop is None:
        stem = name.rsplit(".", 1)[0].lower()
        loop = stem.endswith("loop") or "loop" in [w.lower() for w in name_words(name)]
    if level is None:
        level = BUTTONS[index]["level"]
    try:
        decoder = load(voice, SAMPLE_FOLDER + name)
        mixer.play(decoder, voice=voice, loop=loop)
    except OSError:
        return False  # file was removed
    except (ValueError, RuntimeError) as error:
        print("Can't play:", name, error)
        if name in BUTTONS[index]["files"]:
            BUTTONS[index]["files"].remove(name)
            if not BUTTONS[index]["files"]:
                bad.append(index)
        blink_bad([index], times=1)
        light(index)
        return False
    playing[voice] = index
    fading.discard(voice)
    level_want[voice] = level
    level_now[voice] = 0.0 if fade_in else level
    mixer.voice[voice].level = level_now[voice]
    if voice != MUSIC_VOICE:
        if voice in started:
            started.remove(voice)
        started.append(voice)
    if loop:
        looping.add(voice)
    light(index)
    return True


def stop(voice):
    mixer.stop_voice(voice)
    index = playing.pop(voice, None)
    looping.discard(voice)
    fading.discard(voice)
    if voice in started:
        started.remove(voice)
    light(index)


def fade_out(voices):
    for v in voices:
        if v in playing:
            fading.add(v)


def press_music(index):
    global pending
    if pending == ("music", index):
        pending = None  # pressed again while waiting: cancel it
    elif playing.get(MUSIC_VOICE) == index and MUSIC_VOICE not in fading:
        fade_out([MUSIC_VOICE])  # same music again: fade it out
    else:
        fade_out([MUSIC_VOICE])  # fade out what's there, then start this
        pending = ("music", index)


def press_scene(index):
    global pending
    if pending == ("scene", index):
        pending = None
    elif index in playing.values():
        fade_out([v for v in playing if playing[v] == index])  # scene off
    else:
        fade_out(list(playing))  # crossfade: everything out, then the scene in
        pending = ("scene", index)


def start_pending():
    """Start waiting music or scene once its voices are free."""
    global pending
    if pending is None:
        return
    what, index = pending
    if what == "music" and MUSIC_VOICE not in playing:
        pending = None
        start(MUSIC_VOICE, index, fade_in=True)
    elif what == "scene" and not playing:
        pending = None
        for voice, (name, level, loop) in enumerate(BUTTONS[index]["sounds"]):
            start(voice, index, loop=loop, name=name, level=level, fade_in=True)


def press_effect(key, index):
    for v in EFFECT_VOICE_LIST:
        if playing.get(v) == index:
            if v in looping:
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
    if start(voice, index, loop=False):
        holds[key] = (voice, index, time.monotonic())


def stop_all():
    global pending
    pending = None
    fade_out(list(playing))


current_press = set(trellis.pressed_keys)  # ignore a button held from the intro
while True:
    pressed = set(trellis.pressed_keys)
    now = time.monotonic()

    for key in pressed - current_press:
        index = key[1] * 8 + key[0]
        b = BUTTONS[index]
        if b is None:
            continue
        if index in bad:
            blink_bad([index], times=1)
        elif b["kind"] == "stop":
            stop_all()
        elif b["kind"] == "scene":
            press_scene(index)
        elif b["kind"] == "music":
            press_music(index)
        else:
            press_effect(key, index)

    # Held effect buttons turn into loops
    for key in list(holds):
        voice, index, pressed_at = holds[key]
        if key not in pressed:
            del holds[key]
        elif now - pressed_at >= HOLD_TIME:
            del holds[key]
            if playing.get(voice) == index:
                try:
                    mixer.voice[voice].loop = True
                    looping.add(voice)
                    light(index)
                    continue
                except AttributeError:
                    stop(voice)  # older CircuitPython: restart it as a loop
            elif voice in playing:
                stop(voice)
            start(voice, index, loop=True)

    # Put each button's color back when its own sound ends
    for v in list(playing):
        if not mixer.voice[v].playing:
            stop(v)

    # Fades and the music dip
    dip = any(v in playing and v not in looping and v not in fading
              and kind_on(v) == "effect" for v in EFFECT_VOICE_LIST)
    for v in list(playing):
        if v in fading:
            target = 0.0
        else:
            target = level_want[v]
            if v == MUSIC_VOICE and dip:
                target *= DUCK_SHARE
        if level_now[v] != target:
            if level_now[v] < target:
                level_now[v] = min(target, level_now[v] + FADE_STEP)
            else:
                level_now[v] = max(target, level_now[v] - FADE_STEP)
            mixer.voice[v].level = level_now[v]
        if v in fading and level_now[v] == 0:
            stop(v)
    start_pending()

    time.sleep(0.01)  # small delay helps with button bounce
    current_press = pressed
