/**
 * @file preview_display.c
 * Headless LVGL display + binary frame stream for LVGL Studio.
 *
 * Protocol (stdout, LVP2):
 *   "LVP2", u16 width, u16 height, u8 bpp, u8 format, u32 seq,
 *   u32 payload_size, u32 stride, then payload_size bytes.
 *
 * format: 0=RGB565, 1=RGB32 (XRGB), 2=L8, 3=BGR888.
 * 1-bit I1 display buffers are expanded to L8 before transmission.
 */
#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#include <windows.h>

#include "preview_display.h"
#include "bmp_writer.h"

#include <fcntl.h>
#include <io.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/types.h>

#pragma pack(push, 1)
typedef struct {
    char magic[4];
    uint16_t width;
    uint16_t height;
    uint8_t bpp;
    uint8_t format;
    uint32_t seq;
    uint32_t payload_size;
    uint32_t stride;
} preview_frame_header_t;
#pragma pack(pop)

enum {
    FRAME_FORMAT_RGB565 = 0,
    FRAME_FORMAT_RGB32 = 1,
    FRAME_FORMAT_L8 = 2,
    FRAME_FORMAT_BGR888 = 3
};

static lv_display_t *s_disp = NULL;
static uint8_t *s_lv_buf = NULL;
static uint8_t *s_frame_buf = NULL;
static uint8_t *s_frame_ptr = NULL;
static int s_width = 0;
static int s_height = 0;
static int s_bpp = 0;
static int s_format = 0;
static uint32_t s_lv_stride = 0;
static uint32_t s_frame_stride = 0;
static uint32_t s_frame_bytes = 0;
static uint32_t s_seq = 0;
static int s_frame_fd = -1;
static bool s_stream_ok = true;
static bool s_first_flush = false;

static char s_shot_path[512];
static bool s_shot_pending = false;

static bool write_all(int fd, const void *data, size_t size)
{
    const uint8_t *p = (const uint8_t *)data;
    while(size > 0) {
        unsigned int chunk = (size > 0x7FFFFFFFU) ? 0x7FFFFFFFU : (unsigned int)size;
        int written = _write(fd, p, chunk);
        if(written <= 0) {
            return false;
        }
        p += written;
        size -= (size_t)written;
    }
    return true;
}

static bool write_frame(const uint8_t *pixels, uint32_t stride)
{
    preview_frame_header_t header;
    memcpy(header.magic, "LVP2", 4);
    header.width = (uint16_t)s_width;
    header.height = (uint16_t)s_height;
    header.bpp = (uint8_t)s_bpp;
    header.format = (uint8_t)s_format;
    header.seq = s_seq++;
    header.payload_size = s_frame_bytes;
    header.stride = stride;

    return write_all(s_frame_fd, &header, sizeof(header)) &&
           write_all(s_frame_fd, pixels, s_frame_bytes);
}

static void expand_i1_to_l8(const uint8_t *src, uint32_t src_stride)
{
    for(int y = 0; y < s_height; y++) {
        const uint8_t *src_row = src + (size_t)y * src_stride;
        uint8_t *dst_row = s_frame_buf + (size_t)y * (size_t)s_width;
        for(int x = 0; x < s_width; x++) {
            /* LVGL I1 stores pixels MSB-first; 1 is the light palette entry. */
            dst_row[x] = ((src_row[x >> 3] >> (7 - (x & 7))) & 1U) ? 0xFF : 0x00;
        }
    }
}

