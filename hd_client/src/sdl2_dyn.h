/* Copyright (c) 2026 hellojiaru (暴走的回车 | Runaway Enter Key)
 * Licensed under the YYH-AI Non-Commercial Source-Available License v1.0
 * See LICENSE in the repository root — Free for personal non-commercial use; commercial use,
 * third-party platform/lobby integration, and rebranded redistribution are prohibited. */
/* Zero-SDK dynamic loader for SDL2.dll (uses emulator/dll/SDL2.dll already bundled in repo). */
#ifndef YYH_SDL2_DYN_H
#define YYH_SDL2_DYN_H

#include <stdint.h>
#include <stddef.h>
#include "platform_compat.h"
#ifdef CreateWindow
#undef CreateWindow
#endif

/* SDL2 ABI constants (stable across all SDL 2.0.x / 2.2x / 2.3x builds) */
#define SDL_INIT_VIDEO          0x00000020u
#define SDL_INIT_AUDIO          0x00000010u
#define SDL_INIT_GAMECONTROLLER 0x00002000u

#define SDL_WINDOWPOS_CENTERED  0x2FFF0000u
#define SDL_WINDOW_FULLSCREEN_DESKTOP 0x00001001u
#define SDL_WINDOW_OPENGL       0x00000002u
#define SDL_WINDOW_SHOWN        0x00000004u
#define SDL_WINDOW_HIDDEN       0x00000008u
#define SDL_WINDOW_RESIZABLE    0x00000020u
#define SDL_WINDOW_ALLOW_HIGHDPI 0x00002000u

#define SDL_GL_RED_SIZE                   0
#define SDL_GL_GREEN_SIZE                 1
#define SDL_GL_BLUE_SIZE                  2
#define SDL_GL_DOUBLEBUFFER               5
#define SDL_GL_CONTEXT_MAJOR_VERSION      17
#define SDL_GL_CONTEXT_MINOR_VERSION      18
#define SDL_GL_CONTEXT_FLAGS              20
#define SDL_GL_CONTEXT_PROFILE_MASK       21
#define SDL_GL_CONTEXT_PROFILE_CORE       0x0001
#define SDL_GL_CONTEXT_FORWARD_COMPATIBLE_FLAG 0x0002

#define SDL_QUIT            0x100
#define SDL_WINDOWEVENT     0x200
#define SDL_KEYDOWN         0x300
#define SDL_KEYUP           0x301
#define SDL_CONTROLLERDEVICEADDED   0x653
#define SDL_CONTROLLERDEVICEREMOVED 0x654

#define SDL_WINDOWEVENT_RESIZED      5
#define SDL_WINDOWEVENT_SIZE_CHANGED 6
#define SDL_WINDOWEVENT_FOCUS_GAINED 12

#define AUDIO_S16LSB        0x8010u

/* Scancodes (USB HID standard used by SDL2) */
#define SDL_SCANCODE_A      4
#define SDL_SCANCODE_B      5
#define SDL_SCANCODE_C      6
#define SDL_SCANCODE_D      7
#define SDL_SCANCODE_E      8
#define SDL_SCANCODE_F      9
#define SDL_SCANCODE_G      10
#define SDL_SCANCODE_H      11
#define SDL_SCANCODE_I      12
#define SDL_SCANCODE_J      13
#define SDL_SCANCODE_K      14
#define SDL_SCANCODE_L      15
#define SDL_SCANCODE_N      17
#define SDL_SCANCODE_O      18
#define SDL_SCANCODE_P      19
#define SDL_SCANCODE_Q      20
#define SDL_SCANCODE_R      21
#define SDL_SCANCODE_S      22
#define SDL_SCANCODE_U      24
#define SDL_SCANCODE_W      26
#define SDL_SCANCODE_X      27
#define SDL_SCANCODE_Y      28
#define SDL_SCANCODE_Z      29
#define SDL_SCANCODE_1      30
#define SDL_SCANCODE_2      31
#define SDL_SCANCODE_3      32
#define SDL_SCANCODE_4      33
#define SDL_SCANCODE_5      34
#define SDL_SCANCODE_6      35
#define SDL_SCANCODE_7      36
#define SDL_SCANCODE_8      37
#define SDL_SCANCODE_RETURN 40
#define SDL_SCANCODE_ESCAPE 41
#define SDL_SCANCODE_SPACE  44
#define SDL_SCANCODE_F1     58
#define SDL_SCANCODE_F2     59
#define SDL_SCANCODE_F3     60
#define SDL_SCANCODE_F4     61
#define SDL_SCANCODE_F5     62
#define SDL_SCANCODE_F6     63
#define SDL_SCANCODE_F7     64
#define SDL_SCANCODE_F8     65
#define SDL_SCANCODE_F9     66
#define SDL_SCANCODE_F10    67
#define SDL_SCANCODE_F11    68
#define SDL_SCANCODE_F12    69
#define SDL_SCANCODE_RIGHT  79
#define SDL_SCANCODE_LEFT   80
#define SDL_SCANCODE_DOWN   81
#define SDL_SCANCODE_UP     82
#define SDL_SCANCODE_KP_1   89
#define SDL_SCANCODE_KP_2   90
#define SDL_SCANCODE_KP_3   91
#define SDL_SCANCODE_KP_4   92
#define SDL_SCANCODE_KP_5   93
#define SDL_SCANCODE_KP_6   94
#define SDL_SCANCODE_LCTRL  224
#define SDL_SCANCODE_LSHIFT 225
#define SDL_SCANCODE_LALT   226
#define SDL_SCANCODE_RCTRL  228
#define SDL_SCANCODE_RSHIFT 229
#define SDL_SCANCODE_RALT   230

