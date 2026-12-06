/**
 * @file sim_api.c
 * Preview-side implementation of the public sim.h API used by UI code.
 */
#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#include <windows.h>

#include "sim.h"
#include "sim_api.h"
#include "preview_display.h"

#include <stdio.h>
#include <string.h>

#include "lvgl.h"

static sim_info_t s_info;
static char s_version[16];
static uint32_t s_start_ms = 0;
static bool s_exit_requested = false;
static sim_loop_hook_t s_loop_hook = NULL;

void sim_api_configure(int width, int height)
{
    snprintf(s_version, sizeof(s_version), "%d.%d.%d",
             LVGL_VERSION_MAJOR, LVGL_VERSION_MINOR, LVGL_VERSION_PATCH);

    memset(&s_info, 0, sizeof(s_info));
    s_info.hor_res = width;
    s_info.ver_res = height;
    s_info.color_depth = LV_COLOR_DEPTH;
    s_info.zoom = 1;
    s_info.lvgl_version = s_version;
    s_info.title = "LVGL Studio Preview";
}

void sim_api_set_start_ms(uint32_t start_ms)
{
    s_start_ms = start_ms;
}

bool sim_api_exit_requested(void)
{
    return s_exit_requested;
}

void sim_api_call_loop_hook(void)
{
    if(s_loop_hook != NULL) {
        s_loop_hook();
    }
}

const sim_info_t *sim_info(void)
{
    return &s_info;
}

bool sim_screenshot(const char *path)
{
    if(path == NULL || path[0] == '\0') {
        return false;
    }
    return preview_display_request_screenshot(path);
}

void sim_set_loop_hook(sim_loop_hook_t hook)
{
    s_loop_hook = hook;
}

void sim_request_exit(void)
{
    s_exit_requested = true;
}

uint32_t sim_uptime_ms(void)
{
    return (uint32_t)GetTickCount() - s_start_ms;
}
