"""Tabletop Audio SoundPads -> soundboard builds.

A SoundPad (tabletopaudio.com/<name>_sp.html) is a page of 28-40 sound buttons. The page has
each button's name, group (backgrounds, characters, events, music), loop tick and volume; a
script (bootstrap/js/sp_<name>_simple_min.js) has each button's sound file. Some buttons are
"sprites": one file holding 4 takes (start time + length each), which become 4 variants.

parse_index / parse_pad / parse_sounds only read text (tested offline); layout() turns a pad
into build buttons; fetching and converting is in server.py.
"""
import html
import re

SITE = "https://tabletopaudio.com/"
INDEX = SITE + "soundpad.html"
LICENSE = "CC BY-NC-ND 4.0"

# group -> (button type, color name), in the order they go on the board
GROUPS = [("backgrounds", "effect", "BLUE"), ("music", "music", "PURPLE"),
          ("characters", "effect", "YELLOW"), ("events", "effect", "ORANGE")]
GROUP_NAMES = {"backgrounds": "Backgrounds", "music": "Music", "characters": "Characters",
               "events": "Events"}

# the controls on every bank (button number -> type); Bank only when there are 2+ banks
CONTROLS = {28: "stop", 29: "voldown", 30: "volup", 31: "duck", 32: "bank"}
CONTROL_LABELS = {"stop": "Stop all", "voldown": "Vol -", "volup": "Vol +", "duck": "Hold to dip",
                  "bank": "Bank"}
SOUND_SLOTS = 27      # buttons 1-27 hold sounds (and scenes) on every bank
MAX_BANKS = 3
MAX_SCENES = 4
EVENTS_PER_SCENE = 6  # random sounds in each made-up scene
SHORT_EVENT = 5       # seconds: events this short come more often
SHORT_WAIT = (15, 40)
LONG_WAIT = (30, 90)

# which sound-library setting folder each pad goes in (others: "Any setting")
SETTING = {
    "Fantasy": ["tavern", "dungeon", "darkforest", "castle_raven", "combat", "combat_siege",
                "monsters", "olde_towne", "sanctum", "vikings", "wuxia", "ancient_greece",
                "atlantis", "dm_tools", "bleakwater_docks"],
    "Horror": ["cthulhu", "vampire", "house_on_the_hill", "weirder_things", "deep_six"],
    "Sci-fi": ["alien_starship", "combat_future", "desert_planet", "future_city", "hell_planet",
               "ice_planet", "jungle_planet", "starship", "wasteland"],
    "Modern": ["film_noir", "secret_agent"],
    "Pirate & Nautical": ["age_of_sail"],
}

# names as the site shows them (a new pad not listed here gets a name from its link)
TITLES = {
    "age_of_sail": "Age of Sail",
    "alien_starship": "Alien Starship",
    "ancient_greece": "Ancient Greece",
    "atlantis": "Atlantis",
    "bleakwater_docks": "Bleakwater Docks",
    "castle_raven": "Castle Raven",
    "combat_future": "Combat:Future",
    "combat_siege": "Combat:Siege",
    "combat": "Combat",
    "cthulhu": "Cthulhu",
    "darkforest": "Dark Forest",
    "deep_six": "Deep Six",
    "desert_planet": "Desert Planet",
    "dm_tools": "DM Tools",
    "dungeon": "The Dungeon",
    "film_noir": "Film Noir",
    "future_city": "Future City",
    "hell_planet": "Hell Planet",
    "house_on_the_hill": "House on the Hill",
    "ice_planet": "Ice Planet",
    "jungle_planet": "Jungle Planet",
    "monsters": "Monster Pack",
    "olde_towne": "Olde Towne",
    "sanctum": "Sanctum",
    "secret_agent": "Secret Agent",
    "starship": "Starship",
    "steampunk": "Steampunk",
    "tavern": "The Tavern",
    "true_west": "True West",
    "vampire": "Vampire",
    "vikings": "Vikings",
    "wasteland": "Wasteland",
    "weirder_things": "Weirder Things",
    "wuxia": "Wuxia",
}

_SLUG = re.compile(r"^[a-z0-9_]{2,40}$")


