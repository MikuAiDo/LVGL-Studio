# LVGL Studio 布局对齐

按设备像素对齐美工底片、放置控件，直接复制坐标和 LVGL 9 定位语句。

## 下载

[下载最新版 Windows x64 便携包](https://github.com/MikuAiDo/LVGL-Studio/releases/latest/download/LVGL_Studio_Windows_x64.zip) · [查看版本说明](https://github.com/MikuAiDo/LVGL-Studio/releases/latest)

## 启动

Windows 便携版解压整个文件夹，运行 `LVGL_Studio.exe`。源码版安装依赖后运行以下命令，也可以双击 `run_studio.bat`。

```powershell
python -m pip install -r requirements.txt
python -m studio.app --workspace "D:\我的工程"
```

## 项目管理

用左上角「项目」菜单管理不同产品的布局。每个项目对应一个文件夹，项目内可用「新建页面…」添加多个共享素材库的页面。旧版项目可以直接打开。

| 操作 | 快捷键 | 用途 |
| --- | --- | --- |
| 新建项目 | Ctrl+N | 保存当前编辑，创建独立文件夹和空白首页，可指定设备尺寸和屏形 |
| 打开项目 | Ctrl+O | 选择包含 `.lvgl-studio` 的项目文件夹，也可打开已有 LVGL 工程目录 |
| 保存项目 | Ctrl+S | 立即保存当前项目的所有页面。日常编辑也会自动保存 |
| 项目另存为 | Ctrl+Shift+S | 把当前布局和素材库复制到新文件夹，切换到副本继续编辑 |

要保留成品再做新版，请先「项目另存为」，再修改副本。可以从「项目 → 最近项目」回到原项目。点击顶部的当前项目名可打开所在文件夹。备份或搬移时请复制整个项目文件夹，包含 `.lvgl-studio/layout/` 和项目使用的 C 素材。

## 从设计切片开始

有整套设计稿时，点「项目 → 从切片文件夹新建…」（Ctrl+Shift+N）。选择含「底片」和「切片」子目录的产品文件夹，也可以先选上一级再选择产品。勾选底片后，每张底片创建一个页面，原尺寸切片进入共用素材库。默认使用 240×240 圆屏，文件保存在独立项目中。

按 **Ctrl+P** 打开页面总览，可按缩略图、页名、原始文件名或是否已放置控件找页面。切换到目标页后，从素材库拖入需要的图片。

圆形底片若只多出一行或一列像素，程序会识别透明外缘，优先裁掉透明度更高的一侧，保留内部像素。其余不同尺寸的底片继续等比居中适配。

## 按底片排版

1. 点「导入底片…」选择外部 PNG/JPG，或点「从素材库选底片…」。在左侧素材上点右键也可「设为当前页底片」。底片自动等比缩放并居中适配页面，空余区域透明。
2. 从素材库或资源管理器拖入图片，或添加 page 容器、文本、圆弧和折线图。在右侧修改控件属性，按住空格查看底片。方向键每次移动 1 像素，Shift 加方向键每次移动 10 像素。
3. 选中控件，复制坐标或 LVGL 语句。复制容器会包含子控件。
4. 点击「移除底片」清除当前页面的底片副本。原图、素材库、图层和其他页面的底片均保留。

「页面操作」支持修改画布、复制和删除页面。新建文本默认使用 LVGL 自动宽高和中心定位基准。

素材库的「字体」分页支持批量导入 LVGL 点阵字体 `.c`。选中字体可看实际字形和像素行高，双击可应用到选中的文本，或创建一个文本控件。导入副本保存在工程的 `.lvgl-studio/layout/fonts/`，所有页面共用。

### 快速对齐

把图片拖到目标附近，按 **A** 尝试贴合底片。在画布中按住 **D** 看差异，相同像素为黑色。用方向键逐像素微调，松开 D 恢复原来的叠加设置。按住空格只看底片，按住 **P** 只看布局。

| 操作 | 用法 |
| --- | --- |
| 拖动对齐 | 从素材库拖入或移动现有控件时，粉线表示边缘或中心对齐，绿色标尺显示等间距。S 切换，Shift 锁定移动方向，Alt 暂停吸附 |
| 吸附设置 | 点「吸附」旁的箭头，分别设置父级、同级图层、间距和吸附距离。选「按图案」时忽略透明边，保留原图和 LVGL 坐标定义 |
| 固定参照 | Ctrl 点击多选同级图层，再单击画布中的某一层。对齐和排列时黄色参考层不动，再点一次解除 |
| 多选排列 | 指定间距后点「排成一行」或「排成一列」。选中三个以上控件也能均分现有空隙，或在「对齐参照」选择整组移动到父级边缘或中心 |
| 输入偏移 | 在右侧修改「对齐偏移」X/Y，直接使用 LVGL 相对当前定位基准的数值 |
| G 辅助线 | 显示画布中心线，放大至 4× 及以上还会显示像素网格 |
| M 测距 | 拖出两点，查看横纵差和距离。Ctrl+C 复制测量结果 |
| I 取色 | 从底片点击复制 RGB，按住 Shift 点击复制 #RRGGBB |

「贴合底片」仅处理选中的一张图片。先在附近 ±24 px 搜索，再扩大到画布或所属 page 的可见范围。明确的匹配会自动贴合，多个相似位置或局部差异较大时会打开核对窗口。按 **Shift+A** 可主动核对，选择位置、调节叠加透明度或微调 X/Y，确认后才移动。保留现有缩放、旋转、支点和定位基准。**Esc** 可取消，**Ctrl+Z** 可撤销贴合或成组排列。

吸附的间距判断与落点复核参考了 [Excalidraw](https://github.com/excalidraw/excalidraw/blob/master/packages/excalidraw/snapping.ts) 和 [tldraw](https://github.com/tldraw/tldraw/blob/main/packages/editor/src/lib/editor/managers/SnapManager/BoundsSnaps.ts)。对齐参照参考了 [Inkscape](https://inkscape-manuals.readthedocs.io/en/latest/align-and-distribute.html)。底片贴合借鉴了 [OpenCV 的掩膜模板匹配](https://docs.opencv.org/4.x/df/dfb/group__imgproc__object.html)和 [Ceres 的鲁棒损失函数](https://ceres-solver.readthedocs.io/latest/nnls_modeling.html#lossfunction)，使用现有 Qt 和 Pillow 实现。

更多控件操作见 [便携版使用说明](packaging/README_PORTABLE.md)。

## 测试与打包

```powershell
python -m unittest discover -s tests
python -m PyInstaller packaging/lvgl_studio.spec
```
