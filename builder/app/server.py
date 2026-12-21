"""Soundboard builder: a small single-user web app for Ed's NeoTrellis M4 soundboard.

Data lives in DATA_DIR:
  builds/<id>.json    saved builds
  library/            uploaded sounds (originals) + index.json
  cache/              board-ready MP3s (mono or stereo, 22050 Hz, 128 kbps)
  exports/<id>.zip    last export of each build
  trash/              deleted builds
  sound-folder/       a folder of sounds to pick from (drop files in here)
"""
import copy
import datetime
import hashlib
import json
import os
import re
import secrets
import shutil
import subprocess
import threading
import time
import zipfile

from flask import Flask, abort, jsonify, request, send_file, send_from_directory

import concurrent.futures

import boardspec
import exporter
import importer
from online import archive, common as online_common, freesound, save, settings, soundpad, tta, ytdlp

DATA = os.environ.get("DATA_DIR", "/data")
BOARD = os.environ.get("BOARD_DIR", "/board")
# "Label=/path;Label2=/path2": folders on the server to pick sounds from
ROOTS_ENV = os.environ.get("SOUND_ROOTS", "Sound folder=/data/sound-folder;"
                           "Repo samples=/board/samples")
# The sorted sound library that "Find sounds" saves into. Also listed in SOUND_ROOTS under
# LIBRARY_LABEL so saved sounds can be picked like any server folder.
LIBRARY = os.environ.get("LIBRARY_DIR", "/library")
LIBRARY_LABEL = "Sound library"
AUDIO_EXT = {".mp3", ".wav", ".ogg", ".oga", ".flac", ".m4a", ".aac", ".opus", ".aif",
             ".aiff", ".wma", ".webm"}
HERE = os.path.dirname(os.path.abspath(__file__))

for sub in ("builds", "library", "cache", "exports", "trash", "sound-folder"):
    os.makedirs(os.path.join(DATA, sub), exist_ok=True)

app = Flask(__name__, static_folder=None)
app.config["MAX_CONTENT_LENGTH"] = 300 * 1024 * 1024
LOCK = threading.Lock()
CONVERT_LOCKS = {}


def roots():
    out = {}
    for part in ROOTS_ENV.split(";"):
        if "=" in part:
            label, path = part.split("=", 1)
            if os.path.isdir(path.strip()):
                out[label.strip()] = os.path.realpath(path.strip())
    # "Find sounds" hands saved files over as dir:Sound library/...; keep that label working
    # even if SOUND_ROOTS forgot it.
    if LIBRARY_LABEL not in out and os.path.isdir(LIBRARY):
        out[LIBRARY_LABEL] = os.path.realpath(LIBRARY)
    return out


def color_names():
    return boardspec.read_color_names(os.path.join(BOARD, "color_names.py"))


def now():
    return datetime.datetime.now().isoformat(timespec="seconds")


def read_json(path, default=None):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def write_json(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(data, f, indent=1)
    os.replace(tmp, path)


def build_path(build_id):
    if not re.fullmatch(r"b_[a-z0-9]{6,20}", build_id or ""):
        abort(404)
    return os.path.join(DATA, "builds", build_id + ".json")


def load_build(build_id):
    b = read_json(build_path(build_id))
    if b is None:
        abort(404)
    return b


# ------------------------------------------------------------------ sources
def library_index():
    return read_json(os.path.join(DATA, "library", "index.json"), [])


def source_file(src):
    """Path of the original file for a sound source, or abort(404)."""
    if not isinstance(src, str):
        abort(400)
    if src.startswith("lib:"):
        lid = src[4:]
        for item in library_index():
            if item["id"] == lid:
                p = os.path.join(DATA, "library", lid + item["ext"])
                if os.path.exists(p):
                    return p
        abort(404)
    if src.startswith("dir:"):
        label, _, rel = src[4:].partition("/")
        return safe_join(label, rel, want_file=True)
    abort(400)


def safe_join(label, rel, want_file=False):
    base = roots().get(label)
    if base is None:
        abort(404)
    p = os.path.realpath(os.path.join(base, rel))
    if p != base and not p.startswith(base + os.sep):
        abort(403)
    if want_file and not os.path.isfile(p):
        abort(404)
    if not want_file and not os.path.isdir(p):
        abort(404)
    return p


def probe_duration(path):
    try:
        out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                              "-of", "default=nw=1:nk=1", path], capture_output=True,
                             text=True, timeout=60)
        return round(float(out.stdout.strip()), 2)
    except (ValueError, subprocess.SubprocessError, OSError):
        return None


