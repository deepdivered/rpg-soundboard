# SPDX-FileCopyrightText: 2018 Limor Fried for Adafruit Industries
# SPDX-License-Identifier: MIT
# Enhanced by Israel Perez
# MP3 version: stereo, music ducking, safe handling of wrong-format files

import os
import time
import gc
import sys
import board
import audioio
import audiomixer
import audiomp3
import adafruit_fancyled.adafruit_fancyled as fancy
import adafruit_trellism4

import color_names
from color_names import *  # pylint: disable=wildcard-import,unused-wildcard-import

# ---------------------------------------------------------------------------
# Settings you can change
# ---------------------------------------------------------------------------
SAMPLE_FOLDER = "/samples/"   # folder that holds the MP3s
SAMPLE_RATE = 22050           # every MP3 in /samples must use this rate
EFFECT_VOICES = 2             # sound effects that can play at once (set 1 if it stutters)

MUSIC_LEVEL = 0.5             # background music volume (0.0 to 1.0)
DUCK_LEVEL = 0.2              # music volume while a sound effect plays
EFFECT_LEVEL = 1.0            # sound effect volume
FADE_STEP = 0.04              # how fast the music dips and comes back

BRIGHTNESS = 0.1              # button light brightness
PLAYING_COLOR = WHITE         # button color while its sound plays
BAD_FILE_COLOR = RED          # bad files blink this color
INTRO_SWIRL = [RED, GREEN, BLUE]  # colors for the welcome swirl
EFFECT_COLOR = ORANGE         # button color for effects with no color in the name
MUSIC_COLOR = PURPLE          # button color for music with no color in the name

CHANNELS = 2                  # output is stereo: one channel per speaker
# CircuitPython 10 and newer play mono MP3s on both speakers.
# Older versions need stereo MP3s.
MONO_OK = sys.implementation.version[0] >= 10
MUSIC_VOICE = 0
EFFECT_VOICE_LIST = list(range(1, 1 + EFFECT_VOICES))


