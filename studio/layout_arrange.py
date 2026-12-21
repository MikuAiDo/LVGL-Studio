"""Layout commands in device pixels. A selection always uses one parent space."""
from __future__ import annotations

from .layout_bounds import alignment_bounds
from .layout_guides import aligned_position, axis_anchors
from .layout_project import POSITION_LIMIT


def can_group(page, indices):
    return bool(indices) and len({page.layers[i].parent for i in indices}) == 1


def clamp_delta(page, indices, dx, dy):
    """Clamp the translation as a whole so even extreme coordinates keep their spacing."""
    for i in indices:
        layer = page.layers[i]
        dx = max(-POSITION_LIMIT - layer.x, min(POSITION_LIMIT - layer.x, dx))
        dy = max(-POSITION_LIMIT - layer.y, min(POSITION_LIMIT - layer.y, dy))
    return dx, dy


def arrange_positions(page, indices, images, command, *, visible=False, target="selection", gap=8):
    """Compute one complete edit. An integer target pins a specific layer."""
    if not can_group(page, indices):
        raise ValueError("请选择同一画布或同一 page 内的图层。")
    layers = {i: page.layers[i] for i in indices}
    pin = target if isinstance(target, int) else None
    if pin is not None and pin not in layers:
        raise ValueError("请重新选择参考图层。")
    boxes = {}
    for i, layer in layers.items():
        if layer.kind == "image" and layer.asset not in images:
            raise ValueError("请先重新关联缺失的图片。")
        boxes[i] = alignment_bounds(layer, images, visible=visible)
    first = indices[0]
    parent = page.container(layers[first].parent) or page
    shifts = {i: [0, 0] for i in indices}

    def center(axis):
        if pin is not None:
            box = boxes[pin]
            return box[axis] + box[axis + 2] // 2
        if target == "parent":
            return (parent.width, parent.height)[axis] // 2
        low, high = extent(axis)
        return low + (high - low) // 2

    def extent(axis):
        return (min(b[axis] for b in boxes.values()),
                max(b[axis] + b[axis + 2] for b in boxes.values()))

    if command in ("row", "column", "space_x", "space_y"):
        axis = 0 if command in ("row", "space_x") else 1
        size = axis + 2
        order = sorted(indices, key=lambda i: (boxes[i][axis], i))
        count = len(indices) - 1
        total = sum(b[size] for b in boxes.values())
        line_up = command in ("row", "column")
        if line_up:
            if not count or gap < 0:
                raise ValueError("请至少选择两个图层，并输入非负间距。")
            free = count * gap
            cursor = center(axis) - (total + free) // 2
        else:
            if count < 2:
                raise ValueError("等间距排列至少需要三个图层。")
            # Preserve first/last origins, including the case of overlapping boxes.
            last = boxes[order[-1]]
            cursor = boxes[order[0]][axis]
            free = last[axis] + last[size] - cursor - total
            if free < 0:
                raise ValueError("空间不足，请先拉开两端的图层。")
        cross = 1 - axis
        cross_center = center(cross)
        for n, i in enumerate(order):
            box = boxes[i]
            # Round cumulative gaps to avoid drift on odd-sized images.
            shifts[i][axis] = cursor + (n * free + count // 2) // count - box[axis]
            cursor += box[size]
            if line_up:
                shifts[i][cross] = cross_center - box[cross] - box[cross + 2] // 2
        if pin is not None:
            offset = shifts[pin][axis]
            for shift in shifts.values():
                shift[axis] -= offset
    else:
        anchors = {
            "left": (0, None), "hcenter": (1, None), "right": (2, None),
            "top": (None, 0), "vcenter": (None, 1), "bottom": (None, 2),
            "center": (1, 1),
        }[command]
        if len(indices) == 1:
            return {first: aligned_position(page, first, images, *anchors, visible=visible)}
        for axis, anchor in enumerate(anchors):
            if anchor is None:
                continue
            lo, hi = extent(axis)
            if pin is None and (target == "parent" or command == "center"):
                # Translate as a unit when aligning to the canvas or a page.
                edge = (parent.width, parent.height)[axis]
                delta = axis_anchors(0, edge)[anchor] - axis_anchors(lo, hi - lo)[anchor]
                for shift in shifts.values():
                    shift[axis] = delta
            else:
                reference = (axis_anchors(boxes[pin][axis], boxes[pin][axis + 2]) if pin is not None
                             else axis_anchors(lo, hi - lo))
                for i, box in boxes.items():
                    shifts[i][axis] = reference[anchor] - axis_anchors(box[axis], box[axis + 2])[anchor]

    positions = {i: (layer.x + shifts[i][0], layer.y + shifts[i][1]) for i, layer in layers.items()}
    if any(abs(v) > POSITION_LIMIT for pos in positions.values() for v in pos):
        raise ValueError("对齐后坐标超出可用范围。")
    return positions
