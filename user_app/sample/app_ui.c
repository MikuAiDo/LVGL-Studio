/**
 * @file app_ui.c
 * Sample UI for the LVGL desktop simulator.
 *
 * Replace the contents of user_app/ with your portable embedded UI, or point
 * -UserDir at your UI source tree and build with -NoSample. This sample is
 * intentionally simple: it
 * exercises labels, panels, switches, sliders, an arc, a chart, a textarea and
 * the LVGL keyboard, plus the simulator screenshot/exit API.
 */
#include "lvgl.h"
#include "sim.h"

#include <stdio.h>
#include <string.h>

#ifndef SIM_APP_ENTRY
#define SIM_APP_ENTRY app_ui_init
#endif

#define SAMPLE_STR_IMPL(x) #x
#define SAMPLE_STR(x) SAMPLE_STR_IMPL(x)

#define C_BG       0x0B1118
#define C_BG2      0x101A23
#define C_PANEL    0x121B24
#define C_PANEL2   0x17232E
#define C_BORDER   0x23313D
#define C_TEXT     0xE8F0F7
#define C_MUTED    0x7F91A3
#define C_ACCENT   0x36D6B0
#define C_ACCENT2  0x5AA9FF
#define C_AMBER    0xFFB454
#define C_DARKTEXT 0x06211B

static lv_obj_t *s_uptime;
static lv_obj_t *s_display_label;
static lv_obj_t *s_colour_label;
static lv_obj_t *s_hint;
static lv_obj_t *s_led_status;
static lv_obj_t *s_brightness;
static lv_obj_t *s_arc;
static lv_obj_t *s_arc_label;
static lv_obj_t *s_switch;
static lv_obj_t *s_slider;
static lv_obj_t *s_temp_label;
static lv_obj_t *s_chart;
static lv_chart_series_t *s_series;
static lv_obj_t *s_ta;
static lv_obj_t *s_kb;
static lv_obj_t *s_status_dot;

static uint32_t s_tick;
static const int16_t s_wave[24] = {
    250, 252, 255, 258, 260, 261, 260, 258, 255, 252, 249, 246,
    244, 243, 244, 246, 249, 252, 255, 258, 260, 261, 260, 258
};

static void panel_style(lv_obj_t *obj)
{
    lv_obj_remove_style_all(obj);
    lv_obj_set_style_bg_color(obj, lv_color_hex(C_PANEL), 0);
    lv_obj_set_style_bg_opa(obj, LV_OPA_COVER, 0);
    lv_obj_set_style_radius(obj, 14, 0);
    lv_obj_set_style_border_width(obj, 1, 0);
    lv_obj_set_style_border_color(obj, lv_color_hex(C_BORDER), 0);
    lv_obj_set_style_pad_all(obj, 12, 0);
    lv_obj_set_style_shadow_width(obj, 14, 0);
    lv_obj_set_style_shadow_color(obj, lv_color_hex(0x000000), 0);
    lv_obj_set_style_shadow_opa(obj, LV_OPA_30, 0);
    lv_obj_set_style_shadow_offset_y(obj, 5, 0);
    lv_obj_remove_flag(obj, LV_OBJ_FLAG_SCROLLABLE);
}

static lv_obj_t *plain_obj(lv_obj_t *parent)
{
    lv_obj_t *obj = lv_obj_create(parent);
    lv_obj_remove_style_all(obj);
    lv_obj_remove_flag(obj, LV_OBJ_FLAG_SCROLLABLE);
    /* remove_style_all() also removes the size style; make flex containers
     * content-sized by default. Callers that need a fixed size override it. */
    lv_obj_set_size(obj, LV_SIZE_CONTENT, LV_SIZE_CONTENT);
    return obj;
}

static lv_obj_t *label(lv_obj_t *parent, const char *text, const lv_font_t *font,
                       lv_color_t color)
{
    lv_obj_t *l = lv_label_create(parent);
    lv_label_set_text(l, text);
    lv_obj_set_style_text_font(l, font, 0);
    lv_obj_set_style_text_color(l, color, 0);
    return l;
}

