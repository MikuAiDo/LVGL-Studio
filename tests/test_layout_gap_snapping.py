import unittest
from dataclasses import replace

from studio.layout_guides import SnapOptions, build_snap_targets
from studio.layout_project import Layer, Page


def box(x, y, width, height, **kwargs):
    return Layer(kind="text", x=x, y=y, width=width, height=height, **kwargs)


def targets(*layers, vertical=False, shape="square"):
    if vertical:
        layers = [replace(b, x=b.y, y=b.x, width=b.height, height=b.width) for b in layers]
    page = Page("A", 240, 240, shape, layers=list(layers))
    return build_snap_targets(page, 0, {}, options=SnapOptions(parent=False, siblings=False))


class GapSnappingTests(unittest.TestCase):
    def setUp(self):
        self.row = box(0, 0, 20, 10), box(10, 50, 10, 10), box(80, 50, 10, 10)

    def test_insert_in_row_or_column_with_exact_device_distances(self):
        for axis, x, y in ((0, 39, 50), (1, 50, 39)):
            with self.subTest(axis=axis):
                t = targets(*self.row, vertical=axis == 1)
                result = t.resolve(x, y, 4)
                guide = result[axis]
                self.assertIsNone(result[1 - axis])
                self.assertEqual((guide.position, guide.span), (40, (50, 60)))
                self.assertEqual(guide.gaps, ((20, 40), (60, 80)))
                self.assertEqual(t.resolve(x, y, 4, lock_x=axis == 0, lock_y=axis == 1),
                                 (None, None))

    def test_odd_free_space_reports_both_integer_distances(self):
        moving, left, right = self.row
        t = targets(moving, left, replace(right, x=81))
        guide, _ = t.resolve(40, 50, 4)
        self.assertEqual(guide.gaps, ((20, guide.position), (guide.position + 20, 81)))
        self.assertEqual(sorted(b - a for a, b in guide.gaps), [20, 21])
        self.assertIn("20", guide.caption(0))
        self.assertIn("21", guide.caption(0))

    def test_insert_requires_space_on_both_sides(self):
        moving, left, right = self.row
        for x in (39, 40, 41):
            with self.subTest(right=x):
                t = targets(moving, left, replace(right, x=x))
                self.assertIsNone(t.resolve(20, 50, 4)[0])

    def test_repeat_existing_gap_in_either_direction_unless_occupied(self):
        items = self.row[0], box(64, 50, 15, 10), box(99, 50, 11, 10)
        for position, gaps in ((24, ((44, 64), (79, 99))), (130, ((79, 99), (110, 130)))):
            with self.subTest(position=position):
                t = targets(*items)
                guide, _ = t.resolve(position - 1, 50, 4)
                self.assertEqual((guide.position, guide.gaps), (position, gaps))
                blocked = targets(*items, box(position, 50, 20, 10))
                self.assertIsNone(blocked.resolve(position - 1, 50, 4)[0])

    def test_extensions_stay_inside_the_viewport(self):
        for first, position in ((10, -30), (190, 250)):
            with self.subTest(position=position):
                t = targets(self.row[0], box(first, 50, 10, 10), box(first + 30, 50, 10, 10))
                self.assertIsNone(t.resolve(position, 50, 4)[0])

    def test_intervening_control_blocks_gap_only_in_its_visible_row(self):
        blocker = box(40, 50, 20, 10)
        for y in (49, 50, 51):
            with self.subTest(y=y):
                t = targets(*self.row, replace(blocker, y=y))
                self.assertIsNone(t.resolve(39, 50, 4)[0])
        for other in (replace(blocker, visible=False), replace(blocker, opacity=0),
                      replace(blocker, y=80)):
            with self.subTest(visible=other.visible, opacity=other.opacity, y=other.y):
                self.assertEqual(targets(*self.row, other).resolve(39, 50, 4)[0].position, 40)

    def test_one_pixel_of_overlap_does_not_join_unrelated_rows(self):
        for y in (40, 41, 59, 60):
            with self.subTest(y=y):
                self.assertIsNone(targets(*self.row).resolve(39, y, 4)[0])
        moving, left, right = self.row
        t = targets(moving, left, replace(right, y=59))
        self.assertIsNone(t.resolve(39, 50, 4)[0])
        # Genuinely thin controls on the same row still have a meaningful gap.
        lines = targets(*(replace(b, height=1) for b in self.row))
        self.assertEqual(lines.resolve(39, 50, 4)[0].position, 40)

    def test_background_panel_does_not_fill_foreground_gaps(self):
        moving, left, right = self.row
        panel = box(2, 2, 236, 236)
        behind = targets(moving, panel, left, right)
        self.assertEqual(behind.resolve(39, 50, 4)[0].position, 40)
        self.assertIsNone(targets(moving, left, right, panel).resolve(39, 50, 4)[0])

    def test_hold_resists_jitter_but_allows_direct_hits_and_release(self):
        page = Page("A", 240, 240, "square", layers=[self.row[0]])
        t = build_snap_targets(page, 0, {})
        original = t.resolve(3, 50, 4)
        self.assertEqual(t.resolve(5, 50, 4, previous=original, hold=2)[0].position, 0)
        self.assertIsNone(t.resolve(7, 50, 4, previous=original, hold=2)[0])
        page.layers.append(box(5, 50, 20, 10))
        t = build_snap_targets(page, 0, {})
        self.assertEqual(t.resolve(3, 50, 4, previous=original, hold=2)[0].position, 0)
        self.assertEqual(t.resolve(5, 50, 4, previous=original, hold=2)[0].position, 5)
        self.assertIsNone(t.resolve(5, 50, 4, previous=original, hold=2, releasing=True)[0])

    def test_unrelated_line_and_merged_edges_do_not_reduce_required_overlap(self):
        # The remote line has the same X interval as the left control.
        t = targets(*self.row, box(10, 100, 10, 1))
        self.assertIsNone(t.resolve(39, 41, 4)[0])
        # The combined left edge still belongs to tall controls.
        t = targets(*self.row, box(9, 50, 10, 9), box(40, 51, 20, 10))
        self.assertIsNone(t.resolve(39, 50, 4)[0])

    def test_container_position_is_local_but_marks_are_global(self):
        parent = Layer(kind="container", key="page_1", x=27, y=31, width=100, height=80)
        children = [replace(b, parent=parent.key) for b in self.row]
        # A control outside the container overlays the gap but is not a sibling.
        t = targets(*children, parent, box(67, 81, 20, 10))
        guide, _ = t.resolve(39, 50, 4)
        self.assertEqual((guide.position, guide.span), (40, (81, 91)))
        self.assertEqual(guide.gaps, ((47, 67), (87, 107)))

    def test_circle_uses_only_rows_where_both_sides_are_visible(self):
        # The tops of the tall side controls lie outside the circular display.
        layers = self.row[0], box(20, 0, 10, 80), box(210, 0, 10, 80)
        self.assertEqual(targets(*layers).resolve(109, 5, 4)[0].position, 110)
        t = targets(*layers, shape="circle")
        self.assertIsNone(t.resolve(109, 5, 4)[0])
        guide, _ = t.resolve(109, 65, 4)
        self.assertEqual((guide.position, guide.span), (110, (65, 75)))
        self.assertEqual(guide.gaps, ((30, 110), (130, 210)))

    def test_fractional_motion_at_high_zoom_uses_unrounded_distance(self):
        t = targets(*self.row)
        self.assertEqual(t.resolve(39.5, 50, 0.5)[0].position, 40)
        self.assertIsNone(t.resolve(39.375, 50, 0.5)[0])

    def test_two_compatible_gaps_share_the_final_landing_point(self):
        t = targets(box(0, 0, 20, 20), box(10, 40, 10, 20), box(80, 40, 10, 20),
                    box(40, 10, 20, 10), box(40, 80, 20, 10))
        preview = t.resolve(38, 39, 4)
        for guide in preview:
            self.assertEqual((guide.position, guide.span), (40, (40, 60)))
        self.assertEqual(t.resolve(38, 39, 4, previous=preview, hold=2, releasing=True), preview)

    def test_conflicting_gaps_do_not_leave_a_stale_guide_or_jump_on_release(self):
        # Y=31 temporarily creates enough overlap for X=12. Moving to X=12
        # invalidates that Y gap, so X must not keep the temporary row's guide.
        t = targets(box(10, 30, 6, 5), box(0, 30, 5, 6), box(25, 30, 3, 9),
                    box(5, 14, 10, 8), box(10, 45, 2, 5))
        preview = t.resolve(11, 27, 4)
        self.assertIsNone(preview[0])
        self.assertEqual(t.resolve(11, 27, 4, previous=preview, hold=2, releasing=True), preview)