def valid_slug(slug):
    return isinstance(slug, str) and bool(_SLUG.fullmatch(slug)) and slug != "custom"


def setting_of(slug):
    for setting, slugs in SETTING.items():
        if slug in slugs:
            return setting
    return "Any setting"


def pretty(slug):
    return " ".join(w.capitalize() for w in slug.split("_"))


def parse_index(page):
    """[(slug, name)] of every SoundPad linked from soundpad.html (not the custom one)."""
    out, seen = [], set()
    for slug in re.findall(r'href="([a-z0-9_]+)_sp\.html"', page):
        if slug not in seen and valid_slug(slug):
            seen.add(slug)
            out.append(slug)
    return sorted(out)


def parse_title(page, slug):
    m = re.search(r"<title>\s*([^<]*?)\s*-\s*SoundPad", page)
    return html.unescape(m.group(1)).strip() if m else pretty(slug)


def script_url(page):
    m = re.search(r'src="(bootstrap/js/sp_[a-z0-9_]+\.js)', page)
    return SITE + m.group(1) if m else None


def parse_pad(page):
    """The page's buttons in page order: [{id, label, group, loop, gain}]."""
    out = []
    parts = re.split(r'(?=<div id="bg_\d+")', page)
    for part in parts[1:]:
        m = re.match(r'<div id="(bg_\d+)"\s+class="([^"]*)"', part)
        if not m:
            continue
        label = re.search(r'class="scrawl[^"]*">([^<]*)', part)
        group = next((g for g, _, _ in GROUPS if g in m.group(2).split()), "events")
        gain = re.search(r'class="vol-slider"\s+value="([\d.]+)"', part)
        tick = re.search(r'<input[^>]*name="loop"[^>]*>', part)
        out.append({"id": m.group(1),
                    # "Footsteps X4" on the site = 4 takes; they become variants, so drop "X4"
                    "label": re.sub(r"\s+[xX]\d+$", "", re.sub(r"\s+", " ", html.unescape(
                        label.group(1) if label else "")).strip()) or m.group(1),
                    "group": group,
                    "loop": bool(tick and "checked" in tick.group(0)),
                    "gain": float(gain.group(1)) if gain else 0.5})
    return out


def parse_sounds(script):
    """{button id: [{url, start, length}]} from the pad's script. start/length in seconds,
    None for a whole file."""
    bases = dict(re.findall(r'\b(\w+)="(https://sounds\.tabletopaudio\.com/[^"]*)"', script))
    out = {}
    pieces = re.split(r"(?=\{src:)", script)
    for piece in pieces[1:]:
        m = re.match(r'\{src:(?:(\w+)\+)?"([^"]+)"', piece)
        if not m:
            continue
        url = (bases.get(m.group(1), "") if m.group(1) else "") + m.group(2)
        if not url.startswith("https://sounds.tabletopaudio.com/"):
            continue
        sprites = re.findall(r'\{id:"(bg_\d+)[a-z]?",startTime:(\d+),duration:(\d+)\}', piece)
        if sprites:
            for ident, start, length in sprites:
                out.setdefault(ident, []).append(
                    {"url": url, "start": int(start) / 1000, "length": int(length) / 1000})
            continue
        ident = re.match(r'\{src:[^,]+,id:"(bg_\d+)"', piece)
        if ident:
            out.setdefault(ident.group(1), []).append({"url": url, "start": None, "length": None})
    return out


def volume_of(gain):
    """The pad's slider (about 0.1-1) as a button volume. Pads keep loops low to mix many;
    on the board only 3 play at once, so lift them a little."""
    return int(min(100, max(30, round(gain * 140))))