static void display_flush_cb(lv_display_t *disp, const lv_area_t *area, uint8_t *px_map)
{
    if(!s_first_flush) {
        fprintf(stderr, "[preview] first flush %d,%d %dx%d\n",
                (int)area->x1, (int)area->y1,
                (int)(area->x2 - area->x1 + 1), (int)(area->y2 - area->y1 + 1));
        s_first_flush = true;
    }

    (void)px_map;
    if(s_format == FRAME_FORMAT_L8 && LV_COLOR_DEPTH == 1) {
        expand_i1_to_l8(s_lv_buf, s_lv_stride);
        s_frame_ptr = s_frame_buf;
    }
    else {
        /* Partial rendering updates only dirty areas inside the full-sized
         * backing buffer; send the complete composed frame. */
        s_frame_ptr = s_lv_buf;
    }

    if(s_stream_ok) {
        if(!write_frame(s_frame_ptr, s_frame_stride)) {
            fprintf(stderr, "[preview] frame write failed (seq=%u)\n", s_seq);
            s_stream_ok = false;
        }
    }

    lv_display_flush_ready(disp);
}

bool preview_display_init(int width, int height, int fps)
{
    if(width < 64 || height < 64 || width > 4096 || height > 4096) {
        fprintf(stderr, "[preview] invalid display size %dx%d\n", width, height);
        return false;
    }

    /* Keep the original stdout for frames; route user printf/LVGL logs to
     * stderr so they cannot corrupt the binary frame stream. */
    s_frame_fd = _dup(_fileno(stdout));
    if(s_frame_fd < 0) {
        fprintf(stderr, "[preview] cannot duplicate stdout\n");
        return false;
    }
    if(_dup2(_fileno(stderr), _fileno(stdout)) < 0) {
        fprintf(stderr, "[preview] cannot redirect stdout to stderr\n");
        return false;
    }
    _setmode(s_frame_fd, _O_BINARY);
    _setmode(_fileno(stdin), _O_BINARY);
    setvbuf(stdout, NULL, _IONBF, 0);
    setvbuf(stderr, NULL, _IONBF, 0);

    s_width = width;
    s_height = height;
    s_lv_stride = lv_draw_buf_width_to_stride((uint32_t)width, LV_COLOR_FORMAT_NATIVE);

#if LV_COLOR_DEPTH == 1
    s_bpp = 1;
    s_format = FRAME_FORMAT_L8;
    s_frame_stride = (uint32_t)width;
    s_frame_bytes = s_frame_stride * (uint32_t)height;
    s_frame_buf = (uint8_t *)malloc(s_frame_bytes);
    if(s_frame_buf == NULL) {
        fprintf(stderr, "[preview] out of memory for L8 frame buffer\n");
        return false;
    }
    memset(s_frame_buf, 0, s_frame_bytes);
    s_frame_ptr = s_frame_buf;
#elif LV_COLOR_DEPTH == 8
    s_bpp = 1;
    s_format = FRAME_FORMAT_L8;
    s_frame_stride = s_lv_stride;
    s_frame_bytes = s_frame_stride * (uint32_t)height;
    s_frame_ptr = NULL;
#elif LV_COLOR_DEPTH == 16
    s_bpp = 2;
    s_format = FRAME_FORMAT_RGB565;
    s_frame_stride = s_lv_stride;
    s_frame_bytes = s_frame_stride * (uint32_t)height;
    s_frame_ptr = NULL;
#elif LV_COLOR_DEPTH == 24
    s_bpp = 3;
    s_format = FRAME_FORMAT_BGR888;
    s_frame_stride = s_lv_stride;
    s_frame_bytes = s_frame_stride * (uint32_t)height;
    s_frame_ptr = NULL;
#elif LV_COLOR_DEPTH == 32
    s_bpp = 4;
    s_format = FRAME_FORMAT_RGB32;
    s_frame_stride = s_lv_stride;
    s_frame_bytes = s_frame_stride * (uint32_t)height;
    s_frame_ptr = NULL;
#else
#error "Unsupported LV_COLOR_DEPTH"
#endif

    s_lv_buf = (uint8_t *)malloc((size_t)s_lv_stride * (size_t)height);
    if(s_lv_buf == NULL) {
        fprintf(stderr, "[preview] out of memory for display buffer\n");
        free(s_frame_buf);
        s_frame_buf = NULL;
        return false;
    }
    memset(s_lv_buf, 0, (size_t)s_lv_stride * (size_t)height);
    if(s_frame_ptr == NULL) {
        s_frame_ptr = s_lv_buf;
    }

    s_seq = 0;
    s_stream_ok = true;

    s_disp = lv_display_create(width, height);
    if(s_disp == NULL) {
        fprintf(stderr, "[preview] lv_display_create failed\n");
        free(s_frame_buf);
        s_frame_buf = NULL;
        free(s_lv_buf);
        s_lv_buf = NULL;
        return false;
    }

    lv_display_set_buffers(s_disp, s_lv_buf, NULL,
                           s_lv_stride * (uint32_t)height,
                           LV_DISPLAY_RENDER_MODE_FULL);
    lv_display_set_flush_cb(s_disp, display_flush_cb);
    lv_display_set_default(s_disp);

    (void)fps;

    fprintf(stderr,
            "[preview] display %dx%d, native=%d-bit, frame=%s, stride=%u, %u bytes/frame\n",
            width, height, (int)LV_COLOR_DEPTH,
            s_format == FRAME_FORMAT_RGB565 ? "RGB565" :
            s_format == FRAME_FORMAT_RGB32 ? "RGB32" :
            s_format == FRAME_FORMAT_L8 ? "L8" : "BGR888",
            (unsigned)s_frame_stride, (unsigned)s_frame_bytes);
    return true;
}