static lv_obj_t *section_title(lv_obj_t *parent, const char *text)
{
    lv_obj_t *l = label(parent, text, &lv_font_montserrat_14, lv_color_hex(C_MUTED));
    lv_obj_set_style_text_letter_space(l, 1, 0);
    return l;
}

static lv_obj_t *make_button(lv_obj_t *parent, const char *text, bool primary, int32_t width)
{
    lv_obj_t *btn = lv_button_create(parent);
    lv_obj_remove_style_all(btn);
    lv_obj_set_size(btn, width, 32);
    lv_obj_set_style_radius(btn, 8, 0);
    lv_obj_set_style_bg_opa(btn, LV_OPA_COVER, 0);
    lv_obj_set_style_bg_color(btn, lv_color_hex(primary ? C_ACCENT : C_PANEL2), 0);
    lv_obj_set_style_border_width(btn, primary ? 0 : 1, 0);
    lv_obj_set_style_border_color(btn, lv_color_hex(C_BORDER), 0);
    lv_obj_set_style_shadow_width(btn, 0, 0);
    lv_obj_set_style_bg_color(btn, lv_color_hex(primary ? 0x2ABF9D : 0x1C2B38),
                              LV_STATE_PRESSED);
    lv_obj_t *l = label(btn, text, &lv_font_montserrat_14,
                        lv_color_hex(primary ? C_DARKTEXT : C_TEXT));
    lv_obj_center(l);
    return btn;
}

static lv_obj_t *info_row(lv_obj_t *parent, const char *key, const char *value)
{
    lv_obj_t *row = plain_obj(parent);
    lv_obj_set_size(row, LV_PCT(100), 18);
    lv_obj_set_flex_flow(row, LV_FLEX_FLOW_ROW);
    lv_obj_set_flex_align(row, LV_FLEX_ALIGN_SPACE_BETWEEN, LV_FLEX_ALIGN_CENTER,
                          LV_FLEX_ALIGN_CENTER);

    label(row, key, &lv_font_montserrat_14, lv_color_hex(C_MUTED));
    lv_obj_t *v = label(row, value, &lv_font_montserrat_14, lv_color_hex(C_TEXT));
    lv_obj_set_style_text_align(v, LV_TEXT_ALIGN_RIGHT, 0);
    return v;
}

static void update_led_status(void)
{
    bool on = lv_obj_has_state(s_switch, LV_STATE_CHECKED);
    lv_label_set_text(s_led_status, on ? "LED is ON" : "LED is OFF");
    lv_obj_set_style_text_color(s_led_status,
                                lv_color_hex(on ? C_ACCENT : C_MUTED), 0);
}

static void switch_event_cb(lv_event_t *e)
{
    (void)e;
    update_led_status();
}

static void slider_event_cb(lv_event_t *e)
{
    (void)e;
    int value = lv_slider_get_value(s_slider);
    lv_label_set_text_fmt(s_brightness, "%d%%", value);
    lv_arc_set_value(s_arc, value);
    lv_label_set_text_fmt(s_arc_label, "%d%%", value);
}

static void status_pulse_cb(void *var, int32_t value)
{
    lv_obj_set_style_opa((lv_obj_t *)var, (lv_opa_t)value, 0);
}

static void sample_tick_cb(lv_timer_t *timer)
{
    (void)timer;

    s_tick++;
    int16_t value = s_wave[s_tick % 24];
    lv_chart_set_next_value(s_chart, s_series, value);
    lv_label_set_text_fmt(s_temp_label, "%d.%d °C", value / 10, value % 10);

    uint32_t seconds = sim_uptime_ms() / 1000U;
    lv_label_set_text_fmt(s_uptime, "%02u:%02u:%02u",
                          (unsigned)(seconds / 3600U),
                          (unsigned)((seconds / 60U) % 60U),
                          (unsigned)(seconds % 60U));
}

static void screenshot_event_cb(lv_event_t *e)
{
    (void)e;
    if(sim_screenshot("sample_screenshot.bmp")) {
        lv_label_set_text(s_hint, "Screenshot queued: sample_screenshot.bmp");
        lv_obj_set_style_text_color(s_hint, lv_color_hex(C_ACCENT), 0);
    }
    else {
        lv_label_set_text(s_hint, "Screenshot already pending or path too long");
        lv_obj_set_style_text_color(s_hint, lv_color_hex(C_AMBER), 0);
    }
}

