import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from studio.design_pack import create_design_project, page_titles, scan_design_pack
from studio.layout_project import Layer, LayoutProject, Page, read_raster


class DesignPackTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.product = self.root / "设计稿" / "理疗仪"
        self.screens = self.product / "底片" / "不带外圈"
        self.library = self.product / "切片"
        self.target = self.root / "项目" / "理疗仪"
        self.page = Page("空白页", 240, 240, "circle")

    @staticmethod
    def _save(path, color, size=(241, 241)):
        path.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", size, color).save(path)
        return path

    def test_detect_product_subfolders_prefer_unframed_and_natural_order(self):
        self._save(self.screens.parent / "带外圈" / "外壳.png", "yellow")
        ten = self._save(self.screens / "menu10.png", "red")
        two = self._save(self.screens / "menu2.png", "green")
        first = self._save(self.screens / "menu.png", "blue")
        button = self._save(self.library / "按键" / "确认.JPEG", "orange", (12, 15))
        self._save(self.library / ".lvgl-studio" / "旧图.png", "gray")
        for folder in (self.product, self.screens.parent, self.screens, self.library):
            with self.subTest(folder=folder):
                pack = scan_design_pack(folder)
                self.assertEqual(pack.root, self.product)
                self.assertEqual(pack.references, (first, two, ten))
                self.assertEqual(pack.assets, (button,))
                self.assertFalse(pack.errors or pack.duplicates)
        with self.assertRaises(ValueError):
            scan_design_pack(self.product.parent)

    def test_prefer_short_reference_name_keep_different_animation_names(self):
        self._save(self.screens / "A_product_V1.0_20240102-13.png", "red")
        short = self._save(self.screens / "首页.png", "red")
        other = self._save(self.screens / "详情.png", "red", (240, 241))
        bone1 = self._save(self.library / "bone1.png", "white")
        bone2 = self._save(self.library / "bone2.png", "white")
        self._save(self.library / "子目录" / "bone1.png", "white")
        pack = scan_design_pack(self.product)
        self.assertEqual(set(pack.references), {short, other})
        self.assertEqual(pack.assets, (bone1, bone2))
        self.assertEqual(len(pack.duplicates), 2)
        self.assertIn("首页.png", pack.duplicates[0])

    def test_corrupt_images_are_reported_and_other_references_are_available(self):
        other = self._save(self.screens.parent / "设置.jpg", "red")
        for path in (self.screens / "损坏.png", self.library / "错误.JPG"):
            path.parent.mkdir(parents=True)
            path.write_bytes(b"broken")
        pack = scan_design_pack(self.screens)
        self.assertEqual(pack.references, (other,))
        self.assertFalse(pack.assets)
        self.assertEqual(len(pack.errors), 2)
        self.assertIn("损坏.png", pack.errors[0])
        self.assertIn("错误.JPG", pack.errors[1])

    def test_numbered_titles_are_readable_unique_and_keep_version(self):
        names = ["示例设备甲_界面导出_V1.0.0_Demo_20240101-23.png",
                 "示例设备乙_界面导出_V2.0.0_Demo_20240201-03.png",
                 "示例设备乙_界面导出_V3.0.0_Demo_20240201-03.png",
                 "main_menu_ui2.png", "第二组/main_menu_ui2.jpg", "main_menu_ui2 (2).jpg"]
        titles = page_titles([Path(name) for name in names])
        self.assertEqual(titles[0], "画面 23")
        self.assertIn("V2", titles[1])
        self.assertIn("V3", titles[2])
        self.assertEqual(titles[3], "main_menu_ui2")
        self.assertEqual(len(set(titles)), len(names))

    def test_create_selected_pages_with_one_library_and_no_source_dependency(self):
        a, b, c = [self._save(self.screens / f"{name}.png", color)
                   for name, color in zip("ABC", ("red", "green", "blue"))]
        icon = self._save(self.library / "图标.png", "black", (13, 9))
        pack = scan_design_pack(self.product)
        self.page.layers.append(Layer(kind="text"))
        project = create_design_project(pack, self.target, self.page, references=(c, a))
        self.assertTrue(icon.exists() and b.exists())
        self.assertFalse((self.product / ".lvgl-studio").exists())
        self.product.rename(self.root / "移走原图")
        reopened = LayoutProject(self.target)
        self.assertEqual(project.pages, reopened.pages)
        self.assertEqual(project.active_page, reopened.pages[0].id)
        self.assertEqual([p.name for p in reopened.pages], ["C", "A"])
        self.assertNotEqual(reopened.pages[0].id, reopened.pages[1].id)
        for page in reopened.pages:
            self.assertEqual((page.width, page.height, page.shape), (240, 240, "circle"))
            self.assertEqual(page.opacity, 100)
            self.assertTrue(page.reference_visible)
            self.assertFalse(page.reference_on_top or page.layers)
            self.assertFalse(reopened.reference_image(page).isNull())
        asset, = reopened.assets
        self.assertEqual(read_raster(reopened.path_for(asset)).size, (13, 9))
        self.assertEqual(len(self.page.layers), 1)
        self.assertIsNone(self.page.reference)

    def test_reject_foreign_paths_empty_selection_source_destination_and_overwrite(self):
        image = self._save(self.screens / "主菜单.png", "green")
        outside = self._save(self.root / "其他项目.png", "blue")
        pack = scan_design_pack(self.product)
        for selection in ((), (outside,), (image, image)):
            with self.assertRaises(ValueError):
                create_design_project(pack, self.target, self.page, references=selection)
        with self.assertRaises(ValueError):
            create_design_project(replace(pack, assets=(outside,)), self.target, self.page)
        with self.assertRaises(ValueError):
            create_design_project(pack, self.library / "新文件夹", self.page)
        self.assertFalse(self.target.exists() or self.library.exists())
        project = create_design_project(pack, self.target, Page("标题", 320, 240, "square"))
        original = project.file.read_bytes()
        self.assertEqual(project.pages[0].shape, "square")
        self.assertEqual(project.reference_image(project.pages[0]).width(), 320)
        with self.assertRaises(FileExistsError):
            create_design_project(pack, self.target, self.page)
        self.assertEqual(project.file.read_bytes(), original)

    def test_disappearing_files_and_commit_failure_leave_no_partial_project(self):
        self._save(self.screens / "主页.png", "yellow")
        icon = self._save(self.library / "图标.png", "green")
        pack = scan_design_pack(self.product)
        with patch.object(LayoutProject, "save", side_effect=PermissionError("只读")), \
                self.assertRaises(PermissionError):
            create_design_project(pack, self.target, self.page)
        self.assertFalse(any(self.target.parent.iterdir()))
        icon.rename(self.root / "已移走.png")
        with self.assertRaises(OSError):
            create_design_project(pack, self.target, self.page)
        self.assertFalse(any(self.target.parent.iterdir()))

    def test_external_link_target_is_rejected_on_scan_and_rechecked_at_import(self):
        self._save(self.screens / "主页.png", "yellow")
        source = self._save(self.library / "图标.png", "green")
        external = self._save(self.root / "外部.png", "red")
        pack = scan_design_pack(self.product)
        original = Path.resolve

        def redirected(path, *args, **kwargs):
            return external if path == source else original(path, *args, **kwargs)

        with patch.object(Path, "resolve", redirected):
            changed = scan_design_pack(self.product)
            self.assertFalse(changed.assets)
            self.assertIn("链接", changed.errors[0])
            with self.assertRaises(ValueError):
                create_design_project(pack, self.target, self.page)
        self.assertFalse(self.target.exists())
