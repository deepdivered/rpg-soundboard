"""Run the board's code.py on a normal computer with stand-in (fake) board modules.

    python3 board_sim.py <CIRCUITPY folder> [--cp 10] [--press "1:5,1.2:5"] [--seconds 4]

<CIRCUITPY folder> holds code.py, color_names.py, soundboard.json and samples/,
like the board's drive. Prints one JSON report: which setup was used, the
settings after soundboard.json, each button, and what played.

The fake MP3 decoder reads the real MP3 frame header, so wrong sample rates or
channel counts show up the same way they would on the board.
--press "t:n,..." presses button n (1-32) at t seconds and lets go 0.2 s later
(write t:n:hold to hold it for 1.5 s).
--welcome-seconds 2 sets how long welcome.mp3 "plays" (default 2).

The report's "played" list has each sound start (time, voice, file, loop, the
voice level at the start); "stopped" has each voice stop (time, voice; voice
"out" is the welcome sound); "said" has every print with its time.
"""
import builtins
import json
import os
import sys
import types


class StopSim(Exception):
    pass


ROOT = None
REAL_OPEN = builtins.open
REAL_LISTDIR = os.listdir


def real_path(path):
    if path.startswith("/"):
        return os.path.join(ROOT, path.lstrip("/"))
    return os.path.join(ROOT, path)


def fake_open(path, *args, **kwargs):
    return REAL_OPEN(real_path(path), *args, **kwargs)


def fake_listdir(path="."):
    return REAL_LISTDIR(real_path(path))


# ---------------------------------------------------------------- MP3 header
RATES = {3: (44100, 48000, 32000), 2: (22050, 24000, 16000), 0: (11025, 12000, 8000)}


def mp3_format(fileobj):
    """(sample_rate, channels) from the first MP3 frame header. ValueError if none."""
    data = fileobj.read(65536)
    fileobj.seek(0)
    start = 0
    if data[:3] == b"ID3":
        size = (data[6] << 21) | (data[7] << 14) | (data[8] << 7) | data[9]
        start = 10 + size
    for i in range(start, len(data) - 4):
        if data[i] == 0xFF and (data[i + 1] & 0xE0) == 0xE0:
            version = (data[i + 1] >> 3) & 3
            layer = (data[i + 1] >> 1) & 3
            rate_index = (data[i + 2] >> 2) & 3
            if version == 1 or layer != 1 or rate_index == 3:  # want MPEG layer III
                continue
            channels = 1 if (data[i + 3] >> 6) == 3 else 2
            return RATES[version][rate_index], channels
    raise ValueError("not an MP3")


class MP3Decoder:
    def __init__(self, fileobj):
        self.file = fileobj

    @property
    def file(self):
        return self._file

    @file.setter
    def file(self, fileobj):
        self._file = fileobj
        self.sample_rate, self.channel_count = mp3_format(fileobj)
        self.path = getattr(fileobj, "name", "?")

    def open(self, path):
        self.file = fake_open(path, "rb")


# ---------------------------------------------------------------- audio
LOG = []
STOPS = []
CLOCK = [0.0]
WELCOME_SECONDS = [2.0]


class Voice:
    def __init__(self):
        self.level = 0.0
        self.playing = False
        self._loop = False
        self.ends = None

    @property
    def loop(self):
        return self._loop

    @loop.setter
    def loop(self, value):
        self._loop = value
        if value:
            self.ends = None


class Mixer:
    def __init__(self, voice_count, sample_rate, channel_count, **kw):
        self.voice = [Voice() for _ in range(voice_count)]
        self.sample_rate = sample_rate
        self.channel_count = channel_count

    def play(self, decoder, voice=0, loop=False):
        v = self.voice[voice]
        v.playing = True
        v._loop = loop
        v.ends = None if loop else CLOCK[0] + 1.0  # every fake sound lasts 1 s
        LOG.append({"t": round(CLOCK[0], 2), "voice": voice, "file": os.path.relpath(
            decoder.path, ROOT), "loop": loop, "level": round(v.level, 3)})

    def stop_voice(self, voice=0):
        if self.voice[voice].playing:
            STOPS.append({"t": round(CLOCK[0], 2), "voice": voice})
        self.voice[voice].playing = False

    def tick(self):
        for v in self.voice:
            if v.playing and v.ends is not None and CLOCK[0] >= v.ends:
                v.playing = False
                ENDS.append({"t": round(CLOCK[0], 2), "voice": self.voice.index(v)})