def converted(src, stereo=False, bitrate=boardspec.BITRATE):
    """Board-ready MP3 for a source (cached). Returns its path."""
    path = source_file(src)
    st = os.stat(path)
    key = "%s|%s|%d|%d|%d" % (src, path, st.st_size, int(st.st_mtime), 2 if stereo else 1)
    if bitrate != boardspec.BITRATE:
        key += "|%dk" % bitrate
    key = hashlib.sha1(key.encode()).hexdigest()
    out = os.path.join(DATA, "cache", key + ".mp3")
    with LOCK:
        lock = CONVERT_LOCKS.setdefault(key, threading.Lock())
    with lock:
        if not os.path.exists(out):
            tmp = out + ".part.mp3"
            cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", path, "-vn",
                   "-map_metadata", "-1", "-ac", "2" if stereo else "1",
                   "-ar", str(boardspec.SAMPLE_RATE), "-b:a", "%dk" % bitrate,
                   "-id3v2_version", "0", "-write_id3v1", "0", tmp]
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
            if res.returncode != 0 or not os.path.exists(tmp):
                if os.path.exists(tmp):
                    os.remove(tmp)
                raise RuntimeError("ffmpeg could not convert it: "
                                   + (res.stderr.strip().splitlines() or ["?"])[-1][:200])
            os.replace(tmp, out)
    return out


# ------------------------------------------------------------------ pages
@app.get("/")
def index():
    return send_from_directory(os.path.join(HERE, "static"), "index.html")


@app.get("/manifest.webmanifest")
def manifest():
    return send_from_directory(os.path.join(HERE, "static"), "manifest.webmanifest",
                               mimetype="application/manifest+json")


@app.get("/sw.js")
def service_worker():
    # served from the root so it covers the whole app; never cached, so updates reach phones
    res = send_from_directory(os.path.join(HERE, "static"), "sw.js", mimetype="text/javascript", max_age=0)
    res.headers["Cache-Control"] = "no-cache"
    return res


@app.get("/static/<path:name>")
def static_files(name):
    return send_from_directory(os.path.join(HERE, "static"), name)


@app.get("/api/spec")
def api_spec():
    return jsonify(boardspec.spec(color_names()))


@app.get("/healthz")
def health():
    return "ok"


# ------------------------------------------------------------------ builds
@app.get("/api/builds")
def list_builds():
    out = []
    for name in os.listdir(os.path.join(DATA, "builds")):
        if not name.endswith(".json"):
            continue
        b = read_json(os.path.join(DATA, "builds", name))
        if not b:
            continue
        count = sum(len([x for x in bank.get("buttons", {}).values() if x and x.get("type")])
                    for bank in b.get("banks", []))
        lengths = {}  # one copy per sound, as the export makes
        for bank in b.get("banks", []):
            for x in bank.get("buttons", {}).values():
                for s in (x or {}).get("sounds", []) + (x or {}).get("scene", []):
                    lengths[s.get("src")] = s.get("duration") or 0
        secs = sum(lengths.values())
        zp = os.path.join(DATA, "exports", b["id"] + ".zip")
        out.append({"id": b["id"], "name": b.get("name"), "updated": b.get("updated"),
                    "created": b.get("created"), "buttons": count,
                    "banks": len(b.get("banks", [])),
                    "est_bytes": int(secs * boardspec.export_bitrate(b) * 1000 / 8),
                    "exported": b.get("exported"),
                    "zip_ready": os.path.exists(zp)})
    out.sort(key=lambda x: x.get("updated") or "", reverse=True)
    return jsonify(out)


def new_id():
    return "b_" + secrets.token_hex(5)


@app.post("/api/builds")
def create_build():
    name = ((request.get_json(silent=True) or {}).get("name") or "New build").strip()[:80]
    b = boardspec.default_build(name)
    b["id"] = new_id()
    b["created"] = b["updated"] = now()
    write_json(build_path(b["id"]), b)
    return jsonify(b)


@app.get("/api/builds/<build_id>")
def get_build(build_id):
    return jsonify(load_build(build_id))


