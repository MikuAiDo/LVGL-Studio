# 把你设备端的 LVGL UI 放进这里

LVGL Studio 只负责运行环境：`lv_init()`、headless 显示、鼠标/软键盘、tick、主循环、
帧传输和构建。界面代码由 `user_app/` 提供，默认入口是：

```c
void app_ui_init(void);
```

## 最快接入方式

1. 启动 Studio：双击 `run_studio.bat`，或执行 `python -m studio.app`。
2. 在 Studio 中点击 **Open Folder** 打开你的工程，或把 UI 层 `.c/.h` 复制到本目录。
3. 在 **Settings → Build → 用户源码目录** 指向 UI 目录；入口函数默认 `app_ui_init`，
   不同则在该页修改。
4. 点击 **Build & Preview**。Studio 只编译 `lvgl_preview` 目标，不再要求你改
   `lv_conf.h`/`sim_config.h`。
5. 示例 UI 默认开启；如果你自己的入口也叫 `app_ui_init`，在 Settings → Build
   关闭“编译内置示例 UI”，避免重复符号。

也可以直接用命令行启动 Studio 并指定外部 UI 目录：

```powershell
python -m studio.app --workspace D:\my_project
```

旧 SDL 命令行模拟器仍可用，但它不是 Studio 的主界面：

```powershell
.\build.ps1 -NoSample -Entry my_ui_init -Run
```

## 不要复制这些文件

| 文件/模块 | 原因 |
|---|---|
| `main.c` | Studio 有预览引擎的 `main()` 和主循环 |
| `lv_port_disp.c` / `lv_port_indev.c` | Studio 提供 headless 显示和输入 |
| `lv_port_tick.c`、`lv_tick_inc()` 调用 | 预览引擎设置 tick 回调 |
| `lv_init()` / `lv_timer_handler()` 调用 | 预览引擎负责初始化和主循环 |
| FreeRTOS 任务创建、启动文件、HAL 初始化 | 不属于 UI 层，且 PC 上没有对应硬件 |

如果你的 UI 文件里混有上述调用，用 `#ifdef SIMULATOR` 或直接移除；
推荐把硬件访问收敛到 `ui_hw_*` 应用层。

## 图片和字体：assets 目录

图片/字体转换器生成的 `.c` 建议放到 **工作区根目录** 的：

```text
assets/images/
assets/fonts/
```

CMake 会自动递归编译并生成 `asset_registry.h`；代码里可直接使用
`lv_image_set_src(obj, &my_image)`、`lv_obj_set_style_text_font(label, &my_font, 0)`，
不需要手动声明。

## 旋钮项目

新项目使用 `templates/knob_app`：非触摸旋钮、240×240 黑底、事件队列、
`event_manipulation_task`、`go_to_layer`，并提供
`EVT_ROTATE_LEFT` / `EVT_ROTATE_RIGHT` / `EVT_SHORT_PRESS` /
`EVT_DOUBLE_CLICK` / `EVT_LONG_PRESS`。Studio 预览下方的 KNOB 面板可模拟这五个动作。

## 软件定时器

模板 `templates/knob_app/ui_timer.c/h` 用 `lv_tick_get()` 提供可增减的软件定时器：

```c
ui_timer_add(1000, true, on_second, NULL);   /* 周期 */
ui_timer_add(3000, false, on_timeout, NULL); /* 单次 */
ui_timer_remove(timer);
```

模拟器由 `app_ui_task()`（通过 `sim_set_loop_hook`）驱动；设备端在 UI 主循环
中调用 `app_ui_task()` 即可。它同时处理旋钮事件和 `ui_timer_tick()`。

## 可选：额外源码/头文件/宏

在本目录创建 `user.cmake`（可从 `user.cmake.example` 复制）。Studio 的目标名是
`lvgl_preview`，旧 SDL 目标是 `lvgl_sim`：

```cmake
target_sources(lvgl_preview PRIVATE
    "${CMAKE_CURRENT_LIST_DIR}/extra/widgets.c"
)
target_include_directories(lvgl_preview PRIVATE
    "${CMAKE_CURRENT_LIST_DIR}/extra/include"
)
target_compile_definitions(lvgl_preview PRIVATE
    MY_BOARD_REV=2
)
```

Studio 的 Settings → Build 也可以填写额外 defines/includes，不必写 user.cmake。

## 字体和图片

- 设备端的 LVGL 字体 `.c`、图片 `.c` 直接复制进来，CMake 会递归编译。
- 如果依赖 `lv_conf.h` 中的自定义字体声明，在 Settings → Advanced 指定自定义
  `lv_conf.h` 目录；此时 Studio 的 LVGL 字体/色深设置不会覆盖该文件。
- 只让某个 label 使用自定义字体时，可以在 UI 代码里直接 `LV_FONT_DECLARE(...)`。
- 字体许可由你自行确认；不要复制不允许在 PC 上使用的商业字体。

## 硬件桩函数

`src/sim/port_stubs.c` 默认提供两个强符号：

```c
uint32_t HAL_GetTick(void);   /* GetTickCount() */
void HAL_Delay(uint32_t ms);  /* Sleep() */
```

如果设备工程也会链接自己的 `HAL_GetTick`/`HAL_Delay`，在 Settings → Build 关闭
“HAL stubs”，避免重复定义。

GPIO、串口、I2C、RTOS 队列等需要你在本目录添加 `stubs.c` 自行实现，
或者用 `#ifdef SIMULATOR` 走模拟数据分支。Studio 是 UI 预览工具：
它不会模拟 MCU 外设和中断时序。

## 示例界面

`sample/app_ui.c` 是可替换示例，用来验证标签、面板、开关、滑杆、圆弧、曲线、
文本输入、软键盘和截图 API。它使用 LVGL 内置 Montserrat 字体，不依赖中文字体。
替换成你的界面后，在 Settings → Build 关闭示例 UI。