/* GameController buttons & axes */
#define SDL_CONTROLLER_BUTTON_A             0
#define SDL_CONTROLLER_BUTTON_B             1
#define SDL_CONTROLLER_BUTTON_X             2
#define SDL_CONTROLLER_BUTTON_Y             3
#define SDL_CONTROLLER_BUTTON_BACK          4
#define SDL_CONTROLLER_BUTTON_START         6
#define SDL_CONTROLLER_BUTTON_LEFTSHOULDER  9
#define SDL_CONTROLLER_BUTTON_RIGHTSHOULDER 10
#define SDL_CONTROLLER_BUTTON_DPAD_UP       11
#define SDL_CONTROLLER_BUTTON_DPAD_DOWN     12
#define SDL_CONTROLLER_BUTTON_DPAD_LEFT     13
#define SDL_CONTROLLER_BUTTON_DPAD_RIGHT    14

#define SDL_CONTROLLER_AXIS_LEFTX           0
#define SDL_CONTROLLER_AXIS_LEFTY           1
#define SDL_CONTROLLER_AXIS_TRIGGERLEFT     4
#define SDL_CONTROLLER_AXIS_TRIGGERRIGHT    5

typedef struct SDL_Window SDL_Window;
typedef void *SDL_GLContext;
typedef struct SDL_GameController SDL_GameController;
typedef uint32_t SDL_AudioDeviceID;

typedef struct {
    int freq;
    uint16_t format;
    uint8_t channels;
    uint8_t silence;
    uint16_t samples;
    uint16_t padding;
    uint32_t size;
    void (*callback)(void *userdata, uint8_t *stream, int len);
    void *userdata;
} SDL_AudioSpec;

typedef struct {
    uint32_t type;
    uint32_t timestamp;
    uint32_t windowID;
    uint8_t state;
    uint8_t repeat;
    uint8_t padding2;
    uint8_t padding3;
    struct {
        int scancode;
        int32_t sym;
        uint16_t mod;
        uint32_t unused;
    } keysym;
} SDL_KeyboardEvent;

typedef struct {
    uint32_t type;
    uint32_t timestamp;
    uint32_t windowID;
    uint8_t event;
    uint8_t padding1, padding2, padding3;
    int32_t data1;
    int32_t data2;
} SDL_WindowEvent;

typedef union {
    uint32_t type;
    SDL_KeyboardEvent key;
    SDL_WindowEvent window;
    uint8_t padding[56];
} SDL_Event;