@app.put("/api/builds/<build_id>")
def save_build(build_id):
    old = load_build(build_id)
    b = request.get_json(silent=True)
    if not isinstance(b, dict) or not isinstance(b.get("banks"), list):
        abort(400)
    b["id"] = build_id
    b["created"] = old.get("created")
    b["exported"] = old.get("exported")
    b["updated"] = now()
    b["name"] = (b.get("name") or "Untitled").strip()[:80]
    b["banks"] = b["banks"][:3] or [{"buttons": {}}]
    write_json(build_path(build_id), b)
    return jsonify({"ok": True, "updated": b["updated"]})


@app.post("/api/builds/<build_id>/copy")
def copy_build(build_id):
    b = copy.deepcopy(load_build(build_id))
    b["id"] = new_id()
    b["name"] = (b.get("name") or "") + " (copy)"
    b["created"] = b["updated"] = now()
    b.pop("exported", None)
    write_json(build_path(b["id"]), b)
    return jsonify(b)


@app.delete("/api/builds/<build_id>")
def delete_build(build_id):
    p = build_path(build_id)
    if not os.path.exists(p):
        abort(404)
    shutil.move(p, os.path.join(DATA, "trash", "%s-%d.json" % (build_id, int(time.time()))))
    zp = os.path.join(DATA, "exports", build_id + ".zip")
    if os.path.exists(zp):
        os.remove(zp)
    return jsonify({"ok": True})


@app.post("/api/builds/<build_id>/export")
def export_build(build_id):
    b = load_build(build_id)
    names = color_names()
    setup, files, notes = exporter.build_plan(b, names)
    stereo = boardspec.export_stereo(b)
    kbps = boardspec.export_bitrate(b)
    zp = os.path.join(DATA, "exports", build_id + ".zip")
    report = exporter.write_zip(b, setup, files, notes, lambda s: converted(s, stereo, kbps), zp,
                                BOARD, names)
    b["exported"] = now()
    write_json(build_path(build_id), b)
    report["setup"] = setup
    return jsonify(report)


@app.get("/api/builds/<build_id>/zip")
def download_zip(build_id):
    b = load_build(build_id)
    zp = os.path.join(DATA, "exports", build_id + ".zip")
    if not os.path.exists(zp):
        abort(404)
    name = re.sub(r"[^A-Za-z0-9 _-]+", "", b.get("name") or "soundboard").strip() or "soundboard"
    return send_file(zp, as_attachment=True, download_name=name + " - soundboard.zip")


# ------------------------------------------------------------------ sounds
# ------------------------------------------------------------------ import a board
BOARD_FILE = re.compile(r"(soundboard\.json|soundboard\.txt|welcome\.(mp3|wav)|samples/.+\.(mp3|wav|txt))",
                        re.IGNORECASE)


def add_to_library(path, name):
    """Copy one sound into the app's sound library. Returns its build entry, or None."""
    ext = os.path.splitext(name)[1].lower()
    lid = secrets.token_hex(6)
    dest = os.path.join(DATA, "library", lid + ext)
    shutil.copyfile(path, dest)
    dur = probe_duration(dest)
    if dur is None:
        os.remove(dest)
        return None
    item = {"id": lid, "name": name, "ext": ext, "bytes": os.path.getsize(dest),
            "duration": dur, "uploaded": now()}
    with LOCK:
        idx = library_index()
        idx.append(item)
        write_json(os.path.join(DATA, "library", "index.json"), idx)
    return {"src": "lib:" + lid, "name": name, "duration": dur}


