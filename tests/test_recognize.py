"""Unit tests for scripts/recognize.py."""

import contextlib
import importlib.util
import io
import json
import os
import signal
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
RECOGNIZE_PATH = REPO_ROOT / "scripts" / "recognize.py"


def _load_recognize_module():
    spec = importlib.util.spec_from_file_location("recognize", RECOGNIZE_PATH)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


recognize = _load_recognize_module()


class TestClampStr(unittest.TestCase):
    def test_collapses_whitespace_and_newlines(self):
        self.assertEqual(recognize.clamp_str("  Hello\r\n  world\t\nfoo  "), "Hello world foo")

    def test_non_string_returns_empty(self):
        for value in (None, 123, 4.5, ["a"], {"k": "v"}, True):
            self.assertEqual(recognize.clamp_str(value), "")

    def test_clamps_to_max_length(self):
        long_text = "a" * (recognize.MAX_TEXT_LEN + 50)
        self.assertEqual(len(recognize.clamp_str(long_text)), recognize.MAX_TEXT_LEN)
        self.assertEqual(recognize.clamp_str("abcdef", max_len=4), "abcd")


class TestSafeHttpsUrl(unittest.TestCase):
    def test_accepts_https_url(self):
        url = "https://music.youtube.com/search?q=daft+punk"
        self.assertEqual(recognize.safe_https_url(f"  {url}\n"), url)

    def test_rejects_non_https_and_invalid_values(self):
        invalid = [
            "http://example.com",
            "javascript:alert(1)",
            "file:///etc/passwd",
            "ftp://example.com/a",
            "/relative/path",
            "",
            None,
            42,
        ]
        for value in invalid:
            self.assertEqual(recognize.safe_https_url(value), "")

    def test_clamps_long_https_url(self):
        url = "https://example.com/" + ("x" * (recognize.MAX_URL_LEN + 100))
        result = recognize.safe_https_url(url)
        self.assertEqual(len(result), recognize.MAX_URL_LEN)
        self.assertTrue(result.startswith("https://"))


class TestParseSongrecJson(unittest.TestCase):
    def _sample_payload(self, **track_overrides):
        track = {
            "title": "Harder, Better, Faster, Stronger",
            "subtitle": "Daft Punk",
            "sections": [
                {
                    "type": "SONG",
                    "metadata": [
                        {"title": "Label", "text": "Virgin"},
                        {"title": "Album", "text": "Discovery"},
                    ],
                }
            ],
            "images": {
                "coverart": "https://cdn.example.com/low.jpg",
                "coverarthq": "https://cdn.example.com/hq.jpg",
            },
        }
        track.update(track_overrides)
        return json.dumps({"matches": [{"id": "1"}], "track": track})

    def test_parses_clean_json(self):
        result = recognize.parse_songrec_json(self._sample_payload())
        self.assertIsNotNone(result)
        self.assertEqual(result["title"], "Harder, Better, Faster, Stronger")
        self.assertEqual(result["artist"], "Daft Punk")
        self.assertEqual(result["album"], "Discovery")
        self.assertEqual(result["coverUrl"], "https://cdn.example.com/hq.jpg")
        self.assertEqual(
            result["youtubeMusicUrl"],
            "https://music.youtube.com/search?q=Daft+Punk+Harder%2C+Better%2C+Faster%2C+Stronger",
        )
        self.assertIsInstance(result["timestamp"], int)

    def test_handles_leading_braces_and_trailing_logs(self):
        raw = (
            "[INFO] Opening audio device {alsa_output.monitor}\n"
            "[WARN] Unclosed { brace in log\n"
            + self._sample_payload()
            + "\n[INFO] Stream closed {ok}\n"
        )
        result = recognize.parse_songrec_json(raw)
        self.assertIsNotNone(result)
        self.assertEqual(result["title"], "Harder, Better, Faster, Stronger")
        self.assertEqual(result["artist"], "Daft Punk")

    def test_skips_preceding_json_object_without_track(self):
        raw = '{"status": "listening", "device": "default"}\n' + self._sample_payload()
        result = recognize.parse_songrec_json(raw)
        self.assertIsNotNone(result)
        self.assertEqual(result["title"], "Harder, Better, Faster, Stronger")

    def test_falls_back_to_coverart_and_rejects_http_cover(self):
        raw = self._sample_payload(images={"coverart": "https://cdn.example.com/low.jpg"})
        result = recognize.parse_songrec_json(raw)
        self.assertEqual(result["coverUrl"], "https://cdn.example.com/low.jpg")

        raw_http = self._sample_payload(images={"coverarthq": "http://insecure.example.com/a.jpg"})
        result_http = recognize.parse_songrec_json(raw_http)
        self.assertEqual(result_http["coverUrl"], "")

    def test_handles_malformed_optional_fields(self):
        raw = self._sample_payload(sections="not-a-list", images=["not-a-dict"])
        result = recognize.parse_songrec_json(raw)
        self.assertIsNotNone(result)
        self.assertEqual(result["album"], "")
        self.assertEqual(result["coverUrl"], "")

    def test_returns_none_for_missing_or_invalid_inputs(self):
        cases = [
            None,
            "",
            "no braces at all",
            "{not valid json",
            '{"matches": []}',
            '{"track": null}',
            '{"track": "invalid"}',
            '{"track": {"title": "   ", "subtitle": "Artist"}}',
        ]
        for raw in cases:
            self.assertIsNone(recognize.parse_songrec_json(raw))