def layout(name, buttons, sounds):
    """Build banks for a pad. buttons: parse_pad() order, each with "sounds" (build sound
    entries) added. Returns (banks, notes): banks = [{"buttons": {"1": {...}}}]."""
    notes = []
    order = [b for g, _, _ in GROUPS for b in buttons if b["group"] == g and b.get("sounds")]
    missing = [b["label"] for b in buttons if not b.get("sounds")]
    if missing:
        notes.append("Left out (no sound found): " + ", ".join(missing))
    one_bank = len(order) <= SOUND_SLOTS + 1  # one bank also gets button 32 (no Bank button)
    slots = list(range(1, SOUND_SLOTS + 1)) + ([32] if one_bank else [])
    room = len(slots)
    if len(order) > room * MAX_BANKS:
        notes.append("%d sounds didn't fit." % (len(order) - room * MAX_BANKS))
        order = order[:room * MAX_BANKS]
    nbanks = max(1, -(-len(order) // room))
    banks = [{"buttons": {}} for _ in range(nbanks)]
    kinds = {g: (t, c) for g, t, c in GROUPS}
    for i, b in enumerate(order):
        bank, slot = divmod(i, room)
        kind, color = kinds[b["group"]]
        item = {"type": kind, "label": b["label"][:40], "color": color, "sounds": b["sounds"],
                "volume": volume_of(b["gain"])}
        if b["loop"]:
            item["mode"] = "loop"
        elif kind == "music":
            item["mode"] = "toggle"
        else:
            item["mode"] = "instant"  # one-shot effects: a press always plays
        if len(b["sounds"]) > 1:
            item["order"] = "random"
        if kind == "music":
            item["loop"] = bool(b["loop"])
        banks[bank]["buttons"][str(slots[slot])] = item
    # scenes in spare buttons of the last bank: a background + music + a random event
    used = len(order) - (nbanks - 1) * room
    spare = slots[used:]
    beds = [b for b in order if b["group"] == "backgrounds" and b["loop"]]
    tunes = [b for b in order if b["group"] == "music"]
    events = [b for b in order if b["group"] in ("events", "characters") and not b["loop"]]
    scenes = 0
    for n in spare[:MAX_SCENES]:
        if scenes >= len(beds):
            break
        bed = beds[scenes]
        parts = [dict(bed["sounds"][0], mode="loop", volume=volume_of(bed["gain"]))]
        label = bed["label"]
        if tunes:
            tune = tunes[scenes % len(tunes)]
            parts.append(dict(tune["sounds"][0], mode="loop", volume=volume_of(tune["gain"])))
            label += " + " + tune["label"]
        # events in two groups (same wait = one group, played like one button pressed again
        # and again): short sounds come often, longer ones now and then
        for k in range(min(EVENTS_PER_SCENE, len(events))):
            ev = events[(scenes * EVENTS_PER_SCENE + k) % len(events)]
            short = (ev["sounds"][0].get("duration") or 0) <= SHORT_EVENT
            lo, hi = SHORT_WAIT if short else LONG_WAIT
            parts.append(dict(ev["sounds"][0], mode="random", volume=volume_of(ev["gain"]),
                              min=lo, max=hi))
        banks[-1]["buttons"][str(n)] = {"type": "scene", "label": label[:40], "color": "GREEN",
                                        "scene": parts}
        scenes += 1
    for bank in banks:
        for n, kind in CONTROLS.items():
            if kind == "bank" and nbanks == 1:
                continue
            bank["buttons"][str(n)] = {"type": kind, "label": CONTROL_LABELS[kind]}
    if scenes:
        notes.append("%d scene%s on spare buttons." % (scenes, "" if scenes == 1 else "s"))
    return banks, notes


# ------------------------------------------------------------------ fetching (server side)
import datetime  # noqa: E402
import os  # noqa: E402
import shutil  # noqa: E402
import subprocess  # noqa: E402
import tempfile  # noqa: E402

from . import common  # noqa: E402
from . import save as save_mod  # noqa: E402

MAX_FILE = 40 * 1024 * 1024
_NAME_BAD = re.compile(r'[\\/:*?"<>|\x00-\x1f\x7f]')


def list_pads(timeout=20):
    """[{slug, name}] of every SoundPad (names from the slugs; exact titles come with a pad)."""
    page = common.http_get(INDEX, timeout, allowed_only=True).decode("utf-8", "replace")
    return sorted(({"slug": s, "name": TITLES.get(s, pretty(s)), "setting": setting_of(s)}
                   for s in parse_index(page)), key=lambda p: p["name"].lower().replace("the ", "", 1))


def file_name(label, n=None):
    text = re.sub(r"\s+", " ", _NAME_BAD.sub("", label)).strip(" .")[:80] or "sound"
    return "%s%s.mp3" % (text, "" if n is None else " %d" % n)


def cut_mp3(src, dst, start=None, length=None):
    """Any sound (or a piece of it) -> MP3 192 kbps."""
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y"]
    if start is not None:
        cmd += ["-ss", "%.3f" % start, "-t", "%.3f" % length]
    cmd += ["-i", src, "-vn", "-b:a", "192k", "-f", "mp3", dst]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    if res.returncode != 0 or not os.path.exists(dst):
        raise common.SourceError("a sound couldn't be turned into an MP3")


def run(job_store, jid, slug, root, label, make_build):
    """Job: read the pad, save its sounds into <root>/<setting>/Scene packs/Tabletop Audio -
    <pad>/, then make_build(name, banks, notes) -> build. Progress in the job store."""
    work = tempfile.mkdtemp(prefix="soundpad-")
    try:
        job_store.update(jid, message="Reading the SoundPad…", percent=2)
        page_url = SITE + slug + "_sp.html"
        page = common.http_get(page_url, 20).decode("utf-8", "replace")
        title = parse_title(page, slug)
        js = script_url(page)
        if not js:
            raise common.SourceError("that SoundPad's sound list wasn't found")
        buttons = parse_pad(page)
        pieces = parse_sounds(common.http_get(js, 20).decode("utf-8", "replace"))
        if not buttons or not pieces:
            raise common.SourceError("that SoundPad has no sounds we can read")
        folder = os.path.join(os.path.realpath(root), setting_of(slug), "Scene packs",
                              "Tabletop Audio - " + _NAME_BAD.sub("", title).strip())
        common.make_dirs(folder)
        today = datetime.date.today().isoformat()
        downloaded = {}
        done_files = 0
        total = sum(len(pieces.get(b["id"], [])) for b in buttons) or 1
        used = set()
        for b in buttons:
            parts = pieces.get(b["id"], [])
            b["sounds"] = []
            for i, part in enumerate(parts):
                name = file_name(b["label"], i + 1 if len(parts) > 1 else None)
                while name.lower() in used:  # two buttons with the same name
                    name = name[:-4] + " (2).mp3"
                used.add(name.lower())
                dest = os.path.join(folder, name)
                if not os.path.exists(dest):  # made before: keep it
                    url = part["url"]
                    if url not in downloaded:
                        raw = os.path.join(work, "d%d" % len(downloaded))
                        common.http_download(url, raw, 60, max_bytes=MAX_FILE)
                        downloaded[url] = raw
                    tmp = os.path.join(folder, ".part-%s-%s" % (jid, name))
                    try:
                        cut_mp3(downloaded[url], tmp, part["start"], part["length"])
                        os.replace(tmp, dest)
                    finally:
                        if os.path.exists(tmp):
                            os.remove(tmp)
                    os.chmod(dest, 0o664)
                    common.append_credits(folder, {
                        "title": "%s: %s" % (title, b["label"]), "source": "Tabletop Audio SoundPad",
                        "creator": "Tabletop Audio", "license": LICENSE, "page_url": page_url}, today)
                seconds = save_mod.probe(dest)
                rel = os.path.relpath(dest, os.path.realpath(root)).replace(os.sep, "/")
                b["sounds"].append({"src": "dir:%s/%s" % (label, rel), "name": name,
                                    "duration": seconds})
                done_files += 1
                job_store.update(jid, percent=5 + int(85 * done_files / total),
                                 message="Saving sounds… %d of %d" % (done_files, total))
        banks, notes = layout(title, buttons, None)
        job_store.update(jid, percent=95, message="Making the build…")
        build = make_build("SoundPad - " + title, banks, notes)
        job_store.update(jid, state="done", percent=100, message="Done", build=build["id"],
                         name=build["name"], notes=notes,
                         folder=os.path.relpath(folder, os.path.realpath(root)))
    except common.SourceError as exc:
        job_store.update(jid, state="error", message=str(exc))
    except Exception as exc:  # report it in plain words, keep the server up
        job_store.update(jid, state="error", message="Something went wrong: %s" % exc)
    finally:
        shutil.rmtree(work, True)
