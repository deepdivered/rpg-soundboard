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

from flask import Flask, abort, jsonify, request, send_file, send_from_directory

import boardspec
import exporter

DATA = os.environ.get("DATA_DIR", "/data")
BOARD = os.environ.get("BOARD_DIR", "/board")
# "Label=/path;Label2=/path2": folders on the server to pick sounds from
ROOTS_ENV = os.environ.get("SOUND_ROOTS", "Sound folder=/data/sound-folder;"
                           "Repo samples=/board/samples")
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


def converted(src, stereo=False):
    """Board-ready MP3 for a source (cached). Returns its path."""
    path = source_file(src)
    st = os.stat(path)
    key = hashlib.sha1(("%s|%s|%d|%d|%d" % (src, path, st.st_size, int(st.st_mtime),
                                             2 if stereo else 1)).encode()).hexdigest()
    out = os.path.join(DATA, "cache", key + ".mp3")
    with LOCK:
        lock = CONVERT_LOCKS.setdefault(key, threading.Lock())
    with lock:
        if not os.path.exists(out):
            tmp = out + ".part.mp3"
            cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", path, "-vn",
                   "-map_metadata", "-1", "-ac", "2" if stereo else "1",
                   "-ar", str(boardspec.SAMPLE_RATE), "-b:a", "%dk" % boardspec.BITRATE,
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
        secs = 0.0
        for bank in b.get("banks", []):
            for x in bank.get("buttons", {}).values():
                for s in (x or {}).get("sounds", []) + (x or {}).get("scene", []):
                    secs += s.get("duration") or 0
        zp = os.path.join(DATA, "exports", b["id"] + ".zip")
        out.append({"id": b["id"], "name": b.get("name"), "updated": b.get("updated"),
                    "created": b.get("created"), "buttons": count,
                    "banks": len(b.get("banks", [])),
                    "est_bytes": int(secs * boardspec.BITRATE * 1000 / 8),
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
    stereo = bool((b.get("export") or {}).get("stereo"))
    zp = os.path.join(DATA, "exports", build_id + ".zip")
    report = exporter.write_zip(b, setup, files, notes, lambda s: converted(s, stereo), zp,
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


if __name__ == "__main__":
    from waitress import serve
    serve(app, host="0.0.0.0", port=int(os.environ.get("PORT", "8810")), threads=8,
          max_request_body_size=app.config["MAX_CONTENT_LENGTH"])
