"""Device-pixel alignment of displayed bounds, independent of canvas zoom."""
from __future__ import annotations

from bisect import bisect_left, bisect_right
from dataclasses import dataclass

from PySide6.QtCore import QRectF
from PySide6.QtGui import QPainterPath

from .layout_bounds import alignment_bounds
from .layout_project import POSITION_LIMIT, Page


def screen_path(page: Page) -> QPainterPath:
    """The visible part of the device. Anchors still use the full rectangle."""
    path = QPainterPath()
    rect = QRectF(0, 0, page.width, page.height)
    if page.shape == "circle":
        side = max(page.width, page.height)
        circle = QRectF(0, 0, side, side)
        circle.moveCenter(rect.center())
        path.addEllipse(circle)
        if not rect.contains(circle):
            device_rect = QPainterPath()
            device_rect.addRect(rect)
            path = path.intersected(device_rect)
    elif page.shape == "rounded":
        path.addRoundedRect(rect, 12, 12)
    else:
        path.addRect(rect)
    return path


def axis_anchors(start: int, length: int) -> tuple[int, int, int]:
    # The end is exclusive so two adjacent boxes have no gap or overlap.
    return start, start + length // 2, start + length


def _limit(value: int) -> int:
    return max(-POSITION_LIMIT, min(POSITION_LIMIT, value))


def aligned_position(page: Page, index: int, images, horizontal: int | None = None,
                     vertical: int | None = None, *, visible=False) -> tuple[int, int]:
    """Align the transformed box to the parent, without changing its LVGL anchor."""
    layer = page.layers[index]
    parent = page.container(layer.parent) or page
    left, top, width, height = alignment_bounds(layer, images, visible=visible)
    x, y = layer.x, layer.y
    if horizontal is not None:
        x += axis_anchors(0, parent.width)[horizontal] - axis_anchors(left, width)[horizontal]
    if vertical is not None:
        y += axis_anchors(0, parent.height)[vertical] - axis_anchors(top, height)[vertical]
    if max(abs(x), abs(y)) > POSITION_LIMIT:
        raise ValueError("对齐后坐标超出可用范围。")
    return x, y


@dataclass(frozen=True)
class Guide:
    """A local LVGL position and the guide geometry in global device pixels."""
    position: int
    line: int | None
    span: tuple[int, int]
    kind: str
    gaps: tuple[tuple[int, int], ...] = ()

    def caption(self, axis):
        if self.gaps:
            lengths = [b - a for a, b in self.gaps]
            label = str(lengths[0]) if lengths[0] == lengths[1] else f"{lengths[0]} / {lengths[1]}"
            return ("水平" if not axis else "垂直") + f"间距 {label} px"
        if self.kind == "center":
            return "水平居中" if not axis else "垂直居中"
        if self.kind == "touch":
            return "水平紧贴" if not axis else "垂直紧贴"
        return (("左对齐", "右对齐"), ("顶部对齐", "底部对齐"))[axis][self.kind == "end"]


def _backdrops(siblings):
    """A panel beneath a row of controls should not fill all their gaps."""
    if len(siblings) < 3:
        return set()
    minimum = min(w * h for (_, _, w, h), _ in siblings)
    budget = 25000
    backdrops = set()
    for i, ((x, y, w, h), _) in enumerate(siblings):
        if w * h <= 2 * minimum:
            continue
        enclosed = 0
        for j in range(i + 1, len(siblings)):
            if not budget:
                return backdrops
            budget -= 1
            (a, b, u, v), _ = siblings[j]
            if x <= a and y <= b and a + u <= x + w and b + v <= y + h:
                enclosed += 1
                if enclosed == 2:
                    backdrops.add(i)
                    break
    return backdrops


