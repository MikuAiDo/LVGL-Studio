import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from studio.layout_assets import scan_c_images
from studio.layout_fonts import FontLibrary
from studio.layout_project import Asset, Layer, LayoutProject, Page
from studio.project_copy import copy_layout_project, create_layout_project
from studio.settings_model import load_settings, save_settings, settings_path


FONTS = Path(__file__).resolve().parents[1] / "third_party/lvgl/src/font"
IMAGE_C = """
static const uint8_t pixels[] = {255,255,128};
const lv_image_dsc_t solid = {.header.cf=LV_COLOR_FORMAT_RGB565A8,
    .header.w=1,.header.h=1,.data=pixels,};
"""


class ProjectCopyTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.source = self.root / "喂食机"
        self.target = self.root / "新项目" / "喂食机 副本"
        self.page = Page("主界面", 240, 240, "circle")

    def test_create_persists_first_page_without_overwriting(self):
        created = create_layout_project(self.target, self.page)
        self.assertEqual(created.pages, [self.page])
        self.assertEqual(LayoutProject(self.target).active_page, self.page.id)
        self.assertFalse(settings_path(self.target).exists())
        with self.assertRaises(FileExistsError):
            create_layout_project(self.target, Page("新页面", 320, 240, "square"))
        self.assertEqual(LayoutProject(self.target).pages, [self.page])

    def test_save_as_uses_unsaved_state_and_copies_only_live_images(self):
        source = LayoutProject(self.source)
        image = self.root / "图片.png"
        Image.new("RGB", (15, 25), "red").save(image)
        placed, unused, deleted = [source.store_raster(image) for _ in range(3)]
        source.assets = [placed, unused]
        self.page.reference = source.store_raster(image, (240, 240))
        self.page.layers = [Layer(kind="container", key="page_1"),
                            Layer(placed, x=3, parent="page_1", align="CENTER", scale=137)]
        second = Page("按钮", 240, 240, "circle", reference=self.page.reference)
        source.pages = [self.page, second]
        source.save()
        original = source.file.read_bytes()
        source.active_page = second.id
        self.page.layers[1].x = -7
        source.pending_image_deletes = [deleted.path]
        source.dirty = True
        with patch.object(source, "save", side_effect=PermissionError):
            result = copy_layout_project(source, self.target)
        self.assertEqual(result.pages, source.pages)
        self.assertEqual(result.assets, source.assets)
        self.assertEqual(result.active_page, second.id)
        self.assertFalse(result.dirty)
        self.assertFalse(result.pending_image_deletes)
        self.assertFalse(result.path_for(deleted).exists())
        self.assertFalse(settings_path(self.target).exists())
        self.assertTrue(result.path_for(unused).is_file())
        self.assertEqual(result.reference_image(result.pages[1]).width(), 240)
        result.delete_import(placed)
        result.finish_image_deletes()
        self.assertTrue(source.dirty)
        self.assertEqual(source.pending_image_deletes, [deleted.path])
        self.assertEqual(source.file.read_bytes(), original)
        self.assertTrue(source.path_for(deleted).is_file())
        self.assertTrue(source.path_for(placed).is_file())
        self.assertEqual(self.page.layers[1].x, -7)

    def test_copy_includes_c_libraries_and_layout_defaults_without_firmware(self):
        used = Asset("ui/img/solid.c", "solid")
        unused = Asset("assets/images/sub/icon.c", "icon")
        for asset in (used, unused):
            path = self.source / asset.path
            path.parent.mkdir(parents=True)
            path.write_text(IMAGE_C.replace("solid", asset.symbol), encoding="ascii")
        folder = self.source / "ui/font/headers"
        folder.mkdir(parents=True)
        shutil.copyfile(FONTS / "lv_font_montserrat_16.c", folder / "custom.c")
        library = FontLibrary(self.source, FONTS, "")
        library.import_file(FONTS / "lv_font_montserrat_14.c")
        unrelated = ["assets/images/logic.c", "ui/font/headers/widget.c", "main.c", "build/map.bin"]
        for name in unrelated:
            path = self.source / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("private", encoding="ascii")
        settings = load_settings(self.source)
        settings.lvgl.default_font = "montserrat_16"
        settings.display.width = 123
        settings.preview.frame_shape = "rounded"
        settings.build.gcc = "private"
        save_settings(settings)
        source = LayoutProject(self.source)
        self.page.layers = [Layer(asset=used, kind="arc"), Layer(kind="text", text="123")]
        source.pages = [self.page]
        result = copy_layout_project(source, self.target)
        self.source.rename(self.root / "已移走")
        self.assertEqual(set(scan_c_images(result)[0]), {used, unused})
        self.assertEqual(result.pages[0].layers[0].asset, used)
        copied = load_settings(self.target)
        self.assertEqual(copied.display.width, 123)
        self.assertEqual(copied.preview.frame_shape, "rounded")
        self.assertEqual(copied.lvgl.default_font, "montserrat_16")
        self.assertFalse(copied.build.gcc)
        fonts = FontLibrary(self.target, FONTS, "lv_font_" + copied.lvgl.default_font)
        self.assertTrue(fonts.resolve(""))
        self.assertTrue(fonts.resolve("lv_font_montserrat_14"))
        for name in unrelated:
            self.assertFalse((self.target / name).exists())

    def test_refuse_nested_existing_or_unsafe_destinations_and_missing_resources(self):
        source = create_layout_project(self.source, self.page)
        with self.assertRaises(ValueError):
            copy_layout_project(source, self.source / "副本")
        with self.assertRaises(FileExistsError):
            copy_layout_project(source, self.root)
        for name in ("../outside.png", str(self.root / "outside.png"), "missing.png"):
            with self.subTest(name=name), self.assertRaises((ValueError, OSError)):
                source.pages[0].layers = [Layer(Asset(name))]
                copy_layout_project(source, self.target)
            self.assertFalse(self.target.exists())
        self.assertFalse(any(self.target.parent.iterdir()))

    def test_failed_validation_or_write_leaves_no_partial_folder(self):
        with self.assertRaises(ValueError):
            create_layout_project(self.target, Page("无效尺寸", 0, 240, "circle"))
        source = create_layout_project(self.source, self.page)
        source.assets.append(source.store_raster(self.root / "图.png", image=Image.new("RGB", (1, 1))))
        with patch("studio.project_copy.shutil.copyfile", side_effect=OSError("磁盘已满")), \
                self.assertRaisesRegex(OSError, "磁盘已满"):
            copy_layout_project(source, self.target)
        self.assertFalse(any(self.target.parent.iterdir()))
        self.assertTrue(source.file.is_file())
