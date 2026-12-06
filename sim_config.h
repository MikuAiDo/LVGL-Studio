/**
 * @file sim_config.h
 * Configuration for the standalone SDL simulator (lvgl_sim).
 *
 * LVGL Studio uses the headless lvgl_preview target, where width/height/FPS are
 * supplied at runtime and LVGL settings come from studio_config.h. These
 * SDL-only values are kept so the CLI simulator still works independently.
 */
#ifndef SIM_CONFIG_H
#define SIM_CONFIG_H

/* Display resolution in pixels for the SDL simulator window. */
#ifndef SIM_HOR_RES
#define SIM_HOR_RES 800
#endif

#ifndef SIM_VER_RES
#define SIM_VER_RES 480
#endif

/* Window zoom: 1 = one window pixel per display pixel. */
#ifndef SIM_ZOOM
#define SIM_ZOOM 1
#endif

/* Window title. */
#ifndef SIM_TITLE
#define SIM_TITLE "LVGL 9.2 Simulator"
#endif

/* Optional mouse-wheel -> encoder emulation. */
#ifndef SIM_ENABLE_MOUSEWHEEL
#define SIM_ENABLE_MOUSEWHEEL 0
#endif

/* Delay before --screenshot captures the frame, in milliseconds. */
#ifndef SIM_SCREENSHOT_DELAY_MS
#define SIM_SCREENSHOT_DELAY_MS 2000
#endif

#endif /* SIM_CONFIG_H */
