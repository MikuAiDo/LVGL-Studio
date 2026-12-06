/**
 * @file preview_input.c
 * Binary stdin input protocol for the headless preview engine.
 *
 * Every command is exactly 16 bytes:
 *   u8 type, u8 state, i16 x, i16 y, i16 value, u8 reserved[8]
 */
#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#include <windows.h>

#include "preview_input.h"
#include "sim.h"
#include "lvgl.h"

#include <stdio.h>
#include <string.h>

#pragma pack(push, 1)
typedef struct {
    uint8_t type;
    uint8_t state;
    int16_t x;
    int16_t y;
    int16_t value;
    uint8_t reserved[8];
} preview_input_cmd_t;
#pragma pack(pop)

enum {
    PREVIEW_INPUT_MOVE = 1,
    PREVIEW_INPUT_BUTTON = 2,
    PREVIEW_INPUT_KEY = 3,
    PREVIEW_INPUT_QUIT = 4,
    PREVIEW_INPUT_KNOB = 6
};

static CRITICAL_SECTION s_lock;
static int s_x = 0;
static int s_y = 0;
static bool s_pressed = false;
static bool s_eof = false;
static bool s_stop = false;
static HANDLE s_thread = NULL;

static uint32_t s_keys[64];
static int s_key_head = 0;
static int s_key_count = 0;
static bool s_key_release_pending = false;

static void pointer_read_cb(lv_indev_t *indev, lv_indev_data_t *data)
{
    (void)indev;
    EnterCriticalSection(&s_lock);
    data->point.x = (int32_t)s_x;
    data->point.y = (int32_t)s_y;
    data->state = s_pressed ? LV_INDEV_STATE_PRESSED : LV_INDEV_STATE_RELEASED;
    LeaveCriticalSection(&s_lock);
}

static void keypad_read_cb(lv_indev_t *indev, lv_indev_data_t *data)
{
    (void)indev;
    EnterCriticalSection(&s_lock);
    if(s_key_release_pending) {
        s_key_release_pending = false;
        data->state = LV_INDEV_STATE_RELEASED;
    }
    else if(s_key_count > 0) {
        data->state = LV_INDEV_STATE_PRESSED;
        data->key = s_keys[s_key_head];
        s_key_head = (s_key_head + 1) % (int)(sizeof(s_keys) / sizeof(s_keys[0]));
        s_key_count--;
        s_key_release_pending = true;
    }
    else {
        data->state = LV_INDEV_STATE_RELEASED;
    }
    LeaveCriticalSection(&s_lock);
}

static DWORD WINAPI reader_thread(LPVOID arg)
{
    (void)arg;
    HANDLE input = GetStdHandle(STD_INPUT_HANDLE);

    for(;;) {
        EnterCriticalSection(&s_lock);
        bool stop = s_stop;
        LeaveCriticalSection(&s_lock);
        if(stop) {
            break;
        }

        preview_input_cmd_t cmd;
        DWORD read = 0;
        if(!ReadFile(input, &cmd, sizeof(cmd), &read, NULL) || read != sizeof(cmd)) {
            EnterCriticalSection(&s_lock);
            s_eof = true;
            LeaveCriticalSection(&s_lock);
            break;
        }

        bool knob_pending = false;
        int knob_event = 0;
        EnterCriticalSection(&s_lock);
        switch(cmd.type) {
            case PREVIEW_INPUT_MOVE:
                s_x = cmd.x;
                s_y = cmd.y;
                break;
            case PREVIEW_INPUT_BUTTON:
                s_pressed = (cmd.state != 0);
                break;
            case PREVIEW_INPUT_KEY:
                if(s_key_count < (int)(sizeof(s_keys) / sizeof(s_keys[0]))) {
                    int tail = (s_key_head + s_key_count) %
                               (int)(sizeof(s_keys) / sizeof(s_keys[0]));
                    s_keys[tail] = (uint32_t)(uint16_t)cmd.value;
                    s_key_count++;
                }
                break;
            case PREVIEW_INPUT_KNOB:
                knob_pending = true;
                knob_event = cmd.value;
                break;
            case PREVIEW_INPUT_QUIT:
                s_eof = true;
                s_stop = true;
                break;
            default:
                break;
        }
        LeaveCriticalSection(&s_lock);

        if(knob_pending) {
            sim_knob_event_post(knob_event);
        }

        if(cmd.type == PREVIEW_INPUT_QUIT) {
            break;
        }
    }
    return 0;
}

bool preview_input_init(void)
{
    InitializeCriticalSection(&s_lock);
    s_thread = CreateThread(NULL, 0, reader_thread, NULL, 0, NULL);
    if(s_thread == NULL) {
        fprintf(stderr, "[preview] cannot create input thread\n");
        return false;
    }

    lv_indev_t *pointer = lv_indev_create();
    lv_indev_set_type(pointer, LV_INDEV_TYPE_POINTER);
    lv_indev_set_read_cb(pointer, pointer_read_cb);
    lv_indev_set_mode(pointer, LV_INDEV_MODE_TIMER);

    lv_indev_t *keypad = lv_indev_create();
    lv_indev_set_type(keypad, LV_INDEV_TYPE_KEYPAD);
    lv_indev_set_read_cb(keypad, keypad_read_cb);
    lv_indev_set_mode(keypad, LV_INDEV_MODE_TIMER);

    return true;
}

void preview_input_deinit(void)
{
    EnterCriticalSection(&s_lock);
    s_stop = true;
    LeaveCriticalSection(&s_lock);
    /* The reader thread may be blocked in ReadFile. The process exits right
     * after deinit, so we intentionally do not block the main thread here. */
}

bool preview_input_eof(void)
{
    EnterCriticalSection(&s_lock);
    bool eof = s_eof;
    LeaveCriticalSection(&s_lock);
    return eof;
}
