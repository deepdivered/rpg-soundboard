"""What the board's code.py understands: options, settings, colors, button types.

Keep this in step with the soundboard.json section of soundboard/NeoTrellis M4/code.py.
"""
import re

FORMAT = 1
BOARD_BYTES = 8 * 1024 * 1024  # NeoTrellis M4: 8 MB flash for CIRCUITPY
SAMPLE_RATE = 22050
BITRATE = 128  # kbps, same as converter/make-board-ready.bat

# On/off switches: (key, label, help, default)
OPTIONS = [
    ("music_dip", "Music dips under effects",
     "Music drops to the dip level while a one-shot effect plays.", True),
    ("fades", "Fades",
     "Sounds fade in and out and crossfade. This is the default for every button; "
     "each effect or music button can switch it off or on for itself. "
     "Off = start and stop at once.", True),
    ("shuffle", "Shuffle variants and playlists",
     "Several sounds on one button play in random order. Off = in order. "
     "A button's own Order setting wins.", True),
    ("playlists", "Music playlists",
     "Buttons set to Playlist play their sounds one after another "
     "(older builds: music with several sounds and no loop). Off = one sound per press.", True),
    ("scene_random", "Scene random sounds",
     "Scene sounds set to 'random' replay every few seconds.", True),
    ("banks", "Sound banks",
     "Use banks 2 and 3 and the bank button. Off = bank 1 only.", True),
    ("pulse", "Pulsing lights", "Playing buttons gently pulse.", True),
    ("idle_dim", "Dim when idle", "Lights dim after the idle time with no presses.", True),
    ("welcome", "Welcome sound", "Play welcome.mp3 with a light swirl at power-on.", True),
    ("welcome_show", "Welcome light show",
     "At power-on the lights cycle through the chosen effects while the welcome sound "
     "plays (about 5 seconds without one). Any press skips it.", True),
    ("idle_show", "Idle light show",
     "After the idle minutes with no presses, and only while nothing plays, the lights "
     "cycle through the chosen effects. A press stops it and does what the button does. "
     "Replaces dimming.", True),
    ("blink_bad", "Blink bad files", "Buttons whose files can't play blink red.", True),
]

# Choices: (key, label, help, default, [(value, label), ...]). Stored in "options".
CHOICES = [
    ("play_mode", "How sounds play",
     "What happens when you press a sound while others play. Scenes always replace "
     "everything.", "layer",
     [("layer", "Layer: every button plays on top, up to 3 sounds at once. "
                "When all 3 are busy, the oldest fades out."),
      ("classic", "Classic: one music at a time (a new one crossfades), "
                  "effects play on top of it.")]),
]
PLAY_MODES = [v for v, _ in CHOICES[0][4]]

# Light show effects: (key, label). All on by default. Stored as options.show_effects.
SHOW_EFFECTS = [
    ("swirl", "Swirl"), ("rainbow", "Rainbow"), ("sparkle", "Sparkle"),
    ("wipe", "Color wipe"), ("breathe", "Breathe"),
]

# Numbers: (key, label, help, default, min, max, step)
SETTINGS = [
    ("music_level", "Music volume", "Normal music volume (0-1).", 0.5, 0, 1, 0.05),
    ("effect_level", "Effect volume", "Normal effect volume (0-1).", 1.0, 0, 1, 0.05),
    ("duck_share", "Dip level", "Music level while an effect plays (0.4 = 40%).", 0.4, 0, 1, 0.05),
    ("master_start", "Overall volume", "Volume of everything (there are no overall volume buttons: use your speaker's knob).", 0.8, 0, 1, 0.05),
    ("master_step", "Vol + / Vol - step", "How much one press changes the last sound you pressed.", 0.1, 0.05, 0.5, 0.05),
    ("talk_share", "Talk level", "Everything drops to this while push-to-duck is held.",
     0.15, 0, 1, 0.05),
    ("fade_step", "Fade speed", "0.01 = about 1 s fade; 0.005 slower, 0.02 faster.",
     0.01, 0.002, 0.1, 0.001),
    ("hold_time", "Hold time (s)", "Seconds to hold an effect before it loops.", 0.6, 0.2, 2, 0.1),
    ("release_fade", "Release fade", "How fast a hold sound fades when let go.",
     0.05, 0.005, 1, 0.005),
    ("effect_voices", "Effects at once", "1-3. Set 1 if playback stutters.", 2, 1, 3, 1),
    ("brightness", "Brightness", "0.05 dim to 0.3 bright.", 0.1, 0.01, 1, 0.01),
    ("idle_minutes", "Idle minutes",
     "Minutes with no presses before the idle light show (or dimming).", 10, 1, 120, 1),
    ("idle_brightness", "Idle brightness", "Brightness while dimmed.", 0.02, 0, 1, 0.01),
]