static void exit_event_cb(lv_event_t *e)
{
    (void)e;
    sim_request_exit();
}

static void textarea_event_cb(lv_event_t *e)
{
    lv_event_code_t code = lv_event_get_code(e);

    if(code == LV_EVENT_FOCUSED) {
        lv_keyboard_set_textarea(s_kb, s_ta);
        lv_obj_remove_flag(s_kb, LV_OBJ_FLAG_HIDDEN);
        lv_obj_move_foreground(s_kb);
    }
    else if(code == LV_EVENT_DEFOCUSED) {
        lv_obj_add_flag(s_kb, LV_OBJ_FLAG_HIDDEN);
    }
}

static void keyboard_event_cb(lv_event_t *e)
{
    lv_event_code_t code = lv_event_get_code(e);

    if(code == LV_EVENT_READY || code == LV_EVENT_CANCEL) {
        lv_obj_add_flag(s_kb, LV_OBJ_FLAG_HIDDEN);
        lv_obj_remove_state(s_ta, LV_STATE_FOCUSED);

        if(code == LV_EVENT_READY) {
            const char *text = lv_textarea_get_text(s_ta);
            if(text != NULL && text[0] != '\0') {
                lv_label_set_text_fmt(s_hint, "Device name: %s", text);
                lv_obj_set_style_text_color(s_hint, lv_color_hex(C_ACCENT), 0);
            }
        }
    }
}

static void build_header(lv_obj_t *parent)
{
    lv_obj_t *header = lv_obj_create(parent);
    lv_obj_remove_style_all(header);
    lv_obj_set_width(header, LV_PCT(100));
    lv_obj_set_height(header, 64);
    lv_obj_set_style_bg_color(header, lv_color_hex(0x0E1720), 0);
    lv_obj_set_style_bg_opa(header, LV_OPA_COVER, 0);
    lv_obj_set_style_border_side(header, LV_BORDER_SIDE_BOTTOM, 0);
    lv_obj_set_style_border_width(header, 1, 0);
    lv_obj_set_style_border_color(header, lv_color_hex(C_BORDER), 0);
    lv_obj_set_style_pad_hor(header, 16, 0);
    lv_obj_set_flex_flow(header, LV_FLEX_FLOW_ROW);
    lv_obj_set_flex_align(header, LV_FLEX_ALIGN_START, LV_FLEX_ALIGN_CENTER,
                          LV_FLEX_ALIGN_CENTER);
    lv_obj_set_style_pad_column(header, 10, 0);

    lv_obj_t *logo = plain_obj(header);
    lv_obj_set_size(logo, 34, 34);
    lv_obj_set_style_radius(logo, 10, 0);
    lv_obj_set_style_bg_color(logo, lv_color_hex(C_ACCENT), 0);
    lv_obj_set_style_bg_grad_color(logo, lv_color_hex(C_ACCENT2), 0);
    lv_obj_set_style_bg_grad_dir(logo, LV_GRAD_DIR_VER, 0);
    lv_obj_set_style_bg_opa(logo, LV_OPA_COVER, 0);
    lv_obj_t *logo_text = label(logo, "LV", &lv_font_montserrat_14,
                                lv_color_hex(C_DARKTEXT));
    lv_obj_center(logo_text);

    lv_obj_t *titles = plain_obj(header);
    lv_obj_set_flex_flow(titles, LV_FLEX_FLOW_COLUMN);
    lv_obj_set_style_pad_row(titles, 1, 0);
    label(titles, "LVGL 9.2 Simulator", &lv_font_montserrat_20,
          lv_color_hex(C_TEXT));
    label(titles, "Embedded UI preview host | C11", &lv_font_montserrat_14,
          lv_color_hex(C_MUTED));

    lv_obj_t *spacer = plain_obj(header);
    lv_obj_set_flex_grow(spacer, 1);

    lv_obj_t *status = plain_obj(header);
    lv_obj_set_size(status, 104, 30);
    lv_obj_set_style_radius(status, 15, 0);
    lv_obj_set_style_bg_color(status, lv_color_hex(C_ACCENT), 0);
    lv_obj_set_style_bg_opa(status, LV_OPA_20, 0);
    lv_obj_set_style_border_width(status, 1, 0);
    lv_obj_set_style_border_color(status, lv_color_hex(C_ACCENT), 0);
    lv_obj_set_style_border_opa(status, LV_OPA_40, 0);
    lv_obj_set_style_pad_hor(status, 10, 0);
    lv_obj_set_flex_flow(status, LV_FLEX_FLOW_ROW);
    lv_obj_set_flex_align(status, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER,
                          LV_FLEX_ALIGN_CENTER);
    lv_obj_set_style_pad_column(status, 6, 0);

    s_status_dot = plain_obj(status);
    lv_obj_set_size(s_status_dot, 7, 7);
    lv_obj_set_style_radius(s_status_dot, LV_RADIUS_CIRCLE, 0);
    lv_obj_set_style_bg_color(s_status_dot, lv_color_hex(C_ACCENT), 0);
    lv_obj_set_style_bg_opa(s_status_dot, LV_OPA_COVER, 0);

    label(status, "RUNNING", &lv_font_montserrat_14, lv_color_hex(C_ACCENT));

    lv_obj_t *shot_btn = make_button(header, "Screenshot", false, 104);
    lv_obj_add_event_cb(shot_btn, screenshot_event_cb, LV_EVENT_CLICKED, NULL);

    lv_obj_t *exit_btn = make_button(header, "Exit", false, 60);
    lv_obj_add_event_cb(exit_btn, exit_event_cb, LV_EVENT_CLICKED, NULL);
}

