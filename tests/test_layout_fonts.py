import hashlib
import tempfile
import unittest
from pathlib import Path

from PySide6.QtCore import QRectF
from PySide6.QtGui import QImage, QPainter

from studio.layout_fonts import FontLibrary, paint_label
from studio.layout_project import Layer


ROOT = Path(__file__).resolve().parents[1]
LVGL = ROOT / "third_party/lvgl"


class FontPreviewTests(unittest.TestCase):
    def test_native_lvgl_label_coverage(self):
        # Coverage hashes from the 32-bit LVGL 9.2.2 preview with the exported label C.
        feeder = ROOT / "docs/项目代码/2.0旋钮/knob2.0xlpetfeeder"
        library = FontLibrary(feeder, LVGL, "lv_font_montserrat_14")
        # Explicitly register this fixture, as application font sources come from the workspace.
        library.files["lv_font_montserrat_14"] = LVGL / "src/font/lv_font_montserrat_14.c"
        cases = [
            ("", "To VAj\nAV 09", 67, 51, "CENTER", 1, 4,
             "b26ab1dfe5c20ad699cf2ebabf97193fd23216469177766ba75c66506a0c7616"),
            ("HarmonyOS_Sans_SC_Bold_16", "AVATAR To WA\n第一阶段", 101, 70, "CENTER", 0, 0,
             "075689afc434aa5f730a298ff7fb23cea1332b5c88f2d2200afee3d31cb0f166"),
            ("HarmonyOS_Sans_SC_Bold_26", "12:30\n20", 51, 67, "RIGHT", 2, 3,
             "ecdc8168eef92cf9f4e5a4cde5127808bba02d114996432875eb576d0c5335ec"),
            ("HarmonyOS_Sans_SC_Medium_16", "时间: 20 g\n份量", 131, 70, "LEFT", -1, 2,
             "3d9dfc1981ac64e6bdac81e4683f0d79d19640074bb2ded4f70b6806d4ffb194"),
            ("HarmonyOS_Sans_SC_Bold_16", "玉", 50, 50, "LEFT", 0, 0,
             "2eaffaa3bcd6df7f87cd0344adad3715a079e6e72cc5f7553ae99c4e56a9e482"),
            ("HarmonyOS_Sans_SC_Bold_16", "AVATAR", 27, 21, "CENTER", 0, 0,
             "abaefd110069919c6af57f0f477f6d71ba95ca73184828f493d9c0dc52b3612c"),
        ]
        if not feeder.is_dir():
            cases = cases[:1]
        for symbol, text, w, h, align, letters, lines, expected in cases:
            with self.subTest(symbol=symbol, text=text):
                layer = Layer(kind="text", text=text, text_align=align, letter_space=letters, line_space=lines)
                image = QImage(w, h, QImage.Format_RGB32)
                image.fill(0xff000000)
                painter = QPainter(image)
                try:
                    paint_label(painter, QRectF(0, 0, w, h), layer, library.resolve(symbol))
                finally:
                    painter.end()
                mask = bytes(255 if image.pixelColor(x, y).red() else 0 for y in range(h) for x in range(w))
                self.assertEqual(hashlib.sha256(mask).hexdigest(), expected)

    def test_font_refresh_recovers_from_unreadable_font(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp) / "main/ui/fonts"
            folder.mkdir(parents=True)
            path = folder / "custom.c"
            path.write_text("const lv_font_t custom = {};", encoding="ascii")
            library = FontLibrary(Path(temp), LVGL, "lv_font_montserrat_14")
            self.assertIn("无法预览", library.describe("custom", "AV"))
            source = (LVGL / "src/font/lv_font_montserrat_14.c").read_text(encoding="utf-8")
            path.write_text(source.replace("lv_font_montserrat_14", "custom"), encoding="utf-8")
            library.refresh()
            self.assertIn("行高 16 px", library.describe("custom", "AV"))
            self.assertIn("U+7389", library.describe("custom", "玉"))
