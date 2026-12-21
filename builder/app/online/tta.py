"""Tabletop Audio source: reads the site's track list (once a day) and searches it."""
import json
import os
import re
import tempfile
from html.parser import HTMLParser
from urllib.parse import urljoin

from . import common
from .common import SourceError, make_result

SOURCE = "Tabletop Audio"
SITE = "https://tabletopaudio.com/"
LICENSE = "CC BY-NC-ND 4.0"
LICENSE_URL = "https://creativecommons.org/licenses/by-nc-nd/4.0/"
PAGE_SIZE = 20
CACHE_SECONDS = 24 * 3600
RETRY_AFTER = 3600   # after a failed refresh, wait this long before trying again
MAX_BYTES = 5 * 1024 * 1024
CACHE_NAME = "tta.json"

_NICE = {"scifi": "Sci-Fi"}
_SKIP_CLASSES = {"col-md-3", "mix"}

_SONG_RE = re.compile(
    r'song_(\d+)\s*:\s*\{\s*title\s*:\s*"((?:[^"\\]|\\.)*)"\s*,\s*artist\s*:\s*\w+\s*,'
    r'\s*mp3\s*:\s*(?:(\w+)\s*\+\s*)?"((?:[^"\\]|\\.)*)"\s*\}'
)
_BASE_RE = re.compile(r'\b(\w+)\s*=\s*"(https?://sounds\.tabletopaudio\.com/[^"]*)"')
_SCRIPT_RE = re.compile(r'<script[^>]+src=["\']([^"\']*tta[^"\']*\.js[^"\']*)["\']', re.I)


def _unescape(s):
    try:
        return json.loads('"%s"' % s)
    except ValueError:
        return s


class _CardParser(HTMLParser):
    """Collects, for each data-track="song_N", the genre classes and type text of its card."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.cards = {}      # num -> list of tags
        self._classes = []
        self._kind = ""
        self._in_i = False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        cls = (a.get("class") or "").split()
        if tag == "div" and "mix" in cls:
            self._classes = [c for c in cls if c not in _SKIP_CLASSES]
            self._kind = ""
        elif tag == "i":
            self._in_i = True
        track = a.get("data-track") or ""
        m = re.fullmatch(r"song_(\d+)", track)
        if m:
            num = int(m.group(1))
            if num not in self.cards:
                self.cards[num] = self._make_tags()

    def handle_endtag(self, tag):
        if tag == "i":
            self._in_i = False

    def handle_data(self, data):
        if self._in_i and not self._kind:
            self._kind = data.strip()

    def _make_tags(self):
        words = [_NICE.get(c, c.capitalize()) for c in self._classes]
        for part in self._kind.split("+"):
            part = part.strip()
            if part:
                words.append(part.capitalize())
        seen, tags = set(), []
        for w in words:
            if w.lower() not in seen:
                seen.add(w.lower())
                tags.append(w)
        return tags


def find_player_url(page_html):
    """The player script's address, read from the page (its ?d= part changes)."""
    m = _SCRIPT_RE.search(page_html)
    if not m:
        raise SourceError("Tabletop Audio changed its page, can't read the track list")
    return urljoin(SITE, m.group(1))


def parse(page_html, player_js):
    """Catalog entries {num, title, tags, mp3} from the page cards and the player script."""
    bases = {name: url for name, url in _BASE_RE.findall(player_js)}
    entries = []
    for num, title, var, path in _SONG_RE.findall(player_js):
        path = _unescape(path)
        if var:
            if var not in bases:
                continue
            mp3 = bases[var] + path
        else:
            mp3 = path
        entries.append({"num": int(num), "title": _unescape(title), "tags": [], "mp3": mp3})
    if not entries:
        raise SourceError("Tabletop Audio changed its page, can't read the track list")
    parser = _CardParser()
    try:
        parser.feed(page_html)
        parser.close()
    except Exception:
        pass
    for e in entries:
        e["tags"] = parser.cards.get(e["num"], [])
    entries.sort(key=lambda e: e["num"])
    return entries


def _read_cache(path):
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data.get("entries"), list) and isinstance(data.get("fetched"), (int, float)):
            return data
    except (OSError, ValueError, AttributeError):
        pass
    return None


_last_failure = {}   # cache path -> (time, message); used when there is no cache file


def _write_cache(path, entries, now, tried=None):
    try:
        folder = os.path.dirname(path)
        os.makedirs(folder, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=folder, suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"fetched": now, "tried": tried, "entries": entries}, f)
        os.replace(tmp, path)
    except OSError:
        pass


