"""Freesound source: searches the API and returns the HQ preview MP3 of each sound.

The key goes in a request header only, and no error text may contain it.
"""
import json
import re
from urllib.parse import quote, urlencode

from . import common
from .common import SourceError, make_result

SOURCE = "Freesound"
KEY_MISSING = "add your free Freesound key"
KEY_REJECTED = "Freesound key not accepted"
ENDPOINT = "https://freesound.org/apiv2/search/text/"
PAGE_SIZE = 20
MAX_BYTES = 2 * 1024 * 1024
FIELDS = "id,name,username,license,duration,previews,url"
FREE_FILTER = 'license:("Creative Commons 0" OR "Attribution" OR "Attribution NonCommercial")'

_KEY_RE = re.compile(r"^[A-Za-z0-9]{8,128}$")
_EXT_RE = re.compile(r"\.(wav|mp3|ogg|flac|aif|aiff|m4a)$", re.I)


def license_name(url):
    """(short name, free?) from a Creative Commons URL."""
    u = (url or "").lower()
    if "publicdomain/zero" in u:
        return "CC0", True
    if "sampling" in u:
        return "Sampling+", False
    if "/by-nc/" in u:
        return "CC BY-NC", True
    if "/by/" in u:
        return "CC BY", True
    return "See page", False


def search(key, q, free_only, page):
    """Up to 20 results for a query. Raises SourceError with a plain message."""
    key = (key or "").strip()
    if not key:
        raise SourceError(KEY_MISSING)
    if not _KEY_RE.match(key):
        raise SourceError(KEY_REJECTED)
    params = [("query", q), ("page", max(int(page or 1), 1)),
              ("page_size", PAGE_SIZE), ("fields", FIELDS)]
    query = urlencode(params, quote_via=quote)
    if free_only:
        query += "&filter=" + quote(FREE_FILTER, safe=':()"')
    try:
        raw = common.http_get(ENDPOINT + "?" + query, headers={"Authorization": "Token " + key},
                              allowed_only=True, max_bytes=MAX_BYTES)
    except SourceError as e:
        msg = str(e)
        if "(401)" in msg or "(403)" in msg:
            raise SourceError(KEY_REJECTED)
        raise SourceError(msg.replace(key, "***"))
    try:
        data = json.loads(raw.decode("utf-8"))
        items = data["results"]
        if not isinstance(items, list):
            raise ValueError
    except (ValueError, KeyError, TypeError, UnicodeDecodeError):
        raise SourceError("Freesound gave an answer we could not read")
    out = []
    for it in items:
        try:
            sample = (it.get("previews") or {}).get("preview-hq-mp3")
            if not sample or it.get("id") is None:
                continue
            lic, free = license_name(it.get("license"))
            out.append(make_result(
                source=SOURCE, id=str(it["id"]),
                title=_EXT_RE.sub("", str(it.get("name") or "")) or "sound",
                creator=it.get("username"), duration=it.get("duration"),
                license=lic, license_url=it.get("license"), page_url=it.get("url"),
                sample_url=sample, ext="mp3", free=free))
        except AttributeError:
            continue
    return out
