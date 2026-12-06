/**
 * @file lv_conf.h
 * LVGL configuration for LVGL Studio and the CLI simulator.
 *
 * Most user-facing values live in studio_config.h, which is generated from
 * CMake/Studio settings. This file only maps them to LVGL's configuration
 * macros and keeps the fixed desktop-host options.
 */
#ifndef LV_CONF_H
#define LV_CONF_H

#include "studio_config.h"

/*====================
   COLOR SETTINGS
 *====================*/
#define LV_COLOR_DEPTH STUDIO_COLOR_DEPTH

/*=========================
   MEMORY SETTINGS
 *=========================*/
#define LV_MEM_SIZE (STUDIO_LV_MEM_KB * 1024U)

/*====================
   HAL SETTINGS
 *====================*/
#define LV_DEF_REFR_PERIOD 16
#define LV_USE_OS LV_OS_NONE

/*====================
   LOGGING
 *====================*/
#define LV_USE_LOG STUDIO_LOG_ENABLE
#if LV_USE_LOG
    #define LV_LOG_LEVEL STUDIO_LOG_LEVEL
    #define LV_LOG_PRINTF 1
    #define LV_LOG_USE_TIMESTAMP 0
    #define LV_LOG_USE_FILE_LINE 0
#endif

/*====================
   ASSERTS
 *====================*/
#define LV_USE_ASSERT_NULL 1
#define LV_USE_ASSERT_MALLOC 1
#define LV_USE_ASSERT_STYLE 0
#define LV_USE_ASSERT_MEM_INTEGRITY 0
#define LV_USE_ASSERT_OBJ 0

/*====================
   FONTS
 *====================*/
#define LV_FONT_MONTSERRAT_14 STUDIO_FONT_MONTSERRAT_14
#define LV_FONT_MONTSERRAT_16 STUDIO_FONT_MONTSERRAT_16
#define LV_FONT_MONTSERRAT_20 STUDIO_FONT_MONTSERRAT_20
#define LV_FONT_MONTSERRAT_28 STUDIO_FONT_MONTSERRAT_28
#define LV_FONT_DEFAULT STUDIO_DEFAULT_FONT

/*====================
   WIDGETS / LAYOUT
 *====================*/
#define LV_USE_FLEX 1
#define LV_USE_GRID 1
#define LV_USE_CHART STUDIO_USE_CHART
#define LV_USE_ARC STUDIO_USE_ARC
#define LV_USE_SLIDER STUDIO_USE_SLIDER
#define LV_USE_SWITCH STUDIO_USE_SWITCH
#define LV_USE_TEXTAREA STUDIO_USE_TEXTAREA
#define LV_USE_KEYBOARD STUDIO_USE_KEYBOARD
#define LV_USE_TABLE STUDIO_USE_TABLE
#define LV_USE_DROPDOWN STUDIO_USE_DROPDOWN
#define LV_USE_ROLLER STUDIO_USE_ROLLER
#define LV_USE_TABVIEW STUDIO_USE_TABVIEW
#define LV_USE_CALENDAR STUDIO_USE_CALENDAR
#define LV_USE_CANVAS STUDIO_USE_CANVAS
#define LV_USE_IMAGE STUDIO_USE_IMAGE

/*====================
   THEME
 *====================*/
#define LV_USE_THEME_DEFAULT 1
#define LV_THEME_DEFAULT_DARK 1

/*====================
   DEVICES
 *====================*/
/* The upstream SDL display driver supports 16/24/32-bit buffers only. The
 * headless Studio preview supports 1/8-bit too, so disable the SDL driver for
 * those two modes (the legacy SDL target is not built in that configuration). */
#if STUDIO_COLOR_DEPTH == 1 || STUDIO_COLOR_DEPTH == 8
    #define LV_USE_SDL 0
#else
    #define LV_USE_SDL 1
#endif
#if LV_USE_SDL
    #define LV_SDL_INCLUDE_PATH <SDL2/SDL.h>
    #define LV_SDL_RENDER_MODE LV_DISPLAY_RENDER_MODE_DIRECT
    #define LV_SDL_BUF_COUNT 1
    #define LV_SDL_ACCELERATED 1
    #define LV_SDL_FULLSCREEN 0
    #define LV_SDL_DIRECT_EXIT 1
    #define LV_SDL_MOUSEWHEEL_MODE LV_SDL_MOUSEWHEEL_MODE_ENCODER
#endif

/*====================
   MONITORING
 *====================*/
#define LV_USE_PERF_MONITOR 0
#define LV_USE_MEM_MONITOR 0

/*====================
   EXAMPLES / DEMOS
 *====================*/
#define LV_USE_DEMO_WIDGETS 0
#define LV_USE_DEMO_BENCHMARK 0
#define LV_USE_DEMO_STRESS 0
#define LV_USE_DEMO_MUSIC 0

#endif /* LV_CONF_H */
