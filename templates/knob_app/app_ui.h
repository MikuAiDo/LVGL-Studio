#ifndef APP_UI_H
#define APP_UI_H

#include "lvgl.h"
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef enum {
    UI_MAIN_MENU = 0
} AppLayer;

extern AppLayer s_current_layer;

void app_ui_init(void);
void app_ui_post_knob_event(int event);
void app_ui_task(void);
void event_manipulation_task(void);
void go_to_layer(AppLayer layer);
void ui_layer_del(void);

#ifdef __cplusplus
}
#endif

#endif /* APP_UI_H */
