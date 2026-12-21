"""Internet Archive source: search audio items, then list the audio files inside one item."""
import json
import re
from urllib.parse import quote, urlencode

from . import common
from .common import SourceError, make_result

SOURCE = "Internet Archive"
SEARCH_URL = "https://archive.org/advancedsearch.php"
META_URL = "https://archive.org/metadata/"
DOWNLOAD_URL = "https://archive.org/download/"
DETAILS_URL = "https://archive.org/details/"
PAGE_SIZE = 20
MAX_SEARCH_BYTES = 1024 * 1024
MAX_META_BYTES = 8 * 1024 * 1024
MAX_FILES = 200

_ID_RE = re.compile(r"^[A-Za-z0-9._-]+$")
_AUDIO_RE = re.compile(r"\.(mp3|ogg|oga|opus|flac|wav|m4a)$", re.I)
_ODD_QUERY_CHARS = re.compile(r'[^\w\s.\'-]', re.U)


def _page(page):
    try:
        return max(int(page), 1)
    except (ValueError, TypeError):
        return 1


def _valid_id(ident):
    return isinstance(ident, str) and len(ident) <= 200 and bool(_ID_RE.fullmatch(ident)) \
        and ident not in (".", "..")


def license_info(url):
    """(short name, free?) from a licenseurl. Anything under creativecommons/publicdomain counts as free."""
    u = (url or "").strip()
    low = u.lower()
    if not low:
        return None, False
    if "publicdomain/zero" in low:
        return "CC0", True
    m = re.search(r"/licenses/([a-z-]+)/", low)
    if m:
        return "CC " + m.group(1).upper(), True
    if "publicdomain" in low or "creativecommons" in low:
        return "Public domain" if "publicdomain" in low else "Creative Commons", True
    return "See page", False


def _text(v):
    if isinstance(v, list):
        v = ", ".join(str(x) for x in v if x)
    v = str(v).strip() if v is not None else ""
    return v or None


def parse_duration(v):
    """Seconds from '3:05', '1:02:03' or '185.4'; None if it can not be read."""
    if v is None:
        return None
    s = str(v).strip()
    try:
        if ":" in s:
            secs = 0.0
            for part in s.split(":"):
                secs = secs * 60 + float(part)
            return secs
        return float(s)
    except ValueError:
        return None


def _json(raw, what):
    try:
        return json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        raise SourceError("Internet Archive gave an answer we could not read")


# Only items tagged as sound effects / ambience / field recordings. Without this, most hits are
# podcasts, radio shows and music albums.
SOUND_FILTER = ('(subject:"sound effects" OR subject:"sound effect" OR subject:sfx OR subject:ambience '
                'OR subject:ambient OR subject:"field recording" OR subject:"field recordings" '
                'OR title:"sound effects" OR title:sfx)')


def search(q, free_only, page):
    """Up to 20 audio items for a query (one result per item; use files() to list its sounds)."""
    words = re.sub(r"\s+", " ", _ODD_QUERY_CHARS.sub(" ", q or "")).strip()
    if not words:
        return []
    query = "(%s) AND mediatype:audio AND %s" % (words, SOUND_FILTER)
    if free_only:
        query += " AND licenseurl:*creativecommons*"
    params = [("q", query), ("fl[]", "identifier"), ("fl[]", "title"), ("fl[]", "creator"),
              ("fl[]", "licenseurl"), ("rows", PAGE_SIZE), ("page", _page(page)), ("output", "json")]
    raw = common.http_get(SEARCH_URL + "?" + urlencode(params, quote_via=quote),
                          allowed_only=True, max_bytes=MAX_SEARCH_BYTES)
    data = _json(raw, "search")
    try:
        docs = data["response"]["docs"]
        if not isinstance(docs, list):
            raise ValueError
    except (KeyError, TypeError, ValueError):
        raise SourceError("Internet Archive gave an answer we could not read")
    out = []
    for d in docs:
        if not isinstance(d, dict) or not _valid_id(d.get("identifier")):
            continue
        ident = d["identifier"]
        url = _text(d.get("licenseurl"))
        lic, free = license_info(url)
        out.append(make_result(
            source=SOURCE, id=ident, title=_text(d.get("title")) or ident,
            creator=_text(d.get("creator")), license=lic, license_url=url,
            page_url=DETAILS_URL + ident, sample_url=None, sample_kind=None,
            ext="mp3", free=free, item=True))
    return out


def files(identifier, q=""):
    """Audio files inside one item (.mp3 .ogg .oga .opus .flac .wav .m4a). Where an .mp3 exists next to
    other formats of the same name, only the .mp3 is listed. With a search `q`, files whose names
    hold more of its words come first (big sound-effect collections hold thousands of files)."""
    if not _valid_id(identifier):
        raise SourceError("that is not a valid Internet Archive item name")
    raw = common.http_get(META_URL + identifier, allowed_only=True, max_bytes=MAX_META_BYTES)
    data = _json(raw, "metadata")
    if not isinstance(data, dict) or not isinstance(data.get("files"), list):
        raise SourceError("Internet Archive gave an answer we could not read")
    md = data.get("metadata") if isinstance(data.get("metadata"), dict) else {}
    url = _text(md.get("licenseurl"))
    lic, free = license_info(url)
    creator = _text(md.get("creator"))

    cands = []
    for f in data["files"]:
        name = f.get("name") if isinstance(f, dict) else None
        if not isinstance(name, str) or not _AUDIO_RE.search(name):
            continue
        cands.append((name, f))
    words = set(re.findall(r"[a-z0-9]+", (q or "").lower())) if isinstance(q, str) else set()
    if words:
        def hits(c):
            return len(words & set(re.findall(r"[a-z0-9]+", c[0].lower())))
        cands.sort(key=hits, reverse=True)  # stable: same score keeps the item's own order
    has_mp3 = {n[:-4].lower() for n, _ in cands if n.lower().endswith(".mp3")}
    out = []
    for name, f in cands:
        stem, ext = name.rsplit(".", 1)
        if ext.lower() != "mp3" and stem.lower() in has_mp3:
            continue
        out.append(make_result(
            source=SOURCE, id=identifier + "/" + name,
            title=_text(f.get("title")) or stem.rsplit("/", 1)[-1],
            creator=creator, duration=parse_duration(f.get("length")),
            license=lic, license_url=url, page_url=DETAILS_URL + identifier,
            sample_url=DOWNLOAD_URL + identifier + "/" + quote(name, safe="/"),
            sample_kind="audio", ext=ext.lower(), free=free))
        if len(out) >= MAX_FILES:
            break
    return out