def _gap_candidates(intervals, width, lo, hi):
    """Find empty runs in each row (or column), excluding intervening objects.

    Project to bands with a constant set of overlapping siblings. Merge identical
    proposals in adjacent bands. This avoids building every possible pair of
    layers and mistaking a gap across an intervening control for free space.
    """
    events = {}
    for a, b, start, end in intervals:
        if b <= lo or a >= hi or a <= lo and b >= hi:
            continue
        stripe = (a, b, end - start)
        events.setdefault(start, []).append((1, stripe))
        events.setdefault(end, []).append((-1, stripe))
    edges = sorted(events)
    active, runs = {}, {}
    # Avoid quadratic work on thousands of staggered, overlapping stripes.
    # Leave the ordinary edge and centre indexes available in that case.
    work = 0
    for start, end in zip(edges, edges[1:]):
        for change, stripe in events[start]:
            count = active.get(stripe, 0) + change
            if count:
                active[stripe] = count
            else:
                active.pop(stripe, None)
        if len(active) < 2:
            continue
        work += len(active)
        if work > 25000:
            return
        occupied = []
        for a, b, thickness in sorted(active):
            if occupied and a < occupied[-1][1]:
                left, right, old = occupied[-1]
                occupied[-1] = left, max(b, right), max(old, thickness)
            else:
                occupied.append((a, b, thickness))

        def offer(pos, first, second):
            key = pos, first, second, breadth
            bands = runs.setdefault(key, [])
            if bands and bands[-1][1] == start:
                bands[-1] = bands[-1][0], end
            else:
                bands.append((start, end))

        for i, ((a, b, h1), (c, d, h2)) in enumerate(zip(occupied, occupied[1:])):
            gap = c - b
            if gap <= 0 or a < lo or d > hi:
                continue
            breadth = min(h1, h2)
            if gap >= width + 2:
                pos = b + (gap - width + 1) // 2
                offer(pos, (b, pos), (pos + width, c))
            before = occupied[i - 1][1] if i else lo
            after = occupied[i + 2][0] if i + 2 < len(occupied) else hi
            if a - gap - width >= before:
                offer(a - gap - width, (a - gap, a), (b, c))
            if d + gap + width <= after:
                offer(d + gap, (b, c), (d, d + gap))
    for (pos, first, second, breadth), bands in runs.items():
        for band in bands:
            yield pos, band, (first, second), breadth


class _Axis:
    """Build once on mouse-down. Only nearby target coordinates are visited later."""
    def __init__(self, axis, box, origin, size, viewport, siblings, deltas, options, backdrops):
        self.offset = box[axis]
        self.length = box[axis + 2]
        low, high = -POSITION_LIMIT - min(deltas), POSITION_LIMIT - max(deltas)
        lo, hi = viewport[axis]
        start, end = viewport[1 - axis]
        moving = axis_anchors(self.offset, self.length)
        self.lines, self.gaps = {}, {}
        kinds = ("start", "center", "end")

        def add(position, line, span, kind, priority):
            if low <= position <= high and lo <= line <= hi:
                rank = priority, line
                old = self.lines.get(position)
                if not old or rank < old[0]:
                    self.lines[position] = rank, span, kind
                elif rank == old[0]:
                    old_span = old[1]
                    self.lines[position] = rank, (min(old_span[0], span[0]), max(old_span[1], span[1])), kind

        if options.parent:
            for i, line in enumerate(axis_anchors(origin[axis], size[axis])):
                add(line - moving[i], line, (start, end), kinds[i], 0)
        intervals = []
        for index, (rect, clipped) in enumerate(siblings):
            a, length = rect[axis], rect[axis + 2]
            cross = clipped[1 - axis]
            band = cross, cross + clipped[3 - axis]
            if options.siblings:
                fixed = axis_anchors(a, length)
                for i, line in enumerate(fixed):
                    add(line - moving[i], line, band, kinds[i], 1)
                add(fixed[2] - moving[0], fixed[2], band, "touch", 2)
                add(fixed[0] - moving[2], fixed[0], band, "touch", 2)
            if options.spacing and index not in backdrops:
                intervals.append((a, a + length, *band))
        if len(intervals) >= 2:
            for left, span, gaps, breadth in _gap_candidates(intervals, self.length, lo, hi):
                pos = left - self.offset
                required = (min(breadth, box[3 - axis]) + 1) // 2
                if low <= pos <= high and span[1] - span[0] >= required:
                    self.gaps.setdefault(pos, []).append((span, gaps, required))
        self.sorted = sorted(self.lines.keys() | self.gaps.keys())

    def nearest(self, value, cross, threshold, previous=None, hold=0):
        radius = threshold + (hold if previous else 0)
        first = bisect_left(self.sorted, value - radius)
        last = bisect_right(self.sorted, value + radius)
        winner = best = None
        for pos in self.sorted[first:last]:
            distance = abs(pos - value)
            retained = previous is not None and pos == previous.position
            if distance > threshold and not retained:
                continue
            # Equal-gap guides require a common stripe through all three boxes.
            overlap = 0
            gaps = ()
            for band, pair, required in self.gaps.get(pos, ()):
                start = max(cross[0], band[0])
                end = min(cross[1], band[1])
                if end - start >= required and end - start > overlap:
                    overlap, span, gaps = end - start, (start, end), pair
            line = None
            priority, kind = 1, "gap"
            if pos in self.lines:
                (priority, line), extent, kind = self.lines[pos]
                if not gaps:
                    span = min(extent[0], cross[0]), max(extent[1], cross[1])
            elif not gaps:
                continue
            # A small dead band prevents chatter between two nearby stops.
            # Hitting another position exactly must always override retention.
            score = max(0, distance - hold / 2) if retained else distance
            rank = score, not (retained and score > 0), distance, priority, -overlap, pos
            if best is None or rank < best:
                best = rank
                winner = Guide(pos, line, span, kind, gaps)
        return winner


