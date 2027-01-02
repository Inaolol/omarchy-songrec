"""Integrity tests for manifest.json, i18n/en.json, and QML files."""

import json
import re
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
MANIFEST_PATH = REPO_ROOT / "manifest.json"
EN_I18N_PATH = REPO_ROOT / "i18n" / "en.json"
BAR_WIDGET_PATH = REPO_ROOT / "BarWidget.qml"


class TestManifestIntegrity(unittest.TestCase):
    def setUp(self):
        self.manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
        self.bar_widget_src = BAR_WIDGET_PATH.read_text(encoding="utf-8")

    def test_manifest_required_fields_and_entrypoint(self):
        self.assertEqual(self.manifest.get("schemaVersion"), 1)
        for field in ("id", "name", "version", "author", "description"):
            value = self.manifest.get(field)
            self.assertIsInstance(value, str, f"manifest.{field} must be a string")
            self.assertTrue(value.strip(), f"manifest.{field} must be non-empty")

        entry_points = self.manifest.get("entryPoints")
        self.assertIsInstance(entry_points, dict)
        bar_widget_rel = entry_points.get("barWidget")
        self.assertEqual(bar_widget_rel, "BarWidget.qml")
        self.assertTrue((REPO_ROOT / bar_widget_rel).is_file())

        bar_widget_meta = self.manifest.get("barWidget")
        self.assertIsInstance(bar_widget_meta, dict)
        self.assertTrue(bar_widget_meta.get("displayName"))
        self.assertTrue(bar_widget_meta.get("category"))

    def test_manifest_id_matches_bar_widget_module_and_ipc_target(self):
        plugin_id = self.manifest["id"]
        self.assertIn(f'moduleName: "{plugin_id}"', self.bar_widget_src)
        self.assertIn(f'target: "{plugin_id}"', self.bar_widget_src)


class TestI18nIntegrity(unittest.TestCase):
    def setUp(self):
        self.translations = json.loads(EN_I18N_PATH.read_text(encoding="utf-8"))
        self.qml_files = sorted(REPO_ROOT.glob("*.qml"))
        self.bar_widget_src = BAR_WIDGET_PATH.read_text(encoding="utf-8")

    def test_en_json_has_non_empty_string_entries(self):
        self.assertIsInstance(self.translations, dict)
        self.assertGreater(len(self.translations), 0)
        for key, value in self.translations.items():
            self.assertIsInstance(key, str)
            self.assertTrue(key.strip())
            self.assertIsInstance(value, str)
            self.assertTrue(value.strip(), f"Empty translation for key {key!r}")

    def test_qml_translation_keys_match_en_json_exactly(self):
        referenced = set()
        pattern = re.compile(r'strings\.t\(\s*"([^"]+)"\s*\)')
        for qml_file in self.qml_files:
            content = qml_file.read_text(encoding="utf-8")
            referenced.update(pattern.findall(content))

        defined = set(self.translations.keys())
        missing = referenced - defined
        unused = defined - referenced

        self.assertEqual(missing, set(), f"Missing i18n keys referenced in QML: {sorted(missing)}")
        self.assertEqual(unused, set(), f"Unused i18n keys in en.json: {sorted(unused)}")

    def test_no_hardcoded_fallback_error_strings_in_bar_widget(self):
        self.assertNotIn('"No matching song found"', self.bar_widget_src)
        self.assertNotIn('"Could not parse SongRec output"', self.bar_widget_src)
        self.assertIn('strings.t("error.no_match")', self.bar_widget_src)
        self.assertIn('strings.t("error.parse_output")', self.bar_widget_src)


class TestQmlReliabilityContracts(unittest.TestCase):
    def setUp(self):
        self.bar_widget_src = BAR_WIDGET_PATH.read_text(encoding="utf-8")

    def test_detached_execution_for_launch_and_copy(self):
        self.assertIn('Quickshell.execDetached(["omarchy-launch-webapp", url])', self.bar_widget_src)
        self.assertIn('Quickshell.execDetached(["wl-copy", "--", text])', self.bar_widget_src)
        self.assertNotIn("id: launchProcess", self.bar_widget_src)
        self.assertNotIn("id: copyProcess", self.bar_widget_src)

    def test_ipc_listen_handlers_use_toggle_return_value(self):
        self.assertIn('return root.toggleListen("speakers") ? "listening" : "stopped"', self.bar_widget_src)
        self.assertIn('return root.toggleListen("mic") ? "listening" : "stopped"', self.bar_widget_src)

    def test_dynamic_output_device_wiring(self):
        self.assertTrue((REPO_ROOT / "OutputDevice.js").is_file())
        self.assertIn("import Quickshell.Services.Pipewire", self.bar_widget_src)
        self.assertIn('import "OutputDevice.js" as OutputDevice', self.bar_widget_src)
        self.assertIn("PwObjectTracker", self.bar_widget_src)
        for prop in (
            "root.outputIcon",
            "root.outputLabel",
            "root.outputTooltip",
            "root.outputListeningLabel",
            "root.outputListeningTooltip",
        ):
            self.assertIn(prop, self.bar_widget_src)


if __name__ == "__main__":
    unittest.main()
