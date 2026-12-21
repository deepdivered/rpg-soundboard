"""Read a board's files and work out its buttons, the same ways code.py does.

The board uses the first of these it finds: soundboard.json, numbered file names in
/samples (and /samples/bank1..3), then the old soundboard.txt (one line per button).
read_board() returns the buttons with board paths ("samples/x.mp3"); the server copies
those sounds into the app and makes a build. Old behaviors become the new per-button
settings ("play", "order"), so the build shows them in the editor.
"""
import json
import posixpath
import re

import boardspec

AUDIO = (".mp3", ".wav")
CONTROL_WORDS = ("stop", "scene", "volup", "voldown", "bank", "duck")
KINDS = ("effect", "music", "scene", "stop", "volup", "voldown", "duck", "bank")
SETTING_WORDS = {"bgm", "loop", "hold", "fade", "nofade", "fadein", "nofadein", "fadeout", "nofadeout", "toggle", "instant", "holdloop", "noholdloop", "holdrepeat", "holdonce", "once", "playlist", "restart",
                 "norestart", "inorder", "random"}


def strip_top(paths):
    """Uploaded paths without the drive's own folder name ("CIRCUITPY/samples/x" -> "samples/x")."""
    paths = list(paths)
    tops = {p.split("/", 1)[0] for p in paths if "/" in p}
    if len(tops) == 1 and all("/" in p for p in paths):
        top = tops.pop()
        if not any(p.split("/", 1)[0].lower() == "samples" for p in paths):
            return {p: p.split("/", 1)[1] for p in paths}
    return {p: p for p in paths}


def name_words(name):
    stem = name.rsplit(".", 1)[0]
    return stem.replace("_", " ").replace("-", " ").split()


def is_loop_name(name):
    stem = name.rsplit("/", 1)[-1].rsplit(".", 1)[0].lower()
    return stem.endswith("loop") or "loop" in [w.lower() for w in name_words(stem)]


def label_of(name, colors):
    """Short label from a file name: without the button number and setting words."""
    words = name_words(posixpath.basename(name))
    if words and re.fullmatch(r"\d\d", words[0]):
        words = words[1:]
    keep = [w for w in words if w.lower() not in SETTING_WORDS and w.upper() not in colors
            and not re.fullmatch(r"vol\d+", w.lower()) and not w.lower().endswith("loop")]
    return " ".join(keep)[:40]


def color_of(value, colors):
    """A color name the app knows, or #rrggbb, or None."""
    if isinstance(value, str):
        v = value.strip()
        if v.upper() in colors and v.upper() not in ("BLACK",):
            return v.upper()
        if re.fullmatch(r"#[0-9a-fA-F]{6}", v):
            return v.lower()
        m = re.fullmatch(r"0x([0-9a-fA-F]{6})", v)
        if m:
            return "#" + m.group(1).lower()
        m = re.fullmatch(r"\(?\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*\)?", v)
        if m:
            return "#%02x%02x%02x" % tuple(min(255, int(x)) for x in m.groups())
    return None


def scene_from_text(body, folder, have):
    """Scene lines: "file, volume 0-100, loop / once / random 20-60"."""
    out = []
    for line in body.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = [p.strip() for p in line.split(",")]
        vol = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else 100
        words = parts[2].lower().replace("-", " ").split() if len(parts) > 2 else []
        mode = words[0] if words else "once"
        item = {"path": find(parts[0], folder, have), "volume": min(100, vol)}
        if mode == "random":
            nums = [int(w) for w in words[1:] if w.isdigit()]
            lo = nums[0] if nums else 20
            hi = nums[1] if len(nums) > 1 else (nums[0] if nums else 60)
            item.update(mode="random", min=lo, max=max(lo, hi))
        else:
            item["mode"] = "loop" if mode in ("loop", "yes", "y", "on", "1") else "once"
        out.append(item)
    return out


def find(name, folder, have):
    """Board path of a sound named in a list: in the bank folder first, then /samples."""
    for p in ("samples/" + folder + name, "samples/" + name):
        if p in have:
            return p
    return "samples/" + folder + name


def finish(b):
    """Old file-name behaviors written as the new per-button settings."""
    files = b.get("sounds") or []
    if b["type"] == "music" and "play" not in b:
        if any(is_loop_name(f) for f in files):
            b["play"] = "loop"
        else:
            b["play"] = "playlist" if len(files) > 1 else "once"
    elif b["type"] == "effect" and "play" not in b and not b.get("hold"):
        b["play"] = "once"
    if len(files) > 1 and "order" not in b:
        b["order"] = "random"
    return b


