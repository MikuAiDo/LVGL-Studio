/**
 * @file sim.c
 * LVGL desktop simulator lifecycle and command-line handling.
 */
#ifndef SDL_MAIN_HANDLED
#define SDL_MAIN_HANDLED
#endif

#include "sim.h"
#include "host.h"
#include "sim_config.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <SDL2/SDL.h>

#include "lvgl.h"
#include "src/drivers/sdl/lv_sdl_window.h"
#include "src/drivers/sdl/lv_sdl_mouse.h"
#include "src/drivers/sdl/lv_sdl_keyboard.h"
#if SIM_ENABLE_MOUSEWHEEL
#include "src/drivers/sdl/lv_sdl_mousewheel.h"
#endif

#ifndef SIM_APP_ENTRY
#define SIM_APP_ENTRY app_ui_init
#endif

#define SIM_STRINGIFY_IMPL(x) #x
#define SIM_STRINGIFY(x) SIM_STRINGIFY_IMPL(x)

void SIM_APP_ENTRY(void);

typedef struct {
    lv_display_t *disp;
    sim_info_t info;
    bool running;
    bool pending_capture;
    bool auto_exit_after_capture;
    char pending_path[512];
    uint32_t start_ms;
    uint32_t auto_capture_at_ms;
} sim_context_t;

static sim_context_t s_ctx;
static char s_version[16];
static sim_loop_hook_t s_loop_hook = NULL;

static void print_usage(const char *exe)
{
    printf(
        "LVGL 9.2 desktop simulator\n"
        "\n"
        "Usage: %s [options]\n"
        "\n"
        "Options:\n"
        "  --screenshot <path>   Capture a BMP after --delay ms, then exit\n"
        "  --delay <ms>          Screenshot delay (default %d)\n"
        "  --zoom <1..4>         Window zoom (default %d)\n"
        "  --help                Show this help\n"
        "  --version             Show LVGL/SDL versions\n"
        "\n"
        "Hotkeys: F12 = timestamped screenshot\n"
        "Entry point: %s\n",
        exe, SIM_SCREENSHOT_DELAY_MS, SIM_ZOOM, SIM_STRINGIFY(SIM_APP_ENTRY));
}

static void print_version(void)
{
    SDL_version sdl;
    SDL_GetVersion(&sdl);
    printf("LVGL %d.%d.%d, SDL %d.%d.%d, display %dx%d, color depth %d\n",
           LVGL_VERSION_MAJOR, LVGL_VERSION_MINOR, LVGL_VERSION_PATCH,
           sdl.major, sdl.minor, sdl.patch,
           SIM_HOR_RES, SIM_VER_RES, LV_COLOR_DEPTH);
}

static const char *take_value(int argc, char **argv, int *index, const char *opt)
{
    if(*index + 1 >= argc) {
        fprintf(stderr, "[sim] %s requires a value\n", opt);
        return NULL;
    }
    (*index)++;
    return argv[*index];
}

static bool parse_positive_int(const char *text, int min, int max, int *out)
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

const sim_info_t *sim_info(void)
{
    return &s_ctx.info;
}

bool sim_screenshot(const char *path)
{
    if(path == NULL || path[0] == '\0' || s_ctx.pending_capture) {
        return false;
    }

    if(strlen(path) >= sizeof(s_ctx.pending_path)) {
        return false;
    }

    snprintf(s_ctx.pending_path, sizeof(s_ctx.pending_path), "%s", path);
    s_ctx.pending_capture = true;
    return true;
}

void sim_set_loop_hook(sim_loop_hook_t hook)
{
    s_loop_hook = hook;
}

void sim_request_exit(void)
{
    s_ctx.running = false;
}

uint32_t sim_uptime_ms(void)
{
    if(s_ctx.start_ms == 0 && s_ctx.disp == NULL) {
        return 0;
    }
    return SDL_GetTicks() - s_ctx.start_ms;
}

