/**
 * @file host.c
 * SDL-specific host helpers: screenshot, hotkeys, timestamped names.
 *
 * BMP writing is implemented locally instead of using SDL_SaveBMP() because
 * SDL's file API does not reliably handle non-ASCII Windows paths. Opening the
 * file with _wfopen() lets the simulator save screenshots anywhere, including
 * project directories with Chinese characters.
 */
#ifndef SDL_MAIN_HANDLED
#define SDL_MAIN_HANDLED
#endif

#include "host.h"
#include "sim.h"
#include "bmp_writer.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <SDL2/SDL.h>

#if defined(_WIN32)
#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#include <windows.h>
#endif

static void host_timestamped_path_impl(char *out, size_t out_len)
{
    if(out == NULL || out_len == 0) {
        return;
    }

    time_t now = time(NULL);
    struct tm tm_now;
#if defined(_WIN32)
    localtime_s(&tm_now, &now);
#else
    struct tm *tmp = localtime(&now);
    tm_now = tmp ? *tmp : (struct tm){0};
#endif

    char stamp[32];
    strftime(stamp, sizeof(stamp), "%Y%m%d_%H%M%S", &tm_now);
    snprintf(out, out_len, "screenshot_%s.bmp", stamp);
}

bool host_init(lv_display_t *disp)
{
    if(disp == NULL) {
        return false;
    }

    if(lv_sdl_window_get_renderer(disp) == NULL) {
        fprintf(stderr, "[sim] SDL renderer was not created\n");
        return false;
    }

    return true;
}

void host_shutdown(void)
{

}

void host_poll_hotkeys(void)
{
#if defined(_WIN32)
    /* Some keyboard hooks and input-method shims swallow function keys before
     * SDL sees them. Polling the async key state is a robust Windows fallback
     * and also makes injected keys from automation tools work. Only react when
     * the simulator is the foreground process. */
    static bool f12_down = false;

    DWORD foreground_pid = 0;
    GetWindowThreadProcessId(GetForegroundWindow(), &foreground_pid);
    if(foreground_pid != GetCurrentProcessId()) {
        f12_down = false;
        return;
    }

    bool now_down = (GetAsyncKeyState(VK_F12) & 0x8000) != 0;
    if(now_down && !f12_down) {
        char path[256];
        host_timestamped_path_impl(path, sizeof(path));
        if(sim_screenshot(path)) {
            printf("[sim] screenshot requested: %s\n", path);
        }
    }
    f12_down = now_down;
#endif
}

void host_timestamped_path(char *out, size_t out_len)
{
    host_timestamped_path_impl(out, out_len);
}

bool host_capture_bmp(lv_display_t *disp, const char *path, char *err, size_t err_len)
{
    if(err != NULL && err_len > 0) {
        err[0] = '\0';
    }

    if(disp == NULL || path == NULL || path[0] == '\0') {
        if(err != NULL && err_len > 0) {
            snprintf(err, err_len, "invalid display or path");
        }
        return false;
    }

    /* Make sure all pending LVGL drawing has reached the SDL renderer. */
    lv_refr_now(disp);

    SDL_Renderer *renderer = (SDL_Renderer *)lv_sdl_window_get_renderer(disp);
    if(renderer == NULL) {
        if(err != NULL && err_len > 0) {
            snprintf(err, err_len, "SDL renderer is not available");
        }
        return false;
    }

    int out_w = 0;
    int out_h = 0;
    if(SDL_GetRendererOutputSize(renderer, &out_w, &out_h) != 0 || out_w <= 0 || out_h <= 0) {
        if(err != NULL && err_len > 0) {
            snprintf(err, err_len, "cannot query renderer size: %s", SDL_GetError());
        }
        return false;
    }

    size_t pitch = (size_t)out_w * 4U;
    size_t bytes = pitch * (size_t)out_h;
    uint8_t *pixels = (uint8_t *)malloc(bytes);
    if(pixels == NULL) {
        if(err != NULL && err_len > 0) {
            snprintf(err, err_len, "cannot allocate %zu bytes for screenshot", bytes);
        }
        return false;
    }

    bool ok = false;
    if(SDL_RenderReadPixels(renderer, NULL, SDL_PIXELFORMAT_ARGB8888,
                            pixels, (int)pitch) != 0) {
        if(err != NULL && err_len > 0) {
            snprintf(err, err_len, "SDL_RenderReadPixels failed: %s", SDL_GetError());
        }
    }
    else {
        ok = sim_bmp_write_argb8888(path, pixels, out_w, out_h, (int)pitch, err, err_len);
    }

    free(pixels);
    return ok;
}