def folder_buttons(have, folder, read, colors):
    """Numbered files in samples/<folder>: {"5": button} or None if there are none."""
    found = {}
    prefix = "samples/" + folder
    for path in sorted(have):
        if not path.startswith(prefix) or "/" in path[len(prefix):]:
            continue
        name = path[len(prefix):]
        if len(name) < 3 or not name[:2].isdigit():
            continue
        n = int(name[:2])
        if not 1 <= n <= 32:
            continue
        words = name_words(name[2:])
        lower = [w.lower() for w in words]
        audio = name.lower().endswith(AUDIO)
        control = None
        if not audio:
            control = next((w for w in CONTROL_WORDS if w in lower), None)
            if control is None:
                continue
        b = found.get(str(n))
        if b is None:
            kind = control or ("music" if "bgm_" in name.lower() else "effect")
            b = {"type": kind}
            if kind == "scene":
                b["label"] = " ".join(w for w in words if w.lower() != "scene")[:40]
            found[str(n)] = b
        for w in words:
            if "color" not in b and w.upper() in colors and w.upper() not in ("BLACK", "WHITE"):
                b["color"] = w.upper()
            if "volume" not in b and re.fullmatch(r"vol\d+", w.lower()):
                b["volume"] = min(100, int(w[3:]))
        if b["type"] in ("music", "effect") and audio:
            b.setdefault("sounds", []).append(path)
            if "label" not in b:
                b["label"] = label_of(name, colors)
            if "hold" in lower:
                b["hold"] = True
            if "nofade" in lower:
                b["fade"] = False
            elif "fade" in lower:
                b.setdefault("fade", True)
            for w in ("fade_in", "fade_out"):
                word = w.replace("_", "")
                if "no" + word in lower:
                    b[w] = False
                elif word in lower:
                    b.setdefault(w, True)
            if "norestart" in lower:
                b["restart"] = False
            elif "restart" in lower:
                b.setdefault("restart", True)
            if "playlist" in lower:
                b["play"] = "playlist"
            elif "once" in lower:
                b.setdefault("play", "once")
            elif b["type"] == "effect" and "loop" in lower:
                b.setdefault("play", "loop")
            for word, mode in (("toggle", "toggle"), ("instant", "instant")):
                if word in lower:
                    b["mode"] = mode
                    b["play"] = "once"
                    b["restart"] = mode == "instant"
            if "holdonce" in lower:
                b["hold_repeat"] = False
            if "noholdloop" in lower:
                b["hold_loop"] = False
            elif "holdloop" in lower:
                b["hold_loop"] = True
            if "inorder" in lower:
                b["order"] = "sequence"
            elif "random" in lower:
                b.setdefault("order", "random")
        elif b["type"] == "scene" and control == "scene" and "scene" not in b:
            b["scene"] = scene_from_text(read(path), folder, have)
    for b in found.values():
        finish(b)
    return found or None


def from_json(setup, have, colors):
    banks = []
    for bank in setup.get("banks") or []:
        buttons = {}
        items = bank.get("buttons") if isinstance(bank, dict) else None
        for item in items if isinstance(items, list) else []:
            if not isinstance(item, dict) or not isinstance(item.get("button"), int):
                continue
            n, kind = item["button"], item.get("type", "effect")
            if not 1 <= n <= 32 or kind not in KINDS:
                continue
            b = {"type": kind}
            if item.get("label"):
                b["label"] = str(item["label"])[:40]
            c = color_of(item.get("color"), colors)
            if c:
                b["color"] = c
            if isinstance(item.get("volume"), (int, float)):
                b["volume"] = int(min(100, max(0, item["volume"])))
            if kind in ("music", "effect"):
                b["sounds"] = [find(f, "", have) for f in item.get("files") or [] if isinstance(f, str)]
                if item.get("mode") in ("toggle", "loop", "hold", "instant", "playlist"):
                    b["mode"] = item["mode"]
                for k in ("hold", "hold_loop", "hold_repeat", "fade", "fade_in", "fade_out", "restart"):
                    if isinstance(item.get(k), bool):
                        b[k] = item[k]
                if item.get("play") in ("once", "loop", "playlist"):
                    b["play"] = item["play"]
                elif kind == "music" and isinstance(item.get("loop"), bool) and item["loop"]:
                    b["play"] = "loop"
                if item.get("order") in ("random", "sequence"):
                    b["order"] = item["order"]
                finish(b)
            elif kind == "scene":
                b["scene"] = []
                for s in item.get("sounds") or []:
                    if not isinstance(s, dict) or not isinstance(s.get("file"), str):
                        continue
                    e = {"path": find(s["file"], "", have),
                         "volume": int(s["volume"]) if isinstance(s.get("volume"), (int, float)) else 100,
                         "mode": s.get("mode") if s.get("mode") in ("loop", "once", "random") else "once"}
                    if e["mode"] == "random":
                        e["min"] = int(s.get("min", 20))
                        e["max"] = max(e["min"], int(s.get("max", 60)))
                    b["scene"].append(e)
            buttons[str(n)] = b
        banks.append({"buttons": buttons})
    return banks[:3]