static void build_info_card(lv_obj_t *parent)
{
    lv_obj_t *card = lv_obj_create(parent);
    panel_style(card);
    lv_obj_set_size(card, LV_PCT(100), 170);
    lv_obj_set_style_pad_all(card, 12, 0);
    lv_obj_set_flex_flow(card, LV_FLEX_FLOW_COLUMN);
    lv_obj_set_style_pad_row(card, 4, 0);

    section_title(card, "SIMULATOR");
    lv_obj_t *version = label(card, "LVGL 9.2.2", &lv_font_montserrat_28,
                              lv_color_hex(C_ACCENT));
    lv_obj_set_style_text_letter_space(version, 0, 0);

    s_display_label = info_row(card, "Display", "800 x 480");
    s_colour_label = info_row(card, "Colour", "RGB565");
    info_row(card, "Entry", SAMPLE_STR(SIM_APP_ENTRY));
    s_uptime = info_row(card, "Uptime", "00:00:00");
}

static void build_controls_card(lv_obj_t *parent)
{
    lv_obj_t *card = lv_obj_create(parent);
    panel_style(card);
    lv_obj_set_width(card, LV_PCT(100));
    lv_obj_set_flex_grow(card, 1);
    lv_obj_set_style_pad_all(card, 12, 0);
    lv_obj_set_flex_flow(card, LV_FLEX_FLOW_COLUMN);
    lv_obj_set_style_pad_row(card, 4, 0);

    section_title(card, "WIDGET TEST");

    lv_obj_t *content = plain_obj(card);
    lv_obj_set_width(content, LV_PCT(100));
    lv_obj_set_flex_grow(content, 1);
    lv_obj_set_flex_flow(content, LV_FLEX_FLOW_ROW);
    lv_obj_set_flex_align(content, LV_FLEX_ALIGN_SPACE_BETWEEN, LV_FLEX_ALIGN_CENTER,
                          LV_FLEX_ALIGN_CENTER);
    lv_obj_set_style_pad_column(content, 10, 0);

    lv_obj_t *left = plain_obj(content);
    lv_obj_set_flex_grow(left, 1);
    lv_obj_set_flex_flow(left, LV_FLEX_FLOW_COLUMN);
    lv_obj_set_style_pad_row(left, 3, 0);

    lv_obj_t *switch_row = plain_obj(left);
    lv_obj_set_size(switch_row, LV_PCT(100), 26);
    lv_obj_set_flex_flow(switch_row, LV_FLEX_FLOW_ROW);
    lv_obj_set_flex_align(switch_row, LV_FLEX_ALIGN_SPACE_BETWEEN,
                          LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER);
    label(switch_row, "Simulated LED", &lv_font_montserrat_14, lv_color_hex(C_TEXT));

    s_switch = lv_switch_create(switch_row);
    lv_obj_set_size(s_switch, 44, 24);
    lv_obj_set_style_radius(s_switch, LV_RADIUS_CIRCLE, LV_PART_MAIN);
    lv_obj_set_style_bg_color(s_switch, lv_color_hex(C_BORDER), LV_PART_MAIN);
    lv_obj_set_style_bg_opa(s_switch, LV_OPA_COVER, LV_PART_MAIN);
    lv_obj_set_style_bg_color(s_switch, lv_color_hex(C_ACCENT),
                              LV_PART_INDICATOR | LV_STATE_CHECKED);
    lv_obj_set_style_bg_color(s_switch, lv_color_hex(0xF2F7FA), LV_PART_KNOB);
    lv_obj_set_style_pad_all(s_switch, 2, LV_PART_KNOB);
    lv_obj_add_state(s_switch, LV_STATE_CHECKED);
    lv_obj_add_event_cb(s_switch, switch_event_cb, LV_EVENT_VALUE_CHANGED, NULL);

    s_led_status = label(left, "LED is ON", &lv_font_montserrat_14,
                         lv_color_hex(C_ACCENT));

    lv_obj_t *slider_row = plain_obj(left);
    lv_obj_set_size(slider_row, LV_PCT(100), 18);
    lv_obj_set_flex_flow(slider_row, LV_FLEX_FLOW_ROW);
    lv_obj_set_flex_align(slider_row, LV_FLEX_ALIGN_SPACE_BETWEEN,
                          LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER);
    label(slider_row, "Brightness", &lv_font_montserrat_14, lv_color_hex(C_MUTED));
    s_brightness = label(slider_row, "72%", &lv_font_montserrat_14,
                         lv_color_hex(C_TEXT));

    s_slider = lv_slider_create(left);
    lv_obj_set_width(s_slider, LV_PCT(100));
    lv_obj_set_height(s_slider, 8);
    lv_slider_set_range(s_slider, 0, 100);
    lv_slider_set_value(s_slider, 72, LV_ANIM_OFF);
    lv_obj_set_style_bg_color(s_slider, lv_color_hex(C_BORDER), LV_PART_MAIN);
    lv_obj_set_style_bg_opa(s_slider, LV_OPA_COVER, LV_PART_MAIN);
    lv_obj_set_style_bg_color(s_slider, lv_color_hex(C_ACCENT), LV_PART_INDICATOR);
    lv_obj_set_style_bg_color(s_slider, lv_color_hex(C_ACCENT), LV_PART_KNOB);
    lv_obj_set_style_pad_all(s_slider, 2, LV_PART_KNOB);
    lv_obj_add_event_cb(s_slider, slider_event_cb, LV_EVENT_VALUE_CHANGED, NULL);

    s_arc = lv_arc_create(content);
    lv_obj_set_size(s_arc, 82, 82);
    lv_arc_set_range(s_arc, 0, 100);
    lv_arc_set_bg_angles(s_arc, 135, 45);
    lv_arc_set_value(s_arc, 72);
    lv_obj_remove_flag(s_arc, LV_OBJ_FLAG_CLICKABLE);
    lv_obj_remove_style(s_arc, NULL, LV_PART_KNOB);
    lv_obj_set_style_bg_opa(s_arc, LV_OPA_TRANSP, LV_PART_KNOB);
    lv_obj_set_style_arc_width(s_arc, 7, LV_PART_MAIN);
    lv_obj_set_style_arc_color(s_arc, lv_color_hex(C_BORDER), LV_PART_MAIN);
    lv_obj_set_style_arc_width(s_arc, 7, LV_PART_INDICATOR);
    lv_obj_set_style_arc_color(s_arc, lv_color_hex(C_ACCENT), LV_PART_INDICATOR);
    lv_obj_set_style_arc_rounded(s_arc, true, LV_PART_INDICATOR);
    s_arc_label = label(s_arc, "72%", &lv_font_montserrat_14, lv_color_hex(C_TEXT));
    lv_obj_center(s_arc_label);
}

