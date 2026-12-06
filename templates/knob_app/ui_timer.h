#ifndef UI_TIMER_H
#define UI_TIMER_H

#include <stdbool.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef struct ui_timer ui_timer_t;
typedef void (*ui_timer_cb_t)(ui_timer_t *timer, void *user_data);

/*
 * Small, allocation-free software timer pool for application timing.
 * Replaces the platform's hardware/RTOS timers in portable UI code.
 *
 * - repeat=false -> one-shot
 * - repeat=true  -> periodic
 * - returns NULL when all slots are used
 * - callbacks run from ui_timer_tick() on the UI thread
 */
ui_timer_t *ui_timer_add(uint32_t period_ms, bool repeat,
                         ui_timer_cb_t callback, void *user_data);
bool ui_timer_remove(ui_timer_t *timer);
bool ui_timer_set_period(ui_timer_t *timer, uint32_t period_ms);
void ui_timer_remove_all(void);

/* Call this from the main UI loop with a millisecond tick value. */
void ui_timer_tick(uint32_t now_ms);

#ifdef __cplusplus
}
#endif

#endif /* UI_TIMER_H */