@app.post("/api/import")
def import_board():
    """The files of a board (the CIRCUITPY drive picked as a folder, or a zip of it) -> a new build."""
    work = os.path.join(DATA, "cache", "import-" + secrets.token_hex(6))
    os.makedirs(work)
    try:
        got = {}  # board path -> file on disk
        uploads = request.files.getlist("files")
        if len(uploads) == 1 and (uploads[0].filename or "").lower().endswith(".zip"):
            with zipfile.ZipFile(uploads[0].stream) as z:
                names = [n for n in z.namelist() if not n.endswith("/")]
                for raw, rel in importer.strip_top(names).items():
                    if ".." in rel.split("/") or rel.startswith("/") or not BOARD_FILE.fullmatch(rel):
                        continue
                    dest = os.path.join(work, "f%d" % len(got))
                    with z.open(raw) as src, open(dest, "wb") as out:
                        shutil.copyfileobj(src, out)
                    got[rel] = dest
        else:
            named = {(f.filename or "").replace("\\", "/"): f for f in uploads}
            for raw, rel in importer.strip_top(list(named)).items():
                if ".." in rel.split("/") or rel.startswith("/") or not BOARD_FILE.fullmatch(rel):
                    continue
                dest = os.path.join(work, "f%d" % len(got))
                named[raw].save(dest)
                got[rel] = dest
    except zipfile.BadZipFile:
        shutil.rmtree(work, True)
        return err("That zip couldn't be opened.", 400)
    try:
        if not got:
            return err("No board files found. Pick the CIRCUITPY drive (or a zip of it).", 400)

        def read(rel):
            with open(got[rel], encoding="utf-8", errors="replace") as f:
                return f.read()

        plan = importer.read_board(set(got), read, color_names())
        notes = list(plan["notes"])
        copied = {}

        def sound(rel):
            if rel not in copied:
                copied[rel] = add_to_library(got[rel], rel.rsplit("/", 1)[-1])
                if copied[rel] is None:
                    notes.append("%s couldn't be read as a sound, so it was left out." % rel)
            return copied[rel]

        b = boardspec.default_build((request.form.get("name") or "Imported board").strip()[:80])
        for part in ("options", "settings", "colors"):
            for k, v in plan[part].items():
                if k not in b[part] or type(v) is type(b[part][k]) or \
                        (isinstance(v, (int, float)) and isinstance(b[part][k], (int, float))):
                    b[part][k] = v
        b["banks"] = []
        for bank in plan["banks"]:
            buttons = {}
            for n, x in bank["buttons"].items():
                y = {k: v for k, v in x.items() if k not in ("sounds", "scene")}
                if "sounds" in x:
                    y["sounds"] = [e for e in (sound(p) for p in x["sounds"]) if e]
                    if not y["sounds"]:
                        continue
                    if y["type"] == "music":
                        y["loop"] = y.get("play") == "loop"
                if "scene" in x:
                    y["scene"] = []
                    for s in x["scene"]:
                        e = sound(s["path"])
                        if e:
                            y["scene"].append(dict(e, **{k: v for k, v in s.items() if k != "path"}))
                    if not y["scene"]:
                        continue
                buttons[n] = y
            b["banks"].append({"buttons": buttons})
        if plan["welcome"]:
            b["welcome"] = sound(plan["welcome"])
        if not any(bank["buttons"] for bank in b["banks"]):
            return err("No buttons found on that board. " + " ".join(notes[:3]), 400)
        b["id"] = new_id()
        b["created"] = b["updated"] = now()
        b["imported_from"] = plan["source"]
        write_json(build_path(b["id"]), b)
        return jsonify({"build": b, "source": plan["source"], "notes": notes,
                        "sounds": len([c for c in copied.values() if c])})
    finally:
        shutil.rmtree(work, True)


@app.get("/api/library")
def get_library():
    return jsonify(sorted(library_index(), key=lambda x: x.get("uploaded", ""), reverse=True))


@app.post("/api/library")
def upload():
    saved, errors = [], []
    for f in request.files.getlist("files"):
        name = os.path.basename(f.filename or "sound")
        ext = os.path.splitext(name)[1].lower()
        if ext not in AUDIO_EXT:
            errors.append("%s: not an audio file type I know" % name)
            continue
        lid = secrets.token_hex(6)
        p = os.path.join(DATA, "library", lid + ext)
        f.save(p)
        dur = probe_duration(p)
        if dur is None:
            os.remove(p)
            errors.append("%s: ffmpeg can't read it" % name)
            continue
        item = {"id": lid, "name": name, "ext": ext, "bytes": os.path.getsize(p),
                "duration": dur, "uploaded": now()}
        with LOCK:
            idx = library_index()
            idx.append(item)
            write_json(os.path.join(DATA, "library", "index.json"), idx)
        saved.append(dict(item, src="lib:" + lid))
    return jsonify({"saved": saved, "errors": errors})


@app.get("/api/folders")
def list_roots():
    return jsonify(sorted(roots().keys()))


@app.get("/api/folder")
def browse():
    label = request.args.get("root", "")
    rel = request.args.get("path", "").strip("/")
    p = safe_join(label, rel)
    dirs, files = [], []
    for name in sorted(os.listdir(p), key=str.lower):
        if name.startswith("."):
            continue
        full = os.path.join(p, name)
        if os.path.isdir(full):
            dirs.append(name)
        elif os.path.splitext(name)[1].lower() in AUDIO_EXT:
            files.append({"name": name, "bytes": os.path.getsize(full),
                          "src": "dir:%s/%s" % (label, (rel + "/" + name).strip("/"))})
    return jsonify({"root": label, "path": rel, "dirs": dirs, "files": files})


