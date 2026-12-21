"""Shared pieces for finding sounds online: result shape, file names, credits, safe downloads."""
import http.client
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request

USER_AGENT = "soundboard-builder/1.1 (private home use)"

TYPES = ["Music", "Ambience", "Effects", "Creatures", "Voices", "Scene packs"]

ALLOWED_HOSTS = (
    "sounds.tabletopaudio.com",
    "tabletopaudio.com",
    "freesound.org",
    "cdn.freesound.org",
    "archive.org",
)
ALLOWED_SUFFIXES = (".archive.org", ".freesound.org")

MAX_STEM = 100
_BAD_CHARS = re.compile(r'[\\/:*?"<>|\x00-\x1f\x7f]')


class SourceError(Exception):
    """A source could not be reached or gave something unexpected. The message is plain words."""


def make_result(**kw):
    """One search result, always with every key. Missing keys get a default."""
    r = {
        "source": None, "id": None, "title": None, "creator": None,
        "duration": None, "license": None, "license_url": None, "page_url": None,
        "sample_url": None, "sample_kind": "audio", "ext": "mp3", "free": False,
    }
    r.update(kw)
    return r


def clean_name(title, source, ext):
    """File name '<title> - <source>.<ext>' that is safe on Windows, stem at most 100 characters."""
    tail = " - " + _BAD_CHARS.sub("", source or "")
    text = _BAD_CHARS.sub("", title or "")
    text = re.sub(r"\s+", " ", text).strip()
    text = text[: max(MAX_STEM - len(tail), 0)].strip(" .")
    if not text:
        text = "sound"
    return text + tail + "." + ext.lstrip(".")


def unique_path(folder, name):
    """Path in folder for name; if taken, 'name (2).ext', 'name (3).ext'... Never an existing file."""
    stem, ext = os.path.splitext(name)
    path = os.path.join(folder, name)
    n = 2
    while os.path.exists(path):
        path = os.path.join(folder, "%s (%d)%s" % (stem, n, ext))
        n += 1
    return path


def credits_line(r, today):
    """One credits.txt line for a result."""
    parts = [r.get("title"), r.get("source"), r.get("creator"), r.get("license"), r.get("page_url")]
    parts = [re.sub(r"\s+", " ", str(p if p is not None else "")).replace("|", "/").strip() for p in parts]
    return " | ".join(parts) + " | saved " + today


def append_credits(folder, r, today):
    """Add the credits line to folder/credits.txt (created with mode 664 if new)."""
    path = os.path.join(folder, "credits.txt")
    new = not os.path.exists(path)
    with open(path, "a", encoding="utf-8") as f:
        f.write(credits_line(r, today) + "\n")
    if new:
        os.chmod(path, 0o664)


def host_allowed(url):
    """True only for https URLs on the sites we are willing to download from."""
    try:
        p = urllib.parse.urlparse(url)
        host = (p.hostname or "").lower()
    except ValueError:
        return False
    if p.scheme != "https" or not host:
        return False
    return host in ALLOWED_HOSTS or host.endswith(ALLOWED_SUFFIXES)


def library_folders(root):
    """Real top folders of the library (not starting with _ or .) and the fixed list of types."""
    settings = []
    try:
        for n in sorted(os.listdir(root), key=str.lower):
            if n[0] in "_." or not os.path.isdir(os.path.join(root, n)):
                continue
            settings.append(n)
    except OSError:
        pass
    return {"settings": settings, "types": list(TYPES)}


def make_dirs(path):
    """mkdir -p; each folder it creates gets mode 2775. Existing folders are left alone."""
    path = os.path.abspath(path)
    missing = []
    p = path
    while not os.path.isdir(p):
        missing.append(p)
        parent = os.path.dirname(p)
        if parent == p:
            break
        p = parent
    for d in reversed(missing):
        try:
            os.mkdir(d)
        except FileExistsError:
            continue
        os.chmod(d, 0o2775)


class _CheckedRedirects(urllib.request.HTTPRedirectHandler):
    """Follow redirects only to hosts host_allowed() accepts."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not host_allowed(newurl):
            raise SourceError("the site sent us to a place we do not download from")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def http_get(url, timeout=15, headers=None, *, allowed_only=False, max_bytes=None):
    """GET a URL and return the bytes. Any failure becomes SourceError.

    allowed_only: the URL and every redirect must pass host_allowed() (use for downloads).
    max_bytes: raise SourceError if the body is bigger.
    timeout is also a total time limit for the whole read.
    """
    if allowed_only and not host_allowed(url):
        raise SourceError("that address is not on the list of sites we download from")
    h = {"User-Agent": USER_AGENT}
    h.update(headers or {})
    req = urllib.request.Request(url, headers=h)
    opener = urllib.request.build_opener(_CheckedRedirects) if allowed_only else urllib.request.build_opener()
    deadline = time.monotonic() + timeout
    try:
        with opener.open(req, timeout=timeout) as resp:
            chunks = []
            total = 0
            while True:
                if time.monotonic() > deadline:
                    raise SourceError("the site was too slow")
                chunk = resp.read1(4096)  # returns as soon as any data arrives
                if not chunk:
                    break
                total += len(chunk)
                if max_bytes is not None and total > max_bytes:
                    raise SourceError("the file is bigger than the allowed size")
                chunks.append(chunk)
            expected = resp.headers.get("Content-Length")
            if expected and expected.isdigit() and int(expected) != total:
                raise SourceError("the download was cut short")
            return b"".join(chunks)
    except SourceError:
        raise
    except urllib.error.HTTPError as e:
        raise SourceError("the site answered with an error (%s)" % e.code)
    except (urllib.error.URLError, http.client.HTTPException, OSError, ValueError) as e:
        raise SourceError("could not reach the site (%s)" % e)