NVM = [None]
MIXERS = []
ENDS = []  # sounds that reached their end


class AudioOut:
    """Plays the mixer, or the welcome sound for WELCOME_SECONDS."""
    def __init__(self, *a, **kw):
        self.ends = None

    @property
    def playing(self):
        return self.ends is not None and CLOCK[0] < self.ends

    def play(self, source):
        if isinstance(source, Mixer):
            MIXERS.append(source)
            self.ends = None
            return
        self.ends = CLOCK[0] + WELCOME_SECONDS[0]
        LOG.append({"t": round(CLOCK[0], 2), "voice": "out",
                    "file": os.path.relpath(getattr(source, "path", "?"), ROOT),
                    "loop": False, "level": 1.0})

    def stop(self):
        if self.playing:
            STOPS.append({"t": round(CLOCK[0], 2), "voice": "out"})
        self.ends = None


# ---------------------------------------------------------------- trellis
PRESSES = []  # (start, end, (x, y))


class Pixels:
    def __init__(self):
        self.brightness = 1.0
        self.data = {}

    def __setitem__(self, key, value):
        self.data[key] = value

    def fill(self, value):
        self.data = {}


class TrellisM4Express:
    def __init__(self, rotation=0):
        self.pixels = Pixels()

    @property
    def pressed_keys(self):
        return [key for start, end, key in PRESSES if start <= CLOCK[0] < end]


# ---------------------------------------------------------------- time
LIMIT = [4.0]


def sleep(seconds):
    CLOCK[0] += seconds
    for m in MIXERS:
        m.tick()
    if CLOCK[0] >= LIMIT[0]:
        raise StopSim()


def install_fakes(cp_major):
    sys.implementation.version = (cp_major, 0, 0)  # what the board reports
    mods = {
        "board": types.SimpleNamespace(A0="A0", A1="A1"),
        "audioio": types.SimpleNamespace(AudioOut=AudioOut),
        "audiomixer": types.SimpleNamespace(Mixer=Mixer),
        "audiomp3": types.SimpleNamespace(MP3Decoder=MP3Decoder),
        "adafruit_trellism4": types.SimpleNamespace(TrellisM4Express=TrellisM4Express),
    }
    def palette_lookup(palette, pos):
        color = palette[int(pos * len(palette)) % len(palette)]
        return types.SimpleNamespace(pack=lambda: color if isinstance(color, int) else 0)
    fancy = types.SimpleNamespace(palette_lookup=palette_lookup)
    pkg = types.ModuleType("adafruit_fancyled")
    pkg.adafruit_fancyled = fancy
    mods["adafruit_fancyled"] = pkg
    mods["adafruit_fancyled.adafruit_fancyled"] = fancy
    nvm_file = os.path.join(ROOT, "nvm.bin")  # the board's nvm memory, kept between runs
    nvm = bytearray(REAL_OPEN(nvm_file, "rb").read()) if os.path.exists(nvm_file) else bytearray(8192)
    mods["microcontroller"] = types.SimpleNamespace(nvm=nvm)
    NVM[0] = nvm
    for name, mod in mods.items():
        sys.modules[name] = mod
    fake_time = types.ModuleType("time")
    fake_time.monotonic = lambda: CLOCK[0]
    fake_time.sleep = sleep
    sys.modules["time"] = fake_time
    os.listdir = fake_listdir


