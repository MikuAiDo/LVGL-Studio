# Knob starter project

This is the standard 240×240 non-touch rotary-knob template used by
**LVGL Studio → New Project**.

Files:

- `ui_main_menu.c` — the only UI page. It keeps `ui_mainmenu_init()` and
  `ui_mainmenu_event_manipulation()`.
- `app_ui.c` — entry, event queue, `app_ui_task()`, `go_to_layer()`.
- `ui_events.h` — `EVT_*` / `KNOB_EVENT_*` macros shared with the simulator.
- `ui_timer.c/h` — software timer pool replacing platform/hardware timers.
- `assets/images`, `assets/fonts` — drop converter-generated `.c` files here.

## Timers

Use `ui_timer_add()` / `ui_timer_remove()` instead of hardware timers:

```c
ui_timer_add(1000, true, my_periodic_cb, NULL);   /* repeat */
ui_timer_add(3000, false, my_once_cb, NULL);      /* one-shot */
```

Call `app_ui_task()` from the UI main loop (the simulator already calls it via
`sim_set_loop_hook`). It drains knob events and runs `ui_timer_tick()` using
`lv_tick_get()` as the millisecond time base.

The simulated knob buttons in Studio send these events:

| Studio button | Event |
|---|---|
| 左转 | `EVT_ROTATE_LEFT` |
| 右转 | `EVT_ROTATE_RIGHT` |
| 单击 | `EVT_SHORT_PRESS` |
| 双击 | `EVT_DOUBLE_CLICK` |
| 长按 | `EVT_LONG_PRESS` |

The screen is intentionally black. Add your page content in
`ui_mainmenu_init()` and map the switch cases in
`ui_mainmenu_event_manipulation()`.

On a real device, replace the simulator loop-hook with an RTOS task that calls
`event_manipulation_task()` and back the queue with your platform queue. The
page and event functions do not depend on the simulator.
