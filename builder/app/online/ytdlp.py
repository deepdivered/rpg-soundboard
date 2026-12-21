"""YouTube and SoundCloud through yt-dlp. yt-dlp only ever gets a URL built from a checked result id."""
import json
import os
import re
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import threading
import time

from .common import SourceError, make_result

SITES = {
    "youtube": {"name": "YouTube", "prefix": "ytsearch"},
    "soundcloud": {"name": "SoundCloud", "prefix": "scsearch", "page_size": 10},  # 20 at once often takes over 13 s
}
PAGE_SIZE = 20
MAX_PAGE = 10
MAX_SECONDS = 3 * 3600
MAX_MB = 300
# The search route gives up on a source after server.SOURCE_TIMEOUT (15 s); yt-dlp must be killed
# by then too, or each new search would pile up more processes. SLOT_WAIT + SEARCH_TIMEOUT <= 15.
SEARCH_TIMEOUT = 13
INFO_TIMEOUT = 60
DOWNLOAD_TIMEOUT = 1800
UPDATE_TIMEOUT = 300
SAMPLE_SECONDS = 120
SAMPLE_WATCHDOG = 150
# At most SLOTS yt-dlp runs at once (search, info, samples; the container has 1 GB of memory).
SLOTS = 3
SLOT_WAIT = 2
BUSY = "busy, try again in a moment"
_SLOTS = threading.BoundedSemaphore(SLOTS)
# yt-dlp may write fragment files into its working folder (SoundCloud HLS does), and the app's own
# folder is read-only in the container. So every yt-dlp run gets a fresh scratch folder under
# <data>/cache, removed when the run ends; leftovers older than SCRATCH_MAX_AGE are swept.
SCRATCH = ".ytsample-"
SCRATCH_MAX_AGE = 3600

_YT_ID = re.compile(r"[A-Za-z0-9_-]{11}")
_SC_PART = re.compile(r"[A-Za-z0-9_-]+")
_PERCENT = re.compile(r"(\d+(?:\.\d+)?)%")
_CTRL = re.compile(r"[\x00-\x1f\x7f]+")


def _site(site):
    if not isinstance(site, str) or site not in SITES:
        raise SourceError("unknown site")
    return SITES[site]


def _page(page):
    """Page number 1..MAX_PAGE (odd values -> 1); None past MAX_PAGE (no more results)."""
    try:
        page = max(int(page), 1)
    except (ValueError, TypeError, OverflowError):
        return 1
    return None if page > MAX_PAGE else page


def _take_slot():
    """Take one of the SLOTS run slots (waiting up to SLOT_WAIT s) and return the semaphore."""
    slots = _SLOTS
    if not slots.acquire(timeout=SLOT_WAIT):
        raise SourceError(BUSY)
    return slots


def binary(data_dir):
    """Command prefix for yt-dlp: a newer copy under <data>/tools/yt-dlp if there is one, else the image's."""
    tools = os.path.join(data_dir, "tools", "yt-dlp")
    if os.path.isdir(os.path.join(tools, "yt_dlp")):
        return ["env", "PYTHONPATH=" + tools, sys.executable, "-m", "yt_dlp"]
    return ["yt-dlp"]


def page_url(site, ident):
    """Web address for a result id. Raises SourceError('bad id') unless the id is exactly the expected shape."""
    _site(site)
    if not isinstance(ident, str):
        raise SourceError("bad id")
    if site == "youtube":
        if not _YT_ID.fullmatch(ident):
            raise SourceError("bad id")
        return "https://www.youtube.com/watch?v=" + ident
    parts = ident.split("/")
    if len(parts) != 2 or not all(_SC_PART.fullmatch(p) for p in parts):
        raise SourceError("bad id")
    return "https://soundcloud.com/%s/%s" % (parts[0], parts[1])


def license_badge(text):
    """(short name, free?) from the license text yt-dlp reports. Any Creative Commons counts as free."""
    t = (text or "").strip().lower()
    if not t:
        return "unknown", False
    if t.startswith("cc-") or t.startswith("cc "):
        return "CC " + t[3:].upper(), True
    if "creative commons" in t:
        m = re.search(r"attribution(?:[- ]noncommercial)?(?:[- ]share ?alike|[- ]no ?derivs?)?", t)
        word = m.group(0) if m else "attribution"
        name = "BY"
        if "noncommercial" in word:
            name += "-NC"
        if "sharealike" in word.replace(" ", ""):
            name += "-SA"
        if "noderiv" in word.replace(" ", ""):
            name += "-ND"
        return "CC " + name, True
    return "unknown", False


