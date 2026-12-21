"""Saving one online sound into the sound library, as a background job.

Steps: check length -> download to <target>/.part-<job> -> ffmpeg to MP3 if needed ->
measure (ffprobe) -> same sound already there? -> free name -> rename -> chmod 664 -> credits line.
Every failure removes the .part files and leaves a plain message for Ed.
"""
import datetime
import math
import os
import re
import secrets
import shutil
import subprocess
import threading
import time

from . import common, ytdlp
from .common import SourceError

MAX_BYTES = 300 * 1024 * 1024
MAX_SECONDS = 3 * 3600
HTTP_TIMEOUT = 1800          # whole download, seconds
CONVERT_TIMEOUT = 1800
PROBE_TIMEOUT = 60
STALE_SECONDS = 3600         # .part-* / .ytdl-* older than this are leftovers
KEEP_JOBS = 200

DIRECT = ("Tabletop Audio", "Freesound", "Internet Archive")
SITES = {"YouTube": "youtube", "SoundCloud": "soundcloud"}
PART = ".part-"
YTDL = ".ytdl-"

_EXT = re.compile(r"[a-z0-9]{1,5}")
_SUB_BAD = re.compile(r'[:*?"<>|\x00-\x1f\x7f]')
_SAVE_LOCK = threading.Lock()
# Only one download/convert at a time: the container has 1 GB of memory and the disk is shared.
_HEAVY = threading.BoundedSemaphore(1)
WAITING = "Waiting for another save to finish…"
_SWEPT = set()
_SWEEP_LOCK = threading.Lock()

FAILED = "Something went wrong while saving that sound, so nothing was saved. Please try again."
TOO_LONG = "That sound is longer than 3 hours, so it was not saved."
TOO_BIG = "That sound is over 300 MB, too big to save."


class TargetError(ValueError):
    """The folder Ed picked is not allowed. The message is plain words."""


# ------------------------------------------------------------------ jobs
class JobStore:
    """Save jobs in memory. get() hands out copies so callers can't change a running job."""

    def __init__(self):
        self._lock = threading.Lock()
        self._jobs = {}

    def new(self):
        jid = secrets.token_hex(8)
        with self._lock:
            self._jobs[jid] = {"state": "running", "percent": 0, "message": "Saving…",
                               "saved": None, "existing": False, "_t": time.time()}
            if len(self._jobs) > KEEP_JOBS:
                done = sorted((j["_t"], k) for k, j in self._jobs.items()
                              if j["state"] in ("done", "error"))
                for _, k in done[: len(self._jobs) - KEEP_JOBS]:
                    del self._jobs[k]
        return jid

    def update(self, jid, **kw):
        with self._lock:
            if jid in self._jobs:
                self._jobs[jid].update(kw)

    def get(self, jid):
        with self._lock:
            j = self._jobs.get(jid)
            if j is None:
                return None
            return {k: (dict(v) if isinstance(v, dict) else v) for k, v in j.items() if k != "_t"}


# ------------------------------------------------------------------ checks
def known_duration(v):
    """A duration we can trust: a finite number >= 0. Anything else is unknown (None)."""
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    if not math.isfinite(v) or v < 0:
        return None
    return float(v)


def _text(v, limit=300):
    if v is None:
        return None
    return re.sub(r"\s+", " ", str(v)).strip()[:limit] or None


def check_result(r):
    """A clean copy of a result the browser sent, or SourceError (plain words) if we won't save it."""
    if not isinstance(r, dict):
        raise SourceError("that is not a sound we can save")
    source = r.get("source")
    if source not in DIRECT and source not in SITES:
        raise SourceError("that is not a sound we can save")
    ext = r.get("ext") if r.get("ext") is not None else "mp3"
    if not isinstance(ext, str) or not _EXT.fullmatch(ext.lower()):
        raise SourceError("that is not a sound we can save")
    out = {
        "source": source, "id": _text(r.get("id")), "title": _text(r.get("title")),
        "creator": _text(r.get("creator")), "license": _text(r.get("license")),
        "page_url": _text(r.get("page_url"), 2000), "duration": known_duration(r.get("duration")),
        "ext": ext.lower(), "sample_url": None,
    }
    if source in SITES:
        if not isinstance(r.get("id"), str):
            raise SourceError("that is not a sound we can save")
        out["page_url"] = ytdlp.page_url(SITES[source], r["id"])   # raises on a bad id
        out["id"] = r["id"]
        out["ext"] = "mp3"
    else:
        if r.get("item"):
            raise SourceError("open this item and save one of the sounds inside it")
        url = r.get("sample_url")
        if not isinstance(url, str) or not common.host_allowed(url):
            raise SourceError("that sound's address is not on the list of sites we download from")
        out["sample_url"] = url
    return out