def key_of(index):
    """Button position (x, y) for a sample number."""
    return (index % 8, index // 8)


trellis = adafruit_trellism4.TrellisM4Express(rotation=0)
trellis.pixels.brightness = BRIGHTNESS

# One stereo output for everything
audio = audioio.AudioOut(board.A1, right_channel=board.A0)

# Which sound goes on which button
#
# Easy way: start each file name in /samples with its button number,
# 01 to 32 (left to right, top row first). A color name after the
# number is optional:  "05 RED cannon hit.mp3", "29 bgm_tavern-loop.mp3"
# If no file starts with a number, soundboard.txt is used instead.
# ---------------------------------------------------------------------------
def is_music(name):
    return "bgm_" in name.lower()


def numbered_samples():
    """Buttons from file names that start with 01-32, or None if there are none."""
    try:
        names = sorted(os.listdir(SAMPLE_FOLDER))
    except OSError:
        return None
    found = [None] * 32
    any_found = False
    for name in names:
        if name.startswith(".") or not name.lower().endswith(".mp3"):
            continue
        if len(name) < 3 or not name[:2].isdigit():
            continue
        button = int(name[:2])
        if not 1 <= button <= 32:
            continue
        if found[button - 1] is not None:
            print("Two files for button %d, using %s" % (button, found[button - 1][0]))
            continue
        words = name[2:].replace("_", " ").replace("-", " ").split()
        color = getattr(color_names, words[0].upper(), None) if words else None
        if color is None or color == BLACK:
            color = MUSIC_COLOR if is_music(name) else EFFECT_COLOR
        found[button - 1] = (name, color)
        any_found = True
    return found if any_found else None


def soundboard_txt_samples():
    """Buttons from soundboard.txt: one line per button, "file.mp3, COLOR" or "pass"."""
    samples = []
    try:
        with open("soundboard.txt", "r") as layout:
            for line in layout:
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                if line == "pass":
                    samples.append(None)
                else:
                    name, color = line.split(",", 1)
                    samples.append((name.strip(), eval(color.strip())))  # pylint: disable=eval-used
    except OSError:
        print("No numbered files in", SAMPLE_FOLDER, "and no soundboard.txt")
    return samples


SAMPLES = numbered_samples()
if SAMPLES is None:
    SAMPLES = soundboard_txt_samples()
SAMPLES = SAMPLES[:32]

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
        # Newer CircuitPython: the decoder opens the file itself
        decoder.open(path)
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
# Check every sample: light good ones, note missing or wrong-format ones
# ---------------------------------------------------------------------------
bad = []
for i, sample in enumerate(SAMPLES):
    if sample is None:
        continue
    path = SAMPLE_FOLDER + sample[0]
    try:
        decoder = load(1, path)
    except OSError:
        print("Not found:", path)
        continue
    except (ValueError, RuntimeError) as error:
        print("Can't read:", path, error)
        bad.append(i)
        continue
    if right_format(decoder):
        trellis.pixels[key_of(i)] = sample[1]
    else:
        print("Wrong format: %s is %d Hz, %d channel(s). Needs %d Hz, %s."
              % (path, decoder.sample_rate, decoder.channel_count, SAMPLE_RATE,
                 "mono or stereo" if MONO_OK else "stereo"))
        bad.append(i)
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
music_level = MUSIC_LEVEL
mixer.voice[MUSIC_VOICE].level = music_level
for v in EFFECT_VOICE_LIST:
    mixer.voice[v].level = EFFECT_LEVEL

playing = {}   # voice number -> sample number playing on it
started = []   # effect voices, oldest first


def light(index, on):
    trellis.pixels[key_of(index)] = PLAYING_COLOR if on else SAMPLES[index][1]


def stop(voice):
    mixer.stop_voice(voice)
    index = playing.pop(voice, None)
    if voice in started:
        started.remove(voice)
    if index is not None and index not in playing.values():
        light(index, False)


def pick_voice(index, music):
    """Choose the voice for a press. Returns (voice, stop_only)."""
    if music:
        return MUSIC_VOICE, playing.get(MUSIC_VOICE) == index
    for v in EFFECT_VOICE_LIST:      # same effect again: restart it
        if playing.get(v) == index:
            return v, False
    for v in EFFECT_VOICE_LIST:      # a free voice
        if v not in playing:
            return v, False
    return started[0], False         # all busy: replace the oldest effect


current_press = set(trellis.pressed_keys)  # ignore a button held from the intro
while True:
    pressed = set(trellis.pressed_keys)

    for key in pressed - current_press:
        index = key[1] * 8 + key[0]
        if index >= len(SAMPLES) or SAMPLES[index] is None:
            continue
        if index in bad:
            blink_bad([index], times=1)
            continue

        name = SAMPLES[index][0]
        music_file = is_music(name)
        voice, stop_only = pick_voice(index, music_file)
        if voice in playing:
            stop(voice)
        if stop_only:
            continue  # pressing the playing music again stops it
        gc.collect()

        try:
            decoder = load(voice, SAMPLE_FOLDER + name)
            loop = music_file and name.rsplit(".", 1)[0].lower().endswith("loop")
            mixer.play(decoder, voice=voice, loop=loop)
        except OSError:
            continue  # file was removed
        except (ValueError, RuntimeError) as error:
            print("Can't play:", name, error)
            bad.append(index)
            blink_bad([index], times=1)
            continue

        playing[voice] = index
        if voice != MUSIC_VOICE:
            started.append(voice)
        light(index, True)

    # Put each button's color back when its own sound ends
    for v in list(playing):
        if not mixer.voice[v].playing:
            stop(v)

    # Ducking: music dips while any effect plays, then fades back up
    effect_on = any(v != MUSIC_VOICE for v in playing)
    target = DUCK_LEVEL if effect_on else MUSIC_LEVEL
    if music_level != target:
        if music_level < target:
            music_level = min(target, music_level + FADE_STEP)
        else:
            music_level = max(target, music_level - FADE_STEP)
        mixer.voice[MUSIC_VOICE].level = music_level

    time.sleep(0.01)  # small delay helps with button bounce
    current_press = pressed
