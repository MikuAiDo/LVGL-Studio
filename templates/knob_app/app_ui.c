/**
 * Knob application entry and page/event plumbing.
 *
 * Simulator: event_manipulation_task() is driven by sim_set_loop_hook().
 * Device: create an RTOS task that calls event_manipulation_task() and replace
 * the ring buffer with the platform queue; the page dispatch stays unchanged.
 */
#include "app_ui.h"
#include "ui_events.h"
#include "ui_main_menu.h"
#include "ui_timer.h"

#ifdef SIM_PREVIEW
#include "sim.h"
#endif

#include <stdbool.h>
#include <stdint.h>

#define UI_EVENT_QUEUE_SIZE 32

static volatile int s_events[UI_EVENT_QUEUE_SIZE];
static volatile uint32_t s_event_head = 0;
static volatile uint32_t s_event_tail = 0;
static volatile uint32_t s_event_dropped = 0;

static lv_obj_t *s_canvas = NULL;
AppLayer s_current_layer = UI_MAIN_MENU;

static void event_queue_post(int event)
{
    uint32_t next = (s_event_head + 1U) % UI_EVENT_QUEUE_SIZE;
    if(next == s_event_tail) {
        s_event_dropped++;
        return;
    }
    s_events[s_event_head] = event;
    s_event_head = next;
}

static bool event_queue_take(int *event)
{
    if(s_event_tail == s_event_head) {
        return false;
    }
    *event = s_events[s_event_tail];
    s_event_tail = (s_event_tail + 1U) % UI_EVENT_QUEUE_SIZE;
    return true;
}

void app_ui_post_knob_event(int event)
{
    /* Safe from the knob input thread: queue only, never touch LVGL here. */
    event_queue_post(event);
}

#ifdef SIM_PREVIEW
static void app_knob_event_handler(int event)
{
    app_ui_post_knob_event(event);
}
#endif

void event_manipulation_task(void)
{
    int event;
    while(event_queue_take(&event)) {
        switch(s_current_layer) {
            case UI_MAIN_MENU:
                ui_mainmenu_event_manipulation(event);
                break;
            default:
                break;
        }
    }
}

void app_ui_task(void)
{
    ui_timer_tick((uint32_t)lv_tick_get());
    event_manipulation_task();
}

void ui_layer_del(void)
{
    lv_anim_delete_all();
    ui_timer_remove_all();
    if(s_canvas != NULL) {
        lv_obj_clean(s_canvas);
    }
}

void go_to_layer(AppLayer layer)
{
    ui_layer_del();
    s_current_layer = layer;
    switch(layer) {
        case UI_MAIN_MENU:
        default:
            ui_mainmenu_init(s_canvas);
            break;
    }
}

void app_ui_init(void)
{
    lv_obj_t *screen = lv_screen_active();
    lv_obj_set_style_bg_color(screen, lv_color_black(), 0);
    lv_obj_set_style_bg_opa(screen, LV_OPA_COVER, 0);

    s_canvas = lv_obj_create(screen);
    lv_obj_set_size(s_canvas, LV_PCT(100), LV_PCT(100));
    lv_obj_align(s_canvas, LV_ALIGN_CENTER, 0, 0);
    lv_obj_set_style_bg_color(s_canvas, lv_color_black(), 0);
    lv_obj_set_style_bg_opa(s_canvas, LV_OPA_COVER, 0);
    lv_obj_set_style_border_width(s_canvas, 0, 0);
    lv_obj_set_style_radius(s_canvas, 0, 0);
    lv_obj_set_style_pad_all(s_canvas, 0, 0);
    lv_obj_remove_flag(s_canvas, LV_OBJ_FLAG_SCROLLABLE);

#ifdef SIM_PREVIEW
    /* Studio preview: the host loop drives the event task. On a device, create
     * an RTOS task that calls event_manipulation_task() and call
     * app_ui_post_knob_event() from the knob driver. */
    sim_set_knob_event_handler(app_knob_event_handler);
    sim_set_loop_hook(app_ui_task);
#endif

    go_to_layer(UI_MAIN_MENU);
}