def target_folder(root, setting, kind, subfolder):
    """<root>/<setting>/<type>[/<subfolder>] after checking each part. Raises TargetError."""
    folders = common.library_folders(root)
    if not isinstance(setting, str) or setting not in folders["settings"]:
        raise TargetError("pick one of the library's setting folders")
    if not isinstance(kind, str) or kind not in folders["types"]:
        raise TargetError("pick one of the sound types")
    parts = [setting, kind]
    if subfolder is not None:
        if not isinstance(subfolder, str):
            raise TargetError("that subfolder name can't be used")
        sub = subfolder.strip()
        if sub:
            if "/" in sub or "\\" in sub or sub[0] in "._" or os.path.isabs(sub):
                raise TargetError("a subfolder name can't have / or \\ or start with . or _")
            sub = re.sub(r"\s+", " ", _SUB_BAD.sub("", sub)).strip()[:100].rstrip(" .")
            # check again: removing characters can leave an empty name or one starting with . or _
            if not sub or sub[0] in "._" or sub in (".", ".."):
                raise TargetError("that subfolder name can't be used")
            parts.append(sub)
    base = os.path.realpath(root)
    path = os.path.realpath(os.path.join(base, *parts))
    if not path.startswith(base + os.sep):
        raise TargetError("that folder is outside the sound library")
    return path


# ------------------------------------------------------------------ tools (patched in tests)
def probe(path):
    """Length of a sound file in seconds (ffprobe), or None if it can't be read."""
    try:
        out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                              "-of", "default=nw=1:nk=1", path], capture_output=True, text=True,
                             timeout=PROBE_TIMEOUT)
        v = float(out.stdout.strip())
    except (ValueError, subprocess.SubprocessError, OSError):
        return None
    return round(v, 2) if math.isfinite(v) and v >= 0 else None


def to_mp3(src, dst):
    """Convert any sound file to MP3 192 kbps, keeping channels and sample rate."""
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", src, "-vn",
           "-b:a", "192k", "-f", "mp3", dst]
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=CONVERT_TIMEOUT)
    except subprocess.TimeoutExpired:
        raise SourceError("turning it into an MP3 took too long")
    except OSError:
        raise SourceError("the MP3 converter is not installed")
    if res.returncode != 0 or not os.path.exists(dst):
        raise SourceError("that file could not be turned into an MP3")


# ------------------------------------------------------------------ the job
def start(job_store, result, target_dir, *, data_dir="/data", library_root="/library",
          label="Sound library"):
    """Start saving result (already checked with check_result) into target_dir. Returns the job id."""
    jid = job_store.new()
    job_store.update(jid, state="waiting", message=WAITING)
    t = threading.Thread(target=run, name="save-" + jid, daemon=True,
                         args=(job_store, jid, result, target_dir, data_dir, library_root, label))
    t.start()
    return jid


def _remove(path):
    try:
        os.remove(path)
    except OSError:
        pass


def _credits_key(r):
    line = common.credits_line(r, "")
    return line[: line.rindex(" | saved ")] + " | saved "


def find_existing(folder, name, r, size):
    """Path of the same sound already saved here (same size, same credits entry), or None."""
    try:
        with open(os.path.join(folder, "credits.txt"), encoding="utf-8") as f:
            key = _credits_key(r)
            if not any(line.startswith(key) for line in f):
                return None
    except OSError:
        return None
    stem, ext = os.path.splitext(name)
    path, n = os.path.join(folder, name), 2
    while os.path.lexists(path):
        try:
            if os.path.isfile(path) and os.path.getsize(path) == size:
                return path
        except OSError:
            pass
        path = os.path.join(folder, "%s (%d)%s" % (stem, n, ext))
        n += 1
    return None


def _saved(path, root, label, duration):
    rel = os.path.relpath(path, os.path.realpath(root)).replace(os.sep, "/")
    return {"src": "dir:%s/%s" % (label, rel), "name": os.path.basename(path),
            "duration": duration, "path": rel}


