"""Turn a saved build into soundboard.json plus board-ready MP3s, zipped.

Sound files keep their own names ("samples/dragon roar.mp3"); everything about the
buttons lives in soundboard.json, so settings can change without renaming files.
"""
import datetime
import json
import os
import re
import zipfile

import boardspec

def file_base(name, fallback="sound"):
    """A sound's own name made safe for the board's drive: letters, numbers, spaces and - _ ( ) ' & , ."""
    out = re.sub(r"[^A-Za-z0-9 _\-()'&,.]+", " ", name or "")
    out = re.sub(r"\s+", " ", out).strip(" .")[:60].strip()
    return out or fallback


def clean_name(name):
    return os.path.splitext(name or "")[0]



def export_choices(options):
    """play_mode and show_effects for soundboard.json, checked against boardspec."""
    out = {}
    for k, _, _, d, vals in boardspec.CHOICES:
        v = options.get(k)
        out[k] = v if v in [x for x, _ in vals] else d
    names = [k for k, _ in boardspec.SHOW_EFFECTS]
    chosen = options.get("show_effects")
    out["show_effects"] = ([e for e in names if e in chosen] if isinstance(chosen, list)
                           else list(names))
    return out


def build_plan(build, color_names):
    """Work out every file, the soundboard.json and notes, without converting yet.

    Returns (setup_dict, files, notes) where files is a list of
    {"zip": "samples/01 x.mp3", "src": "...", "kind": "mp3"} or {"zip":..., "text": "..."}.
    """
    options = dict(build.get("options") or {})
    settings = dict(build.get("settings") or {})
    colors = dict(build.get("colors") or {})
    banks_in = build.get("banks") or [{"buttons": {}}]
    banks_in = banks_in[:3]
    multi = len(banks_in) > 1
    files = []
    notes = []
    used_names = set()
    by_src = {}  # src -> exported path inside samples: one copy per sound for the whole build
    # (soundboard.json names files by path, so bank 2 can use a file in bank1/)

    def unique(folder, base, ext):
        name = base + ext
        n = 2
        while (folder + name).lower() in used_names:
            name = "%s %d%s" % (base, n, ext)
            n += 1
        used_names.add((folder + name).lower())
        return name

    def add_mp3(folder, base, src, reuse=True):
        key = src
        if reuse and key in by_src:
            return by_src[key], False
        name = unique(folder, base, ".mp3")
        path = folder + name
        files.append({"zip": "samples/" + path, "src": src})
        by_src.setdefault(key, path)
        return path, True

    setup_banks = []
    for bi, bank in enumerate(banks_in):
        folder = "bank%d/" % (bi + 1) if multi else ""
        out_buttons = []
        buttons = bank.get("buttons") or {}
        for n in range(1, 33):
            b = buttons.get(str(n))
            if not b or not b.get("type"):
                continue
            kind = b["type"]
            label = (b.get("label") or "").strip()
            color = b.get("color") or None
            volume = b.get("volume")
            item = {"button": n, "type": kind}
            if label:
                item["label"] = label
            if color:
                item["color"] = color
            if volume is not None and kind in ("effect", "music", "scene"):
                item["volume"] = int(volume)
            where = "bank %d button %d" % (bi + 1, n) if multi else "button %d" % n
            if kind in boardspec.SOUND_TYPES:
                sounds = [s for s in (b.get("sounds") or []) if s.get("src")]
                if not sounds:
                    notes.append("%s (%s) has no sound and was left out." % (where, kind))
                    continue
                play = b.get("play") if b.get("play") in ("once", "loop", "playlist") else None
                if play:
                    item["play"] = play
                if kind == "music":
                    item["loop"] = play == "loop" if play else bool(b.get("loop"))
                else:
                    item["hold"] = bool(b.get("hold"))
                fade = b.get("fade")
                if isinstance(fade, bool):  # only when set; else the fades option
                    item["fade"] = fade
                if b.get("mode") in ("toggle", "loop", "hold", "instant", "playlist"):
                    item["mode"] = b["mode"]
                if isinstance(b.get("hold_loop"), bool):
                    item["hold_loop"] = b["hold_loop"]
                if b.get("hold_same") is True:
                    item["hold_same"] = True
                for k in ("fade_in", "fade_out"):  # each only when set
                    if isinstance(b.get(k), bool):
                        item[k] = b[k]
                restart = b.get("restart")
                if isinstance(restart, bool):  # only when set; else effects restart, music stops
                    item["restart"] = restart
                order = b.get("order")
                if order in ("random", "sequence"):  # only when set; else the shuffle option
                    item["order"] = order
                item["files"] = [add_mp3(folder, file_base(clean_name(s.get("name"))), s["src"])[0]
                                 for s in sounds]
            elif kind == "scene":
                lines = [s for s in (b.get("scene") or []) if s.get("src")]
                if not lines:
                    notes.append("%s (scene) has no sounds and was left out." % where)
                    continue
                item["sounds"] = []
                for s in lines:
                    mode = s.get("mode") if s.get("mode") in ("loop", "once", "random") else "once"
                    path, _ = add_mp3(folder, file_base(clean_name(s.get("name"))), s["src"])
                    vol = int(s.get("volume", 100))
                    entry = {"file": path, "volume": vol, "mode": mode}
                    if mode == "random":
                        lo = int(s.get("min", 20))
                        hi = max(lo, int(s.get("max", 60)))
                        entry["min"], entry["max"] = lo, hi
                    item["sounds"].append(entry)
                steady = len([s for s in item["sounds"] if s["mode"] != "random"])
                voices = 1 + int(settings.get("effect_voices", 2))
                if steady > voices:
                    notes.append("%s: scene has %d steady sounds; only %d play at once."
                                 % (where, steady, voices))
            elif kind not in boardspec.CONTROL_TYPES:
                notes.append("%s has an unknown type %s and was left out." % (where, kind))
                continue
            out_buttons.append(item)
        setup_banks.append({"buttons": out_buttons})

    if multi and options.get("banks", True):
        for bi, bank in enumerate(setup_banks):
            if not any(i["type"] == "bank" for i in bank["buttons"]):
                notes.append("Bank %d has no bank button, so you can't switch away from it."
                             % (bi + 1))
    welcome = build.get("welcome")
    if welcome and welcome.get("src"):
        files.append({"zip": "welcome.mp3", "src": welcome["src"]})

    setup = {
        "format": boardspec.FORMAT,
        "name": build.get("name", ""),
        "made_by": "soundboard builder",
        "made": datetime.datetime.now().isoformat(timespec="seconds"),
        "options": dict({k: bool(options.get(k, d)) for k, _, _, d in boardspec.OPTIONS},
                        **export_choices(options)),
        "settings": {k: settings.get(k, d) for k, _, _, d, *_ in boardspec.SETTINGS},
        "colors": {k: colors.get(k, d) for k, _, d in boardspec.COLORS},
        "banks": setup_banks,
    }
    setup["colors"]["bank"] = colors.get("bank") or boardspec.BANK_COLORS
    setup["colors"]["intro_swirl"] = colors.get("intro_swirl") or boardspec.INTRO_SWIRL
    return setup, files, notes