def scratch_parent(data_dir):
    return os.path.join(data_dir, "cache")


def sweep_scratch(folder, now=None, max_age=SCRATCH_MAX_AGE):
    """Remove SCRATCH* folders in folder (not below it) older than max_age. Returns how many.

    Only real folders whose name starts with SCRATCH; links and files are left alone.
    """
    now = time.time() if now is None else now
    removed = 0
    try:
        names = os.listdir(folder)
    except OSError:
        return 0
    for n in names:
        if not n.startswith(SCRATCH):
            continue
        p = os.path.join(folder, n)
        try:
            st = os.lstat(p)
            if stat.S_ISDIR(st.st_mode) and now - st.st_mtime > max_age:
                shutil.rmtree(p)
                removed += 1
        except OSError:
            pass
    return removed


def make_scratch(data_dir):
    """A new empty scratch folder for one yt-dlp run (caller removes it).

    Under <data>/cache (old leftovers swept first); if that can't be written, the system temp folder.
    """
    parent = scratch_parent(data_dir)
    try:
        os.makedirs(parent, exist_ok=True)
        sweep_scratch(parent)
        return tempfile.mkdtemp(prefix=SCRATCH, dir=parent)
    except OSError:
        pass
    try:
        return tempfile.mkdtemp(prefix=SCRATCH)
    except OSError as e:
        raise SourceError("could not make a work folder (%s)" % (e.strerror or e))


def _fail_text(proc_stderr):
    lines = [l.strip() for l in (proc_stderr or "").splitlines() if l.strip()]
    errs = [l for l in lines if l.startswith("ERROR")]
    last = (errs or lines or [""])[-1]
    last = _CTRL.sub(" ", last)[:150]
    return " (%s)" % last if last else ""


def _run(args, timeout, what, cwd=None):
    """Run a command without a shell. Every failure becomes a SourceError in plain words."""
    try:
        p = subprocess.run(args, capture_output=True, text=True, timeout=timeout, check=False, cwd=cwd)
    except FileNotFoundError:
        raise SourceError("the %s tool is not installed" % what)
    except subprocess.TimeoutExpired:
        raise SourceError("%s took too long" % what)
    except OSError as e:
        raise SourceError("could not run the %s tool (%s)" % (what, e))
    if p.returncode != 0:
        raise SourceError("%s could not do that%s" % (what, _fail_text(p.stderr)))
    return p.stdout


def _run_scratch(data_dir, args, timeout, what):
    """_run in a run slot, with a fresh writable working folder that is removed afterwards."""
    slots = _take_slot()
    try:
        tmp = make_scratch(data_dir)
        try:
            return _run(args, timeout, what, cwd=tmp)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    finally:
        slots.release()


def _json(text, what):
    try:
        data = json.loads(text)
    except (ValueError, TypeError):
        raise SourceError("%s gave an answer we could not read" % what)
    if not isinstance(data, dict):
        raise SourceError("%s gave an answer we could not read" % what)
    return data


