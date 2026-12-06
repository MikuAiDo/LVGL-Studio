/**
 * @file sim.h
 * Public API of the LVGL desktop simulator host.
 *
 * Portable UI code can call these functions from LVGL callbacks. The host
 * always performs the actual work on the main thread during its next loop.
 */
#ifndef SIM_H
#define SIM_H

#include <stdbool.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef struct {
    int32_t hor_res;
    int32_t ver_res;
    int32_t color_depth;
    int32_t zoom;
    const char *lvgl_version;
    const char *title;
} sim_info_t;

typedef void (*sim_loop_hook_t)(void);
typedef void (*sim_knob_event_handler_t)(int event);

const sim_info_t *sim_info(void);

/**
 * Register a callback for simulated rotary-knob events. The callback is invoked
 * from the preview input thread, so it should only post to a queue, not call
 * LVGL directly. Pass NULL to clear.
 */
void sim_set_knob_event_handler(sim_knob_event_handler_t handler);

/** Post a knob event to the registered handler (used by the preview input bus). */
void sim_knob_event_post(int event);

/**
 * Register an optional callback invoked once per simulator main-loop iteration.
 * Call it from app_ui_init() if your portable UI needs host-side periodic work.
 * Passing NULL removes the hook.
 */
void sim_set_loop_hook(sim_loop_hook_t hook);

/**
 * Request a BMP screenshot. The file is written by the host loop on the next
 * frame; it is safe to call from an LVGL event/timer callback.
 * @return false if the path is empty/too long or another capture is pending.
 */
bool sim_screenshot(const char *path);

/** Ask the simulator to close and run its cleanup path. */
void sim_request_exit(void);

/** Milliseconds since the simulator window was created. */
uint32_t sim_uptime_ms(void);

/** Internal entry point used by main.c. */
int sim_run(int argc, char **argv);

#ifdef __cplusplus
}
#endif

#endif /* SIM_H */
