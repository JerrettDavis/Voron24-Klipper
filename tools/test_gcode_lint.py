import pathlib
import subprocess
import sys
import tempfile
import unittest


class ChamberCommands(unittest.TestCase):
    def lint(self, tail):
        with tempfile.TemporaryDirectory() as directory:
            path = pathlib.Path(directory) / "print.gcode"
            path.write_text(
                "START_PRINT BED_TEMP=100 EXTRUDER_TEMP=245 MATERIAL=ABS "
                "INITIAL_TOOL=0 TOOLS_USED=0 SIZE=150_150_200_200 "
                "SOAK=8 SYNC_MMU_EXTRUDER=1\n"
                "G90\nM83\nG1 X175 Y175 Z0.2 F600\n"
                ";LAYER_CHANGE\nG1 X176 Y175 E0.04 F600\nEND_PRINT\n" + tail,
                encoding="utf-8",
            )
            return subprocess.run(
                [sys.executable, str(pathlib.Path(__file__).with_name("gcode_lint.py")), str(path)],
                capture_output=True, text=True,
            )

    def test_chamber_shutdown_after_end_print(self):
        result = self.lint("M141 S0\n")
        self.assertEqual(result.returncode, 0, result.stdout)

    def test_motion_after_end_print_still_fails(self):
        result = self.lint("M141 S0\nG1 X180 Y180 F600\n")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("last command is G1, expected END_PRINT", result.stdout)


if __name__ == "__main__":
    unittest.main()
