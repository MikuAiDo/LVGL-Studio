# LVGL Studio 布局对齐

按设备像素对齐美工底片、放置控件，直接复制坐标和 LVGL 9 定位语句。

## 下载

在 [Releases](https://github.com/MikuAiDo/LVGL-Studio/releases/latest) 下载最新版 Windows 便携包，解压后运行程序。

## 启动

Windows 便携版解压整个文件夹，运行 `LVGL_Studio.exe`。源码版安装依赖后运行以下命令，也可以双击 `run_studio.bat`。

```powershell
python -m pip install -r requirements.txt
python -m studio.app --workspace "D:\我的工程"
```

点击「打开工程…」选择已有工程或空文件夹。「新建页面…」可指定画布宽高和屏形。已有工程直接读取原来的页面、图层、字体和底片。页面和手动导入的图片保存在工程的 `.lvgl-studio/layout/`。

## 按底片排版

1. 点「导入底片…」选择外部 PNG/JPG，或点「从素材库选底片…」。在左侧素材上点右键也可「设为当前页底片」。底片自动等比缩放并居中适配页面，空余区域透明。
2. 从素材库或资源管理器拖入图片，或添加 page 容器、文本、圆弧和折线图。在右侧修改控件属性，按住空格查看底片。方向键每次移动 1 像素，Shift 加方向键每次移动 10 像素。
3. 选中控件，复制坐标或 LVGL 语句。复制容器会包含子控件。
4. 点击「移除底片」清除当前页面的底片副本。原图、素材库、图层和其他页面的底片均保留。

「页面操作」支持修改画布、复制和删除页面。新建文本默认使用 LVGL 自动宽高和中心定位基准。

素材库的「字体」分页支持批量导入 LVGL 点阵字体 `.c`。选中字体可看实际字形和像素行高，双击可应用到选中的文本，或创建一个文本控件。导入副本保存在工程的 `.lvgl-studio/layout/fonts/`，所有页面共用。

更多控件操作见 [便携版使用说明](packaging/README_PORTABLE.md)。

## 测试与打包

```powershell
python -m unittest discover -s tests
python -m PyInstaller packaging/lvgl_studio.spec
```
