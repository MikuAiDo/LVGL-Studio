from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from studio.settings_model import (StudioSettings, load_settings, save_settings,
                                   settings_path)


class SettingsModelTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(__file__).resolve().parent.parent
        self.settings = StudioSettings(workspace=str(self.root))

    def test_defaults_validate_against_project(self) -> None:
        self.assertEqual(self.settings.display.width, 800)
        self.assertEqual(self.settings.display.color_depth, 16)
        errors = self.settings.validate(self.root, self.root)
        self.assertEqual(errors, [])

    def test_invalid_values_are_rejected(self) -> None:
        self.settings.display.width = 10
        self.settings.display.color_depth = 2
        self.settings.build.entry = "not valid!"
        errors = self.settings.validate(self.root, self.root)
        self.assertTrue(any("宽度" in e for e in errors))
        self.assertTrue(any("色深" in e for e in errors))
        self.assertTrue(any("入口" in e for e in errors))

    def test_all_lvgl_color_depths_are_accepted(self) -> None:
        for depth in (1, 8, 16, 24, 32):
            self.settings.display.color_depth = depth
            errors = self.settings.validate(self.root, self.root)
            self.assertFalse(any("色深" in e for e in errors), (depth, errors))

    def test_fingerprints_distinguish_rebuild_and_runtime(self) -> None:
        original = self.settings.build_fingerprint()
        runtime = original
        self.settings.display.width = 480
        self.settings.preview.fps = 30
        self.assertEqual(self.settings.build_fingerprint(), runtime)

        self.settings.display.color_depth = 32
        self.assertNotEqual(self.settings.build_fingerprint(), original)

    def test_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            ws = Path(temp)
            (ws / "user_app").mkdir()
            (ws / "user_app" / "ui.c").write_text("void app_ui_init(void){}",
                                                  encoding="utf-8")
            settings = StudioSettings(workspace=str(ws))
            settings.display.width = 480
            settings.lvgl.fonts["20"] = False
            save_settings(settings)
            self.assertTrue(settings_path(ws).is_file())
            loaded = load_settings(ws)
            self.assertEqual(loaded.display.width, 480)
            self.assertFalse(loaded.lvgl.fonts["20"])
            data = json.loads(settings_path(ws).read_text(encoding="utf-8"))
            self.assertEqual(data["display"]["width"], 480)


if __name__ == "__main__":
    unittest.main()
