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
try:
    import json
except ImportError:
    json = None

try:
    import microcontroller  # its nvm memory keeps volumes set with Vol + / Vol -
    NVM = microcontroller.nvm
except (ImportError, AttributeError):
    NVM = None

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
MASTER_START = 0.8    # Overall volume of everything (the board has no master buttons:
                      # use the speaker's own knob).
MASTER_STEP = 0.1     # How much one press of Vol + / Vol - changes the last sound
                      # you pressed. The board remembers it, even after power off.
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
PLAY_MODE = "layer"   # How sounds stack up:
                      # "layer"   = every button plays on top of what's already playing,
                      #             music or effect, up to 3 sounds at once (1 + EFFECT_VOICES).
                      #             When all are busy, the oldest fades out to make room.
                      # "classic" = one music at a time (a new music crossfades), plus
                      #             EFFECT_VOICES effects on top.
                      # Scenes always replace everything.
FADES = True          # True = sounds fade in and out. False = start and stop at once.
                      # A "nofade" word in a file name turns fades off for that button,
                      # a "fade" word turns them on. "fadein" / "nofadein" and
                      # "fadeout" / "nofadeout" set the start and the end on their own.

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
INTRO_SWIRL = [RED, GREEN, BLUE]  # Colors of the welcome swirl and light shows. Use 2 or more.

# --- Light shows ---
WELCOME_SHOW = True   # True = a light show at power-on while welcome.mp3 plays
                      # (about 5 seconds if there's no welcome.mp3). Any press skips it.
IDLE_SHOW = True      # True = a light show after IDLE_MINUTES with no presses and
                      # nothing playing. A press stops it and does what the button does.
                      # It replaces dimming. False = the lights dim instead.
SHOW_EFFECTS = ["swirl", "rainbow", "sparkle", "wipe", "breathe"]
                      # The light effects the shows cycle through, about 8 seconds each.
                      # Remove any you don't like (keep at least one).

# --- Files ---
SAMPLE_FOLDER = "/samples/"  # Folder on the board that holds the MP3s.
SAMPLE_RATE = 22050          # Every MP3 must be this rate. Only change it if you
                             # convert all your files to a new rate too.

# ===========================================================================
# END OF SETTINGS. Nothing below needs editing.
# ===========================================================================

# ---------------------------------------------------------------------------
# soundboard.json (made by the soundboard builder app)
# If soundboard.json is on the board next to code.py, it sets every option
# and every button: the settings above and the file-name rules are not used.
# Delete soundboard.json to go back to file names (or soundboard.txt).
# ---------------------------------------------------------------------------
MUSIC_DIP = True      # music dips under effects
HOLD_TO_LOOP = True   # hold an effect button to loop it (a button's own setting wins)
HOLD_TO_PLAY = True   # "hold" effects play only while held
SHUFFLE = True        # random variants and shuffled playlists (off = in order);
                      # a button's own "random" / "inorder" word wins
PLAYLISTS = True      # music with several files plays them one after another
WELCOME = True        # play welcome.mp3 with the light swirl at power-on
SCENE_RANDOM = True   # scenes' "random" sounds
BLINK_BAD = True      # blink buttons whose files can't be played
USE_BANKS = True      # sound banks (off = bank 1 only)
IDLE_DIM = True       # dim the lights when idle

JSON_NUMBERS = {"music_level": "MUSIC_LEVEL", "effect_level": "EFFECT_LEVEL",
                "duck_share": "DUCK_SHARE", "master_start": "MASTER_START",
                "master_step": "MASTER_STEP", "talk_share": "TALK_SHARE",
                "fade_step": "FADE_STEP", "hold_time": "HOLD_TIME",
                "release_fade": "RELEASE_FADE", "effect_voices": "EFFECT_VOICES",
                "brightness": "BRIGHTNESS", "idle_minutes": "IDLE_MINUTES",
                "idle_brightness": "IDLE_BRIGHTNESS"}
JSON_SWITCHES = {"music_dip": "MUSIC_DIP", "fades": "FADES", "hold_to_loop": "HOLD_TO_LOOP",
                 "hold_to_play": "HOLD_TO_PLAY", "shuffle": "SHUFFLE",
                 "playlists": "PLAYLISTS", "welcome": "WELCOME",
                 "scene_random": "SCENE_RANDOM", "blink_bad": "BLINK_BAD",
                 "banks": "USE_BANKS", "pulse": "PULSE", "idle_dim": "IDLE_DIM",
                 "welcome_show": "WELCOME_SHOW", "idle_show": "IDLE_SHOW"}
SHOW_NAMES = ("swirl", "rainbow", "sparkle", "wipe", "breathe")
JSON_COLORS = {"effect": "EFFECT_COLOR", "music": "MUSIC_COLOR", "scene": "SCENE_COLOR",
               "stop": "STOP_COLOR", "volume": "VOLUME_COLOR", "duck": "DUCK_COLOR",
               "playing": "PLAYING_COLOR", "loop": "LOOP_COLOR", "bad_file": "BAD_FILE_COLOR"}
JSON_KINDS = ("effect", "music", "scene", "stop", "volup", "voldown", "duck", "bank")


