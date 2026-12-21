"""Exercise selection, movement and alignment through the actual editor controls."""
import os
import tempfile
import unittest
from pathlib import Path

from PIL import Image
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from studio.layout_canvas import ASSET_ROLE
from studio.layout_dialog import LayoutDialog
from studio.layout_project import Layer, LayoutProject, Page, drawn_bounds
from studio.settings_model import StudioSettings


class MultiAlignTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.project = p = LayoutProject(Path(tmp.name))
        for name, size in (("one", (11, 12)), ("two", (12, 13)), ("small", (15, 16))):
            p.assets.append(p.store_raster(p.workspace / (name + ".png"), image=Image.new("RGB", size, "red")))
        a, b, c = p.assets
        # Array, list and visual orders differ. The last root image draws at
        # (65, 104), 8 x 9, while its stored LVGL position is (62, 101).
        self.page = Page("菜单", 240, 240, "square", layers=[
            Layer(a, 16, 24, align="TOP_RIGHT"),
            Layer(b, 162, 170, align="CENTER"),
            Layer(c, 62, 101, scale=137, align="BOTTOM_LEFT"),
            Layer(kind="container", key="page_1", x=120, y=41, width=96, height=70),
            Layer(a, 8, 6, parent="page_1"),
            Layer(b, 40, 32, parent="page_1"),
        ])
        p.pages.append(self.page)
        p.active_page = self.page.id
        p.save()
        self.dialog = d = LayoutDialog(p, StudioSettings())
        self.addCleanup(d.close)
        d.show()
        d.activateWindow()
        self.canvas = d.canvas
        self.app.processEvents()

    def positions(self):
        return [(layer.x, layer.y) for layer in self.page.layers]

    def point(self, index):
        layer = self.page.layers[index]
        left, top, width, height = drawn_bounds(layer, *layer.size(self.dialog.images))
        parent = self.page.container(layer.parent)
        center = QPointF(left + width // 2, top + height // 2)
        if parent:
            center += QPointF(parent.x, parent.y)
        origin, zoom = self.canvas._transform()
        return (origin + center * zoom).toPoint()

    def click_canvas(self, index, modifiers=Qt.NoModifier):
        QTest.mouseClick(self.canvas, Qt.LeftButton, modifiers, self.point(index))
        self.app.processEvents()

    def click_list(self, index, modifiers=Qt.NoModifier):
        layers = self.dialog.layers
        item = next(layers.item(i) for i in range(layers.count()) if layers.item(i).data(ASSET_ROLE) == index)
        layers.scrollToItem(item)
        self.app.processEvents()
        QTest.mouseClick(layers.viewport(), Qt.LeftButton, modifiers, layers.visualItemRect(item).center())
        self.app.processEvents()

    def assert_selection(self, *indices):
        self.assertEqual(self.dialog._selection(), indices)
        self.assertEqual(self.canvas.selection, indices)

    def select_root_images(self):
        self.click_list(2)
        self.click_list(0, Qt.ShiftModifier)
        self.assert_selection(0, 1, 2)

    def test_canvas_ctrl_toggle_list_ctrl_and_shift_range_stay_in_sync(self):
        d = self.dialog
        self.click_canvas(2)
        self.click_canvas(0, Qt.ControlModifier)
        self.assert_selection(0, 2)
        self.assertTrue(d.alignment_bar.isEnabled())
        self.assertFalse(d.space_x.isEnabled())
        self.assertFalse(d.copy_coords.isEnabled())
        self.click_canvas(2, Qt.ControlModifier)
        self.assert_selection(0)
        self.assertTrue(d.copy_coords.isEnabled())
        self.click_list(1, Qt.ControlModifier)
        self.assert_selection(0, 1)
        self.click_list(0, Qt.ControlModifier)
        self.assert_selection(1)
        self.select_root_images()
        self.assertTrue(d.space_x.isEnabled() and d.space_y.isEnabled())
        self.assertFalse(self.project.dirty)
        self.assertFalse(d.undo.isEnabled())

    def test_mixed_parents_disable_alignment_and_do_not_move(self):
        d = self.dialog
        before = self.positions()
        self.click_canvas(0)
        self.click_canvas(4, Qt.ControlModifier)
        self.click_canvas(5, Qt.ControlModifier)
        self.assert_selection(0, 4, 5)
        self.assertFalse(d.alignment_bar.isEnabled())
        self.assertFalse(d.spacing_bar.isEnabled())
        self.assertIn("不同父级", d.layer_empty.text())
        QTest.keyClick(self.canvas, Qt.Key_Right)
        start = self.point(4)
        end = start + QPoint(15, -3)
        QTest.mousePress(self.canvas, Qt.LeftButton, pos=start)
        QTest.mouseMove(self.canvas, end)
        QTest.mouseRelease(self.canvas, Qt.LeftButton, pos=end)
        self.assertEqual(self.positions(), before)
        self.assert_selection(0, 4, 5)
        self.assertFalse(d.undo.isEnabled())
        self.assertFalse(self.project.dirty)

    def test_drag_nonprimary_member_arrow_move_undo_and_save(self):
        d = self.dialog
        self.select_root_images()
        d.snap.setChecked(False)
        before = self.positions()
        start = self.point(1)
        QTest.mousePress(self.canvas, Qt.LeftButton, pos=start)
        for delta in (QPoint(2, 2), QPoint(7, 4), QPoint(11, 7)):
            QTest.mouseMove(self.canvas, start + delta)
        QTest.mouseRelease(self.canvas, Qt.LeftButton, pos=start + delta)
        moved = [(x + 11, y + 7) for x, y in before[:3]] + before[3:]
        self.assertEqual(self.positions(), moved)
        self.assert_selection(0, 1, 2)
        self.assertEqual(len(d.undo_history[self.page.id]), 1)
        QTest.keyClick(self.canvas, Qt.Key_Up, Qt.ShiftModifier)
        self.assertEqual(self.positions(), [(x, y - 10) for x, y in moved[:3]] + moved[3:])
        d.undo.click()
        self.assertEqual(self.positions(), moved)
        self.click_canvas(4)
        self.assert_selection(4)
        d.undo.click()
        self.assertEqual(self.positions(), before)
        self.assert_selection(0, 1, 2)
        self.assertFalse(d.undo.isEnabled())
        d.redo.click()
        self.assertEqual(self.positions(), moved)
        self.assertTrue(d.flush())
        saved = LayoutProject(self.project.workspace)
        self.assertEqual(saved.pages[0].layers, self.page.layers)

    def test_all_axis_buttons_use_transformed_selection_bounds(self):
        d = self.dialog
        self.select_root_images()
        original = self.positions()
        anchors = [layer.align for layer in self.page.layers]
        for command, axis, expected in (
            ("left", 0, [16, 16, 13]), ("hcenter", 0, [90, 89, 88]), ("right", 0, [163, 162, 163]),
            ("top", 1, [24, 24, 21]), ("vcenter", 1, [97, 97, 96]), ("bottom", 1, [171, 170, 171]),
        ):
            with self.subTest(command=command):
                button = d.alignment_bar.buttons[command]
                QTest.mouseClick(button, Qt.LeftButton)
                result = self.positions()
                self.assertEqual([p[axis] for p in result[:3]], expected)
                self.assertEqual([p[1 - axis] for p in result], [p[1 - axis] for p in original])
                self.assertEqual(result[3:], original[3:])
                self.assertEqual([layer.align for layer in self.page.layers], anchors)
                self.assertEqual(self.page.layers[2].scale, 137)
                QTest.mouseClick(button, Qt.LeftButton)
                self.assertEqual(len(d.undo_history[self.page.id]), 1)
                d.undo.click()
                self.assertEqual(self.positions(), original)
                self.assert_selection(0, 1, 2)

    def test_center_children_as_one_unit_in_parent_coordinates(self):
        before = self.positions()
        self.click_canvas(4)
        self.click_canvas(5, Qt.ControlModifier)
        self.assert_selection(4, 5)
        QTest.mouseClick(self.dialog.alignment_bar.buttons["center"], Qt.LeftButton)
        self.assertEqual(self.positions(), before[:4] + [(26, 16), (58, 42)])
        self.dialog.undo.click()
        self.assertEqual(self.positions(), before)
        self.assert_selection(4, 5)

    def test_click_selected_layer_pins_it_without_editing_and_can_toggle(self):
        d = self.dialog
        self.select_root_images()
        self.click_canvas(0)
        self.assertEqual(self.canvas.anchor_layer, 0)
        self.assertEqual(d.align_target.currentData(), 0)
        self.click_canvas(0)
        self.assertIsNone(self.canvas.anchor_layer)
        self.click_canvas(2)
        self.assertEqual(self.canvas.anchor_layer, 2)
        self.assertFalse(self.project.dirty)
        before = self.positions()
        d.alignment_bar.buttons["left"].click()
        self.assertEqual(self.positions()[:3], [(65, 24), (65, 170), before[2]])
        d.undo.click()
        self.assertEqual(self.positions(), before)
        d.space_x.click()
        self.assertEqual(self.positions()[:3], [(-10, 24), (136, 170), before[2]])
        d.undo.click()
        self.click_canvas(4)
        self.assertIsNone(self.canvas.anchor_layer)
        self.assertFalse(d.target_bar.isVisible())

    def test_fixed_gap_uses_visual_order_and_pinned_layer_zero(self):
        d = self.dialog
        self.select_root_images()
        d.align_target.setCurrentIndex(d.align_target.findData(0))
        before = self.positions()
        d.line_gap.setValue(5)
        d.line_row.click()
        # Left edges 16, 32, 45 and centre Y=30 including the scaled sprite.
        self.assertEqual(self.positions()[:3], [(16, 24), (45, 24), (29, 23)])
        self.assertEqual(len(d.undo_history[self.page.id]), 1)
        d.undo.click()
        self.assertEqual(self.positions(), before)
        d.line_column.click()
        self.assertEqual(self.positions()[:3], [(16, 24), (15, 55), (14, 38)])
        self.assertEqual(self.page.layers[2].scale, 137)
        self.assertEqual(self.page.layers[2].align, "BOTTOM_LEFT")

    def test_parent_target_keeps_group_shape_or_centres_new_row_in_container(self):
        d = self.dialog
        self.click_canvas(4)
        self.click_canvas(5, Qt.ControlModifier)
        d.align_target.setCurrentIndex(d.align_target.findData("parent"))
        d.alignment_bar.buttons["right"].click()
        self.assertEqual(self.positions()[4:], [(52, 6), (84, 32)])
        d.line_gap.setValue(3)
        d.line_row.click()
        self.assertEqual(self.positions()[4:], [(35, 29), (49, 29)])
        self.assertEqual(self.positions()[3], (120, 41))

    def test_even_spacing_distributes_roundoff_across_odd_and_even_images(self):
        d = self.dialog
        self.select_root_images()
        original = self.positions()
        QTest.mouseClick(d.space_x, Qt.LeftButton)
        # The two horizontal gaps are 64 and 63 pixels, vertical gaps 63 and 62.
        self.assertEqual(self.positions()[2], (88, 101))
        QTest.mouseClick(d.space_y, Qt.LeftButton)
        self.assertEqual(self.positions(), original[:2] + [(88, 96)] + original[3:])
        self.assertEqual(len(d.undo_history[self.page.id]), 2)
        self.assertTrue(d.flush())
        self.assertEqual(LayoutProject(self.project.workspace).pages[0].layers[2], self.page.layers[2])
        d.undo.click()
        self.assertEqual(self.positions()[2], (88, 101))
        d.undo.click()
        self.assertEqual(self.positions(), original)
        self.assert_selection(0, 1, 2)

    def test_insufficient_space_does_not_modify_positions_or_create_history(self):
        d = self.dialog
        self.select_root_images()
        for command, button in (("left", d.space_x), ("top", d.space_y)):
            QTest.mouseClick(d.alignment_bar.buttons[command], Qt.LeftButton)
            self.assertTrue(d.flush())
            before = self.positions()
            QTest.mouseClick(button, Qt.LeftButton)
            self.assertIn("空间不足", d.feedback.text())
            self.assertEqual(self.positions(), before)
            self.assertFalse(self.project.dirty)
            self.assertEqual(len(d.undo_history[self.page.id]), 1)
            d.undo.click()

    def test_spacing_pins_the_last_origin_even_if_its_box_is_inside_another(self):
        d = self.dialog
        # Image 2 draws at [163, 171) x [171, 180) wholly inside image 1.
        # It starts last on both axes, so it must not move to image 1's outer edge.
        self.page.layers[2].x, self.page.layers[2].y = 160, 168
        self.select_root_images()
        original = self.positions()
        QTest.mouseClick(d.space_x, Qt.LeftButton)
        self.assertEqual(self.positions(), [original[0], (89, 170)] + original[2:])
        QTest.mouseClick(d.space_y, Qt.LeftButton)
        self.assertEqual(self.positions(), [original[0], (89, 97)] + original[2:])