def from_txt(body, have, colors, notes):
    buttons = {}
    n = 0
    for line in body.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        n += 1
        if line == "pass" or n > 32:
            continue
        name, _, color = line.partition(",")
        name = name.strip()
        b = {"type": "music" if name.startswith("bgm_") else "effect",
             "sounds": [find(name, "", have)], "label": label_of(name, colors)}
        c = color_of(color, colors)
        if c:
            b["color"] = c
        buttons[str(n)] = finish(b)
    return [{"buttons": buttons}]


def read_board(paths, read, colors, known=None):
    """paths: the board's files ("samples/x.mp3", "soundboard.txt"...); read(path) -> text.

    Returns {"source", "banks", "options", "settings", "colors", "welcome", "notes"}.
    known: {"options": names, "settings": names, "colors": names} kept from soundboard.json.
    """
    have = set(paths)
    notes = []
    out = {"source": None, "banks": [{"buttons": {}}], "options": {}, "settings": {},
           "colors": {}, "welcome": None, "notes": notes}
    for w in ("welcome.mp3", "welcome.wav"):
        if w in have:
            out["welcome"] = w
            break
    banks = None
    if "soundboard.json" in have:
        try:
            setup = json.loads(read("soundboard.json"))
            if not isinstance(setup, dict):
                raise ValueError
            banks = from_json(setup, have, colors)
            if not any(b["buttons"] for b in banks):
                banks = None
                notes.append("soundboard.json has no buttons, so file names were used.")
            else:
                out["source"] = "soundboard.json"
                for part in ("options", "settings", "colors"):
                    got = setup.get(part)
                    allowed = (known or KNOWN)[part]
                    if isinstance(got, dict):
                        out[part] = {k: v for k, v in got.items() if k in allowed}
        except (ValueError, TypeError, KeyError):
            banks = None
            notes.append("soundboard.json couldn't be read, so file names were used.")
    if banks is None:
        shared = folder_buttons(have, "", read, colors)
        banks = []
        for i in range(1, 4):
            own = folder_buttons(have, "bank%d/" % i, read, colors)
            if own is not None:
                merged = dict(shared or {})
                merged.update(own)
                banks.append({"buttons": merged})
        if not banks and shared:
            banks = [{"buttons": shared}]
        if banks:
            out["source"] = "file names"
    if not banks and "soundboard.txt" in have:
        banks = from_txt(read("soundboard.txt"), have, colors, notes)
        out["source"] = "soundboard.txt"
    if not banks or not any(b["buttons"] for b in banks):
        notes.append("No buttons found: no soundboard.json, numbered files in samples, or soundboard.txt.")
        banks = [{"buttons": {}}]
    out["banks"] = banks
    missing = set()
    for bank in banks:
        for n, b in list(bank["buttons"].items()):
            if "sounds" in b:
                missing.update(p for p in b["sounds"] if p not in have)
                b["sounds"] = [p for p in b["sounds"] if p in have]
            if "scene" in b:
                missing.update(x["path"] for x in b["scene"] if x["path"] not in have)
                b["scene"] = [x for x in b["scene"] if x["path"] in have]
            if (b["type"] in ("music", "effect") and not b["sounds"]) or \
                    (b["type"] == "scene" and not b["scene"]):
                del bank["buttons"][n]  # the board skips these too
    for p in sorted(missing):
        notes.append("%s is listed but isn't on the board, so it was left out." % p)
    return out


KNOWN = {
    "options": {k for k, *_ in boardspec.OPTIONS} | {k for k, *_ in boardspec.CHOICES} | {"show_effects"},
    "settings": {k for k, *_ in boardspec.SETTINGS},
    "colors": {k for k, *_ in boardspec.COLORS} | {"bank", "intro_swirl"},
}