static void build_chart_card(lv_obj_t *parent)
{
    lv_obj_t *card = lv_obj_create(parent);
    panel_style(card);
    lv_obj_set_size(card, LV_PCT(100), 210);
    lv_obj_set_flex_flow(card, LV_FLEX_FLOW_COLUMN);
    lv_obj_set_style_pad_row(card, 4, 0);

    lv_obj_t *title_row = plain_obj(card);
    lv_obj_set_size(title_row, LV_PCT(100), 20);
    lv_obj_set_flex_flow(title_row, LV_FLEX_FLOW_ROW);
    lv_obj_set_flex_align(title_row, LV_FLEX_ALIGN_SPACE_BETWEEN,
                          LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER);
    section_title(title_row, "LIVE TEMPERATURE");
    label(title_row, "LAST 30 S", &lv_font_montserrat_14, lv_color_hex(C_ACCENT2));

    s_temp_label = label(card, "24.8 °C", &lv_font_montserrat_28,
                         lv_color_hex(C_TEXT));

    s_chart = lv_chart_create(card);
    lv_obj_remove_style_all(s_chart);
    lv_obj_set_width(s_chart, LV_PCT(100));
    lv_obj_set_flex_grow(s_chart, 1);
    lv_obj_set_style_bg_opa(s_chart, LV_OPA_TRANSP, 0);
    lv_obj_set_style_border_width(s_chart, 0, 0);
    lv_obj_set_style_pad_all(s_chart, 0, 0);
    lv_obj_set_style_line_color(s_chart, lv_color_hex(C_BORDER), LV_PART_MAIN);
    lv_obj_set_style_line_opa(s_chart, LV_OPA_40, LV_PART_MAIN);
    lv_obj_set_style_line_width(s_chart, 1, LV_PART_MAIN);
    lv_obj_set_style_line_width(s_chart, 2, LV_PART_ITEMS);
    lv_obj_set_style_width(s_chart, 0, LV_PART_INDICATOR);
    lv_obj_set_style_height(s_chart, 0, LV_PART_INDICATOR);
    lv_chart_set_type(s_chart, LV_CHART_TYPE_LINE);
    lv_chart_set_point_count(s_chart, 40);
    lv_chart_set_update_mode(s_chart, LV_CHART_UPDATE_MODE_SHIFT);
    lv_chart_set_range(s_chart, LV_CHART_AXIS_PRIMARY_Y, 200, 300);
    lv_chart_set_div_line_count(s_chart, 3, 0);
    s_series = lv_chart_add_series(s_chart, lv_color_hex(C_ACCENT),
                                   LV_CHART_AXIS_PRIMARY_Y);
    for(int i = 0; i < 40; i++) {
        lv_chart_set_next_value(s_chart, s_series, s_wave[i % 24]);
    }
}

