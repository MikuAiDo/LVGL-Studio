"""Line chart layout and LVGL code."""
from dataclasses import dataclass
import re

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen


@dataclass(frozen=True)
class ChartStyle:
    minimum: int = 0
    maximum: int = 15
    values: tuple = (0, 3, 8, 12, 10, 7, 4)
    color: str = "#0058f8"
    line_width: int = 1

    def __post_init__(self):
        if (type(self.minimum) is not int or type(self.maximum) is not int
                or not -32767 <= self.minimum < self.maximum <= 32767
                or not isinstance(self.values, (tuple, list)) or not 2 <= len(self.values) <= 128
                or any(type(v) is not int or not self.minimum <= v <= self.maximum for v in self.values)
                or not isinstance(self.color, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", self.color)
                or type(self.line_width) is not int or not 1 <= self.line_width <= 64):
            raise ValueError("图表参数无效")
        object.__setattr__(self, "values", tuple(self.values))


def paint_chart(painter, rect, style):
    painter.save()
    painter.setClipRect(rect, Qt.IntersectClip)
    painter.setRenderHint(QPainter.Antialiasing, False)
    pen = QPen(QColor(style.color), style.line_width, Qt.SolidLine, Qt.FlatCap, Qt.MiterJoin)
    painter.setPen(pen)
    path = QPainterPath()
    for index, value in enumerate(style.values):
        x = int(rect.width()) * index // (len(style.values) - 1)
        y = int(rect.height()) - (value - style.minimum) * int(rect.height()) // (style.maximum - style.minimum)
        point = rect.topLeft() + QPointF(x, y)
        if index:
            path.lineTo(point)
        else:
            path.moveTo(point)
    painter.drawPath(path)
    painter.restore()


def chart_code(obj, parent, style):
    values = ", ".join(map(str, style.values))
    return [
        f"lv_obj_t *{obj} = lv_chart_create({parent});",
        f"lv_obj_remove_style_all({obj});",
        f"lv_obj_remove_flag({obj}, LV_OBJ_FLAG_SCROLLABLE);",
        f"lv_chart_set_type({obj}, LV_CHART_TYPE_LINE);",
        f"lv_chart_set_point_count({obj}, {len(style.values)});",
        f"lv_chart_set_range({obj}, LV_CHART_AXIS_PRIMARY_Y, {style.minimum}, {style.maximum});",
        f"lv_chart_set_div_line_count({obj}, 0, 0);",
        f"lv_obj_set_style_line_width({obj}, {style.line_width}, LV_PART_ITEMS);",
        f"lv_obj_set_style_line_opa({obj}, LV_OPA_COVER, LV_PART_ITEMS);",
        f"lv_chart_series_t *{obj}_series = lv_chart_add_series({obj}, lv_color_hex(0x{style.color[1:]}), LV_CHART_AXIS_PRIMARY_Y);",
        f"const int32_t {obj}_values[] = {{{values}}};",
        f"for (uint32_t i = 0; i < {len(style.values)}; i++) {{",
        f"    lv_chart_set_value_by_id({obj}, {obj}_series, i, {obj}_values[i]);",
        "}",
    ]