@app.get("/api/probe")
def probe():
    p = source_file(request.args.get("src"))
    return jsonify({"duration": probe_duration(p)})


@app.get("/api/audio")
def audio():
    src = request.args.get("src")
    stereo = request.args.get("stereo") == "1"
    try:
        out = converted(src, stereo)
    except RuntimeError as exc:
        return jsonify({"error": str(exc)}), 422
    return send_file(out, mimetype="audio/mpeg", max_age=3600)


# ------------------------------------------------------------------ find sounds online
SOURCE_TIMEOUT = 15          # seconds one source may take before it is reported as too slow
SEARCH_CACHE_SECONDS = 600
MAX_PAGE = 50
SOURCES = ["tta", "freesound", "archive", "youtube", "soundcloud"]
SOURCE_NAMES = {"tta": "Tabletop Audio", "freesound": "Freesound", "archive": "Internet Archive",
                "youtube": "YouTube", "soundcloud": "SoundCloud"}
JOBS = save.JobStore()
_search_cache = {}
_search_lock = threading.Lock()


def clear_search_cache():
    with _search_lock:
        _search_cache.clear()


def err(message, code):
    return jsonify({"error": message}), code


ONLINE_FAILED = "Something went wrong on the server. Please try again."


def plain_errors(fn):
    """Any unexpected crash in an online route becomes a short JSON message, not an HTML page."""
    import functools
    from werkzeug.exceptions import HTTPException

    @functools.wraps(fn)
    def wrapper(*a, **k):
        try:
            return fn(*a, **k)
        except HTTPException:
            raise
        except Exception:
            app.logger.exception("online route %s failed", fn.__name__)
            return err(ONLINE_FAILED, 500)
    return wrapper


def page_arg(raw):
    """page from the query string: a whole number from 1 to MAX_PAGE (anything odd -> 1)."""
    try:
        page = int(raw)
    except (ValueError, TypeError, OverflowError):
        return 1
    return min(max(page, 1), MAX_PAGE)


def run_source(src, q, free, page):
    if src == "tta":
        return tta.search(os.path.join(DATA, "cache"), q, page)
    if src == "freesound":
        return freesound.search(settings.load(DATA).get("freesound_key"), q, free, page)
    if src == "archive":
        return archive.search(q, free, page)
    res = ytdlp.search(DATA, src, q, page)
    return [r for r in res if r.get("free")] if free else res


def source_error(src, exc):
    """Plain message for one source's slot. Never the Freesound key, never a traceback."""
    name = SOURCE_NAMES[src]
    if isinstance(exc, online_common.SourceError):
        msg = str(exc)
        if msg in (freesound.KEY_MISSING, freesound.KEY_REJECTED):
            return msg
        return "can't reach %s right now (%s)" % (name, msg)
    if isinstance(exc, concurrent.futures.TimeoutError):
        return "can't reach %s right now (it was too slow)" % name
    return "can't reach %s right now" % name


@app.get("/api/online/search")
@plain_errors
def online_search():
    q = re.sub(r"\s+", " ", request.args.get("q", "")).strip()[:200]
    if not q:
        return err("type something to search for", 400)
    wanted = [s.strip() for s in request.args.get("sources", ",".join(SOURCES)).split(",")]
    sources = [s for s in SOURCES if s in wanted]
    if not sources:
        return err("pick at least one place to search", 400)
    free = request.args.get("free") == "1"
    page = page_arg(request.args.get("page", 1))
    now_t = time.monotonic()
    results, errors, todo = {}, {}, []
    with _search_lock:
        for key in [k for k, v in _search_cache.items() if now_t - v[0] > SEARCH_CACHE_SECONDS]:
            del _search_cache[key]
        for s in sources:
            hit = _search_cache.get((s, q.lower(), free, page))
            if hit:
                results[s] = copy.deepcopy(hit[1])
            else:
                todo.append(s)
    if todo:
        pool = concurrent.futures.ThreadPoolExecutor(max_workers=len(todo))
        try:
            futs = {s: pool.submit(run_source, s, q, free, page) for s in todo}
            concurrent.futures.wait(futs.values(), timeout=SOURCE_TIMEOUT)
            for s, f in futs.items():
                if not f.done():
                    errors[s] = source_error(s, concurrent.futures.TimeoutError())
                    continue
                try:
                    res = f.result()
                    if not isinstance(res, list):
                        raise TypeError("not a list")
                except Exception as exc:  # one source never breaks the search
                    errors[s] = source_error(s, exc)
                    continue
                results[s] = res
                with _search_lock:
                    _search_cache[(s, q.lower(), free, page)] = (time.monotonic(),
                                                                copy.deepcopy(res))
        finally:
            pool.shutdown(wait=False, cancel_futures=True)
    return jsonify({"results": results, "errors": errors})