void preview_display_deinit(void)
{
    if(s_disp != NULL) {
        lv_display_delete(s_disp);
        s_disp = NULL;
    }
    if(s_frame_fd >= 0) {
        _close(s_frame_fd);
        s_frame_fd = -1;
    }
    free(s_frame_buf);
    s_frame_buf = NULL;
    free(s_lv_buf);
    s_lv_buf = NULL;
    s_frame_ptr = NULL;
}

lv_display_t *preview_display_get(void)
{
    return s_disp;
}

int preview_display_width(void)
{
    return s_width;
}

int preview_display_height(void)
{
    return s_height;
}

int preview_display_color_depth(void)
{
    return LV_COLOR_DEPTH;
}

bool preview_display_request_screenshot(const char *path)
{
    if(path == NULL || path[0] == '\0' || strlen(path) >= sizeof(s_shot_path)) {
        return false;
    }
    snprintf(s_shot_path, sizeof(s_shot_path), "%s", path);
    s_shot_pending = true;
    return true;
}

void preview_display_handle_screenshot(void)
{
    if(!s_shot_pending) {
        return;
    }
    if(s_frame_ptr == NULL) {
        s_shot_pending = false;
        fprintf(stderr, "[preview] screenshot failed: no frame available\n");
        return;
    }
    s_shot_pending = false;

    char err[256];
    bool ok;
    switch(s_format) {
        case FRAME_FORMAT_RGB565:
            ok = sim_bmp_write_rgb565(s_shot_path, s_frame_ptr, s_width, s_height,
                                      (int)s_frame_stride, err, sizeof(err));
            break;
        case FRAME_FORMAT_L8:
            ok = sim_bmp_write_l8(s_shot_path, s_frame_ptr, s_width, s_height,
                                  (int)s_frame_stride, err, sizeof(err));
            break;
        case FRAME_FORMAT_BGR888:
            ok = sim_bmp_write_bgr888(s_shot_path, s_frame_ptr, s_width, s_height,
                                      (int)s_frame_stride, err, sizeof(err));
            break;
        case FRAME_FORMAT_RGB32:
        default:
            ok = sim_bmp_write_argb8888(s_shot_path, s_frame_ptr, s_width, s_height,
                                        (int)s_frame_stride, err, sizeof(err));
            break;
    }

    if(ok) {
        fprintf(stderr, "[preview] screenshot saved: %s\n", s_shot_path);
    }
    else {
        fprintf(stderr, "[preview] screenshot failed: %s\n", err);
    }
}
