# LVGL Studio v1.4.0 · 底片贴合与位置核对

[下载 Windows x64 便携包](https://github.com/MikuAiDo/LVGL-Studio/releases/download/v1.4.0/LVGL_Studio_Windows_x64.zip)，解压整个文件夹后运行 `LVGL_Studio.exe`。已有项目可直接打开。

- **按 A 贴合底片**。先在所选图片附近 ±24 像素内匹配，未命中时搜索画布或所属 page 的可见区域。明确匹配后自动移动。
- **按 Shift+A 核对位置**。查看底片位置与局部叠加，切换候选、调节预览透明度或微调 X/Y。确认前不会移动图层，取消后保留原位。
- 改进了半透明图标、文字遮挡、圆屏边缘裁切和超出画布的切片匹配。遇到相似图案或不确定的位置时，会提示核对或保留原位。

贴合只调整所选图片的位置，保留缩放、旋转、支点和 LVGL 定位基准。若切片和底片中图案的大小不同，请先调整缩放。按 Ctrl+Z 可撤销。

[使用说明](https://github.com/MikuAiDo/LVGL-Studio/blob/v1.4.0/packaging/README_PORTABLE.md)