static void build_input_card(lv_obj_t *parent)
{
    lv_obj_t *card = lv_obj_create(parent);
    panel_style(card);
    lv_obj_set_width(card, LV_PCT(100));
    lv_obj_set_flex_grow(card, 1);
    lv_obj_set_style_pad_all(card, 12, 0);
    lv_obj_set_flex_flow(card, LV_FLEX_FLOW_COLUMN);
    lv_obj_set_style_pad_row(card, 5, 0);

    lv_obj_t *title_row = plain_obj(card);
    lv_obj_set_size(title_row, LV_PCT(100), 18);
    lv_obj_set_flex_flow(title_row, LV_FLEX_FLOW_ROW);
    lv_obj_set_flex_align(title_row, LV_FLEX_ALIGN_SPACE_BETWEEN,
                          LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER);
    section_title(title_row, "TEXT INPUT");
    label(title_row, "click to open keyboard", &lv_font_montserrat_14,
          lv_color_hex(C_MUTED));

    s_ta = lv_textarea_create(card);
    lv_obj_set_width(s_ta, LV_PCT(100));
    lv_obj_set_height(s_ta, 40);
    lv_textarea_set_one_line(s_ta, true);
    lv_textarea_set_max_length(s_ta, 32);
    lv_textarea_set_placeholder_text(s_ta, "Type a device name...");
    lv_obj_set_style_bg_color(s_ta, lv_color_hex(0x0C141C), 0);
    lv_obj_set_style_bg_opa(s_ta, LV_OPA_COVER, 0);
    lv_obj_set_style_border_width(s_ta, 1, 0);
    lv_obj_set_style_border_color(s_ta, lv_color_hex(C_BORDER), 0);
    lv_obj_set_style_radius(s_ta, 8, 0);
    lv_obj_set_style_text_color(s_ta, lv_color_hex(C_TEXT), 0);
    lv_obj_set_style_text_font(s_ta, &lv_font_montserrat_14, 0);
    lv_obj_set_style_pad_all(s_ta, 8, 0);
    lv_obj_add_event_cb(s_ta, textarea_event_cb, LV_EVENT_FOCUSED, NULL);
    lv_obj_add_event_cb(s_ta, textarea_event_cb, LV_EVENT_DEFOCUSED, NULL);
}