typedef struct {
    yyh_lib_t dll;
    int (*Init)(uint32_t flags);
    void (*Quit)(void);
    const char *(*GetError)(void);
    SDL_Window *(*CreateWindow)(const char *title, int x, int y, int w, int h, uint32_t flags);
    void (*DestroyWindow)(SDL_Window *win);
    void (*SetWindowTitle)(SDL_Window *win, const char *title);
    int (*SetWindowFullscreen)(SDL_Window *win, uint32_t flags);
    void (*GetWindowSize)(SDL_Window *win, int *w, int *h);
    void (*RaiseWindow)(SDL_Window *win);
    int (*GL_SetAttribute)(int attr, int value);
    SDL_GLContext (*GL_CreateContext)(SDL_Window *win);
    void (*GL_DeleteContext)(SDL_GLContext ctx);
    int (*GL_SetSwapInterval)(int interval);
    void (*GL_SwapWindow)(SDL_Window *win);
    void (*GL_GetDrawableSize)(SDL_Window *win, int *w, int *h);
    void *(*GL_GetProcAddress)(const char *proc);
    int (*PollEvent)(SDL_Event *ev);
    const uint8_t *(*GetKeyboardState)(int *numkeys);
    void (*StopTextInput)(void);
    uint64_t (*GetPerformanceCounter)(void);
    uint64_t (*GetPerformanceFrequency)(void);
    void (*Delay)(uint32_t ms);
    SDL_AudioDeviceID (*OpenAudioDevice)(const char *dev, int iscapture, const SDL_AudioSpec *desired, SDL_AudioSpec *obtained, int allowed);
    void (*CloseAudioDevice)(SDL_AudioDeviceID dev);
    void (*PauseAudioDevice)(SDL_AudioDeviceID dev, int pause_on);
    int (*QueueAudio)(SDL_AudioDeviceID dev, const void *data, uint32_t len);
    uint32_t (*GetQueuedAudioSize)(SDL_AudioDeviceID dev);
    void (*ClearQueuedAudio)(SDL_AudioDeviceID dev);
    int (*NumJoysticks)(void);
    int (*IsGameController)(int idx);
    SDL_GameController *(*GameControllerOpen)(int idx);
    void (*GameControllerClose)(SDL_GameController *gc);
    uint8_t (*GameControllerGetButton)(SDL_GameController *gc, int btn);
    int16_t (*GameControllerGetAxis)(SDL_GameController *gc, int axis);
    void (*GameControllerUpdate)(void);
    int (*GameControllerGetPlayerIndex)(SDL_GameController *gc);
    const char *(*GameControllerName)(SDL_GameController *gc);
} SDL2API;

static int sdl2_load(SDL2API *api, const char *dll_path) {
    memset(api, 0, sizeof(*api));
    api->dll = yyh_dlopen_utf8(dll_path);
#ifdef _WIN32
    if (!api->dll) api->dll = yyh_dlopen_utf8("SDL2.dll");
#elif defined(__APPLE__)
    if (!api->dll) api->dll = yyh_dlopen_utf8("libSDL2.dylib");
    if (!api->dll) api->dll = yyh_dlopen_utf8("libSDL2-2.0.0.dylib");
    if (!api->dll) api->dll = yyh_dlopen_utf8("/opt/homebrew/lib/libSDL2.dylib");
    if (!api->dll) api->dll = yyh_dlopen_utf8("/usr/local/lib/libSDL2.dylib");
#else
    if (!api->dll) api->dll = yyh_dlopen_utf8("libSDL2-2.0.so.0");
    if (!api->dll) api->dll = yyh_dlopen_utf8("libSDL2.so");
#endif
    if (!api->dll) return 0;
#define SDL_SYM(name) do { *(void**)(&api->name) = yyh_dlsym(api->dll, "SDL_" #name); if (!api->name) return 0; } while (0)
    SDL_SYM(Init);
    SDL_SYM(Quit);
    SDL_SYM(GetError);
    SDL_SYM(CreateWindow);
    SDL_SYM(DestroyWindow);
    SDL_SYM(SetWindowTitle);
    SDL_SYM(SetWindowFullscreen);
    SDL_SYM(GetWindowSize);
    SDL_SYM(GL_SetAttribute);
    SDL_SYM(GL_CreateContext);
    SDL_SYM(GL_DeleteContext);
    SDL_SYM(GL_SetSwapInterval);
    SDL_SYM(GL_SwapWindow);
    SDL_SYM(GL_GetProcAddress);
    SDL_SYM(PollEvent);
    SDL_SYM(GetKeyboardState);
    SDL_SYM(StopTextInput);
    SDL_SYM(GetPerformanceCounter);
    SDL_SYM(GetPerformanceFrequency);
    SDL_SYM(Delay);
    SDL_SYM(OpenAudioDevice);
    SDL_SYM(CloseAudioDevice);
    SDL_SYM(PauseAudioDevice);
    SDL_SYM(QueueAudio);
    SDL_SYM(GetQueuedAudioSize);
    SDL_SYM(ClearQueuedAudio);
    SDL_SYM(NumJoysticks);
    SDL_SYM(IsGameController);
    SDL_SYM(GameControllerOpen);
    SDL_SYM(GameControllerClose);
    SDL_SYM(GameControllerGetButton);
    SDL_SYM(GameControllerGetAxis);
    SDL_SYM(GameControllerUpdate);
#undef SDL_SYM
    *(void**)(&api->RaiseWindow) = yyh_dlsym(api->dll, "SDL_RaiseWindow");
    *(void**)(&api->GL_GetDrawableSize) = yyh_dlsym(api->dll, "SDL_GL_GetDrawableSize");
    *(void**)(&api->GameControllerGetPlayerIndex) = yyh_dlsym(api->dll, "SDL_GameControllerGetPlayerIndex");
    *(void**)(&api->GameControllerName) = yyh_dlsym(api->dll, "SDL_GameControllerName");
    return 1;
}

#endif /* YYH_SDL2_DYN_H */
