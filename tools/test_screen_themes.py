import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

from make_screen_themes import COLORS, ROOT, THEMES, contrast, generate


class ScreenThemes(unittest.TestCase):
    @unittest.skipUnless(sys.platform.startswith("linux"), "The native installer targets Linux")
    def test_installer_preserves_theme_destination_and_stock_icons(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            cfg = root / "config"
            generate(cfg / "klipperscreen/themes")
            for name in (
                "klipper_extras/test.py", "klipper_extras/cal_wizard/test.py",
                "klipper_extras/printer_guard/test.py", "moonraker_components/test.py",
                "moonraker_components/test.json", "klipperscreen/panels/test.py", "klipperscreen/panels/test.css",
                "klipperscreen/addons/test.py", "media/guides/test.json",
            ):
                path = cfg / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("fixture\n")
            for name in ("klipper/klippy/extras", "moonraker/moonraker/components", "screen/panels", "screen/styles/z-bolt/images"):
                (root / name).mkdir(parents=True, exist_ok=True)
            stock = root / "screen/styles/z-bolt/images/stock-only.svg"
            stock.write_text("stock\n")
            hook = root / "screen/screen.py"
            hook.write_text("def _load_addons(self):\n    pass\n")
            env = {**os.environ, "CFG": str(cfg), "KLIPPER": str(root / "klipper"),
                   "MOONRAKER": str(root / "moonraker"), "KLIPPERSCREEN": str(root / "screen"),
                   "GUIDES": str(root / "guides"), "FONTS": str(root / "fonts"),
                   # The camera shim step reads real files under $HOME unless these point into the fixture.
                   "SHIM": str(root / "shim"), "CNENV": str(root / "crowsnest.env")}
            command = ["bash", str(ROOT / "tools/install-extras.sh")]
            result = subprocess.run(command, env=env, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertTrue((root / "screen/addons/test.py").is_file())
            self.assertTrue((root / "screen/panels/test.css").is_file())
            for name in THEMES:
                installed = root / "screen/styles" / name
                self.assertTrue((installed / "style.conf").is_file())
                self.assertEqual((installed / "images/stock-only.svg").resolve(), stock)
            self.assertEqual(stock.read_text(), "stock\n")
            result = subprocess.run(command + ["--check"], env=env, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            changed = root / "screen/styles/Digital Spell/style.conf"
            changed.write_text("changed\n")
            result = subprocess.run(command + ["--check"], env=env, capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            hook.unlink()
            result = subprocess.run(command, env=env, capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("native add-on hook", result.stderr)

    def test_readable_text_and_semantic_states(self):
        for name, theme in THEMES.items():
            with self.subTest(theme=name):
                for background in ("bg", "rail", "surface", "raised"):
                    for foreground in ("text", "muted", "nozzle", "bed", "chamber"):
                        self.assertGreaterEqual(contrast(COLORS[foreground], theme[background]), 4.5)
                for background in ("action", "action-press"):
                    self.assertGreaterEqual(contrast(COLORS["action-text"], theme[background]), 4.5)
                # Focus and the chosen state are marks, not text.
                self.assertGreaterEqual(contrast(theme["accent"], theme["surface"]), 3)
                for state in ("success", "warning", "error"):
                    self.assertGreaterEqual(contrast(COLORS[state], COLORS[state + "-bg"]), 4.5)

    def test_native_theme_package_and_tool_icons(self):
        with tempfile.TemporaryDirectory() as directory:
            generate(directory)
            for folder in Path(directory).iterdir():
                with self.subTest(theme=folder.name):
                    config = json.loads((folder / "style.conf").read_text(encoding="utf-8"))
                    self.assertTrue(config["graph_colors"]["extruder"]["colors"])
                    for icon in (folder / "images").glob("*.svg"):
                        root = ET.parse(icon).getroot()
                        self.assertEqual(root.attrib["viewBox"], "0 0 24 24", icon.name)
                    for tool in range(12):
                        self.assertIn(f">{tool}</text>", (folder / "images" / f"extruder-{tool}.svg").read_text())
                    for icon in ("control", "more", "monitor", "shaper", "classic", "spool"):
                        self.assertTrue((folder / "images" / f"{icon}.svg").is_file(), icon)
                    css = (folder / "style.css").read_text(encoding="utf-8")
                    for token in ("RADIUS", "EDGE", "SHADOW"):
                        self.assertNotIn(token, css)
                    for selector in (".dialog", ".message_popup_warning", ".screensaver", "entry", "menuitem"):
                        self.assertIn(selector, css)
                    for generated in folder.rglob("*"):
                        if generated.is_file():
                            checked_in = ROOT / "klipperscreen" / "themes" / folder.name / generated.relative_to(folder)
                            self.assertEqual(
                                generated.read_text(encoding="utf-8"), checked_in.read_text(encoding="utf-8"), str(checked_in)
                            )


if __name__ == "__main__":
    unittest.main()