static void build_footer(lv_obj_t *parent)
{
    lv_obj_t *footer = lv_obj_create(parent);
    lv_obj_remove_style_all(footer);
    lv_obj_set_width(footer, LV_PCT(100));
    lv_obj_set_height(footer, 28);
    lv_obj_set_style_border_side(footer, LV_BORDER_SIDE_TOP, 0);
    lv_obj_set_style_border_width(footer, 1, 0);
    lv_obj_set_style_border_color(footer, lv_color_hex(C_BORDER), 0);
    lv_obj_set_style_pad_hor(footer, 16, 0);
    lv_obj_set_flex_flow(footer, LV_FLEX_FLOW_ROW);
    lv_obj_set_flex_align(footer, LV_FLEX_ALIGN_SPACE_BETWEEN,
                          LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER);

    s_hint = label(footer,
                   "Drop your UI into user_app/ and implement app_ui_init()",
                   &lv_font_montserrat_14, lv_color_hex(C_MUTED));
    label(footer, "F12 screenshot  |  C11  |  SDL2", &lv_font_montserrat_14,
          lv_color_hex(C_MUTED));
}

static void build_keyboard(void)
{
    s_kb = lv_keyboard_create(lv_layer_top());
    lv_obj_set_size(s_kb, LV_PCT(100), 220);
    lv_obj_align(s_kb, LV_ALIGN_BOTTOM_MID, 0, 0);
    lv_obj_set_style_bg_color(s_kb, lv_color_hex(0x0D151D), 0);
    lv_obj_set_style_bg_opa(s_kb, LV_OPA_COVER, 0);
    lv_obj_add_flag(s_kb, LV_OBJ_FLAG_HIDDEN);
    lv_keyboard_set_textarea(s_kb, s_ta);
    lv_obj_add_event_cb(s_kb, keyboard_event_cb, LV_EVENT_READY, NULL);
    lv_obj_add_event_cb(s_kb, keyboard_event_cb, LV_EVENT_CANCEL, NULL);
}

