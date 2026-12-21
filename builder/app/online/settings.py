"""Small settings file for the online finder (Freesound key, yt-dlp version). Mode 600."""
import json
import os

NAME = "settings.json"


def load(data_dir):
    """The saved settings, or {} if the file is missing or broken."""
    try:
        with open(os.path.join(data_dir, NAME), encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return {}
    return d if isinstance(d, dict) else {}


def save(data_dir, d):
    """Write settings.json (mode 600, replaced in one step)."""
    os.makedirs(data_dir, exist_ok=True)
    path = os.path.join(data_dir, NAME)
    tmp = path + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(d, f, indent=2)
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def public(d):
    """What routes may show: never the key itself."""
    key = d.get("freesound_key")
    return {
        "freesound_key_set": bool(isinstance(key, str) and key.strip()),
        "ytdlp_version": d.get("ytdlp_version") or None,
    }
