#ifndef SIM_BMP_WRITER_H
#define SIM_BMP_WRITER_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

/*
 * Writes a 24-bit uncompressed BMP. Both functions accept a top-down buffer
 * and handle BMP's bottom-up row order internally.
 *
 * argb8888: byte order B, G, R, A (SDL_PIXELFORMAT_ARGB8888 on little-endian).
 * rgb565:   little-endian 16-bit RGB565 words.
 */
bool sim_bmp_write_argb8888(const char *path, const uint8_t *pixels,
                            int width, int height, int pitch,
                            char *err, size_t err_len);

bool sim_bmp_write_rgb565(const char *path, const uint8_t *pixels,
                          int width, int height, int pitch,
                          char *err, size_t err_len);

/* 8-bit luminance (L8), one byte per pixel. */
bool sim_bmp_write_l8(const char *path, const uint8_t *pixels,
                      int width, int height, int pitch,
                      char *err, size_t err_len);

/* 24-bit BGR888, three bytes per pixel (BMP byte order). */
bool sim_bmp_write_bgr888(const char *path, const uint8_t *pixels,
                          int width, int height, int pitch,
                          char *err, size_t err_len);

#endif /* SIM_BMP_WRITER_H */