void app_ui_init(void)
{
    lv_obj_t *scr = lv_screen_active();
    lv_obj_remove_style_all(scr);
    lv_obj_set_style_bg_color(scr, lv_color_hex(C_BG), 0);
    lv_obj_set_style_bg_grad_color(scr, lv_color_hex(C_BG2), 0);
    lv_obj_set_style_bg_grad_dir(scr, LV_GRAD_DIR_VER, 0);
    lv_obj_set_style_bg_opa(scr, LV_OPA_COVER, 0);
    lv_obj_set_style_text_font(scr, &lv_font_montserrat_14, 0);
    lv_obj_set_flex_flow(scr, LV_FLEX_FLOW_COLUMN);
    lv_obj_set_style_pad_all(scr, 0, 0);
    lv_obj_set_style_pad_row(scr, 0, 0);

    /* Subtle decorations; IGNORE_LAYOUT keeps them out of the root flex. */
    lv_obj_t *ring = plain_obj(scr);
    lv_obj_set_size(ring, 300, 300);
    lv_obj_set_pos(ring, 660, -130);
    lv_obj_add_flag(ring, LV_OBJ_FLAG_IGNORE_LAYOUT);
    lv_obj_set_style_radius(ring, LV_RADIUS_CIRCLE, 0);
    lv_obj_set_style_bg_opa(ring, LV_OPA_TRANSP, 0);
    lv_obj_set_style_border_width(ring, 1, 0);
    lv_obj_set_style_border_color(ring, lv_color_hex(C_ACCENT), 0);
    lv_obj_set_style_border_opa(ring, LV_OPA_20, 0);

    lv_obj_t *ring2 = plain_obj(scr);
    lv_obj_set_size(ring2, 220, 220);
    lv_obj_set_pos(ring2, -90, 330);
    lv_obj_add_flag(ring2, LV_OBJ_FLAG_IGNORE_LAYOUT);
    lv_obj_set_style_radius(ring2, LV_RADIUS_CIRCLE, 0);
    lv_obj_set_style_bg_opa(ring2, LV_OPA_TRANSP, 0);
    lv_obj_set_style_border_width(ring2, 1, 0);
    lv_obj_set_style_border_color(ring2, lv_color_hex(C_ACCENT2), 0);
    lv_obj_set_style_border_opa(ring2, LV_OPA_20, 0);

    build_header(scr);

    lv_obj_t *body = lv_obj_create(scr);
    lv_obj_remove_style_all(body);
    lv_obj_set_width(body, LV_PCT(100));
    lv_obj_set_flex_grow(body, 1);
    lv_obj_set_style_pad_all(body, 16, 0);
    lv_obj_set_style_pad_column(body, 12, 0);
    lv_obj_set_flex_flow(body, LV_FLEX_FLOW_ROW);
    lv_obj_set_flex_align(body, LV_FLEX_ALIGN_START, LV_FLEX_ALIGN_START,
                          LV_FLEX_ALIGN_START);

    lv_obj_t *left = plain_obj(body);
    lv_obj_set_width(left, 300);
    lv_obj_set_height(left, LV_PCT(100));
    lv_obj_set_flex_flow(left, LV_FLEX_FLOW_COLUMN);
    lv_obj_set_style_pad_row(left, 12, 0);

    lv_obj_t *right = plain_obj(body);
    lv_obj_set_flex_grow(right, 1);
    lv_obj_set_height(right, LV_PCT(100));
    lv_obj_set_flex_flow(right, LV_FLEX_FLOW_COLUMN);
    lv_obj_set_style_pad_row(right, 12, 0);

    build_info_card(left);
    build_controls_card(left);
    build_chart_card(right);
    build_input_card(right);
    build_footer(scr);
    build_keyboard();

    update_led_status();
    lv_arc_set_value(s_arc, lv_slider_get_value(s_slider));
    lv_label_set_text_fmt(s_arc_label, "%d%%", lv_slider_get_value(s_slider));
    lv_label_set_text_fmt(s_brightness, "%d%%", lv_slider_get_value(s_slider));

    /* Runtime values in the info card. */
    const sim_info_t *info = sim_info();
    if(info != NULL) {
        char display[32];
        char colour[16];
        snprintf(display, sizeof(display), "%d x %d", (int)info->hor_res,
                 (int)info->ver_res);
        const char *colour_name = "?";
        switch(info->color_depth) {
            case 1: colour_name = "I1"; break;
            case 8: colour_name = "L8"; break;
            case 16: colour_name = "RGB565"; break;
            case 24: colour_name = "RGB888"; break;
            case 32: colour_name = "ARGB8888"; break;
            default: break;
        }
        snprintf(colour, sizeof(colour), "%s", colour_name);
        lv_label_set_text(s_display_label, display);
        lv_label_set_text(s_colour_label, colour);
    }

    lv_timer_create(sample_tick_cb, 500, NULL);

    /* A subtle pulse keeps the preview visibly alive and exercises the frame
     * pipeline at the configured FPS even when the chart timer is idle. */
    lv_anim_t pulse;
    lv_anim_init(&pulse);
    lv_anim_set_var(&pulse, s_status_dot);
    lv_anim_set_values(&pulse, 255, 80);
    lv_anim_set_duration(&pulse, 900);
    lv_anim_set_playback_duration(&pulse, 900);
    lv_anim_set_repeat_count(&pulse, LV_ANIM_REPEAT_INFINITE);
    lv_anim_set_exec_cb(&pulse, status_pulse_cb);
    lv_anim_start(&pulse);
}
