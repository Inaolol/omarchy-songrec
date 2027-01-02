"""Unit tests for OutputDevice.js via Node."""

import json
import shutil
import subprocess
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
OUTPUT_DEVICE_JS = REPO_ROOT / "OutputDevice.js"


def _run_node(script):
    node = shutil.which("node")
    if not node:
        raise RuntimeError("node is required to test OutputDevice.js")
    proc = subprocess.run(
        [node, "-e", script],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(proc.stdout)


class TestOutputDevice(unittest.TestCase):
    def _classify(self, node, port=None):
        script = f"""
const OutputDevice = require({json.dumps(str(OUTPUT_DEVICE_JS))});
const node = {json.dumps(node)};
const port = {json.dumps(port)};
const kind = OutputDevice.classifyOutput(node, port === null ? undefined : port);
const icon = OutputDevice.outputIconFor(kind);
console.log(JSON.stringify({{ kind, icon }}));
"""
        return _run_node(script)

    def test_internal_speakers(self):
        result = self._classify(
            {"name": "alsa_output.pci-0000_00_1f.3.analog-stereo", "ready": True, "properties": {}},
            {"headphones": False, "label": "Speakers"},
        )
        self.assertEqual(result, {"kind": "speakers", "icon": "󰕾"})

    def test_wired_headphones(self):
        result = self._classify(
            {"name": "alsa_output.pci-0000_00_1f.3.analog-stereo", "ready": True, "properties": {}},
            {"headphones": True, "label": "Headphones"},
        )
        self.assertEqual(result, {"kind": "headphones", "icon": "󰋋"})

    def test_bluetooth_earbuds_take_precedence_over_headphones_port(self):
        result = self._classify(
            {"name": "bluez_output.C2_17_26_84_1B_F4.1", "ready": True, "properties": {}},
            {"headphones": True},
        )
        self.assertEqual(result, {"kind": "bluetooth", "icon": "󰂯"})

    def test_bluetooth_speaker(self):
        result = self._classify(
            {"name": "bluez_output.AA_BB.1", "ready": True, "properties": {}},
            {"headphones": False},
        )
        self.assertEqual(result, {"kind": "bluetooth", "icon": "󰂯"})

    def test_bluetooth_via_ready_node_properties(self):
        result = self._classify(
            {
                "name": "custom_sink",
                "ready": True,
                "properties": {"device.api": "bluez5", "device.bus": "bluetooth"},
            },
            {"headphones": False},
        )
        self.assertEqual(result, {"kind": "bluetooth", "icon": "󰂯"})

    def test_unready_node_never_reads_properties(self):
        script = f"""
const OutputDevice = require({json.dumps(str(OUTPUT_DEVICE_JS))});
function makeUnready(name) {{
  return {{
    name,
    ready: false,
    get properties() {{
      throw new Error("properties must not be read when ready is false");
    }}
  }};
}}
const btKind = OutputDevice.classifyOutput(makeUnready("bluez_output.11_22.1"), {{ headphones: true }});
const hpKind = OutputDevice.classifyOutput(makeUnready("alsa_output.pci-0000_00_1f.3.analog-stereo"), {{ headphones: true }});
console.log(JSON.stringify({{
  btKind,
  btIcon: OutputDevice.outputIconFor(btKind),
  hpKind,
  hpIcon: OutputDevice.outputIconFor(hpKind)
}}));
"""
        result = _run_node(script)
        self.assertEqual(
            result,
            {"btKind": "bluetooth", "btIcon": "󰂯", "hpKind": "headphones", "hpIcon": "󰋋"},
        )

    def test_usb_headphone_keywords_without_explicit_port(self):
        cases = [
            {"name": "alsa_output.usb-headphone", "ready": True, "properties": {}},
            {"name": "alsa_output.usb-generic", "ready": True, "description": "Gaming Headset", "properties": {}},
            {"name": "alsa_output.usb-dac", "ready": True, "properties": {"device.product.name": "USB Earbuds"}},
            {"name": "alsa_output.usb-dac", "ready": True, "properties": {"node.nick": "AirPods Max"}},
        ]
        for node in cases:
            for port in (None, {}):
                with self.subTest(node=node, port=port):
                    self.assertEqual(self._classify(node, port), {"kind": "headphones", "icon": "󰋋"})

    def test_explicit_speaker_port_overrides_generic_name(self):
        result = self._classify(
            {"name": "alsa_output.usb-headset-dock", "ready": True, "properties": {}},
            {"headphones": False},
        )
        self.assertEqual(result, {"kind": "speakers", "icon": "󰕾"})

    def test_null_node_fallbacks(self):
        self.assertEqual(self._classify(None, None), {"kind": "speakers", "icon": "󰕾"})
        self.assertEqual(self._classify(None, {"headphones": True}), {"kind": "headphones", "icon": "󰋋"})


if __name__ == "__main__":
    unittest.main()
