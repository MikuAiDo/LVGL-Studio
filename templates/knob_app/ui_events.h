#ifndef UI_EVENTS_H
#define UI_EVENTS_H

#ifdef __cplusplus
extern "C" {
#endif

/*
 * Event values intentionally match the knob project's existing UIEvent naming.
 * The Studio knob panel sends these exact integer values.
 */
typedef enum {
    EVT_NONE = 0,
    EVT_ROTATE_LEFT = 1,
    EVT_ROTATE_RIGHT = 2,
    EVT_SHORT_PRESS = 3,
    EVT_DOUBLE_CLICK = 4,
    EVT_LONG_PRESS = 5,
    EVT_BUTTON_SCROLL = 6,  /* optional compatibility event */
    EVT_MAX
} UIEvent;

/* Friendly aliases for application code. */
#define KNOB_EVENT_LEFT     EVT_ROTATE_LEFT
#define KNOB_EVENT_RIGHT    EVT_ROTATE_RIGHT
#define KNOB_EVENT_CLICK    EVT_SHORT_PRESS
#define KNOB_EVENT_DOUBLE   EVT_DOUBLE_CLICK
#define KNOB_EVENT_LONG     EVT_LONG_PRESS

#ifdef __cplusplus
}
#endif

#endif /* UI_EVENTS_H */
