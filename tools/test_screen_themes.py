import json
from pathlib import Path
import tempfile
import unittest
import xml.etree.ElementTree as ET

from make_screen_themes import COLORS, ROOT, THEMES, contrast, generate


class ScreenThemes(unittest.TestCase):
    def test_readable_text_and_semantic_states(self):
        for name, theme in THEMES.items():
            with self.subTest(theme=name):
                for background in ("bg", "surface", "active"):
                    for foreground in ("text", "muted"):
                        self.assertGreaterEqual(contrast(COLORS[foreground], theme[background]), 4.5)
                self.assertGreaterEqual(contrast(theme["primary"], theme["surface"]), 4.5)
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
                        self.assertEqual(root.attrib["viewBox"], "0 0 64 64")
                    for tool in range(12):
                        self.assertIn(f">{tool}</text>", (folder / "images" / f"extruder-{tool}.svg").read_text())
                    css = (folder / "style.css").read_text()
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
