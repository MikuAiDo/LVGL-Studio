#ifndef PREVIEW_DISPLAY_H
#define PREVIEW_DISPLAY_H

#include <stdbool.h>
#include <stdint.h>
#include "lvgl.h"

bool preview_display_init(int width, int height, int fps);
void preview_display_deinit(void);
lv_display_t *preview_display_get(void);
int preview_display_width(void);
int preview_display_height(void);
int preview_display_color_depth(void);

bool preview_display_request_screenshot(const char *path);
void preview_display_handle_screenshot(void);

#endif /* PREVIEW_DISPLAY_H */