def is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def color_value(value):
    """A color from soundboard.json: a name like "RED" or "#ff8800". None if not a color."""
    if is_number(value):
        return int(value)
    if not isinstance(value, str):
        return None
    text = value.strip()
    if text.startswith("#") and len(text) == 7:
        try:
            return int(text[1:], 16)
        except ValueError:
            return None
    color = getattr(color_names, text.upper(), None)
    return color if isinstance(color, int) else None


def read_setup():
    """soundboard.json as a dict, or None to use file names."""
    if json is None:
        return None
    try:
        with open("soundboard.json", "r") as setup_file:
            setup = json.load(setup_file)
    except OSError:
        return None  # no soundboard.json
    except ValueError as error:
        print("soundboard.json has a mistake, using file names instead:", error)
        return None
    if not isinstance(setup, dict) or not isinstance(setup.get("banks"), list):
        print("soundboard.json has no banks list, using file names instead")
        return None
    return setup


SETUP = read_setup()
if SETUP is not None:
    here = globals()
    numbers = SETUP.get("settings")
    if isinstance(numbers, dict):
        for json_key, setting in JSON_NUMBERS.items():
            if is_number(numbers.get(json_key)):
                here[setting] = numbers[json_key]
    switches = SETUP.get("options")
    if isinstance(switches, dict):
        for json_key, setting in JSON_SWITCHES.items():
            if isinstance(switches.get(json_key), bool):
                here[setting] = switches[json_key]
        if switches.get("play_mode") in ("layer", "classic"):
            PLAY_MODE = switches["play_mode"]
        if isinstance(switches.get("show_effects"), list):
            SHOW_EFFECTS = [e for e in switches["show_effects"] if e in SHOW_NAMES]
    colors = SETUP.get("colors")
    if isinstance(colors, dict):
        for json_key, setting in JSON_COLORS.items():
            color = color_value(colors.get(json_key))
            if color is not None:
                here[setting] = color
        for json_key, setting in (("bank", "BANK_COLORS"), ("intro_swirl", "INTRO_SWIRL")):
            listed = colors.get(json_key)
            if isinstance(listed, list):
                listed = [c for c in (color_value(v) for v in listed) if c is not None]
                if len(listed) >= (2 if setting == "INTRO_SWIRL" else 1):
                    here[setting] = listed
    EFFECT_VOICES = max(1, min(3, int(EFFECT_VOICES)))
    print("Using soundboard.json")

if not MUSIC_DIP:
    DUCK_SHARE = 1.0
SHOW_EFFECTS = [e for e in SHOW_EFFECTS if e in SHOW_NAMES] or ["swirl"]
LAYER = PLAY_MODE != "classic"
TALK_STEP = FADE_STEP * 4 if FADES else 1.0  # push-to-duck speed
DIM_MINUTES = IDLE_MINUTES if IDLE_DIM and not IDLE_SHOW else 0
SHOW_MINUTES = IDLE_MINUTES if IDLE_SHOW else 0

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
#   nofade / fade                 this button starts and stops at once / fades
#   fadein / nofadein             this button fades up / starts at full volume
#   fadeout / nofadeout           this button fades away / stops at once
#   once / loop / playlist        play one sound once / repeat it / play all its
#                                 files one after another (loop on effects too)
#   random / inorder              several files: random (never twice running) or in order
#   restart / norestart           a press while it plays starts it over / stops it
#                                 (effects start over and music stops unless you say)
#   toggle / instant              a whole mode: click start, click stop / every press
#                                 starts it over (once / loop / playlist / hold are modes too)
#   holdsame / holdnext           hold to play with several files: while held, repeat the
#                                 same one / go on to the next one (the default)
#   holdloop / noholdloop         holding the button makes it repeat (a playlist: the
#                                 whole list) / holding does nothing extra
# Several files with the same number: a random one plays each press.
# A music button with several files and no "loop" or "once" plays them as a
# shuffled playlist, one after another.
# Text files make control buttons:
#   "32 stop.txt"       stop everything
#   "30 volup.txt"      the last sound you pressed gets louder (remembered)
#   "29 voldown.txt"    the last sound you pressed gets quieter (remembered)
#   "25 bank.txt"       switch to the next bank of sounds
#   "27 duck.txt"       hold to drop all sounds low while you talk
#   "31 scene tavern.txt"  a scene: up to 3 sounds at once. One line per
#        sound: file name, volume, then loop, once, or random 20-60
#        (random plays it again every 20 to 60 seconds)
# Banks: folders /samples/bank1, /samples/bank2, /samples/bank3 each hold
# their own numbered files. Files right in /samples show in every bank.
# If no file starts with a number, soundboard.txt is used instead.
# ---------------------------------------------------------------------------
# A button's mode (soundboard.json "mode", or a word in the file name) sets how it
# plays: (play, press again starts over, hold to play). Hold to loop is an add-on
# ("hold_loop") for the modes that don't already repeat or need holding.
MODES = {"toggle": ("once", False, False),
         "loop": ("loop", False, False),
         "hold": (None, None, True),
         "instant": ("once", True, False),
         "playlist": ("playlist", False, False)}
