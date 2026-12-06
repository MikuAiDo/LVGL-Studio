"""Geometry and LVGL code for a normal, value-driven arc with no knob."""
from dataclasses import dataclass
import re

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QPainterPath, QPainterPathStroker, QTransform


@dataclass(frozen=True)
class ArcStyle:
    start: int = 135
    end: int = 45
    minimum: int = 0
    maximum: int = 100
    value: int = 50
    track_width: int = 12
    indicator_width: int = 12
    track_color: str = "#333333"
    indicator_color: str = "#50d7b0"
    rounded: bool = True

    def __post_init__(self):
        for value, low, high in ((self.start, 0, 359), (self.end, 0, 360),
                                 (self.minimum, -32767, 32767), (self.maximum, -32767, 32767),
                                 (self.value, self.minimum, self.maximum),
                                 (self.track_width, 1, 4096), (self.indicator_width, 1, 4096)):
            if type(value) is not int or not low <= value <= high:
                raise ValueError("圆弧参数超出范围")
        if self.minimum >= self.maximum:
            raise ValueError("圆弧最大值必须大于最小值")
        if type(self.rounded) is not bool or any(not re.fullmatch(r"#[0-9a-fA-F]{6}", color)
                                                 for color in (self.track_color, self.indicator_color)):
            raise ValueError("圆弧颜色或端点样式无效")

    def sweeps(self):
        sweep = self.end - self.start
        if sweep < 0:
            sweep += 360
        return sweep, (self.value - self.minimum) * sweep // (self.maximum - self.minimum)


def arc_paths(rect, style):
    # lv_arc.c anchors the circle at the top left even for a non-square object.
    radius = int(min(rect.width(), rect.height())) // 2
    center = rect.topLeft() + QPointF(radius, radius)
    paths = []
    for sweep, width in zip(style.sweeps(), (style.track_width, style.indicator_width)):
        width = min(radius, width)
        path = QPainterPath()
        if sweep and width:
            r = radius - width / 2
            box = QRectF(center.x() - r, center.y() - r, 2 * r, 2 * r)
            if sweep == 360:
                path.addEllipse(box)
            else:
                path.arcMoveTo(box, -style.start)
                path.arcTo(box, -style.start, -sweep)
            stroke = QPainterPathStroker()
            stroke.setWidth(width)
            stroke.setCapStyle(Qt.RoundCap if style.rounded else Qt.FlatCap)
            path = stroke.createStroke(path)
        paths.append(path)
    return center, paths


def paint_arc(painter, rect, style, texture):
    center, (track, indicator) = arc_paths(rect, style)
    painter.fillPath(track, QColor(style.track_color))
    if texture is None:
        painter.fillPath(indicator, QColor(style.indicator_color))
    else:
        # LVGL 9.2.2 SW offsets both axes by half the texture width.
        offset = texture.width() // 2
        origin = center - QPointF(offset, offset)
        brush = QBrush(texture)
        brush.setTransform(QTransform.fromTranslate(origin.x(), origin.y()))
        painter.save()
        painter.setClipRect(QRectF(origin.x(), origin.y(), texture.width(), texture.height()),
                            Qt.IntersectClip)
        painter.fillPath(indicator, brush)
        painter.restore()


def arc_code(obj, parent, style, texture):
    lines = [f"lv_obj_t *{obj} = lv_arc_create({parent});",
             f"lv_obj_remove_style_all({obj});",
             f"lv_arc_set_bg_angles({obj}, {style.start}, {style.end});",
             f"lv_arc_set_range({obj}, {style.minimum}, {style.maximum});",
             f"lv_arc_set_value({obj}, {style.value});"]
    rounded = "true" if style.rounded else "false"
    for part, width, color in (("LV_PART_MAIN", style.track_width, style.track_color),
                               ("LV_PART_INDICATOR", style.indicator_width, style.indicator_color)):
        lines.extend([f"lv_obj_set_style_arc_width({obj}, {width}, {part});",
                      f"lv_obj_set_style_arc_color({obj}, lv_color_hex(0x{color[1:]}), {part});",
                      f"lv_obj_set_style_arc_rounded({obj}, {rounded}, {part});"])
    if texture:
        lines.extend([f"LV_IMAGE_DECLARE({texture.symbol});",
                      f"lv_obj_set_style_arc_image_src({obj}, &{texture.symbol}, LV_PART_INDICATOR);"])
    return lines
