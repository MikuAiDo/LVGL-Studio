/**
 * @file bmp_writer.c
 * Windows-friendly 24-bit BMP writer shared by the SDL host and preview engine.
 */
#include "bmp_writer.h"

#include <errno.h>
#include <stdio.h>
#include <string.h>

#if defined(_WIN32)
#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#include <windows.h>
#endif

static FILE *bmp_open_utf8(const char *path)
{
#if defined(_WIN32)
    wchar_t wide_path[1024];
    int count = MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, path, -1,
                                    wide_path, (int)(sizeof(wide_path) / sizeof(wide_path[0])));
    if(count == 0) {
        count = MultiByteToWideChar(CP_ACP, 0, path, -1, wide_path,
                                    (int)(sizeof(wide_path) / sizeof(wide_path[0])));
    }
    if(count == 0) {
        return NULL;
    }
    return _wfopen(wide_path, L"wb");
#else
    return fopen(path, "wb");
#endif
}

static void put_u16le(uint8_t *p, uint16_t value)
{
    p[0] = (uint8_t)(value & 0xFF);
    p[1] = (uint8_t)((value >> 8) & 0xFF);
}

static void put_u32le(uint8_t *p, uint32_t value)
{
    p[0] = (uint8_t)(value & 0xFF);
    p[1] = (uint8_t)((value >> 8) & 0xFF);
    p[2] = (uint8_t)((value >> 16) & 0xFF);
    p[3] = (uint8_t)((value >> 24) & 0xFF);
}

static bool bmp_write_header(FILE *file, int width, int height, uint32_t row_size)
{
    uint32_t image_size = row_size * (uint32_t)height;
    uint32_t file_size = 14U + 40U + image_size;

    uint8_t file_header[14] = {0};
    file_header[0] = 'B';
    file_header[1] = 'M';
    put_u32le(&file_header[2], file_size);
    put_u16le(&file_header[6], 0);
    put_u16le(&file_header[8], 0);
    put_u32le(&file_header[10], 54U);

    uint8_t info_header[40] = {0};
    put_u32le(&info_header[0], 40U);
    put_u32le(&info_header[4], (uint32_t)width);
    put_u32le(&info_header[8], (uint32_t)height);
    put_u16le(&info_header[12], 1U);
    put_u16le(&info_header[14], 24U);
    put_u32le(&info_header[16], 0U);          /* BI_RGB */
    put_u32le(&info_header[20], image_size);
    put_u32le(&info_header[24], 2835U);       /* 72 DPI */
    put_u32le(&info_header[28], 2835U);

    return fwrite(file_header, 1, sizeof(file_header), file) == sizeof(file_header) &&
           fwrite(info_header, 1, sizeof(info_header), file) == sizeof(info_header);
}

static bool bmp_finish(FILE *file, const char *path, char *err, size_t err_len)
{
    bool ok = true;
    if(fflush(file) != 0) {
        ok = false;
    }
    if(fclose(file) != 0) {
        ok = false;
    }
    if(!ok && err != NULL && err_len > 0) {
        snprintf(err, err_len, "failed while writing '%s': %s", path, strerror(errno));
    }
    return ok;
}

bool sim_bmp_write_argb8888(const char *path, const uint8_t *pixels,
                            int width, int height, int pitch,
                            char *err, size_t err_len)
{
    if(path == NULL || pixels == NULL || width <= 0 || height <= 0 || pitch < width * 4) {
        if(err != NULL && err_len > 0) {
            snprintf(err, err_len, "invalid BMP arguments");
        }
        return false;
    }

    FILE *file = bmp_open_utf8(path);
    if(file == NULL) {
        if(err != NULL && err_len > 0) {
            snprintf(err, err_len, "cannot open '%s': %s", path, strerror(errno));
        }
        return false;
    }

    uint32_t row_size = (((uint32_t)width * 3U) + 3U) & ~3U;
    bool ok = bmp_write_header(file, width, height, row_size);

    static const uint8_t padding[3] = {0, 0, 0};
    for(int y = height - 1; ok && y >= 0; y--) {
        const uint8_t *row = pixels + (size_t)y * (size_t)pitch;
        for(int x = 0; x < width; x++) {
            const uint8_t *px = row + (size_t)x * 4U;
            uint8_t bgr[3] = {px[0], px[1], px[2]};
            if(fwrite(bgr, 1, sizeof(bgr), file) != sizeof(bgr)) {
                ok = false;
                break;
            }
        }
        if(ok) {
            size_t pad = (size_t)(row_size - (uint32_t)width * 3U);
            if(pad > 0 && fwrite(padding, 1, pad, file) != pad) {
                ok = false;
            }
        }
    }

    if(ok) {
        return bmp_finish(file, path, err, err_len);
    }
    fclose(file);
    if(err != NULL && err_len > 0) {
        snprintf(err, err_len, "failed while writing '%s': %s", path, strerror(errno));
    }
    return false;
}

