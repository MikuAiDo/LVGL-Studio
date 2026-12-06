/**
 * @file sim_knob.c
 * Shared knob-event bus used by the Studio preview input and user UI code.
 */
#include "sim.h"

static sim_knob_event_handler_t s_knob_handler = NULL;

void sim_set_knob_event_handler(sim_knob_event_handler_t handler)
{
    s_knob_handler = handler;
}

void sim_knob_event_post(int event)
{
    if(s_knob_handler != NULL) {
        s_knob_handler(event);
    }
}
