#!/usr/bin/env python3
"""SongRec CLI wrapper for the inaolol.songrec Omarchy shell plugin."""

import argparse
import json
import math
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


def _terminate_child(proc, timeout=1.5):
    if proc is None or proc.poll() is not None:
        return
    try:
        pgid = os.getpgid(proc.pid)
    except OSError:
        return
    try:
        os.killpg(pgid, signal.SIGTERM)
    except OSError:
        pass
    try:
        proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(pgid, signal.SIGKILL)
        except OSError:
            pass
        try:
            proc.wait(timeout=1)
        except (subprocess.TimeoutExpired, OSError):
            pass


def _handle_term(signum, _frame):
    _terminate_child(_child_proc, timeout=1.5)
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


def _coerce_timestamp(value):
    if isinstance(value, bool) or value is None:
        return 0
    if isinstance(value, int):
        return value if value >= 0 else 0
    if isinstance(value, float):
        if math.isfinite(value) and value >= 0:
            return int(value)
        return 0
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return 0
        try:
            parsed = int(text)
            return parsed if parsed >= 0 else 0
        except ValueError:
            try:
                parsed_f = float(text)
                if math.isfinite(parsed_f) and parsed_f >= 0:
                    return int(parsed_f)
            except ValueError:
                pass
    return 0


def load_history():
    try:
        if HISTORY_FILE.is_symlink() or not HISTORY_FILE.exists() or not HISTORY_FILE.is_file():
            return []
        data = json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
        if not isinstance(data, list):
            return []
        result = []
        for item in data:
            if len(result) >= MAX_HISTORY:
                break
            if not isinstance(item, dict):
                continue
            try:
                title = clamp_str(item.get("title", ""))
                if not title:
                    continue
                result.append({
                    "title": title,
                    "artist": clamp_str(item.get("artist", "")),
                    "album": clamp_str(item.get("album", "")),
                    "coverUrl": safe_https_url(item.get("coverUrl", "")),
                    "youtubeMusicUrl": safe_https_url(item.get("youtubeMusicUrl", "")),
                    "timestamp": _coerce_timestamp(item.get("timestamp", 0)),
                })
            except Exception:
                continue
        return result
    except Exception:
        return []


def save_history(items):
    tmp_path = None
    fd = None
    try:
        STATE_DIR.mkdir(parents=True, exist_ok=True)
        if HISTORY_FILE.is_symlink():
            return False
        payload = json.dumps(items[:MAX_HISTORY], ensure_ascii=False, indent=2)
        fd, tmp_path = tempfile.mkstemp(
            prefix=".songrec-history-",
            suffix=".tmp",
            dir=str(STATE_DIR),
        )
        try:
            os.fchmod(fd, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fd = None
                fh.write(payload)
                fh.flush()
                os.fsync(fh.fileno())
            if HISTORY_FILE.is_symlink():
                return False
            os.replace(tmp_path, HISTORY_FILE)
            tmp_path = None
            return True
        finally:
            if fd is not None:
                try:
                    os.close(fd)
                except OSError:
                    pass
            if tmp_path is not None:
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass
    except Exception:
        return False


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
    # songrec may log info lines before/after JSON; scan '{' positions for a dict with "track".
    if not isinstance(raw_stdout, str):
        return None
    decoder = json.JSONDecoder()
    pos = 0
    track = None
    while True:
        start = raw_stdout.find("{", pos)
        if start == -1:
            break
        try:
            data, end = decoder.raw_decode(raw_stdout, start)
        except json.JSONDecodeError:
            pos = start + 1
            continue
        if isinstance(data, dict) and isinstance(data.get("track"), dict):
            track = data["track"]
            break
        pos = end

    if track is None:
        return None

    title = clamp_str(track.get("title", ""))
    artist = clamp_str(track.get("subtitle", ""))
    if not title:
        return None

    album = ""
    sections = track.get("sections")
    if isinstance(sections, list):
        for section in sections:
            if isinstance(section, dict):
                metadata = section.get("metadata")
                if isinstance(metadata, list):
                    for meta in metadata:
                        if isinstance(meta, dict) and meta.get("title") == "Album":
                            album = clamp_str(meta.get("text", ""))
                            break
            if album:
                break

    images = track.get("images")
    if not isinstance(images, dict):
        images = {}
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
        if not save_history([]):
            print(json.dumps({"ok": False, "error": "Could not clear history"}, ensure_ascii=False))
            return 0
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
        _terminate_child(_child_proc, timeout=2)
        print(json.dumps({"ok": False, "error": "No song recognized (timed out)"}, ensure_ascii=False))
        return 0
    except FileNotFoundError:
        print(json.dumps({"ok": False, "error": "songrec is not installed"}, ensure_ascii=False))
        return 0
    except Exception as exc:
        print(json.dumps({"ok": False, "error": clamp_str(str(exc))}, ensure_ascii=False))
        return 0
    finally:
        _child_proc = None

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
