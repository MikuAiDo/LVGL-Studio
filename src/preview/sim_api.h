#ifndef PREVIEW_SIM_API_H
#define PREVIEW_SIM_API_H

#include <stdbool.h>
#include <stdint.h>

void sim_api_configure(int width, int height);
void sim_api_set_start_ms(uint32_t start_ms);
bool sim_api_exit_requested(void);
void sim_api_call_loop_hook(void);

#endif /* PREVIEW_SIM_API_H */