bool sim_bmp_write_l8(const char *path, const uint8_t *pixels,
                      int width, int height, int pitch,
                      char *err, size_t err_len)
{
    if(path == NULL || pixels == NULL || width <= 0 || height <= 0 || pitch < width) {
        if(err != NULL && err_len > 0) {
            snprintf(err, err_len, "invalid BMP arguments");
        }
        return false;
    }

    FILE *file = bmp_open_utf8(path);
    if(file == NULL) {
        if(err != NULL && err_len > 0) {
            snprintf(err, err_len, "cannot open '%s': %s", path, strerror(errno));
        }
        return false;
    }

    uint32_t row_size = (((uint32_t)width * 3U) + 3U) & ~3U;
    bool ok = bmp_write_header(file, width, height, row_size);

    static const uint8_t padding[3] = {0, 0, 0};
    for(int y = height - 1; ok && y >= 0; y--) {
        const uint8_t *row = pixels + (size_t)y * (size_t)pitch;
        for(int x = 0; x < width; x++) {
            uint8_t gray = row[x];
            uint8_t bgr[3] = {gray, gray, gray};
            if(fwrite(bgr, 1, sizeof(bgr), file) != sizeof(bgr)) {
                ok = false;
                break;
            }
        }
        if(ok) {
            size_t pad = (size_t)(row_size - (uint32_t)width * 3U);
            if(pad > 0 && fwrite(padding, 1, pad, file) != pad) {
                ok = false;
            }
        }
    }

    if(ok) {
        return bmp_finish(file, path, err, err_len);
    }
    fclose(file);
    if(err != NULL && err_len > 0) {
        snprintf(err, err_len, "failed while writing '%s': %s", path, strerror(errno));
    }
    return false;
}

bool sim_bmp_write_bgr888(const char *path, const uint8_t *pixels,
                          int width, int height, int pitch,
                          char *err, size_t err_len)
{
    if(path == NULL || pixels == NULL || width <= 0 || height <= 0 || pitch < width * 3) {
        if(err != NULL && err_len > 0) {
            snprintf(err, err_len, "invalid BMP arguments");
        }
        return false;
    }

    FILE *file = bmp_open_utf8(path);
    if(file == NULL) {
        if(err != NULL && err_len > 0) {
            snprintf(err, err_len, "cannot open '%s': %s", path, strerror(errno));
        }
        return false;
    }

    uint32_t row_size = (((uint32_t)width * 3U) + 3U) & ~3U;
    bool ok = bmp_write_header(file, width, height, row_size);

    static const uint8_t padding[3] = {0, 0, 0};
    for(int y = height - 1; ok && y >= 0; y--) {
        const uint8_t *row = pixels + (size_t)y * (size_t)pitch;
        size_t row_bytes = (size_t)width * 3U;
        if(fwrite(row, 1, row_bytes, file) != row_bytes) {
            ok = false;
            break;
        }
        size_t pad = (size_t)(row_size - row_bytes);
        if(pad > 0 && fwrite(padding, 1, pad, file) != pad) {
            ok = false;
        }
    }

    if(ok) {
        return bmp_finish(file, path, err, err_len);
    }
    fclose(file);
    if(err != NULL && err_len > 0) {
        snprintf(err, err_len, "failed while writing '%s': %s", path, strerror(errno));
    }
    return false;
}

bool sim_bmp_write_rgb565(const char *path, const uint8_t *pixels,
                          int width, int height, int pitch,
                          char *err, size_t err_len)
{
    if(path == NULL || pixels == NULL || width <= 0 || height <= 0 || pitch < width * 2) {
        if(err != NULL && err_len > 0) {
            snprintf(err, err_len, "invalid BMP arguments");
        }
        return false;
    }

    FILE *file = bmp_open_utf8(path);
    if(file == NULL) {
        if(err != NULL && err_len > 0) {
            snprintf(err, err_len, "cannot open '%s': %s", path, strerror(errno));
        }
        return false;
    }

    uint32_t row_size = (((uint32_t)width * 3U) + 3U) & ~3U;
    bool ok = bmp_write_header(file, width, height, row_size);

    static const uint8_t padding[3] = {0, 0, 0};
    for(int y = height - 1; ok && y >= 0; y--) {
        const uint8_t *row = pixels + (size_t)y * (size_t)pitch;
        for(int x = 0; x < width; x++) {
            uint16_t value = (uint16_t)(row[(size_t)x * 2U] |
                                        ((uint16_t)row[(size_t)x * 2U + 1U] << 8));
            uint8_t r5 = (uint8_t)((value >> 11) & 0x1F);
            uint8_t g6 = (uint8_t)((value >> 5) & 0x3F);
            uint8_t b5 = (uint8_t)(value & 0x1F);
            uint8_t bgr[3] = {
                (uint8_t)((b5 << 3) | (b5 >> 2)),
                (uint8_t)((g6 << 2) | (g6 >> 4)),
                (uint8_t)((r5 << 3) | (r5 >> 2))
            };
            if(fwrite(bgr, 1, sizeof(bgr), file) != sizeof(bgr)) {
                ok = false;
                break;
            }
        }
        if(ok) {
            size_t pad = (size_t)(row_size - (uint32_t)width * 3U);
            if(pad > 0 && fwrite(padding, 1, pad, file) != pad) {
                ok = false;
            }
        }
    }

    if(ok) {
        return bmp_finish(file, path, err, err_len);
    }
    fclose(file);
    if(err != NULL && err_len > 0) {
        snprintf(err, err_len, "failed while writing '%s': %s", path, strerror(errno));
    }
    return false;
}
