/**
 * @file preview_main.c
 * Entry point of the headless LVGL Studio preview process.
 */
#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#include <windows.h>
#include <timeapi.h>

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "lvgl.h"
#include "sim.h"
#include "sim_api.h"
#include "preview_display.h"
#include "preview_input.h"

#ifndef SIM_APP_ENTRY
#define SIM_APP_ENTRY app_ui_init
#endif

#define PREVIEW_STRINGIFY_IMPL(x) #x
#define PREVIEW_STRINGIFY(x) PREVIEW_STRINGIFY_IMPL(x)

void SIM_APP_ENTRY(void);

static uint32_t preview_tick_cb(void)
{
    return (uint32_t)GetTickCount();
}

static bool parse_int(const char *text, int min, int max, int *out)
{
    if(text == NULL || text[0] == '\0') {
        return false;
    }
    char *end = NULL;
    long value = strtol(text, &end, 10);
    if(end == text || *end != '\0' || value < min || value > max) {
        return false;
    }
    *out = (int)value;
    return true;
}

int main(int argc, char **argv)
{
    int width = 800;
    int height = 480;
    int fps = 20;
    bool self_test = false;

    for(int i = 1; i < argc; i++) {
        if(strcmp(argv[i], "--width") == 0 && i + 1 < argc) {
            if(!parse_int(argv[++i], 64, 4096, &width)) {
                fprintf(stderr, "[preview] invalid --width\n");
                return 2;
            }
        }
        else if(strcmp(argv[i], "--height") == 0 && i + 1 < argc) {
            if(!parse_int(argv[++i], 64, 4096, &height)) {
                fprintf(stderr, "[preview] invalid --height\n");
                return 2;
            }
        }
        else if(strcmp(argv[i], "--fps") == 0 && i + 1 < argc) {
            if(!parse_int(argv[++i], 1, 60, &fps)) {
                fprintf(stderr, "[preview] invalid --fps\n");
                return 2;
            }
        }
        else if(strcmp(argv[i], "--self-test") == 0) {
            self_test = true;
        }
        else if(strcmp(argv[i], "--help") == 0 || strcmp(argv[i], "-h") == 0) {
            printf("lvgl_preview --width N --height N --fps N [--self-test]\n");
            return 0;
        }
        else if(strcmp(argv[i], "--version") == 0) {
            printf("LVGL %d.%d.%d\n", LVGL_VERSION_MAJOR, LVGL_VERSION_MINOR,
                   LVGL_VERSION_PATCH);
            return 0;
        }
        else {
            fprintf(stderr, "[preview] unknown option: %s\n", argv[i]);
            return 2;
        }
    }

    lv_init();
    lv_tick_set_cb(preview_tick_cb);

    if(!preview_display_init(width, height, fps)) {
        lv_deinit();
        return 1;
    }

    timeBeginPeriod(1);
    preview_input_init();
    sim_api_configure(width, height);
    sim_api_set_start_ms((uint32_t)GetTickCount());

    fprintf(stderr, "[preview] entry %s\n", PREVIEW_STRINGIFY(SIM_APP_ENTRY));
    SIM_APP_ENTRY();
    lv_refr_now(preview_display_get());

    const uint32_t interval = (uint32_t)(1000 / fps);
    uint32_t last = (uint32_t)GetTickCount();
    int rendered = 0;

    while(!sim_api_exit_requested() && !preview_input_eof()) {
        lv_timer_handler();
        sim_api_call_loop_hook();
        preview_display_handle_screenshot();

        if(self_test && ++rendered >= 20) {
            break;
        }

        uint32_t now = (uint32_t)GetTickCount();
        uint32_t elapsed = now - last;
        if(elapsed < interval) {
            Sleep(interval - elapsed);
            last = (uint32_t)GetTickCount();
        }
        else {
            last = now;
        }
    }

    preview_input_deinit();
    preview_display_deinit();
    lv_deinit();
    timeEndPeriod(1);
    fprintf(stderr, "[preview] exited\n");
    return 0;
}