class TestHistoryStorage(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmpdir.cleanup)
        self.state_dir = Path(self._tmpdir.name) / "state"
        self.history_file = self.state_dir / "songrec-history.json"
        self._patch_dir = mock.patch.object(recognize, "STATE_DIR", self.state_dir)
        self._patch_file = mock.patch.object(recognize, "HISTORY_FILE", self.history_file)
        self._patch_dir.start()
        self._patch_file.start()
        self.addCleanup(self._patch_dir.stop)
        self.addCleanup(self._patch_file.stop)

    def test_load_missing_file_returns_empty_list(self):
        self.assertEqual(recognize.load_history(), [])

    def test_save_and_load_round_trip_and_permissions(self):
        items = [
            {
                "title": f"Song {i}",
                "artist": f"Artist {i}",
                "album": f"Album {i}",
                "coverUrl": f"https://example.com/{i}.jpg",
                "youtubeMusicUrl": f"https://music.youtube.com/search?q=Song+{i}",
                "timestamp": 1700000000 + i,
            }
            for i in range(recognize.MAX_HISTORY + 3)
        ]
        self.assertTrue(recognize.save_history(items))
        self.assertTrue(self.history_file.exists())

        mode = stat.S_IMODE(self.history_file.stat().st_mode)
        self.assertEqual(mode, 0o600)

        loaded = recognize.load_history()
        self.assertEqual(len(loaded), recognize.MAX_HISTORY)
        self.assertEqual(loaded[0]["title"], "Song 0")
        self.assertEqual(loaded[-1]["title"], f"Song {recognize.MAX_HISTORY - 1}")

    def test_load_skips_corrupt_items_and_coerces_bad_timestamps(self):
        self.state_dir.mkdir(parents=True, exist_ok=True)
        raw_items = [
            None,
            "not-a-dict",
            {"title": ""},
            {"title": "   "},
            {"title": 12345},
            {"title": "Valid Null TS", "artist": "A", "timestamp": None},
            {"title": "Valid Bad TS", "artist": "B", "timestamp": "not-a-number"},
            {"title": "Valid Bool TS", "artist": "C", "timestamp": True},
            {"title": "Valid Dict TS", "artist": "D", "timestamp": {"bad": 1}},
            {"title": "Valid Neg TS", "artist": "E", "timestamp": -50},
            {"title": "Valid String TS", "artist": "F", "timestamp": "1700000123"},
            {"title": "Valid Float TS", "artist": "G", "timestamp": 1700000456.9},
        ]
        self.history_file.write_text(json.dumps(raw_items), encoding="utf-8")

        loaded = recognize.load_history()
        self.assertEqual(
            [(item["title"], item["timestamp"]) for item in loaded],
            [
                ("Valid Null TS", 0),
                ("Valid Bad TS", 0),
                ("Valid Bool TS", 0),
                ("Valid Dict TS", 0),
                ("Valid Neg TS", 0),
                ("Valid String TS", 1700000123),
                ("Valid Float TS", 1700000456),
            ],
        )

    def test_load_ignores_corrupt_json_non_list_and_symlinks(self):
        self.state_dir.mkdir(parents=True, exist_ok=True)

        self.history_file.write_text("{bad json", encoding="utf-8")
        self.assertEqual(recognize.load_history(), [])

        self.history_file.write_text('{"title": "not a list"}', encoding="utf-8")
        self.assertEqual(recognize.load_history(), [])

        target = self.state_dir / "real.json"
        target.write_text(json.dumps([{"title": "Secret"}]), encoding="utf-8")
        self.history_file.unlink()
        self.history_file.symlink_to(target)
        self.assertEqual(recognize.load_history(), [])

    def test_save_rejects_symlink_and_preserves_target(self):
        self.state_dir.mkdir(parents=True, exist_ok=True)
        target = self.state_dir / "target.txt"
        target.write_text("keep-me", encoding="utf-8")
        self.history_file.symlink_to(target)

        self.assertFalse(recognize.save_history([]))
        self.assertEqual(target.read_text(encoding="utf-8"), "keep-me")
        leftovers = list(self.state_dir.glob(".songrec-history-*.tmp"))
        self.assertEqual(leftovers, [])

    def test_save_returns_false_and_cleans_temp_on_replace_failure(self):
        with mock.patch.object(recognize.os, "replace", side_effect=OSError("disk full")):
            self.assertFalse(recognize.save_history([{"title": "Track"}]))
        leftovers = list(self.state_dir.glob(".songrec-history-*.tmp"))
        self.assertEqual(leftovers, [])