MODE_WORDS = ("toggle", "instant")


def apply_mode(button, mode):
    play, restart, hold = MODES[mode]
    button["mode"] = mode  # chosen for this button: the HOLD_TO_PLAY switch doesn't undo it
    button["play"] = play
    button["restart"] = restart
    button["hold"] = hold
    if mode in ("loop", "hold"):
        button["hold_loop"] = False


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
                      "folder": folder, "hold": False, "hold_loop": None, "hold_same": None, "fade": None,
                      "fade_in": None, "fade_out": None, "restart": None, "order": None, "play": None}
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
            if "nofade" in lower:
                button["fade"] = False
            elif "fade" in lower and button["fade"] is None:
                button["fade"] = True
            if "nofadein" in lower:
                button["fade_in"] = False
            elif "fadein" in lower and button["fade_in"] is None:
                button["fade_in"] = True
            if "nofadeout" in lower:
                button["fade_out"] = False
            elif "fadeout" in lower and button["fade_out"] is None:
                button["fade_out"] = True
            if "norestart" in lower:
                button["restart"] = False
            elif "restart" in lower and button["restart"] is None:
                button["restart"] = True
            if "playlist" in lower:
                button["play"] = "playlist"
            elif "once" in lower and button["play"] is None:
                button["play"] = "once"
            elif (button["kind"] == "effect" and "loop" in lower
                  and button["play"] is None):
                button["play"] = "loop"
            for word in MODE_WORDS:
                if word in lower:
                    apply_mode(button, word)
            if "holdsame" in lower:
                button["hold_same"] = True
            elif "holdnext" in lower:
                button["hold_same"] = False
            if "noholdloop" in lower:
                button["hold_loop"] = False
            elif "holdloop" in lower:
                button["hold_loop"] = True
            if "inorder" in lower:
                button["order"] = "sequence"
            elif "random" in lower and button["order"] is None:
                button["order"] = "random"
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
                                "level": None, "folder": "", "hold": False, "fade": None,
                                "kind": "music" if name.startswith("bgm_") else "effect"})
    except OSError:
        print("No numbered files in", SAMPLE_FOLDER, "and no soundboard.txt")
    return (buttons + [None] * 32)[:32]


def json_banks(setup):
    """Banks of buttons from soundboard.json. File names are inside /samples."""
    banks = []
    for bank_setup in setup["banks"]:
        found = [None] * 32
        items = bank_setup.get("buttons") if isinstance(bank_setup, dict) else None
        for item in items if isinstance(items, list) else []:
            if not isinstance(item, dict) or not is_number(item.get("button")):
                continue
            number = int(item["button"])
            kind = item.get("type", "effect")
            if not 1 <= number <= 32:
                continue
            if kind not in JSON_KINDS:
                print("soundboard.json button %d: unknown type %s" % (number, kind))
                continue
            files = item.get("files")
            volume = item.get("volume")
            loop = item.get("loop")
            fade = item.get("fade")
            fade_in = item.get("fade_in")
            fade_out = item.get("fade_out")
            restart = item.get("restart")
            order = item.get("order")
            play = item.get("play")
            button = {"files": [f for f in files if isinstance(f, str) and f]
                               if isinstance(files, list) else [],
                      "color": color_value(item.get("color")),
                      "level": min(100, max(0, volume)) / 100 if is_number(volume) else None,
                      "kind": kind, "folder": "", "hold": item.get("hold") is True,
                      "loop": loop if isinstance(loop, bool) else None,
                      "fade": fade if isinstance(fade, bool) else None,
                      "fade_in": fade_in if isinstance(fade_in, bool) else None,
                      "fade_out": fade_out if isinstance(fade_out, bool) else None,
                      "restart": restart if isinstance(restart, bool) else None,
                      "order": order if order in ("random", "sequence") else None,
                      "play": play if play in ("once", "loop", "playlist") else None,
                      "hold_loop": item["hold_loop"] if isinstance(item.get("hold_loop"), bool)
                      else None,
                      "hold_same": item.get("hold_same") is True}
            if item.get("mode") in MODES and kind in ("music", "effect"):
                apply_mode(button, item["mode"])
            if kind == "scene":
                sounds = item.get("sounds")
                button["scene"] = sounds if isinstance(sounds, list) else []
                button["name"] = str(item.get("label") or "button %d" % number)
            found[number - 1] = button
        banks.append(found)
    if not any(any(bank) for bank in banks):
        print("soundboard.json has no buttons, using file names instead")
        return []
    return banks


BANKS = json_banks(SETUP) if SETUP is not None else []
if not BANKS:
    shared = folder_buttons("")
    for n in range(1, 4):
        own = folder_buttons("bank%d/" % n)
        if own is not None:
            BANKS.append([own[i] or (shared[i] if shared else None) for i in range(32)])
    if not BANKS:
        BANKS = [shared if shared is not None else soundboard_txt_buttons()]
if not USE_BANKS:
    BANKS = BANKS[:1]

for bank in BANKS:
    for b in bank:
        if b is None:
            continue
        if not HOLD_TO_PLAY and not b.get("mode"):
            b["hold"] = False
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


