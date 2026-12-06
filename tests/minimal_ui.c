/**
 * @file minimal_ui.c
 * Self-test entry: proves that an external void(void) UI function can replace
 * the sample without touching simulator code.
 */
#include "lvgl.h"
#include "sim.h"

void minimal_ui_init(void)
{
    lv_obj_t *scr = lv_screen_active();
    lv_obj_set_style_bg_color(scr, lv_color_hex(0x101820), 0);

    lv_obj_t *title = lv_label_create(scr);
    lv_label_set_text(title, "ENTRY OK");
    lv_obj_set_style_text_font(title, &lv_font_montserrat_28, 0);
    lv_obj_set_style_text_color(title, lv_color_hex(0x36D6B0), 0);
    lv_obj_align(title, LV_ALIGN_CENTER, 0, -10);

    const sim_info_t *info = sim_info();
    lv_obj_t *sub = lv_label_create(scr);
    if(info != NULL) {
        lv_label_set_text_fmt(sub, "%s | %d x %d | %d-bit",
                              info->lvgl_version, (int)info->hor_res,
                              (int)info->ver_res, (int)info->color_depth);
    }
    else {
        lv_label_set_text(sub, "simulator API available");
    }
    lv_obj_set_style_text_color(sub, lv_color_hex(0x9AABBB), 0);
    lv_obj_align(sub, LV_ALIGN_CENTER, 0, 26);
}
