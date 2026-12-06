#ifndef SIM_HOST_H
#define SIM_HOST_H

#include <stdbool.h>
#include <stddef.h>
#include "lvgl.h"

bool host_init(lv_display_t *disp);
void host_shutdown(void);
void host_poll_hotkeys(void);

bool host_capture_bmp(lv_display_t *disp, const char *path, char *err, size_t err_len);

/* Builds screenshot_YYYYMMDD_HHMMSS.bmp in out. */
void host_timestamped_path(char *out, size_t out_len);

#endif /* SIM_HOST_H */