def catalog(cache_dir, now):
    """The track list. Fetched at most once per 24 h; stale copy used if the site fails."""
    path = os.path.join(cache_dir, CACHE_NAME)
    cached = _read_cache(path)
    if cached and 0 <= now - cached["fetched"] < CACHE_SECONDS:
        return cached["entries"]
    tried = cached.get("tried") if cached else None
    if not isinstance(tried, (int, float)):
        tried = None
    if tried is not None and 0 <= now - tried < RETRY_AFTER:
        return cached["entries"]
    fail = _last_failure.get(path)
    if not cached and fail and 0 <= now - fail[0] < RETRY_AFTER:
        raise SourceError(fail[1])
    try:
        page = common.http_get(SITE, allowed_only=True, max_bytes=MAX_BYTES).decode("utf-8", "replace")
        js = common.http_get(find_player_url(page), allowed_only=True, max_bytes=MAX_BYTES).decode("utf-8", "replace")
        entries = parse(page, js)
    except SourceError as err:
        if cached:
            _write_cache(path, cached["entries"], cached["fetched"], tried=now)
            return cached["entries"]
        _last_failure[path] = (now, str(err))
        raise
    _last_failure.pop(path, None)
    _write_cache(path, entries, now)
    return entries


def _to_result(e):
    return make_result(
        source=SOURCE, id=str(e["num"]), title=e["title"], creator=SOURCE,
        license=LICENSE, license_url=LICENSE_URL, page_url=SITE,
        # "server": the MP3 host answers 403 without a Referer the browser won't send, so the
        # sample plays through /api/online/sample-audio (which looks the MP3 up by id).
        sample_url=e["mp3"], sample_kind="server", ext="mp3", free=True,
    )


_ID = re.compile(r"[0-9]{1,6}")


def valid_id(ident):
    """True if ident has the shape of a Tabletop Audio result id (a track number)."""
    return isinstance(ident, str) and bool(_ID.fullmatch(ident))


def mp3_for(cache_dir, ident):
    """The MP3 address for result id `ident` (the track number), read from the cached catalog.

    None if the id is not a track number we know. Raises SourceError if the catalog can't be read.
    """
    if not valid_id(ident):
        return None
    import time
    num = int(ident)
    for e in catalog(cache_dir, time.time()):
        if e.get("num") == num:
            return e.get("mp3")
    return None


def search(cache_dir, q, page):
    """Results for q (every word must start a word of the title or tags), 20 per page, page from 1."""
    import time
    # each search word must start a word of the title or tags ("rain" finds Rainy Village, not Train)
    words = re.findall(r"[a-z0-9]+", (q or "").lower())
    out = []
    for e in catalog(cache_dir, time.time()):
        hay = re.findall(r"[a-z0-9]+", (e["title"] + " " + " ".join(e["tags"])).lower())
        if all(any(h.startswith(w) for h in hay) for w in words):
            out.append(e)
    try:
        page = max(1, int(page or 1))
    except (TypeError, ValueError):
        page = 1
    start = (page - 1) * PAGE_SIZE
    return [_to_result(e) for e in out[start:start + PAGE_SIZE]]


# the site's own tags, with its stray spellings tidied ("Ambience," and "Scif")
_TAG_FIX = {"ambience,": "Ambience", "scif": "Sci-Fi"}


def _tags(e):
    out = []
    for t in e.get("tags") or []:
        t = _TAG_FIX.get(t.strip().lower(), t.strip().rstrip(","))
        if t and t not in out:
            out.append(t)
    return out


KINDS = ("nomusic", "light", "both", "music")


def kind_of(tags):
    """How a track sounds, from its tags (most have both Ambience and Music):
    nomusic = ambience only, light = ambience with minimal music,
    both = ambience with music, music = music without ambience."""
    low = {t.lower() for t in tags}
    music, amb = "music" in low, "ambience" in low
    if music and not amb:
        return "music"
    if music:
        return "both"
    if "minimal music" in low:
        return "light"
    return "nomusic"


def browse(cache_dir, tags, page, kind=None):
    """The whole collection, newest first, optionally only tracks having every tag in `tags`
    and of one kind (see kind_of).

    Returns {"results": [...20 per page], "total": n matching, "tags": {tag: count among
    tracks of the chosen kind}, "kinds": {kind: count among tracks with the chosen tags}}.
    """
    import time
    want = {t.strip().lower() for t in (tags or []) if isinstance(t, str) and t.strip()}
    kind = kind if kind in KINDS else None
    entries = sorted(catalog(cache_dir, time.time()), key=lambda e: e["num"], reverse=True)
    counts, kinds, hits = {}, dict.fromkeys(KINDS, 0), []
    for e in entries:
        tg = _tags(e)
        k = kind_of(tg)
        has_tags = want <= {t.lower() for t in tg}
        if kind is None or k == kind:
            for t in tg:
                counts[t] = counts.get(t, 0) + 1
        if has_tags:
            kinds[k] += 1
            if kind is None or k == kind:
                hits.append(e)
    try:
        page = max(1, int(page or 1))
    except (TypeError, ValueError):
        page = 1
    start = (page - 1) * PAGE_SIZE
    return {"results": [_to_result(e) for e in hits[start:start + PAGE_SIZE]], "total": len(hits),
            "tags": counts, "kinds": kinds}
