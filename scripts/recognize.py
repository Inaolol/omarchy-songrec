#!/usr/bin/env python3
"""SongRec CLI wrapper for the inaolol.songrec Omarchy shell plugin."""

import argparse
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.parse import quote_plus

STATE_DIR = Path.home() / ".local" / "state" / "omarchy"
HISTORY_FILE = STATE_DIR / "songrec-history.json"
MAX_HISTORY = 10
MAX_TEXT_LEN = 160
MAX_URL_LEN = 512

_child_proc = None


def _handle_term(signum, _frame):
    global _child_proc
    if _child_proc is not None and _child_proc.poll() is None:
        try:
            os.killpg(os.getpgid(_child_proc.pid), signal.SIGTERM)
        except OSError:
            pass
    sys.exit(128 + signum)


signal.signal(signal.SIGTERM, _handle_term)
signal.signal(signal.SIGINT, _handle_term)


def clamp_str(value, max_len=MAX_TEXT_LEN):
    if not isinstance(value, str):
        return ""
    cleaned = " ".join(value.replace("\r", " ").replace("\n", " ").split())
    return cleaned[:max_len]


def safe_https_url(value):
    url = clamp_str(value, MAX_URL_LEN)
    if url.startswith("https://"):
        return url
    return ""


def load_history():
    try:
        if not HISTORY_FILE.exists() or HISTORY_FILE.is_symlink() or not HISTORY_FILE.is_file():
            return []
        data = json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
        if not isinstance(data, list):
            return []
        result = []
        for item in data[:MAX_HISTORY]:
            if isinstance(item, dict) and item.get("title"):
                result.append({
                    "title": clamp_str(item.get("title", "")),
                    "artist": clamp_str(item.get("artist", "")),
                    "album": clamp_str(item.get("album", "")),
                    "coverUrl": safe_https_url(item.get("coverUrl", "")),
                    "youtubeMusicUrl": safe_https_url(item.get("youtubeMusicUrl", "")),
                    "timestamp": int(item.get("timestamp", 0)),
                })
        return result
    except Exception:
        return []


def save_history(items):
    tmp_path = None
    try:
        STATE_DIR.mkdir(parents=True, exist_ok=True)
        if HISTORY_FILE.is_symlink():
            return
        payload = json.dumps(items[:MAX_HISTORY], ensure_ascii=False, indent=2)
        fd, tmp_path = tempfile.mkstemp(
            prefix=".songrec-history-",
            suffix=".tmp",
            dir=str(STATE_DIR),
        )
        try:
            os.fchmod(fd, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(payload)
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp_path, HISTORY_FILE)
            tmp_path = None
        finally:
            if tmp_path is not None:
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass
    except Exception:
        pass


def resolve_device(source):
    cmd = ["pactl", "get-default-sink"] if source == "speakers" else ["pactl", "get-default-source"]
    try:
        out = subprocess.check_output(cmd, text=True, timeout=3).strip()
        if not out:
            return None
        return f"{out}.monitor" if source == "speakers" else out
    except Exception:
        return None


def parse_songrec_json(raw_stdout):
    # songrec may log info lines or print JSON; find the JSON object.
    text = raw_stdout.strip()
    start = text.find("{")
    if start == -1:
        return None
    data = json.loads(text[start:])
    track = data.get("track") if isinstance(data, dict) else None
    if not isinstance(track, dict):
        return None

    title = clamp_str(track.get("title", ""))
    artist = clamp_str(track.get("subtitle", ""))
    if not title:
        return None

    album = ""
    for section in track.get("sections", []) or []:
        if isinstance(section, dict):
            for meta in section.get("metadata", []) or []:
                if isinstance(meta, dict) and meta.get("title") == "Album":
                    album = clamp_str(meta.get("text", ""))
                    break
        if album:
            break

    images = track.get("images") or {}
    cover_url = safe_https_url(images.get("coverarthq") or images.get("coverart") or "")

    query = quote_plus(f"{artist} {title}".strip())
    yt_music_url = f"https://music.youtube.com/search?q={query}"

    return {
        "title": title,
        "artist": artist,
        "album": album,
        "coverUrl": cover_url,
        "youtubeMusicUrl": yt_music_url,
        "timestamp": int(time.time()),
    }


def main():
    global _child_proc
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", choices=["speakers", "mic"], default="speakers")
    parser.add_argument("--timeout", type=int, default=18)
    parser.add_argument("--history", action="store_true")
    parser.add_argument("--clear-history", action="store_true")
    args = parser.parse_args()

    if args.history:
        print(json.dumps({"ok": True, "history": load_history()}, ensure_ascii=False))
        return 0

    if args.clear_history:
        save_history([])
        print(json.dumps({"ok": True, "history": []}, ensure_ascii=False))
        return 0

    device = resolve_device(args.source)
    if not device:
        label = "speakers monitor" if args.source == "speakers" else "microphone"
        print(json.dumps({"ok": False, "error": f"Could not resolve default {label} device"}, ensure_ascii=False))
        return 0
    cmd = ["songrec", "recognize", "-j", "-d", device]

    try:
        _child_proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            start_new_session=True,
        )
        stdout, stderr = _child_proc.communicate(timeout=max(5, min(args.timeout, 45)))
    except subprocess.TimeoutExpired:
        if _child_proc is not None:
            try:
                os.killpg(os.getpgid(_child_proc.pid), signal.SIGTERM)
            except OSError:
                pass
            try:
                _child_proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(os.getpgid(_child_proc.pid), signal.SIGKILL)
                except OSError:
                    pass
        print(json.dumps({"ok": False, "error": "No song recognized (timed out)"}, ensure_ascii=False))
        return 0
    except FileNotFoundError:
        print(json.dumps({"ok": False, "error": "songrec is not installed"}, ensure_ascii=False))
        return 0
    except Exception as exc:
        print(json.dumps({"ok": False, "error": clamp_str(str(exc))}, ensure_ascii=False))
        return 0

    try:
        track = parse_songrec_json(stdout)
    except Exception:
        track = None

    if not track:
        err = "No matching song found"
        if stderr and "No audio" in stderr:
            err = "No audio device available"
        print(json.dumps({"ok": False, "error": err}, ensure_ascii=False))
        return 0

    history = load_history()
    key = (track["artist"].lower(), track["title"].lower())
    history = [h for h in history if (h["artist"].lower(), h["title"].lower()) != key]
    history.insert(0, track)
    history = history[:MAX_HISTORY]
    save_history(history)

    print(json.dumps({"ok": True, "track": track, "history": history}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