class TestResolveDevice(unittest.TestCase):
    def test_speakers_appends_monitor(self):
        with mock.patch.object(recognize.subprocess, "check_output", return_value="alsa_output.pci\n") as mocked:
            self.assertEqual(recognize.resolve_device("speakers"), "alsa_output.pci.monitor")
            mocked.assert_called_once_with(["pactl", "get-default-sink"], text=True, timeout=3)

    def test_mic_returns_default_source(self):
        with mock.patch.object(recognize.subprocess, "check_output", return_value="alsa_input.usb\n") as mocked:
            self.assertEqual(recognize.resolve_device("mic"), "alsa_input.usb")
            mocked.assert_called_once_with(["pactl", "get-default-source"], text=True, timeout=3)

    def test_empty_output_returns_none(self):
        with mock.patch.object(recognize.subprocess, "check_output", return_value="   \n"):
            self.assertIsNone(recognize.resolve_device("speakers"))

    def test_subprocess_errors_return_none(self):
        for err in (
            FileNotFoundError("pactl"),
            subprocess.TimeoutExpired(["pactl"], 3),
            subprocess.CalledProcessError(1, ["pactl"]),
        ):
            with mock.patch.object(recognize.subprocess, "check_output", side_effect=err):
                self.assertIsNone(recognize.resolve_device("speakers"))


class TestTerminateChildAndSignalHandler(unittest.TestCase):
    def test_terminate_child_noop_when_none_or_exited(self):
        with mock.patch.object(recognize.os, "killpg") as killpg:
            recognize._terminate_child(None)
            exited = mock.MagicMock()
            exited.poll.return_value = 0
            recognize._terminate_child(exited)
            killpg.assert_not_called()

    def test_terminate_child_stops_on_sigterm_without_sigkill(self):
        proc = mock.MagicMock(pid=4242)
        proc.poll.return_value = None
        proc.wait.return_value = 0

        with mock.patch.object(recognize.os, "getpgid", return_value=4242), mock.patch.object(
            recognize.os, "killpg"
        ) as killpg:
            recognize._terminate_child(proc, timeout=1.5)

        killpg.assert_called_once_with(4242, signal.SIGTERM)
        proc.wait.assert_called_once_with(timeout=1.5)

    def test_terminate_child_escalates_to_sigkill_on_hang(self):
        proc = mock.MagicMock(pid=4242)
        proc.poll.return_value = None
        proc.wait.side_effect = [subprocess.TimeoutExpired(["songrec"], 1.5), -9]

        with mock.patch.object(recognize.os, "getpgid", return_value=4242), mock.patch.object(
            recognize.os, "killpg"
        ) as killpg:
            recognize._terminate_child(proc, timeout=1.5)

        self.assertEqual(
            killpg.call_args_list,
            [mock.call(4242, signal.SIGTERM), mock.call(4242, signal.SIGKILL)],
        )
        self.assertEqual(proc.wait.call_count, 2)

    def test_handle_term_terminates_child_and_exits(self):
        proc = mock.MagicMock(pid=9999)
        with mock.patch.object(recognize, "_child_proc", proc), mock.patch.object(
            recognize, "_terminate_child"
        ) as term_mock:
            with self.assertRaises(SystemExit) as ctx:
                recognize._handle_term(signal.SIGTERM, None)
        term_mock.assert_called_once_with(proc, timeout=1.5)
        self.assertEqual(ctx.exception.code, 128 + signal.SIGTERM)


