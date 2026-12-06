from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import subprocess
import unittest
from pathlib import Path

from studio.frame_parser import FrameParser


class PreviewEngineTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(__file__).resolve().parent.parent
        self.exe = self.root / ".lvgl-studio" / "build" / "bin" / "lvgl_preview.exe"

    def test_self_test_emits_a_frame(self) -> None:
        if not self.exe.is_file():
            self.skipTest(f"preview executable not built: {self.exe}")
        proc = subprocess.run(
            [str(self.exe), "--self-test", "--fps", "60"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=30,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr.decode("utf-8", "replace"))
        parser = FrameParser()
        frames = parser.feed(proc.stdout)
        self.assertGreaterEqual(len(frames), 1)
        self.assertEqual(frames[0].width, 800)
        self.assertEqual(frames[0].height, 480)
        self.assertEqual(frames[0].bpp, 2)
        self.assertEqual(len(frames[0].data), 800 * 480 * 2)

    def test_version(self) -> None:
        if not self.exe.is_file():
            self.skipTest(f"preview executable not built: {self.exe}")
        proc = subprocess.run([str(self.exe), "--version"], capture_output=True,
                              text=True, timeout=10)
        self.assertEqual(proc.returncode, 0)
        self.assertIn("9.2.2", proc.stdout)


if __name__ == "__main__":
    unittest.main()