README = """Soundboard build: {name}
Made {made} by the soundboard builder on hal9000.

1. Plug the NeoTrellis M4 into your computer. It shows up as a drive called CIRCUITPY.
2. Unzip this file and copy everything in it onto CIRCUITPY (say yes to replace).
   If the board already has a samples folder with old sounds, delete it first so
   old files don't take up space.
3. The board restarts by itself and uses soundboard.json.

Sounds are {channels} MP3s at 22050 Hz{cpnote}.
Total size: {total:.2f} MB of the board's 8 MB.
"""


def write_zip(build, setup, files, notes, convert, zip_path, board_dir, color_names):
    """Convert sounds and write the zip. convert(src) -> path of a board-ready MP3."""
    stereo = boardspec.export_stereo(build)
    include_code = (build.get("export") or {}).get("include_code", True)
    entries = []  # (zip name, bytes or path)
    errors = []
    for f in files:
        if "text" in f:
            entries.append((f["zip"], f["text"].encode()))
            continue
        try:
            entries.append((f["zip"], convert(f["src"])))
        except Exception as exc:  # report and keep going
            errors.append("%s: %s" % (f["zip"], exc))
    # drop files whose sound failed from soundboard.json too
    failed = {e.split(":", 1)[0][len("samples/"):] for e in errors}
    if failed:
        for bank in setup["banks"]:
            for item in bank["buttons"]:
                if "files" in item:
                    item["files"] = [p for p in item["files"] if p not in failed]
                if "sounds" in item:
                    item["sounds"] = [s for s in item["sounds"] if s["file"] not in failed]
    setup_bytes = json.dumps(setup, indent=1).encode()
    entries.insert(0, ("soundboard.json", setup_bytes))
    if include_code:
        for name in ("code.py", "color_names.py"):
            p = os.path.join(board_dir, name)
            if os.path.exists(p):
                entries.append((name, p))
        # lib/ made for the chosen CircuitPython version (.mpy files are version-specific)
        lib = os.path.join(board_dir, boardspec.export_lib(build))
        for dirpath, _, names in os.walk(lib):
            for name in sorted(names):
                p = os.path.join(dirpath, name)
                rel = os.path.relpath(p, lib).replace(os.sep, "/")
                entries.append(("lib/" + rel, p))

    def size_of(content):
        return len(content) if isinstance(content, bytes) else os.path.getsize(content)

    total = sum(size_of(c) for _, c in entries)
    readme = README.format(name=build.get("name", ""), made=setup["made"],
                           channels="stereo" if stereo else "mono",
                           cpnote=" for CircuitPython %s" % next(
                               c[1] for c in boardspec.CP_VERSIONS
                               if c[0] == boardspec.export_cp(build)).replace(" (recommended)", ""),
                           total=total / 1e6)
    entries.append(("READ ME.txt", readme.encode()))
    tmp = zip_path + ".part"
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        for name, content in entries:
            if isinstance(content, bytes):
                z.writestr(name, content)
            else:
                z.write(content, name)
    os.replace(tmp, zip_path)
    listing = [{"name": n, "bytes": size_of(c)} for n, c in entries]
    over = total > boardspec.BOARD_BYTES
    warnings = list(notes)
    if over:
        warnings.insert(0, "Too big: %.2f MB is more than the board's 8 MB. Remove or shorten "
                           "sounds." % (total / 1e6))
    elif total > 0.9 * boardspec.BOARD_BYTES:
        warnings.insert(0, "Nearly full: %.2f MB of 8 MB." % (total / 1e6))
    return {"total_bytes": total, "board_bytes": boardspec.BOARD_BYTES, "over": over,
            "files": listing, "warnings": warnings, "errors": errors,
            "zip_bytes": os.path.getsize(zip_path)}
