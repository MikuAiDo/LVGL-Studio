from __future__ import annotations

import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from studio.main_window import MainWindow
from studio.settings_model import StudioSettings


class AutoReloadScanTests(unittest.TestCase):
    def test_generated_build_files_are_not_treated_as_source(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            workspace = Path(temp)
            source = workspace / "src" / "ui.c"
            source.parent.mkdir(parents=True)
            source.write_text("void app_ui_init(void){}", encoding="utf-8")

            generated = workspace / ".lvgl-studio" / "build" / "CMakeFiles" / "CMakeCCompilerId.c"
            generated.parent.mkdir(parents=True)
            generated.write_text("/* generated */", encoding="utf-8")
            registry = workspace / ".lvgl-studio" / "build" / "generated" / "asset_registry.h"
            registry.parent.mkdir(parents=True)
            registry.write_text("/* generated */", encoding="utf-8")

            old = time.time() - 10
            os.utime(source, (old, old))
            new = time.time()
            os.utime(generated, (new, new))
            os.utime(registry, (new, new))

            settings = StudioSettings(workspace=str(workspace))
            settings.build.user_dir = "."

            dummy = type("Dummy", (), {})()
            dummy._settings = settings
            dummy._workspace = workspace
            latest = MainWindow._latest_mtime(dummy)
            self.assertAlmostEqual(latest, old, delta=0.1)


if __name__ == "__main__":
    unittest.main()
