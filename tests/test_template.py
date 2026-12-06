from __future__ import annotations

import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


class TemplateTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(__file__).resolve().parent.parent
        self.template = self.root / "templates" / "knob_app"

    def test_template_contains_one_ui_page_and_event_pipeline(self) -> None:
        self.assertTrue((self.template / "ui_main_menu.c").is_file())
        self.assertTrue((self.template / "app_ui.c").is_file())
        self.assertTrue((self.template / "ui_events.h").is_file())
        self.assertTrue((self.template / "ui_timer.c").is_file())
        self.assertTrue((self.template / "ui_timer.h").is_file())
        self.assertTrue((self.template / "assets" / "images").is_dir())
        self.assertTrue((self.template / "assets" / "fonts").is_dir())
        text = (self.template / "ui_main_menu.c").read_text(encoding="utf-8")
        self.assertIn("ui_mainmenu_init", text)
        self.assertIn("ui_mainmenu_event_manipulation", text)
        app = (self.template / "app_ui.c").read_text(encoding="utf-8")
        self.assertIn("event_manipulation_task", app)
        self.assertIn("go_to_layer", app)
        self.assertIn("ui_layer_del", app)
        self.assertIn("app_ui_post_knob_event", app)
        self.assertIn("app_ui_task", app)
        timer_header = (self.template / "ui_timer.h").read_text(encoding="utf-8")
        self.assertIn("ui_timer_add", timer_header)
        self.assertIn("ui_timer_remove", timer_header)

    def test_template_is_copyable_into_an_independent_workspace(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            target = Path(temp) / "new_project"
            shutil.copytree(self.template, target)
            self.assertTrue((target / "ui_main_menu.c").is_file())
            self.assertTrue((target / "assets" / "fonts").is_dir())
            self.assertFalse((target / ".lvgl-studio").exists())


if __name__ == "__main__":
    unittest.main()
