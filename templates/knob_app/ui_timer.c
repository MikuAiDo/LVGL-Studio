#include "ui_timer.h"

#include "lvgl.h"

#define UI_TIMER_MAX 8

struct ui_timer {
    bool active;
    bool repeat;
    uint32_t period_ms;
    uint32_t next_ms;
    ui_timer_cb_t callback;
    void *user_data;
};

static ui_timer_t s_timers[UI_TIMER_MAX];

static uint32_t now_ms(void)
{
    return (uint32_t)lv_tick_get();
}

ui_timer_t *ui_timer_add(uint32_t period_ms, bool repeat,
                         ui_timer_cb_t callback, void *user_data)
{
    if(callback == NULL) {
        return NULL;
    }
    if(period_ms == 0) {
        period_ms = 1;
    }

    for(int i = 0; i < UI_TIMER_MAX; i++) {
        ui_timer_t *timer = &s_timers[i];
        if(!timer->active) {
            timer->active = true;
            timer->repeat = repeat;
            timer->period_ms = period_ms;
            timer->next_ms = now_ms() + period_ms;
            timer->callback = callback;
            timer->user_data = user_data;
            return timer;
        }
    }
    return NULL;
}

bool ui_timer_remove(ui_timer_t *timer)
{
    if(timer == NULL) {
        return false;
    }
    for(int i = 0; i < UI_TIMER_MAX; i++) {
        if(timer == &s_timers[i]) {
            timer->active = false;
            return true;
        }
    }
    return false;
}

bool ui_timer_set_period(ui_timer_t *timer, uint32_t period_ms)
{
    if(timer == NULL || !timer->active) {
        return false;
    }
    if(period_ms == 0) {
        period_ms = 1;
    }
    timer->period_ms = period_ms;
    timer->next_ms = now_ms() + period_ms;
    return true;
}

void ui_timer_remove_all(void)
{
    for(int i = 0; i < UI_TIMER_MAX; i++) {
        s_timers[i].active = false;
    }
}

void ui_timer_tick(uint32_t now)
{
    for(int i = 0; i < UI_TIMER_MAX; i++) {
        ui_timer_t *timer = &s_timers[i];
        if(!timer->active) {
            continue;
        }
        if((int32_t)(now - timer->next_ms) < 0) {
            continue;
        }

        /* Let the callback remove itself or add another timer. */
        timer->callback(timer, timer->user_data);
        if(!timer->active) {
            continue;
        }
        if(timer->repeat) {
            timer->next_ms += timer->period_ms;
            /* Avoid a burst if the UI loop was blocked for a long time. */
            if((int32_t)(now - timer->next_ms) > 0) {
                timer->next_ms = now + timer->period_ms;
            }
        }
        else {
            timer->active = false;
        }
    }
}