def main():
    global ROOT
    args = sys.argv[1:]
    ROOT = os.path.abspath(args[0])
    cp = 10
    if "--cp" in args:
        cp = int(args[args.index("--cp") + 1])
    if "--seconds" in args:
        LIMIT[0] = float(args[args.index("--seconds") + 1])
    if "--welcome-seconds" in args:
        WELCOME_SECONDS[0] = float(args[args.index("--welcome-seconds") + 1])
    if "--press" in args:
        for part in args[args.index("--press") + 1].split(","):
            bits = part.split(":")
            t, n = float(bits[0]), int(bits[1]) - 1
            length = 1.5 if len(bits) > 2 and bits[2] == "hold" else 0.2
            PRESSES.append((t, t + length, (n % 8, n // 8)))
    sys.path.insert(0, ROOT)  # color_names.py
    install_fakes(cp)
    printed = []
    said = []
    real_print = builtins.print

    def board_print(*a, **k):
        text = " ".join(str(x) for x in a)
        printed.append(text)
        said.append({"t": round(CLOCK[0], 2), "text": text})

    scope = {"__name__": "__main__", "open": fake_open, "print": board_print}
    code = REAL_OPEN(os.path.join(ROOT, "code.py")).read()
    error = None
    try:
        exec(compile(code, "code.py", "exec"), scope)
    except StopSim:
        pass
    except Exception as exc:  # report it instead of a traceback
        import traceback
        error = traceback.format_exc()
    names = {}
    colors = scope.get("color_names")
    if colors:
        names = {v: k for k, v in vars(colors).items() if isinstance(v, int) and k.isupper()}
    banks = []
    for bank in scope.get("BANKS", []):
        out = {}
        for i, b in enumerate(bank):
            if b is None:
                continue
            item = {"kind": b["kind"], "files": b.get("files"), "level": b.get("level"),
                    "color": names.get(b.get("color"), "#%06x" % (b.get("color") or 0)),
                    "hold": b.get("hold"), "loop": b.get("loop"), "fade": b.get("fade"),
                    "restart": b.get("restart"), "order": b.get("order"),
                    "play": b.get("play"), "fade_in": b.get("fade_in"),
                    "fade_out": b.get("fade_out"), "hold_loop": b.get("hold_loop"), "hold_same": b.get("hold_same")}
            for flag in ("bad", "empty"):
                if b.get(flag):
                    item[flag] = True
            if "sounds" in b:
                item["sounds"] = [list(s) for s in b["sounds"]]
            out[str(i + 1)] = item
        banks.append(out)
    settings = {k: scope.get(k) for k in (
        "MUSIC_LEVEL", "EFFECT_LEVEL", "DUCK_SHARE", "MASTER_START", "MASTER_STEP",
        "TALK_SHARE", "FADE_STEP", "HOLD_TIME", "RELEASE_FADE", "EFFECT_VOICES",
        "BRIGHTNESS", "IDLE_MINUTES", "IDLE_BRIGHTNESS", "PULSE", "MUSIC_DIP", "FADES",
        "HOLD_TO_LOOP", "HOLD_TO_PLAY", "SHUFFLE", "PLAYLISTS", "WELCOME", "SCENE_RANDOM",
        "BLINK_BAD", "USE_BANKS", "IDLE_DIM", "PLAY_MODE", "WELCOME_SHOW", "IDLE_SHOW",
        "SHOW_EFFECTS")}
    settings["BANK_COLORS"] = [names.get(c, "#%06x" % c) for c in scope.get("BANK_COLORS", [])]
    trellis = scope.get("trellis")
    settings["brightness_now"] = trellis.pixels.brightness if trellis else None
    report = {"used_json": scope.get("SETUP") is not None, "settings": settings,
              "banks": banks, "played": LOG, "stopped": STOPS, "ended": ENDS, "printed": printed,
              "said": said, "error": error}
    if NVM[0] is not None:
        with REAL_OPEN(os.path.join(ROOT, "nvm.bin"), "wb") as f:
            f.write(bytes(NVM[0]))
    real_print(json.dumps(report, indent=1))


if __name__ == "__main__":
    main()
