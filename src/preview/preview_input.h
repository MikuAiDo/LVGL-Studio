#ifndef PREVIEW_INPUT_H
#define PREVIEW_INPUT_H

#include <stdbool.h>
#include <stdint.h>

bool preview_input_init(void);
void preview_input_deinit(void);
bool preview_input_eof(void);

#endif /* PREVIEW_INPUT_H */
