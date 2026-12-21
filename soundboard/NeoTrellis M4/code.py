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
        if not is_mp3 and "stop" not in lower:
            continue
        button = found[number - 1]
        if button is None:
            if not is_mp3:
                kind = "stop"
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
        if is_mp3 and button["kind"] != "stop":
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
        b["color"] = {"music": MUSIC_COLOR, "stop": STOP_COLOR}.get(b["kind"], EFFECT_COLOR)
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
bad = []
for i, b in enumerate(BUTTONS):
    if b is None:
        continue
    if b["kind"] == "stop":
        trellis.pixels[key_of(i)] = b["color"]
        continue
    good = []
    had_problem = False
    for name in b["files"]:
        path = SAMPLE_FOLDER + name
        try:
            decoder = load(1, path)
        except OSError:
            print("Not found:", path)
            continue
        except (ValueError, RuntimeError) as error:
            print("Can't read:", path, error)
            had_problem = True
            continue
        if right_format(decoder):
            good.append(name)
        else:
            print("Wrong format: %s is %d Hz, %d channel(s). Needs %d Hz, %s."
                  % (path, decoder.sample_rate, decoder.channel_count, SAMPLE_RATE,
                     "mono or stereo" if MONO_OK else "stereo"))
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
# Mixer: voice 0 = background music, the rest = sound effects
# ---------------------------------------------------------------------------
mixer = audiomixer.Mixer(voice_count=1 + EFFECT_VOICES,
                         sample_rate=SAMPLE_RATE,
                         channel_count=CHANNELS,
                         bits_per_sample=16,
                         samples_signed=True,
                         buffer_size=2048)
audio.play(mixer)
mixer.voice[MUSIC_VOICE].level = 0

playing = {}       # voice -> button playing on it
looping = set()    # effect voices that loop (held buttons)
started = []       # effect voices, oldest first
last_file = {}     # button -> file played last time (so variants don't repeat)
holds = {}         # key -> (voice, button, press time) waiting to see if it's held
music_level = 0.0
music_out = False  # music is fading out
music_next = None  # music button to start after the fade-out


def light(index):
    """Show a button's state: playing, looping or its own color."""
    if index is None or BUTTONS[index] is None:
        return
    voices = [v for v in playing if playing[v] == index]
    if any(v in looping for v in voices):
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


def start(voice, index, loop=None):
    """Play a button's sound on a voice. Returns True if it started."""
    name = pick_file(index)
    if loop is None:
        stem = name.rsplit(".", 1)[0].lower()
        loop = stem.endswith("loop") or "loop" in [w.lower() for w in name_words(name)]
    try:
        decoder = load(voice, SAMPLE_FOLDER + name)
        mixer.play(decoder, voice=voice, loop=loop)
    except OSError:
        return False  # file was removed
    except (ValueError, RuntimeError) as error:
        print("Can't play:", name, error)
        BUTTONS[index]["files"].remove(name)
        if not BUTTONS[index]["files"]:
            bad.append(index)
        blink_bad([index], times=1)
        light(index)
        return False
    playing[voice] = index
    if voice != MUSIC_VOICE:
        mixer.voice[voice].level = BUTTONS[index]["level"]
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
    if voice in started:
        started.remove(voice)
    light(index)


def start_music(index):
    global music_level
    music_level = 0.0
    mixer.voice[MUSIC_VOICE].level = 0
    start(MUSIC_VOICE, index)


def press_music(index):
    global music_out, music_next
    if MUSIC_VOICE not in playing:
        start_music(index)
    elif music_out:
        # already fading out: this press decides what comes next
        music_next = None if music_next == index else index
    else:
        music_out = True
        music_next = None if playing[MUSIC_VOICE] == index else index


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
    global music_out, music_next
    for v in EFFECT_VOICE_LIST:
        if v in playing:
            stop(v)
    if MUSIC_VOICE in playing:
        music_out = True
    music_next = None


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
    if MUSIC_VOICE not in playing:
        music_out = False
        if music_next is not None:
            index, music_next = music_next, None
            start_music(index)

    # Music fades: in at start, out on stop or switch, dips under effects
    if MUSIC_VOICE in playing:
        if music_out:
            target = 0.0
        else:
            target = BUTTONS[playing[MUSIC_VOICE]]["level"]
            if any(v in playing and v not in looping for v in EFFECT_VOICE_LIST):
                target *= DUCK_SHARE
        if music_level != target:
            if music_level < target:
                music_level = min(target, music_level + FADE_STEP)
            else:
                music_level = max(target, music_level - FADE_STEP)
            mixer.voice[MUSIC_VOICE].level = music_level
        if music_out and music_level == 0:
            stop(MUSIC_VOICE)
            music_out = False
            if music_next is not None:
                index, music_next = music_next, None
                start_music(index)

    time.sleep(0.01)  # small delay helps with button bounce
    current_press = pressed