def scale(color, share):
    return ((int(((color >> 16) & 255) * share) << 16)
            | (int(((color >> 8) & 255) * share) << 8)
            | int((color & 255) * share))


# ---------------------------------------------------------------------------
# Light shows: at power-on (welcome) and when the board is idle.
# They cycle through SHOW_EFFECTS, SHOW_SECONDS each, at about 20 frames a second.
# ---------------------------------------------------------------------------
SHOW_SECONDS = 8
SHOW_FRAME = 0.05      # seconds between frames (20 a second)
RAINBOW = [RED, ORANGE, YELLOW, GREEN, AQUA, BLUE, PURPLE, PINK]
sparks = [0.0] * 32    # sparkle: each button's glow
spark_color = [0] * 32


def show_frame(t):
    """Draw the light show t seconds after it began."""
    name = SHOW_EFFECTS[int(t // SHOW_SECONDS) % len(SHOW_EFFECTS)]
    colors = INTRO_SWIRL
    step = int(t / SHOW_FRAME)
    if name == "swirl":
        for i in range(32):
            trellis.pixels[key_of(i)] = fancy.palette_lookup(colors, ((step + i) % 32) / 32).pack()
    elif name == "rainbow":
        for i in range(32):
            x, y = key_of(i)
            pos = ((x + y) / 12 + t * 0.25) % 1.0
            trellis.pixels[key_of(i)] = fancy.palette_lookup(RAINBOW, pos).pack()
    elif name == "sparkle":
        for _ in range(2):
            i = random.randrange(32)
            sparks[i] = 1.0
            spark_color[i] = random.randrange(len(colors))
        for i in range(32):
            sparks[i] *= 0.8
            trellis.pixels[key_of(i)] = scale(colors[spark_color[i]], sparks[i])
    elif name == "wipe":
        column = (step // 2) % 8  # a new column every 0.1 s
        sweep = step // 16
        new = colors[sweep % len(colors)]
        old = colors[(sweep - 1) % len(colors)]
        for i in range(32):
            trellis.pixels[key_of(i)] = new if i % 8 <= column else old
    else:  # breathe
        share = 0.05 + 0.95 * (0.5 - 0.5 * math.cos(t * 2))
        trellis.pixels.fill(scale(colors[int(t / math.pi) % len(colors)], share))


def welcome_show(seconds, sound):
    """Power-on show: while the welcome sound plays, or for seconds without one.
    Any press ends it (and only skips the intro)."""
    print("Light show on")
    began = time.monotonic()
    next_frame = began
    while True:
        now = time.monotonic()
        if (sound and not audio.playing) or (not sound and now - began >= seconds):
            break
        if trellis.pressed_keys:  # any button skips the intro
            break
        if now >= next_frame:
            next_frame = now + SHOW_FRAME
            show_frame(now - began)
        time.sleep(0.005)
    print("Light show off")


# ---------------------------------------------------------------------------
# Welcome sound and light show or swirl (any MP3 format works here)
# ---------------------------------------------------------------------------
def play_welcome():
    sound = False
    if WELCOME:
        try:
            audio.play(load(1, "welcome.mp3"))
            sound = True
        except OSError:
            pass  # no welcome.mp3
    if WELCOME_SHOW:
        welcome_show(5, sound)
    elif sound:
        swirl = 0
        while audio.playing:
            for i in range(32):
                color = fancy.palette_lookup(INTRO_SWIRL, ((swirl + i) % 32) / 32)
                trellis.pixels[key_of(i)] = color.pack()
            swirl += 1
            if trellis.pressed_keys:  # any button skips the intro
                break
            time.sleep(0.005)
    else:
        return
    audio.stop()
    trellis.pixels.fill(0)
    time.sleep(0.5)


if WELCOME or WELCOME_SHOW:
    play_welcome()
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


def scene_sound(sounds, name, folder, level, mode, low, high, scene_name):
    """Check one scene sound and add it to sounds. False if it can't play."""
    if mode == "random" and not SCENE_RANDOM:
        return True
    path = folder + name
    result = check_file(path)
    if result == "missing" and folder:
        path = name  # not in the bank folder: try /samples itself
        result = check_file(path)
    if result != "ok":
        if result == "missing":
            print("Not found:", SAMPLE_FOLDER + path)
        return False
    if mode != "random" and len([s for s in sounds if s[2] != "random"]) >= VOICES:
        print("Scene %s: only %d sounds can play at once" % (scene_name, VOICES))
        return True
    sounds.append((path, level, mode, low, max(low, high)))
    return True


def json_scene(items, scene_name):
    """Scene sounds from soundboard.json: {"file", "volume", "mode", "min", "max"}."""
    sounds = []
    problem = False
    for item in items:
        if not isinstance(item, dict) or not isinstance(item.get("file"), str):
            continue
        volume = item.get("volume")
        level = min(100, max(0, volume)) / 100 if is_number(volume) else 1.0
        mode = item.get("mode")
        mode = mode if mode in ("loop", "once", "random") else "once"
        low = int(item["min"]) if is_number(item.get("min")) else 20
        high = int(item["max"]) if is_number(item.get("max")) else max(low, 60)
        if not scene_sound(sounds, item["file"], "", level, mode, low, high, scene_name):
            problem = True
    return sounds, problem


def read_scene(scene_path, folder):
    """Scene lines: "file name, volume 0-100, loop / once / random 20-60"."""
    sounds = []
    problem = False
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
                if not scene_sound(sounds, parts[0], folder, level, mode, low, high,
                                   scene_path):
                    problem = True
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
        if b["kind"] == "scene" and "scene" in b:
            b["sounds"], had_problem = json_scene(b["scene"], b["name"])
            good = b["sounds"]
        elif b["kind"] == "scene":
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

# ---------------------------------------------------------------------------
# Volumes set with Vol + / Vol -, kept in the board's nvm memory (not a file,
# so the drive stays writable from your computer). Each saved volume has a
# check made from the button's files and its usual volume: put a different
# sound there, or change its volume in the app, and the saved one is dropped.
# ---------------------------------------------------------------------------
SAVE_MAGIC = b"SBV1"
SAVE_SIZE = 4 + 3 * 32 * 3  # magic, then 3 banks x 32 buttons x (level, check, check)


def button_check(b):
    h = 7
    for ch in "|".join(b["files"]) + "|%s|%d" % (b["kind"], round(b["level"] * 100)):
        h = (h * 31 + ord(ch)) & 0xFFFF
    return h


def saved_at(slot):
    return 4 + (slot[0] * 32 + slot[1]) * 3


def read_saved_levels():
    if NVM is None or len(NVM) < SAVE_SIZE:
        return
    for n, bank in enumerate(BANKS[:3]):
        for i, b in enumerate(bank):
            if b is not None and b["kind"] in ("music", "effect"):
                b["check"] = button_check(b)
    data = bytes(NVM[0:SAVE_SIZE])
    if data[0:4] != SAVE_MAGIC:
        return
    for n, bank in enumerate(BANKS[:3]):
        for i, b in enumerate(bank):
            if b is None or "check" not in b:
                continue
            at = saved_at((n, i))
            if data[at] <= 100 and data[at + 1] * 256 + data[at + 2] == b["check"]:
                b["level"] = data[at] / 100


def save_levels(slots):
    if NVM is None or len(NVM) < SAVE_SIZE:
        return
    data = bytearray(NVM[0:SAVE_SIZE])
    if bytes(data[0:4]) != SAVE_MAGIC:
        data = bytearray(SAVE_MAGIC + bytes([255]) * (SAVE_SIZE - 4))
    for slot in slots:
        b = BANKS[slot[0]][slot[1]]
        if b is None or "check" not in b or slot[0] > 2:
            continue
        at = saved_at(slot)
        data[at] = round(b["level"] * 100)
        data[at + 1] = b["check"] >> 8
        data[at + 2] = b["check"] & 0xFF
    try:
        NVM[0:SAVE_SIZE] = data  # one write, a few seconds after the last press
    except (OSError, ValueError, RuntimeError) as error:
        print("Couldn't save volumes:", error)


read_saved_levels()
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
list_repeat = set()    # voices whose playlist goes round again (held)
list_count = {}        # voice -> playlist tracks played so far
started = []           # effect voices, oldest first
fading = set()         # voices fading out, stopped when silent
fast = set()           # voices fading out quickly (hold sounds let go)
no_fade = set()        # voices that stop at once (fade out off for them)
rising = set()         # voices fading in
queued = {}            # voice -> (key, slot): starts when that voice is free (layer mode)
held_play = {}         # key -> voice for "hold" sounds playing while held
talk = 1.0             # push-to-duck share, 1.0 = normal
level_now = [0.0] * VOICES   # each voice's current volume (before master)
level_want = [0.0] * VOICES  # each voice's normal volume
level_out = [-1.0] * VOICES  # what the mixer was last told
last_file = {}         # slot -> file played last time (so variants don't repeat)
holds = {}             # key -> (voice, slot, press time) waiting to see if it's held
pending = None         # ("music" or "scene", slot) to start once voices are free
scene_on = None        # slot of the scene that's on
extras = []            # scene random groups: [due, [(path, level)...], low, high, bag, last, played at]
voice_file = {}        # voice -> file it was last started with
master = MASTER_START
last_sound = None      # slot of the last music/effect button pressed (for Vol + / -)
to_save = set()        # slots whose volume changed, saved a few seconds later
save_due = None
last_press = time.monotonic()
last_busy = last_press  # last time a sound played or a scene was on
dimmed = False
show_on = False
for v in range(VOICES):
    mixer.voice[v].level = 0


def kind_on(voice):
    b = B(playing[voice]) if voice in playing else None
    return b["kind"] if b else None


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


def change_level(change):
    """Vol + / Vol -: the last sound pressed gets louder or quieter, and stays so."""
    global save_due
    b = B(last_sound) if last_sound is not None else None
    if b is None or b.get("bad"):
        print("Volume: press a sound first")
        return
    b["level"] = min(1.0, max(0.05, round((b["level"] + change) * 100) / 100))
    for v in playing:
        if playing[v] == last_sound and v not in fading:
            level_want[v] = b["level"]  # glides there like a fade
    print("Volume of button %d: %d%%" % (last_sound[1] + 1, round(b["level"] * 100)))
    if last_sound[0] == cur_bank:  # a quick white flash shows which sound changed
        trellis.pixels[key_of(last_sound[1])] = WHITE
        time.sleep(0.06)
        light(last_sound)
    to_save.add(last_sound)
    save_due = time.monotonic() + 3


def redraw_all():
    for i in range(32):
        trellis.pixels[key_of(i)] = button_color(i)


def pick_file(slot):
    b = B(slot)
    files = b["files"]
    last = last_file.get(slot)
    order = b.get("order")
    if not (SHUFFLE if order is None else order == "random"):  # in order
        path = files[(files.index(last) + 1) % len(files)] if last in files else files[0]
        last_file[slot] = path
        return path
    choices = [f for f in files if f != last] or files
    path = random.choice(choices)
    last_file[slot] = path
    return path


def button_playlist(b):
    """True if this button plays its sounds one after another."""
    if len(b["files"]) < 2:
        return False
    if b.get("play"):
        return b["play"] == "playlist"
    return b["kind"] == "music"  # old rule: music with several files and no loop


def hold_start(voice, slot):
    """Start a hold-to-play sound; it carries on while held. One sound (or hold_same)
    loops in the mixer; else the next one starts when each ends ("Sounds that ended")."""
    b = B(slot)
    return start(voice, slot, loop=len(b["files"]) < 2 or b.get("hold_same") is True)


def button_hold_loops(b):
    """True if holding this button makes its sound repeat (its own mode; else the
    HOLD_TO_LOOP switch, for effects)."""
    if b.get("hold_loop") is not None:
        return b["hold_loop"]  # the button's own choice wins
    return HOLD_TO_LOOP and b["kind"] == "effect"


def button_restarts(b):
    """True if pressing this button while it plays starts it over (its own setting;
    else effects start over and music stops)."""
    return b["kind"] == "effect" if b.get("restart") is None else b["restart"]


def button_fades(b):
    """True if this button fades in and out: its own setting, or FADES."""
    return FADES if b.get("fade") is None else b["fade"]


def button_fade_in(b, usual):
    """True if this button's sound starts silent and fades up. usual: the default
    for this kind of start (music fades in, effects start at once)."""
    if b.get("fade_in") is not None:
        return b["fade_in"]
    return usual and button_fades(b)


def button_fade_out(b):
    """True if this button's sound fades out when stopped (else it stops at once)."""
    return button_fades(b) if b.get("fade_out") is None else b["fade_out"]


def start(voice, slot, loop=None, path=None, level=None, fade_in=False, fade=None):
    """Play a sound on a voice. Returns True if it started."""
    b = B(slot)
    if fade is None:
        fade_in = button_fade_in(b, fade_in)
        fade = button_fade_out(b)
    elif not fade:
        fade_in = False
    if path is None:
        path = pick_file(slot)
    if loop is None and b.get("play"):
        loop = b["play"] == "loop"
    if loop is None:
        loop = b.get("loop")  # set in soundboard.json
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
    voice_file[voice] = path
    fading.discard(voice)
    fast.discard(voice)
    looping.discard(voice)
    if fade_in:
        rising.add(voice)
    else:
        rising.discard(voice)
    if fade:
        no_fade.discard(voice)
    else:
        no_fade.add(voice)
    level_want[voice] = level
    level_now[voice] = first
    level_out[voice] = first * master * talk
    if voice != MUSIC_VOICE or LAYER:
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
    no_fade.discard(voice)
    rising.discard(voice)
    list_repeat.discard(voice)
    list_count.pop(voice, None)
    if voice in started:
        started.remove(voice)
    light(slot)


def fade_out(voices):
    for v in voices:
        if v in no_fade:
            stop(v)  # this sound doesn't fade: stop it now
        elif v in playing:
            fading.add(v)


def end_scene():
    global scene_on, extras
    old = scene_on
    scene_on = None
    extras = []
    light(old)


def free_voice(voices):
    """A free voice from the list, or None."""
    for v in voices:
        if v not in playing and v not in queued:
            return v
    return None


def make_room(key, slot):
    """Layer mode, all voices busy: a sound fades out quickly, then this sound
    takes its voice. Returns the voice if it's free now, else None (queued).
    Picks, oldest first: a voice already fading out, then a playing voice. If every
    voice already has a sound waiting, the oldest waiting one is replaced by this press."""
    if pending is not None:
        return None  # a scene is about to take every voice: don't hold it up
    waiting = [v for v in started if v not in queued]
    candidates = [v for v in waiting if v in fading] or waiting or list(started)
    voice = candidates[0] if candidates else MUSIC_VOICE
    for k in [k for k in holds if holds[k][0] == voice]:
        del holds[k]
    for k in [k for k in held_play if held_play[k] == voice]:
        del held_play[k]
    if voice in no_fade or voice not in playing:
        if voice in playing:
            stop(voice)
        queued.pop(voice, None)
        return voice
    fading.add(voice)
    fast.add(voice)
    queued[voice] = (key, slot)
    return None


def start_queued():
    """Layer mode: start sounds waiting for a voice that's now free."""
    for voice in list(queued):
        if voice not in playing:
            key, slot = queued.pop(voice)
            if B(slot) is not None:
                begin(voice, key, slot)


def begin(voice, key, slot):
    """Start a music or effect button's sound on a free voice."""
    b = B(slot)
    if b["hold"]:
        if (key is None or key in trellis.pressed_keys) and hold_start(voice, slot):
            held_play[key] = voice  # plays only while held
    elif b["kind"] == "music":
        if start(voice, slot, fade_in=True) and button_hold_loops(b) and key is not None:
            holds[key] = (voice, slot, time.monotonic())
    elif start(voice, slot, loop=b.get("play") == "loop") and button_hold_loops(b) \
            and key is not None:
        holds[key] = (voice, slot, time.monotonic())


def press_layer(key, slot):
    """Layer mode: any music or effect plays on top, up to every voice at once."""
    b = B(slot)
    for v in list(queued):
        if queued[v][1] == slot:
            del queued[v]  # pressed again while waiting: cancel it
            return
    on = [v for v in playing if playing[v] == slot and v not in fading]
    if on:
        v = on[0]
        if v in looping and not b["hold"] and (b["kind"] == "effect" or b.get("hold_loop")):
            stop(v)            # tap a looping effect to stop it
            return
        if not button_restarts(b):
            fade_out([v])      # pressed again: fade it out
            return
        stop(v)                # pressed again: start it over
        voice = v
    else:
        voice = free_voice(range(VOICES))
        if voice is None:
            voice = make_room(key, slot)
            if voice is None:
                return         # starts when the oldest has faded out
    gc.collect()
    begin(voice, key, slot)


def press_music(slot):
    global pending
    if pending == ("music", slot):
        pending = None  # pressed again while waiting: cancel it
    elif playing.get(MUSIC_VOICE) == slot and MUSIC_VOICE not in fading:
        if button_restarts(B(slot)):
            stop(MUSIC_VOICE)    # same music again: start it over
            start(MUSIC_VOICE, slot, fade_in=True)
        else:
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
        queued.clear()
        fade_out([v for v in playing if playing[v] == slot])
    else:
        end_scene()
        queued.clear()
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
        groups = {}
        for path, level, mode, low, high in B(slot)["sounds"]:
            if mode == "random":
                if (low, high) not in groups:  # same wait = one group, like one button
                    groups[(low, high)] = [now + random.uniform(low, high), [], low, high,
                                           [], None, 0.0]
                    extras.append(groups[(low, high)])
                groups[(low, high)][1].append((path, level))
            else:
                start(voice, slot, loop=(mode == "loop"), path=path, level=level, fade_in=True,
                      fade=FADES)
                voice += 1
        light(slot)


def next_in_bag(group):
    """A group's next sound: all of them in a random order, then again, never the
    same one twice in a row; skips one still playing. None if all are playing."""
    sounds, bag, last = group[1], group[4], group[5]
    busy = [voice_file.get(v) for v in playing if playing[v] == scene_on and v not in fading]
    if not bag:
        bag.extend(range(len(sounds)))
        for i in range(len(bag) - 1, 0, -1):  # shuffle
            k = random.randint(0, i)
            bag[i], bag[k] = bag[k], bag[i]
        if len(bag) > 1 and sounds[bag[0]][0] == last:
            bag.append(bag.pop(0))
    for n, i in enumerate(bag):
        if sounds[i][0] not in busy:
            return bag.pop(n)
    return None


def play_extras(now):
    """A scene's random sounds. Sounds with the same wait (min-max seconds) are one
    group that works like one button pressed again and again: when its wait is up it
    plays one of its sounds (all of them in turn, in a random order, never the same
    one twice in a row). Only 3 sounds play at once, so a group whose time has come
    waits for a free voice; the group waiting longest goes first."""
    due = [g for g in extras if now >= g[0]]
    due.sort(key=lambda g: g[6])
    for group in due:
        free = free_voice(range(VOICES) if LAYER else EFFECT_VOICE_LIST)
        if free is None:
            return  # all voices busy: the due groups wait their turn
        i = next_in_bag(group)
        if i is None:
            continue  # its sounds are all still playing: waits
        path, level = group[1][i]
        group[0] = now + random.uniform(group[2], group[3])
        if start(free, scene_on, loop=False, path=path, level=level, fade=FADES):
            group[5] = path
            group[6] = now


def press_effect(key, slot):
    for v in EFFECT_VOICE_LIST:
        if playing.get(v) == slot:
            if v in looping and not B(slot)["hold"]:
                stop(v)       # tap a looping effect to stop it
                return
            if not button_restarts(B(slot)):
                fade_out([v])  # pressed again: fade it out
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
        if hold_start(voice, slot):  # plays only while held
            held_play[key] = voice
    elif start(voice, slot, loop=B(slot).get("play") == "loop") and button_hold_loops(B(slot)):
        holds[key] = (voice, slot, time.monotonic())


def stop_all():
    global pending
    pending = None
    queued.clear()
    end_scene()
    fade_out(list(playing))


redraw_all()
bad_at_start = [i for i in range(32) if BANKS[0][i] is not None and BANKS[0][i].get("bad")]
if BLINK_BAD and bad_at_start:
    blink_bad(bad_at_start)
    redraw_all()

current_press = set(trellis.pressed_keys)  # ignore a button held from the intro
next_pulse = 0.0
while True:
    pressed = set(trellis.pressed_keys)
    now = time.monotonic()

    new_keys = pressed - current_press
    if new_keys:
        last_press = now
        if show_on:
            show_on = False  # a press ends the idle show, then does its job
            print("Light show off")
            redraw_all()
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
        if kind in ("music", "effect") and not b.get("bad"):
            last_sound = slot
        if b.get("bad"):
            if BLINK_BAD:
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
            change_level(MASTER_STEP if kind == "volup" else -MASTER_STEP)
        elif kind == "scene":
            press_scene(slot)
        elif LAYER:
            if kind == "music" and pending is not None:
                pending = None  # music instead of the scene that was waiting
            press_layer(key, slot)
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
        talk = min(talk_target, talk + TALK_STEP)
    elif talk > talk_target:
        talk = max(talk_target, talk - TALK_STEP)

    # Held effect buttons turn into loops
    for key in list(holds):
        voice, slot, pressed_at = holds[key]
        if key not in pressed:
            del holds[key]
        elif now - pressed_at >= HOLD_TIME:
            del holds[key]
            if playing.get(voice) == slot and button_playlist(B(slot)):
                list_repeat.add(voice)  # a held playlist goes round until tapped
                looping.add(voice)
                light(slot)
                continue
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
            held = [k for k in held_play if held_play[k] == v]
            if held:  # a hold-to-play sound ended while its button is down
                stop(v)
                if not (b is not None and hold_start(v, slot)):
                    for k in held:
                        del held_play[k]
                continue
            next_track = (PLAYLISTS and v not in fading and pending is None and v not in queued
                          and b is not None and b["kind"] in ("music", "effect")
                          and button_playlist(b))
            repeat = v in list_repeat or (b is not None and b.get("play") is None)
            count = list_count.get(v, 1)
            if next_track and not repeat and count >= len(b["files"]):
                next_track = False  # played the whole list once
            stop(v)
            if next_track and start(v, slot, fade_in=b["kind"] == "music"):
                list_count[v] = count + 1  # the playlist keeps its own voice
                if repeat and b.get("play") is not None:
                    list_repeat.add(v)
                    looping.add(v)
                    light(slot)

    # Fades, the music dip and overall volume
    dip = any(v in playing and v not in looping and v not in fading
              and kind_on(v) == "effect" for v in (range(VOICES) if LAYER else EFFECT_VOICE_LIST))
    for v in list(playing):
        if v in no_fade and v not in rising:
            step = 1.0
        else:
            step = RELEASE_FADE if v in fast else FADE_STEP
        if v in fading:
            target = 0.0
        else:
            target = level_want[v]
            if dip and ((LAYER and kind_on(v) == "music") or (not LAYER and v == MUSIC_VOICE)):
                target *= DUCK_SHARE
        if level_now[v] < target:
            level_now[v] = min(target, level_now[v] + step)
            if level_now[v] >= level_want[v]:
                rising.discard(v)
        elif level_now[v] > target:
            level_now[v] = max(target, level_now[v] - step)
        out = level_now[v] * master * talk
        if out != level_out[v]:
            mixer.voice[v].level = out
            level_out[v] = out
        if v in fading and level_now[v] == 0:
            stop(v)
    if save_due is not None and now >= save_due:
        save_due = None
        save_levels(to_save)
        to_save.clear()
    start_pending(now)
    start_queued()
    if scene_on is not None:
        play_extras(now)

    # Idle light show: only while nothing plays; any sound starting ends it
    busy = playing or queued or scene_on is not None or pending is not None
    if busy:
        last_busy = now
        if show_on:
            show_on = False
            print("Light show off")
            redraw_all()
    elif show_on:
        if now >= next_pulse:
            next_pulse = now + SHOW_FRAME
            show_frame(now - show_began)
    elif SHOW_MINUTES and now - max(last_press, last_busy) > SHOW_MINUTES * 60:
        show_on = True
        show_began = now
        print("Light show on")

    # Living lights: playing buttons pulse, and the board dims when idle
    if PULSE and not show_on and now >= next_pulse:
        next_pulse = now + 0.05
        share = 0.55 + 0.45 * math.sin(now * 4)
        for slot in set(playing.values()) | ({scene_on} if scene_on else set()):
            if slot[0] == cur_bank:
                trellis.pixels[key_of(slot[1])] = button_color(slot[1], share)
    if DIM_MINUTES and not dimmed and now - last_press > DIM_MINUTES * 60:
        dimmed = True
        trellis.pixels.brightness = IDLE_BRIGHTNESS

    time.sleep(0.01)  # small delay helps with button bounce
    current_press = pressed