def _number(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def _text(v):
    return _CTRL.sub(" ", v).strip() or None if isinstance(v, str) else None


def _sc_id(entry):
    """'<user>/<track>' from a SoundCloud entry's page address, or None."""
    for key in ("webpage_url", "url"):
        u = entry.get(key)
        if isinstance(u, str):
            m = re.fullmatch(r"https://soundcloud\.com/([A-Za-z0-9_-]+)/([A-Za-z0-9_-]+)", u)
            if m:
                return m.group(1) + "/" + m.group(2)
    return None


def _map(site, entry):
    if not isinstance(entry, dict):
        return None
    if site == "youtube":
        ident = entry.get("id")
        if not isinstance(ident, str) or not _YT_ID.fullmatch(ident):
            return None
        creator = _text(entry.get("channel")) or _text(entry.get("uploader"))
        kind = "youtube"
    else:
        ident = _sc_id(entry)
        if not ident:
            return None
        creator = _text(entry.get("uploader")) or ident.split("/")[0]
        kind = "server"
    lic, free = license_badge(entry.get("license") if isinstance(entry.get("license"), str) else None)
    return make_result(
        source=SITES[site]["name"], id=ident, title=_text(entry.get("title")) or "Untitled",
        creator=creator, duration=_number(entry.get("duration")), license=lic, license_url=None,
        page_url=page_url(site, ident), sample_url=None, sample_kind=kind, ext="mp3", free=free,
    )


# words that already say what kind of audio is wanted; without one, YouTube searches get " sound"
# and SoundCloud " sound effect" added
_KIND_WORDS = {"sound", "sounds", "sfx", "effect", "effects", "ambience", "ambient", "ambiance", "music",
               "song", "songs", "soundtrack", "ost", "asmr", "noise", "noises", "audio"}


def search(data_dir, site, q, page):
    """Up to 20 results (SoundCloud 10) for page `page`. yt-dlp can only search 'first N', so ask for size*page and keep the last page."""
    prefix = _site(site)["prefix"]
    page = _page(page)
    if page is None:
        return []
    q = re.sub(r"\s+", " ", _CTRL.sub(" ", q or "")).strip()
    if not q:
        return []
    if not (set(re.findall(r"[a-z]+", q.lower())) & _KIND_WORDS):
        # "dragon roar" finds music videos and game songs; adding these words finds the sound
        q += " sound" if site == "youtube" else " sound effect"
    size = SITES[site].get("page_size", PAGE_SIZE)
    count = size * page
    args = binary(data_dir) + ["--flat-playlist", "-J", "--no-warnings", "--", "%s%d:%s" % (prefix, count, q)]
    data = _json(_run_scratch(data_dir, args, SEARCH_TIMEOUT, SITES[site]["name"]), SITES[site]["name"])
    entries = data.get("entries")
    if not isinstance(entries, list):
        raise SourceError("%s gave an answer we could not read" % SITES[site]["name"])
    out = []
    for e in entries[(page - 1) * size:count]:
        r = _map(site, e)
        if r:
            out.append(r)
    return out


def info(data_dir, site, ident):
    """What we need before saving: license, duration (seconds) and whether the video may be embedded."""
    url = page_url(site, ident)
    name = SITES[site]["name"]
    args = binary(data_dir) + ["-J", "--no-playlist", "--no-warnings", "--skip-download", "--", url]
    data = _json(_run_scratch(data_dir, args, INFO_TIMEOUT, name), name)
    lic, free = license_badge(data.get("license") if isinstance(data.get("license"), str) else None)
    return {
        "license": lic,
        "free": free,
        "duration": _number(data.get("duration")),
        "embeddable": data.get("playable_in_embed") is not False,
    }


class SampleStream:
    """A running sample: read .stdout (MP3 bytes), then call close(). close() is safe to call twice.

    close() also removes the run's scratch folder (workdir).
    """

    def __init__(self, src, ff, limit=None, workdir=None, slots=None):
        self._src, self._ff = src, ff
        self._workdir = workdir
        self._slots = slots   # released once, in close()
        self.stdout = ff.stdout
        self._lock = threading.Lock()
        self._closed = False
        self._timer = threading.Timer(SAMPLE_WATCHDOG if limit is None else limit, self.close)
        self._timer.daemon = True
        self._timer.start()

    def close(self):
        with self._lock:
            if self._closed:
                return
            self._closed = True
        self._timer.cancel()
        for proc in (self._ff, self._src):
            _stop(proc)
        if self._workdir:
            shutil.rmtree(self._workdir, ignore_errors=True)
        if self._slots is not None:
            self._slots.release()


def _stop(proc):
    try:
        proc.kill()
    except OSError:
        pass
    try:
        proc.wait(timeout=5)
    except Exception:
        pass
    for f in (getattr(proc, "stdout", None),):
        try:
            if f is not None:
                f.close()
        except Exception:
            pass


def sample_stream(data_dir, site, ident):
    """Start yt-dlp piped into ffmpeg and return a SampleStream (.stdout = short MP3, .close()).

    A watchdog closes it after SAMPLE_WATCHDOG seconds even if the caller forgets.
    Both run in their own scratch folder (SoundCloud HLS writes fragment files there), removed on close.
    """
    url = page_url(site, ident)
    slots = _take_slot()
    try:
        tmp = make_scratch(data_dir)
    except SourceError:
        slots.release()
        raise
    src = ff = None
    try:
        src = subprocess.Popen(
            binary(data_dir) + ["-q", "--no-warnings", "--no-playlist", "-f", "bestaudio", "-o", "-", "--", url],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, cwd=tmp)
        ff = subprocess.Popen(
            ["ffmpeg", "-v", "error", "-i", "pipe:0", "-vn", "-t", str(SAMPLE_SECONDS),
             "-f", "mp3", "-b:a", "128k", "pipe:1"],
            stdin=src.stdout, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, cwd=tmp)
    except OSError as e:
        for proc in (ff, src):
            if proc is not None:
                _stop(proc)
        shutil.rmtree(tmp, ignore_errors=True)
        slots.release()
        raise SourceError("could not start the sample (%s)" % e)
    if src.stdout is not None:
        src.stdout.close()  # ffmpeg owns the pipe now
    return SampleStream(src, ff, workdir=tmp, slots=slots)


def _kill_group(proc):
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except (OSError, AttributeError, TypeError):
        try:
            proc.kill()
        except OSError:
            pass


def download(data_dir, site, ident, dest_mp3, progress):
    """Save the audio as an MP3 at dest_mp3 (any file name). Nothing else in that folder is touched.

    yt-dlp works in its own temporary folder next to dest_mp3; the one MP3 it makes is moved into place
    and the folder is always removed. progress(percent) is called as yt-dlp reports it.
    Refuses sounds over 3 hours or of unknown length.
    """
    name = _site(site)["name"]
    meta = info(data_dir, site, ident)
    dur = meta.get("duration")
    if dur is None:
        raise SourceError("%s did not say how long that sound is, so we can not save it" % name)
    if dur > MAX_SECONDS:
        raise SourceError("That sound is longer than 3 hours, so it was not saved")
    url = page_url(site, ident)
    folder = os.path.dirname(os.path.abspath(dest_mp3))
    tmp = tempfile.mkdtemp(prefix=".ytdl-", dir=folder)
    proc = timer = None
    try:
        args = binary(data_dir) + [
            "--no-playlist", "--no-warnings", "--newline", "--max-filesize", "%dM" % MAX_MB,
            "-f", "bestaudio", "-x", "--audio-format", "mp3", "--audio-quality", "192K",
            "-o", os.path.join(tmp.replace("%", "%%"), "audio.%(ext)s"), "--", url,
        ]
        try:
            proc = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                    errors="replace", start_new_session=True, cwd=tmp)
        except FileNotFoundError:
            raise SourceError("the %s tool is not installed" % name)
        except OSError as e:
            raise SourceError("could not run the %s tool (%s)" % (name, e))
        timer = threading.Timer(DOWNLOAD_TIMEOUT, _kill_group, args=(proc,))
        timer.daemon = True
        timer.start()
        last = ""
        too_big = False
        for line in proc.stdout:
            line = line.strip()
            if "larger than max-filesize" in line:
                too_big = True
            if line.startswith("ERROR"):
                last = line
            m = _PERCENT.search(line) if "ERROR" not in line else None
            if m:
                try:
                    progress(float(m.group(1)))
                except Exception:
                    pass
        code = proc.wait(timeout=30)
        if too_big:
            raise SourceError("That sound is over 300 MB, too big to save.")
        made = [n for n in os.listdir(tmp) if n.lower().endswith(".mp3")]
        if code != 0 or len(made) != 1:
            raise SourceError("%s could not save that sound%s" % (name, _fail_text(last)))
        os.replace(os.path.join(tmp, made[0]), dest_mp3)
    except subprocess.TimeoutExpired:
        raise SourceError("%s took too long to save that sound" % name)
    finally:
        if timer is not None:
            timer.cancel()
        if proc is not None:
            if getattr(proc, "poll", lambda: None)() is None:
                _kill_group(proc)
            try:
                proc.wait(timeout=5)
            except Exception:
                pass
        shutil.rmtree(tmp, ignore_errors=True)


def update(data_dir):
    """Install the newest yt-dlp into <data>/tools/yt-dlp and return its version."""
    target = os.path.join(data_dir, "tools", "yt-dlp")
    _run([sys.executable, "-m", "pip", "install", "--target", target, "-U", "yt-dlp"], UPDATE_TIMEOUT, "yt-dlp update")
    out = _run(binary(data_dir) + ["--version"], INFO_TIMEOUT, "yt-dlp")
    return out.strip()