@app.get("/api/online/tta-browse")
@plain_errors
def online_tta_browse():
    tags = [t for t in request.args.get("tags", "").split(",") if t.strip()][:5]
    try:
        return jsonify(tta.browse(os.path.join(DATA, "cache"), [t[:40] for t in tags], page_arg(request.args.get("page", 1)),
                                  request.args.get("kind", "")[:10]))
    except online_common.SourceError as exc:
        return err(source_error("tta", exc), 502)


@app.get("/api/online/archive-files")
@plain_errors
def online_archive_files():
    try:
        return jsonify(archive.files(request.args.get("id", ""), request.args.get("q", "")[:200]))
    except online_common.SourceError as exc:
        return err(str(exc), 502)


def yt_site_and_id():
    """(site, id) from the query string, or None if either is not acceptable."""
    site = request.args.get("source", "")
    ident = request.args.get("id", "")
    if site not in ("youtube", "soundcloud"):
        return None
    try:
        ytdlp.page_url(site, ident)
    except online_common.SourceError:
        return None
    return site, ident


TTA_SAMPLE_MAX_BYTES = 60 * 1024 * 1024   # a 10-minute track is about 15 MB
TTA_SAMPLE_SECONDS = 20 * 60               # total time for one sample stream


def tta_sample():
    """Pass a Tabletop Audio MP3 on to the browser as it arrives.

    The address comes from the cached track list by id, never from the browser; the download
    keeps the allow-list and sends the Referer the site wants (common.HOST_HEADERS).
    """
    ident = request.args.get("id", "")
    if not tta.valid_id(ident):
        return err("that is not a Tabletop Audio result", 400)
    try:
        url = tta.mp3_for(os.path.join(DATA, "cache"), ident)
    except online_common.SourceError as exc:
        return err(source_error("tta", exc), 502)
    if not url or not online_common.host_allowed(url):
        return err("that Tabletop Audio sound was not found", 404)
    try:
        upstream = online_common.open_stream(url, timeout=TTA_SAMPLE_SECONDS,
                                             max_bytes=TTA_SAMPLE_MAX_BYTES)
    except online_common.SourceError as exc:
        return err(source_error("tta", exc), 502)

    def body():
        try:
            for chunk in upstream.chunks():
                yield chunk
        except online_common.SourceError:
            return  # too slow / too big / dropped: the sample just ends
        finally:
            upstream.close()

    resp = app.response_class(body(), mimetype="audio/mpeg", direct_passthrough=True)
    if isinstance(upstream.length, int):
        resp.headers["Content-Length"] = str(upstream.length)
    resp.headers["Cache-Control"] = "no-store"
    resp.call_on_close(upstream.close)
    return resp


@app.get("/api/online/sample-audio")
@plain_errors
def online_sample_audio():
    """Samples the browser can't fetch itself: Tabletop Audio (proxied), YouTube/SoundCloud (yt-dlp)."""
    if request.args.get("source") == "tta":
        return tta_sample()
    picked = yt_site_and_id()
    if picked is None:
        return err("samples are made only for Tabletop Audio, YouTube and SoundCloud results", 400)
    try:
        stream = ytdlp.sample_stream(DATA, *picked)
    except online_common.SourceError as exc:
        return err(str(exc), 502)

    def body():
        try:
            while True:
                chunk = stream.stdout.read(16384)
                if not chunk:
                    break
                yield chunk
        finally:
            stream.close()

    resp = app.response_class(body(), mimetype="audio/mpeg", direct_passthrough=True)
    resp.headers["Cache-Control"] = "no-store"
    resp.call_on_close(stream.close)
    return resp