@dataclass(frozen=True)
class SnapOptions:
    parent: bool = True
    siblings: bool = True
    spacing: bool = True
    visible: bool = False
    distance: int = 4


@dataclass(frozen=True)
class SnapTargets:
    axes: tuple = ()

    def resolve(self, x, y, tolerance, *, lock_x=False, lock_y=False, previous=(None, None),
                hold=0, releasing=False, landing=None):
        """Choose the closest X and Y, then verify gaps at the actual landing point."""
        if not self.axes:
            return None, None
        raw = _limit(x), _limit(y)
        landing = landing or (round(raw[0]), round(raw[1]))
        locks = lock_x, lock_y

        def choose(i, other):
            if locks[i]:
                return None
            cross = self.axes[1 - i]
            start = cross.offset + other
            found = self.axes[i].nearest(raw[i], (start, start + cross.length),
                                         tolerance, previous[i], hold)
            if releasing and found and (not previous[i] or previous[i].position != found.position):
                return None
            return found

        result = list(previous) if releasing else [None, None]
        # A gap can disappear when the other axis changes row. Re-evaluate
        # at the actual device pixel, including any unsnapped axis. If two
        # competing gaps oscillate, keep just one independently valid stop.
        for _ in range(3):
            changed = False
            for i in (0, 1):
                other = result[1 - i]
                guide = choose(i, other.position if other else landing[1 - i])
                changed |= guide != result[i]
                result[i] = guide
            if not changed:
                return tuple(result)
        if result[0] != choose(0, result[1].position if result[1] else landing[1]):
            return None, choose(1, landing[0])
        return tuple(result)

    def snap(self, x: int, y: int, tolerance: float, *, lock_x=False, lock_y=False):
        a, b = self.resolve(x, y, tolerance, lock_x=lock_x, lock_y=lock_y)
        return (a.position if a else _limit(x), b.position if b else _limit(y),
                a.line if a else None, b.line if b else None)


def build_snap_targets(page: Page, index: int, images, *, group=(), options=SnapOptions()) -> SnapTargets:
    """Capture visible siblings once per gesture, in global device coordinates."""
    moving = page.layers[index]
    parent = page.container(moving.parent)
    area = parent or page
    ox, oy = (parent.x, parent.y) if parent else (0, 0)
    viewport = QRectF(ox, oy, area.width, area.height).intersected(
        QRectF(0, 0, page.width, page.height))
    path = screen_path(page)

    def visible(layer):
        if not layer.visible or not layer.opacity:
            return False
        if layer.asset is None:
            return layer.kind != "image"
        image = images.get(layer.asset)
        return image is not None and not image.isNull()

    if (not visible(moving) or (parent and not visible(parent))
            or viewport.isEmpty() or not path.intersects(viewport)):
        return SnapTargets()
    selected = {index, *group}
    box = QRectF()
    deltas = [], []
    siblings = []
    for i in page.siblings(moving.parent):
        layer = page.layers[i]
        if i in selected:
            deltas[0].append(layer.x - moving.x)
            deltas[1].append(layer.y - moving.y)
        if not visible(layer):
            continue
        x, y, w, h = alignment_bounds(layer, images, visible=options.visible)
        if w <= 0 or h <= 0:
            continue
        if i in selected:
            box = box.united(QRectF(ox + x, oy + y, w, h))
            continue
        clipped = QRectF(ox + x, oy + y, w, h).intersected(viewport)
        if clipped.isEmpty() or not path.intersects(clipped):
            continue
        if page.shape in ("circle", "rounded") and not path.contains(clipped):
            shape = QPainterPath()
            shape.addRect(clipped)
            clipped = path.intersected(shape).boundingRect()
            if clipped.isEmpty():
                continue
        siblings.append(((ox + x, oy + y, w, h), clipped.toAlignedRect().getRect()))

    if box.isEmpty():
        return SnapTargets()
    left, top, width, height = box.toAlignedRect().getRect()
    offset = left - moving.x, top - moving.y, width, height
    limits = ((int(viewport.left()), int(viewport.right())), (int(viewport.top()), int(viewport.bottom())))
    backdrops = _backdrops(siblings) if options.spacing else set()
    return SnapTargets(tuple(_Axis(axis, offset, (ox, oy), (area.width, area.height),
                                   limits, siblings, deltas[axis], options, backdrops) for axis in (0, 1)))