# Default colors per kind: (key, label, default)
COLORS = [
    ("effect", "Effect", "ORANGE"), ("music", "Music", "PURPLE"), ("scene", "Scene", "GREEN"),
    ("stop", "Stop all", "RED"), ("volume", "Volume up/down", "TEAL"), ("duck", "Push-to-duck", "SKY"),
    ("playing", "Playing", "WHITE"), ("loop", "Looping", "YELLOW"), ("bad_file", "Bad file", "RED"),
]
BANK_COLORS = ["GREEN", "BLUE", "PINK"]
INTRO_SWIRL = ["RED", "GREEN", "BLUE"]

TYPES = [
    ("effect", "Effect"), ("music", "Music"), ("scene", "Scene"), ("stop", "Stop all"),
    ("volup", "Volume up"), ("voldown", "Volume down"), ("duck", "Push-to-duck"),
    ("bank", "Bank switch"),
]
SOUND_TYPES = ("effect", "music")
CONTROL_TYPES = ("stop", "volup", "voldown", "duck", "bank")


def read_color_names(path):
    """NAME -> 0xRRGGBB from color_names.py (simple NAME = 0x... lines)."""
    names = {}
    try:
        with open(path) as f:
            for line in f:
                m = re.match(r"\s*([A-Z][A-Z0-9_]*)\s*=\s*0x([0-9a-fA-F]{6})\b", line)
                if m:
                    names[m.group(1)] = int(m.group(2), 16)
    except OSError:
        pass
    return names


# CircuitPython on the board -> (label, stereo MP3s?, lib folder inside the board folder).
# Library .mpy files only load on the version they were made for.
CP_VERSIONS = [
    ("10", "10 or 11 (recommended)", False, "lib"),
    ("9", "8 or 9", True, "older-circuitpython/lib-8-9"),
    ("7", "7", True, "older-circuitpython/lib-7"),
]


def export_cp(build):
    """The build's CircuitPython choice. Older builds only had the stereo switch."""
    ex = build.get("export") or {}
    cp = str(ex.get("cp") or "")
    if cp not in [c[0] for c in CP_VERSIONS]:
        cp = "9" if ex.get("stereo") else "10"
    return cp


BITRATES = [(128, "Best (128 kbps)"), (96, "Good (96 kbps, about 3/4 the size)"),
            (64, "Smaller files (64 kbps, half the size, still clear)")]


def export_bitrate(build):
    """kbps of the board's MP3 copies: the build's choice, else BITRATE."""
    v = (build.get("export") or {}).get("bitrate")
    return v if v in [k for k, _ in BITRATES] else BITRATE


def export_stereo(build):
    return next(c[2] for c in CP_VERSIONS if c[0] == export_cp(build))


def export_lib(build):
    return next(c[3] for c in CP_VERSIONS if c[0] == export_cp(build))


def default_build(name):
    return {
        "format": FORMAT,
        "name": name,
        "options": dict({k: d for k, _, _, d in OPTIONS},
                        show_effects=[k for k, _ in SHOW_EFFECTS],
                        **{k: d for k, _, _, d, _ in CHOICES}),
        "settings": {k: d for k, _, _, d, *_ in SETTINGS},
        "colors": dict({k: d for k, _, d in COLORS}, bank=list(BANK_COLORS),
                       intro_swirl=list(INTRO_SWIRL)),
        "welcome": None,
        "export": {"cp": "10", "stereo": False, "include_code": True},
        "banks": [{"buttons": {}}],
    }


def spec(color_names):
    return {
        "options": [dict(key=k, label=l, help=h, default=d) for k, l, h, d in OPTIONS],
        "choices": [dict(key=k, label=l, help=h, default=d,
                         values=[dict(key=v, label=vl) for v, vl in vals])
                    for k, l, h, d, vals in CHOICES],
        "show_effects": [dict(key=k, label=l) for k, l in SHOW_EFFECTS],
        "settings": [dict(key=k, label=l, help=h, default=d, min=a, max=b, step=s)
                     for k, l, h, d, a, b, s in SETTINGS],
        "colors": [dict(key=k, label=l, default=d) for k, l, d in COLORS],
        "bank_colors": BANK_COLORS,
        "types": [dict(key=k, label=l) for k, l in TYPES],
        "color_names": {k: "#%06x" % v for k, v in color_names.items()
                        if k not in ("BLACK",)},
        "cp_versions": [dict(key=k, label=l, stereo=st) for k, l, st, _ in CP_VERSIONS],
        "board_bytes": BOARD_BYTES,
        "bitrate": BITRATE,
        "bitrates": [dict(key=k, label=l) for k, l in BITRATES],
        "sample_rate": SAMPLE_RATE,
    }
