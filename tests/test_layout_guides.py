import unittest
from dataclasses import replace

from PySide6.QtCore import QPointF
from PySide6.QtGui import QImage

from studio.layout_guides import aligned_position, build_snap_targets, screen_path
from studio.layout_project import POSITION_LIMIT, Asset, Layer, Page, drawn_bounds


def box(x, y, width, height, **kwargs):
    return Layer(kind="chart", x=x, y=y, width=width, height=height, **kwargs)


class GuideTests(unittest.TestCase):
    def test_parent_edges_and_integer_centres_never_change_lvgl_anchor(self):
        layer = box(-10, -11, 15, 16, align="BOTTOM_LEFT")
        page = Page("A", 240, 241, "square", layers=[layer])
        self.assertEqual(aligned_position(page, 0, {}, 0, 0), (0, 0))
        self.assertEqual(aligned_position(page, 0, {}, 1, 1), (113, 112))
        self.assertEqual(aligned_position(page, 0, {}, 2, 2), (225, 225))
        self.assertEqual(aligned_position(page, 0, {}, vertical=1), (-10, 112))
        self.assertEqual(aligned_position(page, 0, {}, horizontal=1), (113, -11))
        self.assertEqual((layer.x, layer.y, layer.align), (-10, -11, "BOTTOM_LEFT"))

        targets = build_snap_targets(page, 0, {})
        self.assertEqual(targets.snap(115, 111, 2), (113, 112, 120, 120))
        self.assertEqual(targets.snap(115, 111, 1.5), (115, 112, None, 120))
        self.assertEqual(targets.snap(115, 111, 2, lock_y=True), (113, 111, 120, None))
        self.assertEqual(targets.snap(-1, 226, 1, lock_x=True), (-1, 225, None, 241))
        self.assertEqual(targets.snap(120, 120, 2), (120, 120, None, None))

    def test_local_positions_and_global_lines_for_children(self):
        parent = Layer(kind="container", key="page_1", x=27, y=31, width=111, height=79)
        moving = box(-1, 2, 11, 4, parent=parent.key)
        sibling = box(32, 20, 18, 12, parent=parent.key)
        page = Page("A", 240, 240, "square", layers=[
            parent, moving, sibling, box(38, 44, 11, 4), box(65, 90, 15, 8, parent=parent.key)])
        self.assertEqual(aligned_position(page, 1, {}, 1, 1), (50, 37))
        targets = build_snap_targets(page, 1, {})
        self.assertEqual(targets.snap(1, -1, 1), (0, 0, 27, 31))
        self.assertEqual(targets.snap(51, 37, 1), (50, 37, 82, 70))
        self.assertEqual(targets.snap(100, 74, 1), (100, 75, 138, 110))
        self.assertEqual(targets.snap(32, 28, 0), (32, 28, 59, 63))
        # Root layer, clipped sibling and canvas centre are outside the scope.
        self.assertEqual(targets.snap(11, 13, 1), (11, 13, None, None))
        self.assertEqual(targets.snap(65, 90, 1), (65, 90, None, None))
        self.assertEqual(targets.snap(88, 87, 0), (88, 87, None, None))
        parent.opacity = 0
        self.assertEqual(build_snap_targets(page, 1, {}).snap(1, 1, 2), (1, 1, None, None))

    def test_sibling_edges_centres_and_touching_without_cross_matching(self):
        page = Page("A", 240, 240, "square", layers=[
            box(10, 25, 10, 8), box(40, 80, 24, 20)])
        targets = build_snap_targets(page, 0, {})
        self.assertEqual(targets.snap(41, 81, 2), (40, 80, 40, 80))
        self.assertEqual(targets.snap(53, 93, 2), (54, 92, 64, 100))
        self.assertEqual(targets.snap(48, 85, 2), (47, 86, 52, 90))
        self.assertEqual(targets.snap(63, 71, 2), (64, 72, 64, 80))
        self.assertEqual(targets.snap(29, 101, 2), (30, 100, 40, 100))
        self.assertEqual(targets.snap(52, 90, 1), (52, 90, None, None))
        self.assertEqual(targets.snap(11, 26, 2), (11, 26, None, None))
        # A target set is independent of later geometry mutations.
        page.layers[1].x = 10
        self.assertEqual(targets.snap(41, 81, 2), (40, 80, 40, 80))

    def test_clipping_only_removes_unreachable_guides_without_shifting_anchors(self):
        parent = Layer(kind="container", key="page_1", x=-15, y=80, width=100, height=90)
        page = Page("A", 240, 240, "square", layers=[
            parent, box(50, 10, 10, 10, parent=parent.key),
            box(10, 60, 30, 12, parent=parent.key)])
        targets = build_snap_targets(page, 1, {})
        self.assertEqual(targets.snap(0, 0, 0), (0, 0, None, 80))
        self.assertEqual(targets.snap(10, 60, 0), (10, 60, None, 140))
        self.assertEqual(targets.snap(20, 61, 0), (20, 61, 10, 146))
        self.assertEqual(aligned_position(page, 1, {}, 1, 1), (45, 40))

    def test_ties_are_stable_and_nearer_targets_always_win(self):
        moving = box(12, 17, 10, 10)
        siblings = [box(117, 30, 20, 20), box(21, 100, 20, 20), box(43, 190, 20, 20)]
        for order in (siblings, siblings[::-1]):
            page = Page("A", 240, 240, "square", layers=[moving, *order])
            targets = build_snap_targets(page, 0, {})
            self.assertEqual(targets.snap(116, 115, 3), (115, 115, 120, 120))
            self.assertEqual(targets.snap(117, 115, 3), (117, 115, 117, 120))
            self.assertEqual(targets.snap(42, 115, 3), (43, 115, 43, 120))

    def test_invisible_missing_clipped_and_descendant_boxes_do_not_snap(self):
        page = Page("A", 240, 240, "circle")
        parent = Layer(kind="container", key="page_1", x=51, y=62, width=120, height=95)
        for excluded in (box(64, 64, 12, 12, visible=False), box(64, 64, 12, 12, opacity=0),
                         Layer(Asset("missing.png"), 64, 64), box(64, 64, 12, 12, parent=parent.key),
                         box(64, 245, 12, 12), box(-20, 64, 12, 12), box(8, 8, 10, 10)):
            with self.subTest(excluded=excluded):
                page.layers = [parent, excluded]
                targets = build_snap_targets(page, 0, {})
                self.assertEqual(targets.snap(excluded.x, excluded.y, 0),
                                 (excluded.x, excluded.y, None, None))
        for shape, inside in (("rounded", False), ("circle", False), ("square", True)):
            self.assertEqual(screen_path(replace(page, shape=shape)).contains(QPointF(1, 1)), inside)

    def test_scaled_and_rotated_bounds_use_external_pivots(self):
        asset = Asset("hand.png")
        image = QImage(15, 16, QImage.Format_RGB32)
        images = {asset: image}
        layer = Layer(asset, -2, 50, scale=137)
        page = Page("A", 240, 240, "square", layers=[layer])
        self.assertEqual(aligned_position(page, 0, images, 0, 0), (-3, -3))
        self.assertEqual(build_snap_targets(page, 0, images).snap(-4, -1, 2), (-3, -3, 0, 0))
        for angle in (900, -370, 1812):
            layer.rotation, layer.pivot_x, layer.pivot_y = angle, 27, -11
            x, y = aligned_position(page, 0, images, 1, 2)
            left, top, width, height = drawn_bounds(replace(layer, x=x, y=y), 15, 16)
            self.assertEqual((left + width // 2, top + height), (120, 240))
            targets = build_snap_targets(page, 0, images)
            self.assertEqual(targets.snap(x + 1, y + 1, 2), (x, y, 120, 240))

    def test_multi_selection_union_uses_primary_layer_coordinates(self):
        asset = Asset("small.png")
        images = {asset: QImage(15, 16, QImage.Format_RGB32)}
        moving = box(40, 50, 10, 21)
        # Scaled image bounds [20, 28) × [30, 39), group bounds [20, 50) × [30, 71).
        page = Page("A", 240, 240, "square", layers=[
            moving, Layer(asset, 17, 27, scale=137), box(73, 87, 24, 12)])
        targets = build_snap_targets(page, 0, images, group=[0, 1])
        self.assertEqual(targets.snap(21, 19, 1), (20, 20, 0, 0))
        self.assertEqual(targets.snap(126, 121, 1), (125, 120, 120, 120))
        self.assertEqual(targets.snap(62, 65, 1), (63, 66, 73, 87))
        self.assertEqual(targets.snap(40, 50, 0), (40, 50, None, None))
        other = build_snap_targets(page, 1, images, group=[1, 0])
        self.assertEqual(other.snap(-4, -2, 1), (-3, -3, 0, 0))

    def test_rotating_about_external_pivot_does_not_resize_box_during_drag(self):
        asset = Asset("pointer.png")
        images = {asset: QImage(15, 16, QImage.Format_RGB32)}
        layer = Layer(asset, 209, 19, pivot_x=-36, pivot_y=-20, rotation=450)
        page = Page("A", 240, 240, "circle", layers=[layer])
        self.assertEqual(drawn_bounds(layer, 15, 16), (173, 38, 22, 23))
        x, y = aligned_position(page, 0, images, 1, 1)
        self.assertEqual(drawn_bounds(replace(layer, x=x, y=y), 15, 16), (109, 109, 22, 23))
        for dx, dy in ((1, 1), (-64, 71), (-700, 312), (5000, -28000)):
            moved = replace(layer, x=layer.x + dx, y=layer.y + dy)
            self.assertEqual(drawn_bounds(moved, 15, 16), (173 + dx, 38 + dy, 22, 23))

    def test_out_of_range_positions_never_draw_false_guides(self):
        asset = Asset("huge.png")
        layer = Layer(asset, scale=512, pivot_x=POSITION_LIMIT, pivot_y=-POSITION_LIMIT)
        images = {asset: QImage(10, 10, QImage.Format_RGB32)}
        page = Page("A", 240, 240, "square", layers=[layer])
        self.assertEqual(aligned_position(page, 0, images, 0, 0), (POSITION_LIMIT, -POSITION_LIMIT))
        with self.assertRaisesRegex(ValueError, "坐标超出"):
            aligned_position(page, 0, images, 2, 0)
        targets = build_snap_targets(page, 0, images)
        self.assertEqual(targets.snap(99999, -99999, 2), (POSITION_LIMIT, -POSITION_LIMIT, 0, 0))
        layer.scale = 1024
        targets = build_snap_targets(page, 0, images)
        self.assertEqual(targets.snap(99999, -99999, 2), (POSITION_LIMIT, -POSITION_LIMIT, None, None))