class TestMainCli(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmpdir.cleanup)
        self.state_dir = Path(self._tmpdir.name) / "state"
        self.history_file = self.state_dir / "songrec-history.json"
        self._patch_dir = mock.patch.object(recognize, "STATE_DIR", self.state_dir)
        self._patch_file = mock.patch.object(recognize, "HISTORY_FILE", self.history_file)
        self._patch_dir.start()
        self._patch_file.start()
        self.addCleanup(self._patch_dir.stop)
        self.addCleanup(self._patch_file.stop)

    def _run_main(self, argv):
        buf = io.StringIO()
        with mock.patch.object(sys, "argv", ["recognize.py"] + argv), contextlib.redirect_stdout(buf):
            code = recognize.main()
        return code, json.loads(buf.getvalue())

    def test_history_flag(self):
        recognize.save_history([{"title": "Track A", "artist": "Artist A", "timestamp": 100}])
        code, data = self._run_main(["--history"])
        self.assertEqual(code, 0)
        self.assertTrue(data["ok"])
        self.assertEqual(len(data["history"]), 1)
        self.assertEqual(data["history"][0]["title"], "Track A")

    def test_clear_history_success(self):
        recognize.save_history([{"title": "Track A", "artist": "Artist A", "timestamp": 100}])
        code, data = self._run_main(["--clear-history"])
        self.assertEqual(code, 0)
        self.assertEqual(data, {"ok": True, "history": []})
        self.assertEqual(recognize.load_history(), [])

    def test_clear_history_reports_failure_on_symlink(self):
        self.state_dir.mkdir(parents=True, exist_ok=True)
        target = self.state_dir / "outside.json"
        target.write_text("[]", encoding="utf-8")
        self.history_file.symlink_to(target)

        code, data = self._run_main(["--clear-history"])
        self.assertEqual(code, 0)
        self.assertFalse(data["ok"])
        self.assertIn("error", data)

    def test_clear_history_reports_failure_on_write_error(self):
        with mock.patch.object(recognize, "save_history", return_value=False):
            code, data = self._run_main(["--clear-history"])
        self.assertEqual(code, 0)
        self.assertFalse(data["ok"])
        self.assertIn("error", data)

    def test_unresolvable_device_reports_error(self):
        with mock.patch.object(recognize, "resolve_device", return_value=None):
            code, data = self._run_main(["--source", "mic"])
        self.assertEqual(code, 0)
        self.assertFalse(data["ok"])
        self.assertIn("microphone", data["error"])

    def test_recognize_success_deduplicates_history(self):
        recognize.save_history([
            {"title": "One More Time", "artist": "Daft Punk", "timestamp": 10},
            {"title": "Other Track", "artist": "Other Artist", "timestamp": 5},
        ])
        fake_proc = mock.MagicMock()
        fake_proc.communicate.return_value = (
            json.dumps({"track": {"title": "One More Time", "subtitle": "daft punk"}}),
            "",
        )
        with mock.patch.object(recognize, "resolve_device", return_value="sink.monitor"), mock.patch.object(
            recognize.subprocess, "Popen", return_value=fake_proc
        ):
            code, data = self._run_main(["--source", "speakers"])

        self.assertEqual(code, 0)
        self.assertTrue(data["ok"])
        self.assertEqual(data["track"]["title"], "One More Time")
        self.assertEqual([h["title"] for h in data["history"]], ["One More Time", "Other Track"])
        self.assertIsNone(recognize._child_proc)

    def test_recognize_timeout_terminates_child(self):
        fake_proc = mock.MagicMock()
        fake_proc.communicate.side_effect = subprocess.TimeoutExpired(["songrec"], 18)
        with mock.patch.object(recognize, "resolve_device", return_value="sink.monitor"), mock.patch.object(
            recognize.subprocess, "Popen", return_value=fake_proc
        ), mock.patch.object(recognize, "_terminate_child") as term_mock:
            code, data = self._run_main(["--source", "speakers", "--timeout", "18"])

        self.assertEqual(code, 0)
        self.assertFalse(data["ok"])
        self.assertIn("timed out", data["error"])
        term_mock.assert_called_once_with(fake_proc, timeout=2)
        self.assertIsNone(recognize._child_proc)

    def test_songrec_not_installed(self):
        with mock.patch.object(recognize, "resolve_device", return_value="sink.monitor"), mock.patch.object(
            recognize.subprocess, "Popen", side_effect=FileNotFoundError("songrec")
        ):
            code, data = self._run_main(["--source", "speakers"])
        self.assertEqual(code, 0)
        self.assertFalse(data["ok"])
        self.assertEqual(data["error"], "songrec is not installed")


if __name__ == "__main__":
    unittest.main()