@app.get("/api/online/info")
@plain_errors
def online_info():
    picked = yt_site_and_id()
    if picked is None:
        return err("that is not a YouTube or SoundCloud result", 400)
    try:
        return jsonify(ytdlp.info(DATA, *picked))
    except online_common.SourceError as exc:
        return err(str(exc), 502)


@app.post("/api/online/save")
@plain_errors
def online_save():
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return err("nothing to save", 400)
    try:
        result = save.check_result(body.get("result"))
    except online_common.SourceError as exc:
        return err(str(exc), 400)
    try:
        folder = save.target_folder(LIBRARY, body.get("setting"), body.get("type"),
                                    body.get("subfolder"))
    except save.TargetError as exc:
        return err(str(exc), 400)
    job = save.start(JOBS, result, folder, data_dir=DATA, library_root=LIBRARY,
                     label=LIBRARY_LABEL)
    return jsonify({"job": job})


@app.get("/api/soundpads")
@plain_errors
def soundpads():
    """Every Tabletop Audio SoundPad, for "New build from a SoundPad"."""
    try:
        return jsonify(soundpad.list_pads())
    except online_common.SourceError as exc:
        return err(str(exc), 502)


@app.post("/api/soundpads/<slug>/build")
@plain_errors
def soundpad_build(slug):
    """Save a SoundPad's sounds into the sound library and make a build of it (a job)."""
    if not soundpad.valid_slug(slug):
        return err("that isn't a SoundPad", 400)

    def make_build(name, banks, notes):
        b = boardspec.default_build(name)
        b["banks"] = banks
        b["id"] = new_id()
        b["created"] = b["updated"] = now()
        b["imported_from"] = "Tabletop Audio SoundPad " + slug
        # the best sound quality that still fits the board (pads have lots of long loops)
        secs = sum(s.get("duration") or 0 for s in {s["src"]: s for bank in banks
                   for x in bank["buttons"].values() for s in x.get("sounds", [])}.values())
        for kbps, _ in boardspec.BITRATES:
            b["export"]["bitrate"] = kbps
            if secs * kbps * 125 + 1500000 <= boardspec.BOARD_BYTES:  # room to spare
                break
        write_json(build_path(b["id"]), b)
        return b

    jid = JOBS.new()
    JOBS.update(jid, message="Starting…")
    threading.Thread(target=soundpad.run, name="soundpad-" + jid, daemon=True,
                     args=(JOBS, jid, slug, LIBRARY, LIBRARY_LABEL, make_build)).start()
    return jsonify({"job": jid})


@app.get("/api/online/job/<job_id>")
def online_job(job_id):
    st = JOBS.get(job_id)
    if st is None:
        return err("no such save", 404)
    return jsonify(st)


@app.get("/api/online/settings")
@plain_errors
def online_settings():
    return jsonify(settings.public(settings.load(DATA)))


@app.put("/api/online/settings")
@plain_errors
def online_settings_put():
    body = request.get_json(silent=True)
    if not isinstance(body, dict) or "freesound_key" not in body:
        return err("nothing to change", 400)
    key = body["freesound_key"]
    if key is not None and not isinstance(key, str):
        return err("the key must be text", 400)
    key = (key or "").strip()
    if len(key) > 200:
        return err("that key is too long", 400)
    with LOCK:
        d = settings.load(DATA)
        if key:
            d["freesound_key"] = key
        else:
            d.pop("freesound_key", None)
        settings.save(DATA, d)
    clear_search_cache()
    return jsonify(settings.public(d))


@app.post("/api/online/update-ytdlp")
@plain_errors
def online_update_ytdlp():
    # JSON only: a plain form post from another website can't send this content type
    if not request.is_json:
        return err("send this as JSON", 415)
    try:
        version = ytdlp.update(DATA)
    except online_common.SourceError as exc:
        return err(str(exc), 502)
    with LOCK:
        d = settings.load(DATA)
        d["ytdlp_version"] = version
        settings.save(DATA, d)
    return jsonify({"version": version})


@app.get("/api/library-folders")
@plain_errors
def library_folders():
    return jsonify(online_common.library_folders(LIBRARY))


if __name__ == "__main__":
    from waitress import serve
    serve(app, host="0.0.0.0", port=int(os.environ.get("PORT", "8810")), threads=8,
          max_request_body_size=app.config["MAX_CONTENT_LENGTH"])
