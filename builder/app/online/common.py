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

# Extra request headers some hosts insist on (exact host name -> headers). Tabletop Audio's MP3
# server answers 403 without a Referer from its own site. Applied to the first request and to
# every redirect (added when a redirect lands on such a host, removed when it leaves).
HOST_HEADERS = {
    "sounds.tabletopaudio.com": {"Referer": "https://tabletopaudio.com/"},
}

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
    # user@host, backslashes and %-escapes in the host part are read differently by different
    # parsers; refuse them so what we check is always what urllib connects to.
    if any(c in p.netloc for c in "@\\%"):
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


def host_headers(url):
    """The extra headers HOST_HEADERS lists for url's host ({} for most hosts)."""
    try:
        host = (urllib.parse.urlparse(url).hostname or "").lower()
    except ValueError:
        return {}
    return dict(HOST_HEADERS.get(host, {}))


def _host(url):
    try:
        return (urllib.parse.urlparse(url).hostname or "").lower()
    except ValueError:
        return ""


def _apply_host_headers(req, url):
    """Swap the per-host headers on req for the ones url's host needs."""
    for hdrs in HOST_HEADERS.values():
        for name in hdrs:
            req.remove_header(name.capitalize())   # urllib stores names capitalized
    for name, value in host_headers(url).items():
        req.add_header(name, value)


class _HostHeaderRedirects(urllib.request.HTTPRedirectHandler):
    """Follow redirects, keeping the per-host headers right for the new host."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new is not None:
            _apply_host_headers(new, newurl)
            if _host(newurl) != _host(req.full_url):
                new.remove_header("Authorization")   # a key never follows us to another site
        return new


class _CheckedRedirects(_HostHeaderRedirects):
    """Follow redirects only to hosts host_allowed() accepts."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not host_allowed(newurl):
            raise SourceError("the site sent us to a place we do not download from")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _open(url, sock_timeout, headers, allowed_only):
    """Open url (allow-list, per-host headers, checked redirects). Failures -> SourceError."""
    if allowed_only and not host_allowed(url):
        raise SourceError("that address is not on the list of sites we download from")
    h = {"User-Agent": USER_AGENT}
    h.update(host_headers(url))
    h.update(headers or {})
    req = urllib.request.Request(url, headers=h)
    opener = urllib.request.build_opener(_CheckedRedirects if allowed_only else _HostHeaderRedirects)
    try:
        return opener.open(req, timeout=sock_timeout)
    except SourceError:
        raise
    except urllib.error.HTTPError as e:
        raise SourceError("the site answered with an error (%s)" % e.code)
    except (urllib.error.URLError, http.client.HTTPException, OSError, ValueError) as e:
        raise SourceError("could not reach the site (%s)" % e)


class Stream:
    """An open download read piece by piece: .length (int or None), .chunks(), .close().

    chunks() raises SourceError when the total time or byte limit is passed or the site drops.
    close() is safe to call more than once, also while another thread reads.
    """

    def __init__(self, resp, deadline, max_bytes):
        self._resp = resp
        self._deadline = deadline
        self._max = max_bytes
        cl = resp.headers.get("Content-Length")
        self.length = int(cl) if cl and cl.isdigit() else None

    def chunks(self, size=65536):
        total = 0
        while True:
            if time.monotonic() > self._deadline:
                raise SourceError("the site was too slow")
            try:
                chunk = self._resp.read1(size)  # returns as soon as any data arrives
            except (http.client.HTTPException, OSError, ValueError) as e:
                raise SourceError("could not reach the site (%s)" % e)
            if not chunk:
                return
            total += len(chunk)
            if self._max is not None and total > self._max:
                raise SourceError("the file is bigger than the allowed size")
            yield chunk

    def close(self):
        try:
            self._resp.close()
        except Exception:
            pass


def open_stream(url, *, timeout, max_bytes, headers=None, allowed_only=True, read_timeout=30):
    """Start a GET for passing a file on as it arrives (e.g. to the browser) without holding it.

    Same rules as http_get: allow-list on the URL and every redirect, per-host headers.
    timeout is the total time for the whole read; read_timeout the longest wait for one piece.
    Refuses at once (SourceError) if the site says the file is over max_bytes.
    """
    resp = _open(url, min(read_timeout, timeout), headers, allowed_only)
    stream = Stream(resp, time.monotonic() + timeout, max_bytes)
    if max_bytes is not None and stream.length is not None and stream.length > max_bytes:
        stream.close()
        raise SourceError("the file is bigger than the allowed size")
    return stream


def _fetch(url, timeout, headers, allowed_only, max_bytes, sink):
    """GET url and hand each piece of the body to sink(bytes). Returns the byte count.

    Shared by http_get and http_download so both keep the same rules: allow-list on the URL and
    every redirect, per-host headers, max_bytes cap, total time limit, cut-short check,
    failures -> SourceError.
    """
    resp = _open(url, timeout, headers, allowed_only)
    stream = Stream(resp, time.monotonic() + timeout, max_bytes)
    try:
        total = 0
        for chunk in stream.chunks():
            total += len(chunk)
            try:
                sink(chunk)
            except OSError as e:  # disk full etc.: not the site's fault
                raise SourceError("could not write the downloaded file (%s)" % e.strerror)
        if stream.length is not None and stream.length != total:
            raise SourceError("the download was cut short")
        return total
    finally:
        stream.close()


def http_get(url, timeout=15, headers=None, *, allowed_only=True, max_bytes=None):
    """GET a URL and return the bytes. Any failure becomes SourceError.

    allowed_only: the URL and every redirect must pass host_allowed() (default; pass False only
    for an address that is not a download, on purpose).
    max_bytes: raise SourceError if the body is bigger.
    timeout is also a total time limit for the whole read.
    For big files use http_download, which never holds the whole body in memory.
    """
    chunks = []
    _fetch(url, timeout, headers, allowed_only, max_bytes, chunks.append)
    return b"".join(chunks)


def http_download(url, dest_path, timeout=15, headers=None, *, allowed_only=True, max_bytes=None):
    """GET a URL straight into dest_path, piece by piece (same rules as http_get).

    Returns the number of bytes written. On any failure dest_path is removed and SourceError raised.
    """
    if allowed_only and not host_allowed(url):
        raise SourceError("that address is not on the list of sites we download from")
    try:
        with open(dest_path, "wb") as f:
            return _fetch(url, timeout, headers, allowed_only, max_bytes, f.write)
    except BaseException as e:
        try:
            os.remove(dest_path)
        except OSError:
            pass
        if isinstance(e, OSError):
            raise SourceError("could not write the downloaded file (%s)" % e.strerror)
        raise