int sim_run(int argc, char **argv)
{
    const char *screenshot_path = NULL;
    int screenshot_delay = SIM_SCREENSHOT_DELAY_MS;
    int zoom = SIM_ZOOM;

    for(int i = 1; i < argc; i++) {
        const char *arg = argv[i];

        if(strcmp(arg, "--help") == 0 || strcmp(arg, "-h") == 0) {
            print_usage(argv[0]);
            return 0;
        }
        if(strcmp(arg, "--version") == 0) {
            print_version();
            return 0;
        }
        if(strcmp(arg, "--screenshot") == 0) {
            screenshot_path = take_value(argc, argv, &i, arg);
            if(screenshot_path == NULL) {
                return 2;
            }
            continue;
        }
        if(strcmp(arg, "--delay") == 0) {
            const char *value = take_value(argc, argv, &i, arg);
            if(value == NULL || !parse_positive_int(value, 0, 60000, &screenshot_delay)) {
                fprintf(stderr, "[sim] --delay expects an integer from 0 to 60000\n");
                return 2;
            }
            continue;
        }
        if(strcmp(arg, "--zoom") == 0) {
            const char *value = take_value(argc, argv, &i, arg);
            if(value == NULL || !parse_positive_int(value, 1, 4, &zoom)) {
                fprintf(stderr, "[sim] --zoom expects an integer from 1 to 4\n");
                return 2;
            }
            continue;
        }

        fprintf(stderr, "[sim] unknown option: %s (use --help)\n", arg);
        return 2;
    }

    memset(&s_ctx, 0, sizeof(s_ctx));
    s_loop_hook = NULL;
    s_ctx.running = true;
    s_ctx.info.hor_res = SIM_HOR_RES;
    s_ctx.info.ver_res = SIM_VER_RES;
    s_ctx.info.color_depth = LV_COLOR_DEPTH;
    s_ctx.info.zoom = zoom;
    s_ctx.info.title = SIM_TITLE;

    snprintf(s_version, sizeof(s_version), "%d.%d.%d",
             LVGL_VERSION_MAJOR, LVGL_VERSION_MINOR, LVGL_VERSION_PATCH);
    s_ctx.info.lvgl_version = s_version;

    printf("========================================\n");
    printf(" LVGL desktop simulator\n");
    printf(" LVGL %s | %dx%d | %d-bit colour | zoom %d\n",
           s_version, SIM_HOR_RES, SIM_VER_RES, LV_COLOR_DEPTH, zoom);
    printf(" Entry: %s\n", SIM_STRINGIFY(SIM_APP_ENTRY));
    printf(" F12: screenshot\n");
    printf("========================================\n");

    lv_init();

    s_ctx.disp = lv_sdl_window_create(SIM_HOR_RES, SIM_VER_RES);
    if(s_ctx.disp == NULL) {
        fprintf(stderr, "[sim] failed to create the SDL display\n");
        lv_deinit();
        return 1;
    }

    lv_sdl_window_set_title(s_ctx.disp, SIM_TITLE);
    lv_sdl_window_set_resizeable(s_ctx.disp, false);
    if(zoom != 1) {
        lv_sdl_window_set_zoom(s_ctx.disp, (uint8_t)zoom);
    }

    lv_sdl_mouse_create();
    lv_sdl_keyboard_create();
#if SIM_ENABLE_MOUSEWHEEL && defined(LV_SDL_MOUSEWHEEL_MODE) && \
    LV_SDL_MOUSEWHEEL_MODE == LV_SDL_MOUSEWHEEL_MODE_ENCODER
    lv_sdl_mousewheel_create();
#endif

    if(!host_init(s_ctx.disp)) {
        fprintf(stderr, "[sim] host initialization failed\n");
        lv_deinit();
        return 1;
    }

    s_ctx.start_ms = SDL_GetTicks();
    if(screenshot_path != NULL) {
        s_ctx.auto_capture_at_ms = s_ctx.start_ms + (uint32_t)screenshot_delay;
        printf("[sim] screenshot scheduled in %d ms: %s\n",
               screenshot_delay, screenshot_path);
    }

    SIM_APP_ENTRY();

    while(s_ctx.running) {
        uint32_t now = SDL_GetTicks();

        if(!s_ctx.pending_capture && screenshot_path != NULL &&
           (int32_t)(now - s_ctx.auto_capture_at_ms) >= 0) {
            if(!sim_screenshot(screenshot_path)) {
                fprintf(stderr, "[sim] could not queue screenshot: %s\n", screenshot_path);
                s_ctx.running = false;
                break;
            }
            s_ctx.auto_exit_after_capture = true;
        }

        uint32_t wait = lv_timer_handler();
        if(wait > 10) {
            wait = 10;
        }
        SDL_Delay(wait > 0 ? wait : 1);

        if(s_loop_hook != NULL) {
            s_loop_hook();
        }
        host_poll_hotkeys();

        if(s_ctx.pending_capture) {
            char err[256];
            if(host_capture_bmp(s_ctx.disp, s_ctx.pending_path, err, sizeof(err))) {
                printf("[sim] screenshot saved: %s\n", s_ctx.pending_path);
            }
            else {
                fprintf(stderr, "[sim] screenshot failed: %s\n", err);
                s_ctx.pending_capture = false;
                if(s_ctx.auto_exit_after_capture) {
                    host_shutdown();
                    lv_deinit();
                    return 1;
                }
            }
            s_ctx.pending_capture = false;
            s_ctx.pending_path[0] = '\0';

            if(s_ctx.auto_exit_after_capture) {
                s_ctx.running = false;
            }
        }
    }

    host_shutdown();
    lv_deinit();
    printf("[sim] exited\n");
    return 0;
}
