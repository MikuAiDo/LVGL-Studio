#include "ui_main_menu.h"
#include "ui_events.h"
#include "ui_timer.h"

static lv_obj_t *s_status = NULL;
static lv_obj_t *s_pulse = NULL;
static lv_obj_t *s_timer_label = NULL;
static lv_obj_t *s_once_label = NULL;
static int s_index = 0;
static uint32_t s_tick_count = 0;

static void repeat_timer_cb(ui_timer_t *timer, void *user_data)
{
    (void)timer;
    (void)user_data;
    s_tick_count++;
    if(s_timer_label != NULL) {
        lv_label_set_text_fmt(s_timer_label, "TIMER %lus", (unsigned long)s_tick_count);
    }
}

static void once_timer_cb(ui_timer_t *timer, void *user_data)
{
    (void)timer;
    (void)user_data;
    if(s_once_label != NULL) {
        lv_label_set_text(s_once_label, "ONESHOT DONE");
    }
}

static void pulse_opa_cb(void *var, int32_t value)
{
    lv_obj_set_style_opa((lv_obj_t *)var, (lv_opa_t)value, 0);
}

void ui_mainmenu_init(lv_obj_t *parent)
{
    if(parent == NULL) {
        return;
    }

    lv_obj_set_style_bg_color(parent, lv_color_black(), 0);
    lv_obj_set_style_bg_opa(parent, LV_OPA_COVER, 0);

    lv_obj_t *title = lv_label_create(parent);
    lv_label_set_text(title, "MAIN MENU");
    lv_obj_set_style_text_color(title, lv_color_white(), 0);
    lv_obj_set_style_text_font(title, &lv_font_montserrat_20, 0);
    lv_obj_align(title, LV_ALIGN_CENTER, 0, -40);

    lv_obj_t *hint = lv_label_create(parent);
    lv_label_set_text(hint, "LEFT  RIGHT  CLICK  2X  LONG");
    lv_obj_set_style_text_color(hint, lv_color_hex(0xB0B0B0), 0);
    lv_obj_set_style_text_font(hint, &lv_font_montserrat_14, 0);
    lv_obj_align(hint, LV_ALIGN_CENTER, 0, -12);

    s_status = lv_label_create(parent);
    lv_label_set_text(s_status, "WAITING FOR KNOB");
    lv_obj_set_style_text_color(s_status, lv_color_hex(0x58D6B0), 0);
    lv_obj_set_style_text_font(s_status, &lv_font_montserrat_20, 0);
    lv_obj_align(s_status, LV_ALIGN_CENTER, 0, 28);

    s_timer_label = lv_label_create(parent);
    lv_label_set_text(s_timer_label, "TIMER 0s");
    lv_obj_set_style_text_color(s_timer_label, lv_color_hex(0x9AA4B2), 0);
    lv_obj_set_style_text_font(s_timer_label, &lv_font_montserrat_14, 0);
    lv_obj_align(s_timer_label, LV_ALIGN_CENTER, 0, 58);

    s_once_label = lv_label_create(parent);
    lv_label_set_text(s_once_label, "ONESHOT WAIT");
    lv_obj_set_style_text_color(s_once_label, lv_color_hex(0x9AA4B2), 0);
    lv_obj_set_style_text_font(s_once_label, &lv_font_montserrat_14, 0);
    lv_obj_align(s_once_label, LV_ALIGN_CENTER, 0, 76);

    /*
     * Software timers replace platform/hardware timers in portable UI code.
     * Add/remove timers at runtime with ui_timer_add()/ui_timer_remove().
     */
    s_tick_count = 0;
    ui_timer_add(1000, true, repeat_timer_cb, NULL);
    ui_timer_add(3000, false, once_timer_cb, NULL);

    /* Small breathing dot keeps the preview visually alive while idle. */
    s_pulse = lv_obj_create(parent);
    lv_obj_remove_flag(s_pulse, LV_OBJ_FLAG_SCROLLABLE);
    lv_obj_set_size(s_pulse, 8, 8);
    lv_obj_set_style_radius(s_pulse, LV_RADIUS_CIRCLE, 0);
    lv_obj_set_style_bg_color(s_pulse, lv_color_hex(0x58D6B0), 0);
    lv_obj_set_style_bg_opa(s_pulse, LV_OPA_COVER, 0);
    lv_obj_set_style_border_width(s_pulse, 0, 0);
    lv_obj_align(s_pulse, LV_ALIGN_BOTTOM_MID, 0, -22);

    lv_anim_t pulse;
    lv_anim_init(&pulse);
    lv_anim_set_var(&pulse, s_pulse);
    lv_anim_set_values(&pulse, 255, 80);
    lv_anim_set_duration(&pulse, 900);
    lv_anim_set_playback_duration(&pulse, 900);
    lv_anim_set_repeat_count(&pulse, LV_ANIM_REPEAT_INFINITE);
    lv_anim_set_exec_cb(&pulse, pulse_opa_cb);
    lv_anim_start(&pulse);

    s_index = 0;
}

void ui_mainmenu_event_manipulation(int event)
{
    if(s_status == NULL) {
        return;
    }

    switch(event) {
        case EVT_ROTATE_LEFT:
            s_index--;
            lv_label_set_text_fmt(s_status, "LEFT  %d", s_index);
            break;
        case EVT_ROTATE_RIGHT:
            s_index++;
            lv_label_set_text_fmt(s_status, "RIGHT  %d", s_index);
            break;
        case EVT_SHORT_PRESS:
            lv_label_set_text(s_status, "CLICK");
            break;
        case EVT_DOUBLE_CLICK:
            lv_label_set_text(s_status, "DOUBLE CLICK");
            break;
        case EVT_LONG_PRESS:
            lv_label_set_text(s_status, "LONG PRESS");
            break;
        default:
            break;
    }
}