def run(job_store, jid, r, folder, data_dir, root, label):
    part = os.path.join(folder, PART + jid)
    conv = part + "-mp3"
    try:
        sweep_once(root)
    except Exception:
        pass
    try:
        with _HEAVY:
            job_store.update(jid, state="running", message="Saving…")
            _run(job_store, jid, r, folder, data_dir, root, label, part, conv)
    except SourceError as e:
        msg = str(e).strip() or FAILED
        job_store.update(jid, state="error", message=msg[0].upper() + msg[1:], saved=None)
    except Exception:
        job_store.update(jid, state="error", message=FAILED, saved=None)
    finally:
        _remove(part)
        _remove(conv)


def _run(job_store, jid, r, folder, data_dir, root, label, part, conv):
    if r["duration"] is not None and r["duration"] > MAX_SECONDS:
        raise SourceError(TOO_LONG)
    common.make_dirs(folder)
    if os.path.realpath(folder) != folder or not os.path.isdir(folder):
        raise SourceError("that folder could not be used")
    job_store.update(jid, percent=5)

    if r["source"] in SITES:
        def progress(p):
            job_store.update(jid, percent=5 + int(max(0.0, min(float(p), 100.0)) * 0.8))
        ytdlp.download(data_dir, SITES[r["source"]], r["id"], part, progress)
        made = part
    else:
        common.http_download(r["sample_url"], part, timeout=HTTP_TIMEOUT, allowed_only=True,
                             max_bytes=MAX_BYTES)
        made = part
        job_store.update(jid, percent=80)
        if r["ext"] != "mp3":
            to_mp3(part, conv)
            _remove(part)
            made = conv
    job_store.update(jid, percent=90)

    if not os.path.isfile(made):
        raise SourceError("the download did not give us a file")
    size = os.path.getsize(made)
    if size > MAX_BYTES:
        raise SourceError(TOO_BIG)
    seconds = probe(made)
    if seconds is None:
        raise SourceError("the downloaded file is not a sound we can read, so it was not saved")
    if seconds > MAX_SECONDS:
        raise SourceError(TOO_LONG)

    name = common.clean_name(r["title"], r["source"], "mp3")
    with _SAVE_LOCK:
        old = find_existing(folder, name, r, size)
        if old:
            saved = _saved(old, root, label, seconds)
            job_store.update(jid, state="done", percent=100, existing=True, saved=saved,
                             message="Already in your library: " + saved["path"])
            return
        dest = common.unique_path(folder, name)
        os.rename(made, dest)
        os.chmod(dest, 0o664)
        saved = _saved(dest, root, label, seconds)
        message = "Saved to " + saved["path"]
        # credits inside the lock, so a second save of the same sound sees this one
        try:
            common.append_credits(folder, r, datetime.date.today().isoformat())
        except OSError:
            message += " (but the credits line could not be written)"
    job_store.update(jid, state="done", percent=100, existing=False, saved=saved, message=message)


# ------------------------------------------------------------------ leftovers
def sweep(root, now=None, max_age=STALE_SECONDS):
    """Remove .part-* files and .ytdl-* folders older than max_age under root. Returns how many."""
    now = time.time() if now is None else now
    removed = 0
    if not os.path.isdir(root):
        return 0
    for here, dirs, files in os.walk(root):
        keep = []
        for d in dirs:
            p = os.path.join(here, d)
            if d.startswith(YTDL):
                try:
                    st = os.lstat(p)
                    if not os.path.islink(p) and now - st.st_mtime > max_age:
                        shutil.rmtree(p)
                        removed += 1
                except OSError:
                    pass
            elif d[0] not in "._":
                keep.append(d)
        dirs[:] = keep
        for n in files:
            if not n.startswith(PART):
                continue
            p = os.path.join(here, n)
            try:
                st = os.lstat(p)
                if os.path.isfile(p) and not os.path.islink(p) and now - st.st_mtime > max_age:
                    os.remove(p)
                    removed += 1
            except OSError:
                pass
    return removed


def sweep_once(root):
    """sweep(root) the first time it is called for this root in this process."""
    with _SWEEP_LOCK:
        if root in _SWEPT:
            return 0
        _SWEPT.add(root)
    try:
        return sweep(root)
    except OSError:
        return 0
