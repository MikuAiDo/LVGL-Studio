#ifndef UI_MAIN_MENU_H
#define UI_MAIN_MENU_H

#include "lvgl.h"
#include "app_ui.h"

#ifdef __cplusplus
extern "C" {
#endif

void ui_mainmenu_init(lv_obj_t *parent);
void ui_mainmenu_event_manipulation(int event);

#ifdef __cplusplus
}
#endif

#endif /* UI_MAIN_MENU_H */
