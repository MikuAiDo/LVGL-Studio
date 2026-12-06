/**
 * @file port_stubs.c
 * Default implementations for the two most common embedded-SDK timing calls.
 *
 * These are strong symbols so that UI code calling HAL_GetTick()/HAL_Delay()
 * links out of the box. If your device project already provides them, configure
 * with -DSIM_HAL_STUBS=OFF and add your own file to user_app/.
 *
 * This file intentionally has no SDL dependency: it is linked into both the SDL
 * simulator and the headless preview engine.
 */
#include <stdint.h>

#if defined(_WIN32)
#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#include <windows.h>
#else
#include <time.h>
#endif

uint32_t HAL_GetTick(void)
{
#if defined(_WIN32)
    return (uint32_t)GetTickCount();
#else
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (uint32_t)((uint64_t)ts.tv_sec * 1000ULL + (uint64_t)(ts.tv_nsec / 1000000));
#endif
}

void HAL_Delay(uint32_t ms)
{
#if defined(_WIN32)
    Sleep(ms);
#else
    struct timespec ts;
    ts.tv_sec = (time_t)(ms / 1000U);
    ts.tv_nsec = (long)((ms % 1000U) * 1000000UL);
    nanosleep(&ts, NULL);
#endif
}
