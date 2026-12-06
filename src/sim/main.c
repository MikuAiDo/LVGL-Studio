/**
 * @file main.c
 * Entry point of the LVGL PC simulator.
 */
#ifndef SDL_MAIN_HANDLED
#define SDL_MAIN_HANDLED
#endif

#include <stdio.h>
#include <SDL2/SDL.h>

#include "sim.h"

int main(int argc, char **argv)
{
    setvbuf(stdout, NULL, _IONBF, 0);
    setvbuf(stderr, NULL, _IONBF, 0);

    /* Render at native pixel size on high-DPI Windows displays. The hint must
     * be set before SDL initializes the video subsystem. */
    SDL_SetHint("SDL_WINDOWS_DPI_AWARENESS", "permonitorv2");
    SDL_SetHint("SDL_RENDER_SCALE_QUALITY", "1");

    return sim_run(argc, argv);
}
