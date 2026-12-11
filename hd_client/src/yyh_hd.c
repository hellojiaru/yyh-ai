/* Copyright (c) 2026 hellojiaru (暴走的回车 | Runaway Enter Key)
 * Licensed under the YYH-AI Non-Commercial Source-Available License v1.0
 * See LICENSE in the repository root — Free for personal non-commercial use; commercial use,
 * third-party platform/lobby integration, and rebranded redistribution are prohibited. */
/*
 * Yu Yu Hakusho: Makyou Toitsusen — Real-Time 60fps L3 Hybrid HD-2D Client (C11 / OpenGL 3.3)
 *
 * Architecture:
 *   - Native Motorola 68000 / Z80 / YM2612 / VDP simulation via hooked genesis_plus_gx_hd.dll
 *   - Seamless 2048x1024 dual-plane HD stages (all 8 arenas) with real 224-line H-Scroll & V-Scroll
 *   - Ground-locked soft shadows eliminating 60Hz hardware sprite flicker
 *   - Authentic MD Z-order Original-Layout HD HUD (all 11 cel-anime portraits, exact bar widths/colors)
 *   - Crisp GPU edge-directed pixel sprite upscaler + adaptive HDR energy bloom
 *   - 44.1kHz stereo audio, 6-button Keyboard & GameController support, live F1-F12 hotkeys
 */

#include "platform_compat.h"
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <stdbool.h>
#include <string.h>
#include <math.h>

#include "sdl2_dyn.h"
#include "gl33_loader.h"
#include "shaders.h"
#include "ai_bridge.h"
#include "netplay.h"

#define STB_IMAGE_IMPLEMENTATION
#define STBI_ONLY_PNG
#define STBI_ONLY_JPEG
#include "../third_party/stb/stb_image.h"

#define STB_TRUETYPE_IMPLEMENTATION
#include "../third_party/stb/stb_truetype.h"

#define STB_IMAGE_WRITE_IMPLEMENTATION
#include "../third_party/stb/stb_image_write.h"

/* ============================================================================
 * Libretro & Hooked Genesis Plus GX ABI
 * ==========================================================================*/
#define RETRO_PIXEL_FORMAT_RGB565               2
#define RETRO_ENVIRONMENT_SET_PIXEL_FORMAT      10
#define RETRO_ENVIRONMENT_GET_SYSTEM_DIRECTORY  9
#define RETRO_ENVIRONMENT_GET_VARIABLE          15
#define RETRO_ENVIRONMENT_GET_VARIABLE_UPDATE   17
#define RETRO_ENVIRONMENT_GET_LOG_INTERFACE     27
#define RETRO_ENVIRONMENT_GET_SAVE_DIRECTORY    31
#define RETRO_ENVIRONMENT_GET_AUDIO_VIDEO_ENABLE (47 | 0x10000)
#define RETRO_ENVIRONMENT_GET_INPUT_BITMASKS    (51 | 0x10000)
#define RETRO_ENVIRONMENT_GET_GAME_INFO_EXT     66

static int g_av_enable_mask = 3; /* bit0=video, bit1=audio, bit2=fast_savestates */

typedef struct {
    const char *full_path;
    const char *archive_path;
    const char *archive_file;
    const char *dir;
    const char *name;
    const char *ext;
    const char *meta;
    const void *data;
    size_t      size;
    bool        file_in_archive;
    bool        persistent_data;
} retro_game_info_ext;

static retro_game_info_ext g_game_info_ext;

#define RETRO_DEVICE_JOYPAD                     1
#define RETRO_DEVICE_MDPAD_6B                   ((1 + 1) << 8 | 1) /* 513 */
#define RETRO_DEVICE_MDPAD_6B_TEAMPLAYER        ((6 + 1) << 8 | 1) /* 1793 */
#define RETRO_DEVICE_ID_JOYPAD_MASK             256

#define RETRO_DEVICE_ID_JOYPAD_B                0
#define RETRO_DEVICE_ID_JOYPAD_Y                1
#define RETRO_DEVICE_ID_JOYPAD_SELECT           2
#define RETRO_DEVICE_ID_JOYPAD_START            3
#define RETRO_DEVICE_ID_JOYPAD_UP               4
#define RETRO_DEVICE_ID_JOYPAD_DOWN             5
#define RETRO_DEVICE_ID_JOYPAD_LEFT             6
#define RETRO_DEVICE_ID_JOYPAD_RIGHT            7
#define RETRO_DEVICE_ID_JOYPAD_A                8
#define RETRO_DEVICE_ID_JOYPAD_X                9
#define RETRO_DEVICE_ID_JOYPAD_L                10
#define RETRO_DEVICE_ID_JOYPAD_R                11

typedef struct {
    const char *path;
    const void *data;
    size_t      size;
    const char *meta;
} retro_game_info;

typedef struct {
    const char *key;
    const char *value;
} retro_variable;

typedef struct {
    unsigned base_width, base_height;
    unsigned max_width, max_height;
    float    aspect_ratio;
} retro_game_geometry;

typedef struct {
    double fps;
    double sample_rate;
} retro_system_timing;

typedef struct {
    retro_game_geometry geometry;
    retro_system_timing timing;
} retro_system_av_info;

typedef bool    (*retro_environment_t)(unsigned cmd, void *data);
typedef void    (*retro_video_refresh_t)(const void *data, unsigned width, unsigned height, size_t pitch);
typedef void    (*retro_audio_sample_t)(int16_t left, int16_t right);
typedef size_t  (*retro_audio_sample_batch_t)(const int16_t *data, size_t frames);
typedef void    (*retro_input_poll_t)(void);
typedef int16_t (*retro_input_state_t)(unsigned port, unsigned device, unsigned index, unsigned id);

typedef struct {
    const uint8_t *vram;
    const uint8_t *cram;
    const uint8_t *vsram;
    const uint8_t *sat;
    const uint8_t *reg;
    const uint8_t *work_ram;
    uint16_t ntab, ntbb, ntwb, satb, hscb;
    uint8_t  playfield_shift, playfield_col_mask;
    uint16_t playfield_row_mask;
    uint8_t  hscroll_mask, reserved;
} YYH_VdpState;

typedef struct {
    yyh_lib_t dll;
    void   (*init)(void);
    void   (*deinit)(void);
    void   (*set_environment)(retro_environment_t);
    void   (*set_video_refresh)(retro_video_refresh_t);
    void   (*set_audio_sample)(retro_audio_sample_t);
    void   (*set_audio_sample_batch)(retro_audio_sample_batch_t);
    void   (*set_input_poll)(retro_input_poll_t);
    void   (*set_input_state)(retro_input_state_t);
    void   (*set_controller_port_device)(unsigned port, unsigned device);
    bool   (*load_game)(const retro_game_info *info);
    void   (*unload_game)(void);
    void   (*run)(void);
    void   (*get_system_av_info)(retro_system_av_info *info);
    size_t (*serialize_size)(void);
    bool   (*serialize)(void *data, size_t size);
    bool   (*unserialize)(const void *data, size_t size);
    void   (*get_vdp_state)(YYH_VdpState *out);
    void   (*save_ext_state)(YYH_CoreExtState *out);
    void   (*load_ext_state)(const YYH_CoreExtState *in);
} GPGXCore;

/* ============================================================================
 * Constants & Character / Stage Metadata
 * ==========================================================================*/
#define VIRT_W  1280
#define VIRT_H  768
#define MD_W    320
#define MD_H    224
#define ACT_H   192

static const char *STAGE_TITLES[8] = {
    "Dark Tournament",
    "Maze Castle",
    "Subspace Dimension",
    "Makai Plateau",
    "Sensui's Cave",
    "Dark Forest",
    "Dimensional Ruins (Itsuki)",
    "Moonlit Wilderness"
};

/* Steady-state CRAM Pal 0 RGB means (15 non-zero entries, 0..238 scale) for frame-0 synced fade/dim */
static const float STAGE_REF_PAL0[8][3] = {
    { 108.80f, 124.67f, 142.80f }, /* Stage 00 */
    { 122.40f,  97.47f, 122.40f }, /* Stage 02 */
    {  92.93f,  63.47f,  95.20f }, /* Stage 04 */
    {  83.87f,  47.60f,  92.93f }, /* Stage 06 */
    {  27.20f,  45.33f,  68.00f }, /* Stage 08 */
    {  74.80f,  86.13f,  54.40f }, /* Stage 10 */
    { 111.07f, 106.53f,  88.40f }, /* Stage 12 */
    { 120.13f, 117.87f,  99.73f }  /* Stage 14 */
};
static const float REF_PAL1[3] = { 138.3f, 115.6f, 74.8f };

/* Official Japanese ROM character names (index 1..11, Unicode codepoints) */
static const uint32_t CHAR_NAMES_CP[12][8] = {
    { 0 },
    { 0x5E7B, 0x6D77, 0 },                                  /* 1: 幻海 */
    { 0x8535, 0x99AC, 0 },                                  /* 2: 蔵馬 */
    { 0x6851, 0x539F, 0 },                                  /* 3: 桑原 */
    { 0x6D66, 0x98EF, 0 },                                  /* 4: 浦飯 */
    { 0x98DB, 0x5F71, 0 },                                  /* 5: 飛影 */
    { 0x4ED9, 0x6C34, 0 },                                  /* 6: 仙水 */
    { 0x9663, 0 },                                          /* 7: 陣 */
    { 0x6A39, 0 },                                          /* 8: 樹 */
    { 0x6238, 0x611A, 0x5442, '(', 0x5144, ')', 0 },        /* 9: 戸愚呂(兄) */
    { 0x914E, 0 },                                          /* 10: 酎 */
    { 0x6238, 0x611A, 0x5442, '(', 0x5F1F, ')', 0 }         /* 11: 戸愚呂(弟) */
};

/* ============================================================================
 * Cross-Platform 44.1kHz Stereo Audio:
 *   - Windows: Native WinMM waveOut ring-buffer (works even with BizHawk's audio-stripped SDL2.dll!)
 *   - macOS / POSIX: SDL2 QueueAudio (CoreAudio / PulseAudio) with low-latency backpressure cap
 * ==========================================================================*/
#ifdef _WIN32
#define WAVEOUT_NUM_BUFS     8
#define WAVEOUT_BUF_FRAMES   512  /* ~11.6 ms per chunk @ 44100 Hz */
#define WAVEOUT_BUF_SAMPLES  (WAVEOUT_BUF_FRAMES * 2)

typedef struct {
    HWAVEOUT hwo;
    WAVEHDR  hdrs[WAVEOUT_NUM_BUFS];
    int16_t  bufs[WAVEOUT_NUM_BUFS][WAVEOUT_BUF_SAMPLES];
    int16_t  accum[WAVEOUT_BUF_SAMPLES];
    int      accum_samples;
    int      next_buf;
    bool     open;
} WinMMAudio;

static WinMMAudio g_winmm_audio;

static bool winmm_audio_init(int sample_rate) {
    memset(&g_winmm_audio, 0, sizeof(g_winmm_audio));
    WAVEFORMATEX wfx;
    memset(&wfx, 0, sizeof(wfx));
    wfx.wFormatTag      = WAVE_FORMAT_PCM;
    wfx.nChannels       = 2;
    wfx.nSamplesPerSec  = (DWORD)sample_rate;
    wfx.wBitsPerSample  = 16;
    wfx.nBlockAlign     = 4;
    wfx.nAvgBytesPerSec = (DWORD)(sample_rate * 4);
    if (waveOutOpen(&g_winmm_audio.hwo, WAVE_MAPPER, &wfx, 0, 0, CALLBACK_NULL) != MMSYSERR_NOERROR) {
        fprintf(stderr, "[YYH-HD] Warning: WinMM waveOutOpen failed; continuing without audio.\n");
        return false;
    }
    for (int i = 0; i < WAVEOUT_NUM_BUFS; ++i) {
        g_winmm_audio.hdrs[i].lpData = (LPSTR)g_winmm_audio.bufs[i];
        g_winmm_audio.hdrs[i].dwBufferLength = sizeof(g_winmm_audio.bufs[i]);
        waveOutPrepareHeader(g_winmm_audio.hwo, &g_winmm_audio.hdrs[i], sizeof(WAVEHDR));
        g_winmm_audio.hdrs[i].dwFlags |= WHDR_DONE; /* Mark initially free */
    }
    g_winmm_audio.open = true;
    return true;
}

static void winmm_audio_push(const int16_t *stereo_pcm, size_t frames) {
    if (!g_winmm_audio.open || frames == 0) return;
    size_t total_samples = frames * 2;
    size_t pos = 0;
    while (pos < total_samples) {
        int space = WAVEOUT_BUF_SAMPLES - g_winmm_audio.accum_samples;
        int copy  = (int)(total_samples - pos);
        if (copy > space) copy = space;
        memcpy(&g_winmm_audio.accum[g_winmm_audio.accum_samples], &stereo_pcm[pos], (size_t)copy * sizeof(int16_t));
        g_winmm_audio.accum_samples += copy;
        pos += (size_t)copy;
        if (g_winmm_audio.accum_samples >= WAVEOUT_BUF_SAMPLES) {
            /* Submit to next free WAVEHDR slot (drop cleanly if all 8 buffers ~93ms are already queued) */
            WAVEHDR *h = &g_winmm_audio.hdrs[g_winmm_audio.next_buf];
            if (h->dwFlags & WHDR_DONE) {
                memcpy(g_winmm_audio.bufs[g_winmm_audio.next_buf], g_winmm_audio.accum, sizeof(g_winmm_audio.accum));
                waveOutWrite(g_winmm_audio.hwo, h, sizeof(WAVEHDR));
                g_winmm_audio.next_buf = (g_winmm_audio.next_buf + 1) % WAVEOUT_NUM_BUFS;
            }
            g_winmm_audio.accum_samples = 0;
        }
    }
}

static void winmm_audio_reset(void) {
    if (!g_winmm_audio.open) return;
    waveOutReset(g_winmm_audio.hwo);
    for (int i = 0; i < WAVEOUT_NUM_BUFS; ++i)
        g_winmm_audio.hdrs[i].dwFlags |= WHDR_DONE;
    g_winmm_audio.accum_samples = 0;
    g_winmm_audio.next_buf = 0;
}

static void winmm_audio_close(void) {
    if (!g_winmm_audio.open) return;
    waveOutReset(g_winmm_audio.hwo);
    for (int i = 0; i < WAVEOUT_NUM_BUFS; ++i)
        waveOutUnprepareHeader(g_winmm_audio.hwo, &g_winmm_audio.hdrs[i], sizeof(WAVEHDR));
    waveOutClose(g_winmm_audio.hwo);
    g_winmm_audio.open = false;
}
#else /* macOS / POSIX SDL2 QueueAudio */
static SDL2API           g_sdl;
static SDL_AudioDeviceID g_sdl_audio_dev = 0;
static uint32_t          g_sdl_audio_max_bytes = 44100u * 4u / 10u; /* ~100ms cap */

static bool winmm_audio_init(int sample_rate) {
    if (sample_rate < 8000) sample_rate = 44100;
    SDL_AudioSpec want, have;
    memset(&want, 0, sizeof(want));
    memset(&have, 0, sizeof(have));
    want.freq     = sample_rate;
    want.format   = AUDIO_S16LSB;
    want.channels = 2;
    want.samples  = 512;
    g_sdl_audio_dev = g_sdl.OpenAudioDevice(NULL, 0, &want, &have, 0);
    if (g_sdl_audio_dev == 0) {
        fprintf(stderr, "[YYH-HD] Warning: SDL_OpenAudioDevice failed (%s); continuing without audio.\n",
                g_sdl.GetError ? g_sdl.GetError() : "unknown");
        return false;
    }
    g_sdl_audio_max_bytes = (uint32_t)((have.freq > 0 ? have.freq : sample_rate) * 4u * 95u / 1000u);
    g_sdl.PauseAudioDevice(g_sdl_audio_dev, 0);
    return true;
}

static void winmm_audio_push(const int16_t *stereo_pcm, size_t frames) {
    if (g_sdl_audio_dev == 0 || !stereo_pcm || frames == 0) return;
    if (g_sdl.GetQueuedAudioSize(g_sdl_audio_dev) > g_sdl_audio_max_bytes) return;
    g_sdl.QueueAudio(g_sdl_audio_dev, stereo_pcm, (uint32_t)(frames * 4u));
}

static void winmm_audio_reset(void) {
    if (g_sdl_audio_dev == 0) return;
    g_sdl.ClearQueuedAudio(g_sdl_audio_dev);
}

static void winmm_audio_close(void) {
    if (g_sdl_audio_dev == 0) return;
    g_sdl.ClearQueuedAudio(g_sdl_audio_dev);
    g_sdl.CloseAudioDevice(g_sdl_audio_dev);
    g_sdl_audio_dev = 0;
}
#endif

/* ============================================================================
 * Global Runtime State
 * ==========================================================================*/
#ifdef _WIN32
static SDL2API   g_sdl;
#endif
static SDL_Window *g_main_win = NULL;
static GPGXCore  g_core;
static bool      g_mute_audio = false;

static void get_gl_drawable_size(SDL_Window *win, int *w, int *h) {
    if (g_sdl.GL_GetDrawableSize) {
        g_sdl.GL_GetDrawableSize(win, w, h);
    } else {
        g_sdl.GetWindowSize(win, w, h);
    }
}

static uint8_t   g_native_rgb[MD_H * MD_W * 3];
static int       g_native_w = MD_W, g_native_h = MD_H;
static uint8_t   g_sprite_rgba[ACT_H * MD_W * 4];
static uint8_t   g_sprite_dil[ACT_H * MD_W * 4];
static uint8_t   g_bg_sprite_rgba[ACT_H * MD_W * 4];
static uint8_t   g_bg_sprite_dil[ACT_H * MD_W * 4];
static bool      g_has_bg_sprites = false;
static uint8_t   g_ui_sprite_rgba[ACT_H * MD_W * 4];
static uint8_t   g_ui_sprite_dil[ACT_H * MD_W * 4];
static bool      g_has_ui_sprites = false;
static uint8_t   g_live_fg_rgba[ACT_H * MD_W * 4];
static uint8_t   g_live_fg_dil[ACT_H * MD_W * 4];
static bool      g_has_live_fg = false;
static int       g_stage00_orb_cnt = 0;
static float     g_stage00_orbs[8];    /* up to 2 orbs: cx, cy, r_md, 0 */
static float     g_stage00_orb_col[8]; /* up to 2 orbs: r, g, b, 1 [0..1] */
static uint8_t   g_window_rgba[48 * MD_W * 4];
static float     g_hscroll_rg[MD_H * 2];
static uint8_t   g_prio_a[32 * 64];
static uint8_t   g_prio_b[32 * 64];

static uint16_t  g_pad_mask[4] = { 0, 0, 0, 0 };
static bool      g_override_input = false;
static uint16_t  g_override_mask[4] = { 0, 0, 0, 0 };

static SDL_GameController *g_controllers[4] = { NULL, NULL, NULL, NULL };
static char      g_bin_dir[YYH_PATH_MAX];
static char      g_client_dir[YYH_PATH_MAX];
static char      g_root_dir[YYH_PATH_MAX];
static char      g_sys_dir_utf8[YYH_PATH_MAX];

/* Quick save state buffer */
static uint8_t  *g_savestate_buf = NULL;
static size_t    g_savestate_sz  = 0;
static bool      g_savestate_valid = false;

/* Live toggles */
static int  g_render_mode   = 0; /* 0: L3 HD-2D, 1: L1 Sony PVM CRT, 2: Raw Pixel */
static bool g_bloom_enable  = true;
static bool g_shadow_enable = true;
static bool g_hud_enable     = true;
static bool g_sprite_cel_hd  = true; /* F6: 2-Pass xBRZ-4x + Anime4K Cel-Ink HD Sprites (vs Crisp Pixel) */
static bool g_fullscreen     = false;
static bool g_debug_hitboxes = false; /* F10 / Advanced Debug Mode: real-time 68000 hardware hitboxes */

/* Read-only RAM mirror of live patched MD ROM (for real-time 68000 hitbox table lookup) */
static uint8_t  *g_rom_copy    = NULL;
static size_t    g_rom_copy_sz = 0;

/* Ground-locked shadow tracker (4 fighter slots) */
typedef struct {
    bool  valid;
    float cx;      /* MD screen X (0..320) */
    float ground_y;/* Ground baseline MD screen Y (16..208) */
    float rx, ry;  /* Shadow radii in MD px */
    int   age;
} ShadowSlot;

static ShadowSlot g_shadow_slots[4];

typedef struct {
    bool    active;
    int     slot;
    int     team;
    int     char_idx; /* 1..11 */
    int     hp, sp;
    int     x, y, lane;
    bool    airborne;
} FighterInfo;

/* ============================================================================
 * Font Atlas (stb_truetype R8 fill + dilated outline)
 * ==========================================================================*/
#define ATLAS_W 2048
#define ATLAS_H 2048
#define MAX_GLYPHS 1536

typedef struct {
    uint32_t cp;
    int      px_size;
    float    u0, v0, u1, v1; /* Fill glyph UV */
    float    ou0, ov0, ou1, ov1; /* Outline glyph UV */
    int      w, h, ow, oh;
    int      xoff, yoff, advance;
} GlyphEntry;

static GlyphEntry g_glyphs[MAX_GLYPHS];
static int        g_glyph_count = 0;
static uint8_t    g_atlas_buf[ATLAS_W * ATLAS_H];
static GLuint     g_tex_atlas = 0;
static uint32_t   g_mod_names_cp[12][8];

static void atlas_pack_glyph(stbtt_fontinfo *font, stbtt_fontinfo *fb_font, uint32_t cp, int px_size, int outline_r,
                             int *pen_x, int *pen_y, int *row_h) {
    if (g_glyph_count >= MAX_GLYPHS) return;
    stbtt_fontinfo *use_font = font;
    int gid = stbtt_FindGlyphIndex(use_font, (int)cp);
    if (gid == 0 && fb_font) {
        gid = stbtt_FindGlyphIndex(fb_font, (int)cp);
        if (gid != 0) use_font = fb_font;
    }
    if (gid == 0) return;

    float scale = stbtt_ScaleForPixelHeight(use_font, (float)px_size);
    int adv = 0, lsb = 0;
    stbtt_GetGlyphHMetrics(use_font, gid, &adv, &lsb);
    int x0, y0, x1, y1;
    stbtt_GetGlyphBitmapBox(use_font, gid, scale, scale, &x0, &y0, &x1, &y1);
    int gw = x1 - x0;
    int gh = y1 - y0;
    if (gw <= 0 || gh <= 0) {
        GlyphEntry *g = &g_glyphs[g_glyph_count++];
        memset(g, 0, sizeof(*g));
        g->cp = cp;
        g->px_size = px_size;
        g->advance = (int)roundf(adv * scale);
        return;
    }

    uint8_t *bmp = (uint8_t *)calloc((size_t)(gw * gh), 1);
    stbtt_MakeGlyphBitmap(use_font, bmp, gw, gh, gw, scale, scale, gid);

    /* Pack fill bitmap */
    if (*pen_x + gw + 2 >= ATLAS_W) {
        *pen_x = 2;
        *pen_y += *row_h + 2;
        *row_h = 0;
    }
    if (*pen_y + gh + 2 >= ATLAS_H) { free(bmp); return; }
    int fx = *pen_x, fy = *pen_y;
    for (int y = 0; y < gh; ++y)
        memcpy(&g_atlas_buf[(fy + y) * ATLAS_W + fx], &bmp[y * gw], (size_t)gw);
    *pen_x += gw + 2;
    if (gh > *row_h) *row_h = gh;

    /* Build circular dilated outline bitmap for crisp arcade contrast */
    int ow = gw + outline_r * 2;
    int oh = gh + outline_r * 2;
    uint8_t *obmp = (uint8_t *)calloc((size_t)(ow * oh), 1);
    float r2 = (float)(outline_r * outline_r) + 0.35f;
    for (int y = 0; y < gh; ++y) {
        for (int x = 0; x < gw; ++x) {
            uint8_t v = bmp[y * gw + x];
            if (v < 8) continue;
            for (int dy = -outline_r; dy <= outline_r; ++dy) {
                for (int dx = -outline_r; dx <= outline_r; ++dx) {
                    if ((float)(dx * dx + dy * dy) <= r2) {
                        int nx = x + outline_r + dx;
                        int ny = y + outline_r + dy;
                        uint8_t *dst = &obmp[ny * ow + nx];
                        if (v > *dst) *dst = v;
                    }
                }
            }
        }
    }

    if (*pen_x + ow + 2 >= ATLAS_W) {
        *pen_x = 2;
        *pen_y += *row_h + 2;
        *row_h = 0;
    }
    if (*pen_y + oh + 2 >= ATLAS_H) { free(bmp); free(obmp); return; }
    int ox = *pen_x, oy = *pen_y;
    for (int y = 0; y < oh; ++y)
        memcpy(&g_atlas_buf[(oy + y) * ATLAS_W + ox], &obmp[y * ow], (size_t)ow);
    *pen_x += ow + 2;
    if (oh > *row_h) *row_h = oh;

    GlyphEntry *g = &g_glyphs[g_glyph_count++];
    g->cp = cp;
    g->px_size = px_size;
    g->w = gw; g->h = gh;
    g->ow = ow; g->oh = oh;
    g->xoff = x0; g->yoff = y0;
    g->advance = (int)roundf(adv * scale);
    g->u0 = (float)fx / ATLAS_W;       g->v0 = (float)fy / ATLAS_H;
    g->u1 = (float)(fx + gw) / ATLAS_W; g->v1 = (float)(fy + gh) / ATLAS_H;
    g->ou0 = (float)ox / ATLAS_W;       g->ov0 = (float)oy / ATLAS_H;
    g->ou1 = (float)(ox + ow) / ATLAS_W; g->ov1 = (float)(oy + oh) / ATLAS_H;

    free(bmp);
    free(obmp);
}

static const GlyphEntry *find_glyph(uint32_t cp, int px_size) {
    for (int i = 0; i < g_glyph_count; ++i) {
        if (g_glyphs[i].cp == cp && g_glyphs[i].px_size == px_size)
            return &g_glyphs[i];
    }
    return NULL;
}

static void atlas_pack_utf8_str(stbtt_fontinfo *font, stbtt_fontinfo *fb_font, const char *utf8,
                                int px_size, int outline_r, int *pen_x, int *pen_y, int *row_h) {
    if (!utf8) return;
    const unsigned char *s = (const unsigned char *)utf8;
    while (*s) {
        uint32_t cp = 0;
        if (s[0] < 0x80u) { cp = s[0]; s += 1; }
        else if ((s[0] & 0xE0u) == 0xC0u && s[1]) { cp = ((uint32_t)(s[0] & 0x1Fu) << 6) | (s[1] & 0x3Fu); s += 2; }
        else if ((s[0] & 0xF0u) == 0xE0u && s[1] && s[2]) { cp = ((uint32_t)(s[0] & 0x0Fu) << 12) | ((uint32_t)(s[1] & 0x3Fu) << 6) | (s[2] & 0x3Fu); s += 3; }
        else if ((s[0] & 0xF8u) == 0xF0u && s[1] && s[2] && s[3]) { cp = ((uint32_t)(s[0] & 0x07u) << 18) | ((uint32_t)(s[1] & 0x3Fu) << 12) | ((uint32_t)(s[2] & 0x3Fu) << 6) | (s[3] & 0x3Fu); s += 4; }
        else { s += 1; continue; }
        if (cp >= 0x20u && !find_glyph(cp, px_size)) {
            atlas_pack_glyph(font, fb_font, cp, px_size, outline_r, pen_x, pen_y, row_h);
        }
    }
}

static void init_font_atlas(void) {
    static const char *font_candidates[] = {
#ifdef _WIN32
        "C:\\Windows\\Fonts\\YuGothB.ttc",
        "C:\\Windows\\Fonts\\msyhbd.ttc",
        "C:\\Windows\\Fonts\\msgothic.ttc",
        "C:\\Windows\\Fonts\\simhei.ttf",
#elif defined(__APPLE__)
        "/System/Library/Fonts/Hiragino Sans GB.ttc",
        "/System/Library/Fonts/PingFang.ttc",
        "/System/Library/Fonts/STHeiti Medium.ttc",
        "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
        "/System/Library/Fonts/Helvetica.ttc",
#else
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
        "/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
#endif
        NULL
    };
    uint8_t *ttf = NULL;
    size_t ttf_sz = 0;
    for (int i = 0; font_candidates[i]; ++i) {
        FILE *f = yyh_fopen_utf8(font_candidates[i], "rb");
        if (!f) continue;
        fseek(f, 0, SEEK_END);
        long sz = ftell(f);
        fseek(f, 0, SEEK_SET);
        if (sz > 1024) {
            ttf = (uint8_t *)malloc((size_t)sz);
            if (ttf && fread(ttf, 1, (size_t)sz, f) == (size_t)sz) {
                ttf_sz = (size_t)sz;
                fclose(f);
                break;
            }
            free(ttf);
            ttf = NULL;
        }
        fclose(f);
    }
    if (!ttf || ttf_sz == 0) {
        fprintf(stderr, "[YYH-HD] Warning: no CJK system font found; HUD text disabled.\n");
        return;
    }

    stbtt_fontinfo font;
    int offset = stbtt_GetFontOffsetForIndex(ttf, 0);
    if (offset < 0 || !stbtt_InitFont(&font, ttf, offset)) {
        fprintf(stderr, "[YYH-HD] Warning: stbtt_InitFont failed.\n");
        free(ttf);
        return;
    }

    /* Optional Simplified/Traditional Chinese fallback font for custom Mod HUD names */
    uint8_t *fb_ttf = NULL;
    stbtt_fontinfo fb_font;
    stbtt_fontinfo *fb_ptr = NULL;
    {
        static const char *fb_candidates[] = {
#ifdef _WIN32
            "C:\\Windows\\Fonts\\msyhbd.ttc",
#elif defined(__APPLE__)
            "/System/Library/Fonts/PingFang.ttc",
            "/System/Library/Fonts/STHeiti Medium.ttc",
            "/System/Library/Fonts/Supplemental/Songti.ttc",
#else
            "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
#endif
            NULL
        };
        for (int fi = 0; fb_candidates[fi] && !fb_ptr; ++fi) {
            FILE *ff = yyh_fopen_utf8(fb_candidates[fi], "rb");
            if (!ff) continue;
            fseek(ff, 0, SEEK_END);
            long fsz = ftell(ff);
            fseek(ff, 0, SEEK_SET);
            if (fsz > 1024) {
                fb_ttf = (uint8_t *)malloc((size_t)fsz);
                if (fb_ttf && fread(fb_ttf, 1, (size_t)fsz, ff) == (size_t)fsz) {
                    int foff = stbtt_GetFontOffsetForIndex(fb_ttf, 0);
                    if (foff >= 0 && stbtt_InitFont(&fb_font, fb_ttf, foff)) {
                        fb_ptr = &fb_font;
                    } else {
                        free(fb_ttf);
                        fb_ttf = NULL;
                    }
                } else {
                    free(fb_ttf);
                    fb_ttf = NULL;
                }
            }
            fclose(ff);
        }
    }

    g_glyph_count = 0;
    memset(g_mod_names_cp, 0, sizeof(g_mod_names_cp));
    memset(g_atlas_buf, 0, sizeof(g_atlas_buf));
    int pen_x = 2, pen_y = 2, row_h = 0;

    /* Decode optional custom Mod HUD names (UTF-8 -> codepoints) */
    for (int c = 1; c <= 11; ++c) {
        if (!g_ai.mod_name_utf8[c][0]) continue;
        yyh_utf8_to_codepoints(g_ai.mod_name_utf8[c], g_mod_names_cp[c], 8, false);
    }

    /* Pack unique character name glyphs (vanilla + custom Mod names) at 44px and 34px */
    uint32_t seen44[128], seen34[128];
    int n_seen44 = 0, n_seen34 = 0;
    for (int c = 1; c <= 11; ++c) {
        for (int k = 0; CHAR_NAMES_CP[c][k] != 0; ++k) {
            uint32_t cp = CHAR_NAMES_CP[c][k];
            bool dup = false;
            for (int s = 0; s < n_seen44; ++s) if (seen44[s] == cp) { dup = true; break; }
            if (!dup && n_seen44 < 128) {
                seen44[n_seen44++] = cp;
                atlas_pack_glyph(&font, fb_ptr, cp, 44, 4, &pen_x, &pen_y, &row_h);
            }
            if (c == 9 || c == 11) {
                bool dup34 = false;
                for (int s = 0; s < n_seen34; ++s) if (seen34[s] == cp) { dup34 = true; break; }
                if (!dup34 && n_seen34 < 128) {
                    seen34[n_seen34++] = cp;
                    atlas_pack_glyph(&font, fb_ptr, cp, 34, 3, &pen_x, &pen_y, &row_h);
                }
            }
        }
        for (int k = 0; g_mod_names_cp[c][k] != 0; ++k) {
            uint32_t cp = g_mod_names_cp[c][k];
            bool dup = false;
            for (int s = 0; s < n_seen44; ++s) if (seen44[s] == cp) { dup = true; break; }
            if (!dup && n_seen44 < 128) {
                seen44[n_seen44++] = cp;
                atlas_pack_glyph(&font, fb_ptr, cp, 44, 4, &pen_x, &pen_y, &row_h);
            }
            bool dup34 = false;
            for (int s = 0; s < n_seen34; ++s) if (seen34[s] == cp) { dup34 = true; break; }
            if (!dup34 && n_seen34 < 128) {
                seen34[n_seen34++] = cp;
                atlas_pack_glyph(&font, fb_ptr, cp, 34, 3, &pen_x, &pen_y, &row_h);
            }
        }
    }
    /* Pack 体 / 霊 at 26px */
    atlas_pack_glyph(&font, fb_ptr, 0x4F53, 26, 3, &pen_x, &pen_y, &row_h); /* 体 */
    atlas_pack_glyph(&font, fb_ptr, 0x970A, 26, 3, &pen_x, &pen_y, &row_h); /* 霊 */

    /* Pack 1P / 2P / 3P / 4P / CP / AI tags at 30px */
    static const uint32_t tag_cps[] = { '1', '2', '3', '4', 'P', 'C', 'A', 'I', 0 };
    for (int i = 0; tag_cps[i]; ++i)
        atlas_pack_glyph(&font, fb_ptr, tag_cps[i], 30, 3, &pen_x, &pen_y, &row_h);

    /* Pack crisp AI version badge, debug hitbox legend, netplay HUD, vanilla-menu OSD & HD inspector glyphs at 22px */
    static const char *badge_chars = "0123456789.ABCDEFGHIJKLMNOPQRSTUVWXYZ-+[] :_/=#|()!,";
    for (int i = 0; badge_chars[i]; ++i) {
        uint32_t cp = (uint32_t)(unsigned char)badge_chars[i];
        if (!find_glyph(cp, 22))
            atlas_pack_glyph(&font, fb_ptr, cp, 22, 2, &pen_x, &pen_y, &row_h);
    }
    static const uint32_t dbg_zh_cps[] = {
        0x653B, 0x9632, 0x53D7, 0x63A8, /* 攻 防 受 推 */
        0x5929, 0x68AF, 0x597D, 0x53CB, /* 天 梯 好 友 */
        0x76F4, 0x8FDE, 0x5C40, 0x623F, /* 直 连 局 房 */
        0x53CC, 0x5411, 0x6821, 0x9A8C, 0x901A, 0x8FC7, 0x5F02, 0x5E38, /* 双 向 校 验 通 过 异 常 */
        0x81EA, 0x52A8, 0x6258, 0x7BA1, 0x5DF2, 0x5F00, 0x542F, 0x5E2D, /* 自 动 托 管 已 开 启 席 */
        0x4F4D, 0x5C06, 0x7531, 0x63A5, 0x5207, 0x6362, 0x539F, 0x7248, /* 位 将 由 接 切 换 原 版 */
        0x6A21, 0x5F0F, 0x6682, 0x505C, 0x5373, 0x5168, 0x5458, 0x771F, /* 模 式 暂 停 即 全 员 真 */
        0x4EBA, 0x5BF9, 0x6218, 0x5F85, 0x673A, 0x8BAD, 0x7EC3, 0x6728, /* 人 对 战 待 机 训 练 木 */
        0x6869, 0x4FDD, 0x6301, 0x4E0D, 0x9526, 0x6807, 0x8D5B, 0x901F, /* 桩 保 持 不 锦 标 赛 速 */
        0x91CD, 0x5F53, 0x524D, 0x968F, 0x5173, 0x6309, 0x786E, 0x8BA4, /* 重 当 前 随 关 按 确 认 */
        0x52A0, 0x5165, 0x65B0, 0x4E3A, 0x56DE,                         /* 加 入 新 为 回 */
        0x00B7, 0 /* · */
    };
    for (int i = 0; dbg_zh_cps[i]; ++i) {
        if (!find_glyph(dbg_zh_cps[i], 22))
            atlas_pack_glyph(&font, fb_ptr, dbg_zh_cps[i], 22, 2, &pen_x, &pen_y, &row_h);
    }

    /* Pack native 64px arcade headline font (thick 6px circular cel-ink outline, zero upscale blur!) */
    static const char *net64_ascii = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ!. -:";
    for (int i = 0; net64_ascii[i]; ++i) {
        uint32_t cp = (uint32_t)(unsigned char)net64_ascii[i];
        if (!find_glyph(cp, 64))
            atlas_pack_glyph(&font, fb_ptr, cp, 64, 6, &pen_x, &pen_y, &row_h);
    }
    static const uint32_t net64_kanji[] = {
        0x52DD, 0x5229, /* 勝 利 */
        0x6557, 0x5317, /* 敗 北 */
        0x6C7A, 0x7740, /* 決 着 */
        0x5F15, 0x5206, /* 引 分 */
        0x6226, 0x95D8, 0x958B, 0x59CB, /* 戦 闘 開 始 */
        0x6700, 0x7D42, /* 最 終 */
        0x00B7, 0
    };
    for (int i = 0; net64_kanji[i]; ++i) {
        if (!find_glyph(net64_kanji[i], 64))
            atlas_pack_glyph(&font, fb_ptr, net64_kanji[i], 64, 6, &pen_x, &pen_y, &row_h);
    }

    /* Pack native 34px score & arcade subhead ASCII */
    static const char *net34_ascii = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ!. -:/()";
    for (int i = 0; net34_ascii[i]; ++i) {
        uint32_t cp = (uint32_t)(unsigned char)net34_ascii[i];
        if (!find_glyph(cp, 34))
            atlas_pack_glyph(&font, fb_ptr, cp, 34, 3, &pen_x, &pen_y, &row_h);
    }

    /* Pack native 28px CJK + ASCII subtitle font for Round/KO/Victory banners */
    static const char *net28_ascii = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ!. -:/()";
    for (int i = 0; net28_ascii[i]; ++i) {
        uint32_t cp = (uint32_t)(unsigned char)net28_ascii[i];
        if (!find_glyph(cp, 28))
            atlas_pack_glyph(&font, fb_ptr, cp, 28, 3, &pen_x, &pen_y, &row_h);
    }
    static const uint32_t net28_cjk[] = {
        0x5929, 0x68AF, 0x6392, 0x4F4D, 0x8D5B, /* 天 梯 排 位 赛 */
        0x597D, 0x53CB, 0x623F, 0x95F4, 0x8054, 0x673A, /* 好 友 房 间 联 机 */
        0x5C40, 0x57DF, 0x7F51, 0x76F4, 0x8FDE, /* 局 域 网 直 连 */
        0x7B2C, 0x51B3, 0x80DC, 0x62FF, 0x4E0B, 0x672C, 0x83B7, 0x5E73, /* 第 决 胜 拿 下 本 获 平 */
        0x6309, 0x56DE, 0x8F66, 0x7A7A, 0x683C, 0x8FD4, 0x5927, 0x5385, /* 按 回 车 空 格 返 大 厅 */
        0x79D2, 0x540E, 0x81EA, 0x52A8, 0x9000, 0x51FA, /* 秒 后 自 动 退 出 */
        0x7EC8, 0x7ED3, 0x7B97, 0x62A2, 0x5148, 0x8D62, /* 终 结 算 抢 先 赢 */
        0x6B63, 0x5728, 0x540C, 0x6B65, 0x5BF9, 0x624B, 0x6218, 0x5F00, /* 正 在 同 步 对 手 战 开 */
        0x6700, 0x7D42, 0x6C7A, 0x6226, 0x95D8, 0x958B, 0x59CB, 0x52DD, 0x8CA0, 0x7740, /* 最 終 決 戦 闘 開 始 勝 負 着 */
        0x00B7, 0 /* · */
    };
    for (int i = 0; net28_cjk[i]; ++i) {
        if (!find_glyph(net28_cjk[i], 28))
            atlas_pack_glyph(&font, fb_ptr, net28_cjk[i], 28, 3, &pen_x, &pen_y, &row_h);
    }

    /* Pack bilingual netplay notice headlines (44px), subtitles (28px), and ESC confirm / footer hints (22px) */
    atlas_pack_utf8_str(&font, fb_ptr,
                        "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 ·-:/()"
                        "同步校验异常对手连接超时已退出局联机握手",
                        44, 4, &pen_x, &pen_y, &row_h);
    atlas_pack_utf8_str(&font, fb_ptr,
                        "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789.,:/()%-·! "
                        "，。（）天梯排位赛好友联机对局中止提示第帧校验偏移本已安全不扣分"
                        "超过秒未收到数据包自动结束主动正在向结算判胜即将返回大厅未能内完成初始同步取消"
                        "再按一次确认退出中途将负",
                        28, 3, &pen_x, &pen_y, &row_h);
    atlas_pack_utf8_str(&font, fb_ptr,
                        "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789.,:/()%-·! "
                        "，。（）按回车空格立即返回大厅秒后自动退出再一次确认对局排位中途将判负对手已主动",
                        22, 2, &pen_x, &pen_y, &row_h);

    free(fb_ttf);
    free(ttf);

    glGenTextures(1, &g_tex_atlas);
    glBindTexture(GL_TEXTURE_2D, g_tex_atlas);
    glPixelStorei(GL_UNPACK_ALIGNMENT, 1);
    glTexImage2D(GL_TEXTURE_2D, 0, GL_R8, ATLAS_W, ATLAS_H, 0, GL_RED, GL_UNSIGNED_BYTE, g_atlas_buf);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
}

/* ============================================================================
 * OpenGL Resources
 * ==========================================================================*/
static GLuint g_vao = 0;
static GLuint g_prog_stage = 0;
static GLuint g_prog_stage_proc = 0;
static GLuint g_prog_stage_overlay = 0;
static GLuint g_prog_sprite = 0;
static GLuint g_prog_sprite_cel = 0;
static GLuint g_prog_bloom_ext = 0;
static GLuint g_prog_bloom_blur = 0;
static GLuint g_prog_hud = 0;
static GLuint g_prog_l4_alt = 0;
static GLuint g_prog_native = 0;
static GLuint g_prog_blit = 0;

static GLuint g_tex_l4_idx[4] = { 0, 0, 0, 0 };

static GLuint g_fbo_scene = 0, g_tex_scene = 0;
static GLuint g_fbo_sprite_hd = 0, g_tex_sprite_hd = 0;
static GLuint g_fbo_bloom[2] = { 0, 0 }, g_tex_bloom[2] = { 0, 0 };

static GLuint g_tex_native = 0;
static GLuint g_tex_live_bg = 0;
static GLuint g_tex_live_fg = 0;
static GLuint g_tex_sprite = 0;
static GLuint g_tex_bg_sprite = 0;
static GLuint g_tex_ui_sprite = 0;
static GLuint g_tex_window = 0;
static GLuint g_tex_hscroll = 0;
static GLuint g_tex_prio_a = 0;
static GLuint g_tex_prio_b = 0;

static GLuint  g_tex_stage_b[8] = { 0 };
static GLuint  g_tex_stage_a[8] = { 0 };
static GLuint  g_tex_stage_fg[8] = { 0 };
static bool    g_stage_has_mod[8] = { false };
static int     g_mod_stage_cnt = 0;
static GLuint  g_tex_portrait[12] = { 0 };
static GLuint  g_tex_portrait_proc[12] = { 0 };
static int     g_mod_portrait_cnt = 0;
static uint8_t g_live_bg_rgb[ACT_H * MD_W * 3];

/* ===================== MODULAR L4 (v4) TRUE-HD FIGHTER ENGINE ===================== */
#pragma pack(push, 1)
typedef struct {
    char     magic[4];   /* "YL42" replacement or "YS42" native-pixel skin */
    uint32_t char_bank;  /* e.g. 0x00140000 (Yusuke), 0x00220000 (YoungerToguro) */
    uint32_t count;
    uint32_t atlas_w;
    uint32_t atlas_h;
    uint32_t reserved;
} L4AtlasHdrV2;

typedef struct {
    uint64_t hash_r;
    uint64_t hash_l;
    uint16_t rom_idx;
    uint16_t md_w;
    uint16_t md_h;
    uint16_t flags;
    float    u0, v0, u1, v1;
    float    off_x, off_y;
    float    draw_w, draw_h;
} L4PoseV2;
#pragma pack(pop)

#define L4_MAX_CHARS  64
#define L4_MAX_POSES  256
#define L4_MAX_LAYERS 8
#define L4_VW  448
#define L4_VH  256
#define L4_VOX 64
#define L4_VOY 32

typedef struct {
    stbi_uc *rgba;
    int width, height;
} L4SkinAtlas;

typedef struct {
    const L4SkinAtlas *atlas;
    int u, v, width, height;
    int x, y, md_w, md_h;
    bool flip_x, flip_y;
    float opacity;
} L4SkinDraw;

typedef struct {
    bool     loaded;
    uint32_t char_bank;
    uint8_t  color_slot; /* 0 = 1P default, 1..3 = optional 2P/3P/4P alternate L4 skin */
    GLuint   textures[L4_MAX_LAYERS];
    L4SkinAtlas skins[L4_MAX_LAYERS];
    int      tex_cnt;
    int      pose_cnt;
    L4PoseV2 poses[L4_MAX_POSES];
    uint8_t  pose_tex_idx[L4_MAX_POSES];
} L4CharBank;

typedef struct {
    bool    active;
    int     char_slot;
    uint8_t tex_idx;
    int     pal_idx;
    int     vram_base;
    int     first_sat_step;
    float   rect[4];
    float   uv[4];
    float   hit_flash;
    bool    alt_remap;
    int     char_idx;
    uint8_t slot_col;
    int     idx_w;
    int     idx_h;
    float   md_map[4];
} L4SlotDraw;

typedef struct {
    bool     active;
    uint32_t bank;
    int      char_idx;
    uint16_t rom_idx;
    uint64_t hash_r;
    uint8_t  slot_col;
    bool     l4_hit;
    float    scale;
} HDInspectorSlot;

static L4CharBank      g_l4_chars[L4_MAX_CHARS];
static int             g_l4_char_cnt = 0;
static bool            g_l4_enable = true;
static L4SlotDraw      g_l4_draws[4];
static L4SkinDraw      g_l4_skin_draws[4];
static uint8_t         g_l4_sat_skin[80]; /* 0 or fighter slot + 1 */
static uint16_t        g_l4_prev_fidx[4]  = { 0, 0, 0, 0 };
static uint16_t        g_l4_prev_scale[4] = { 0x0100, 0x0100, 0x0100, 0x0100 };
static uint16_t        g_l4_prev_child_ovb[4][3];
static bool            g_l4_sat_replaced[80];
static uint8_t         g_l4_idx_buf[L4_VH * L4_VW];
static uint8_t         g_l4_idx_crop[4][320 * 192];
static char            g_loaded_pack_dirs[16][YYH_PATH_MAX];
static int             g_loaded_pack_cnt = 0;
static char            g_cli_hd_packs_u8[4096] = { 0 };
static uint32_t        g_patched_slot_mask = 0;
static bool            g_hd_inspector = false;
static HDInspectorSlot g_hd_insp[4];

/* ===================== CUSTOM STAGE MOD ENGINE (.yyhstage) ===================== */
#define STAGE_MOD_MAX_GIMMICKS 8

enum {
    GIMMICK_NONE            = 0,
    GIMMICK_HEAL_ZONE       = 1,
    GIMMICK_SPIRIT_WELL     = 2,
    GIMMICK_HAZARD_BURN     = 3,
    GIMMICK_JUMP_PAD        = 4,
    GIMMICK_LIGHTNING       = 5,
    GIMMICK_SPEED_WIND      = 6,
    GIMMICK_ICE_SLIDE       = 7,
    GIMMICK_POWER_ALTAR     = 8
};

typedef struct {
    int   type;
    char  name[48];
    float x_min;            /* Normalized 0.0..1.0 across arena width */
    float x_max;
    int   lane;             /* 0=both, 1=front, 2=back */
    int   interval_frames;  /* 0=always active; >0 periodic cycle */
    int   active_frames;    /* Active window within interval */
    float power;            /* Effect strength (HP/s, SP/s, launch vy, wind px/f, dmg) */
    float color[3];         /* RGB 0..1 visual overlay color */
    bool  active_now;
    bool  telegraph_now;
    float telegraph_pct;
} StageModGimmick;

typedef struct {
    bool     active;
    char     dir_u8[YYH_PATH_MAX];
    char     id[64];
    char     name[128];
    int      base_stage_id; /* 0..14 even */

    GLuint   tex_b;
    GLuint   tex_a;
    GLuint   tex_overlay;
    int      overlay_w;
    int      overlay_h;

    /* Visual & Weather */
    float    scroll_a_mul;
    float    scroll_b_mul;
    float    scroll_overlay_mul; /* <0 = auto (scroll_a_mul for 2048x1024 world fg, 0.0 for 1280x768 viewport) */
    bool     overlay_lock_y;     /* true = track stage floor Y via VScroll so foreground never floats with jumpers */
    float    auto_scroll_b_x;
    float    tint[3];
    float    brightness;
    float    contrast;
    float    saturation;
    float    fog_color[3];
    float    fog_strength;
    float    vignette;
    int      weather_type;
    float    weather_intensity;
    float    weather_speed;
    float    weather_color[3];
    bool     show_zone_overlays;
    bool     show_stage_banner;

    /* Audio */
    int      bgm_mode;        /* 0=vanilla, 1=mix, 2=override */
    float    bgm_volume;
    float    core_audio_mix;
    int16_t *bgm_pcm;
    size_t   bgm_frames;
    size_t   bgm_pos;

    /* Arena Physics & Global Rules */
    int      lane_mode;       /* 0=dual, 1=single_front, 2=single_back */
    float    gravity_scale;
    float    wind_force;
    float    spirit_regen;
    float    hp_regen;
    bool     hp_regen_lethal;
    int      start_sp_pct;
    bool     red_hp_mode;
    float    arena_left_pct;
    float    arena_right_pct;

    /* Interactive Terrain Gimmicks */
    StageModGimmick gimmicks[STAGE_MOD_MAX_GIMMICKS];
    int      gimmick_cnt;

    /* Live Match State */
    bool     was_battle;
    uint32_t round_frame;
    bool     calibrated;
    float    arena_center_wx;
    float    arena_half_w;
    float    cam_world_x;
    float    strike_flash;
    uint32_t trigger_count;
    float    hp_acc[4];
    float    sp_acc[4];
    float    wind_acc[4];
    int      pad_cd[4];
    int      strike_cd[4];
} StageModRuntime;

static char            g_cli_stage_mod_u8[YYH_PATH_MAX] = { 0 };
static StageModRuntime g_stage_mod;
static GLuint load_png_texture_opt(const char *path, int req_comp, GLenum wrap_mode);
static GLuint load_png_texture_opt_dim(const char *path, int req_comp, GLenum wrap_s, GLenum wrap_t, int *out_w, int *out_h);

static void stage_mod_set_defaults(StageModRuntime *sm) {
    sm->base_stage_id = 0;
    sm->scroll_a_mul = 1.0f;
    sm->scroll_b_mul = 1.0f;
    sm->scroll_overlay_mul = -1.0f;
    sm->overlay_lock_y = true;
    sm->auto_scroll_b_x = 0.0f;
    sm->tint[0] = 1.0f; sm->tint[1] = 1.0f; sm->tint[2] = 1.0f;
    sm->brightness = 1.0f;
    sm->contrast = 1.0f;
    sm->saturation = 1.0f;
    sm->fog_color[0] = 0.08f; sm->fog_color[1] = 0.10f; sm->fog_color[2] = 0.18f;
    sm->fog_strength = 0.0f;
    sm->vignette = 0.12f;
    sm->weather_type = 0;
    sm->weather_intensity = 0.65f;
    sm->weather_speed = 1.0f;
    sm->weather_color[0] = 0.85f; sm->weather_color[1] = 0.92f; sm->weather_color[2] = 1.0f;
    sm->show_zone_overlays = true;
    sm->show_stage_banner = true;
    sm->bgm_mode = 0;
    sm->bgm_volume = 0.72f;
    sm->core_audio_mix = 0.45f;
    sm->lane_mode = 0;
    sm->gravity_scale = 1.0f;
    sm->wind_force = 0.0f;
    sm->spirit_regen = 0.0f;
    sm->hp_regen = 0.0f;
    sm->hp_regen_lethal = false;
    sm->start_sp_pct = 0;
    sm->red_hp_mode = false;
    sm->arena_left_pct = 0.0f;
    sm->arena_right_pct = 1.0f;
    sm->arena_center_wx = 960.0f;
    sm->arena_half_w = 220.0f;
}

static void stage_mod_free_resources(void) {
    if (g_stage_mod.tex_b)       { glDeleteTextures(1, &g_stage_mod.tex_b);       g_stage_mod.tex_b = 0; }
    if (g_stage_mod.tex_a)       { glDeleteTextures(1, &g_stage_mod.tex_a);       g_stage_mod.tex_a = 0; }
    if (g_stage_mod.tex_overlay) { glDeleteTextures(1, &g_stage_mod.tex_overlay); g_stage_mod.tex_overlay = 0; }
    free(g_stage_mod.bgm_pcm);
    g_stage_mod.bgm_pcm = NULL;
    g_stage_mod.bgm_frames = 0;
    g_stage_mod.bgm_pos = 0;
    g_stage_mod.active = false;
}

/* Lightweight scoped JSON helpers for stage.json (zero external dependencies) */
static const char *sm_skip_ws(const char *p, const char *end) {
    while (p < end && (*p == ' ' || *p == '\t' || *p == '\r' || *p == '\n')) p++;
    return p;
}

static const char *sm_skip_value(const char *p, const char *end) {
    p = sm_skip_ws(p, end);
    if (p >= end) return end;
    if (*p == '"') {
        p++;
        while (p < end) {
            if (*p == '\\' && p + 1 < end) { p += 2; continue; }
            if (*p == '"') return p + 1;
            p++;
        }
        return end;
    }
    if (*p == '{' || *p == '[') {
        char open_c = *p, close_c = (*p == '{') ? '}' : ']';
        int depth = 1;
        p++;
        while (p < end && depth > 0) {
            if (*p == '"') { p = sm_skip_value(p, end); continue; }
            if (*p == open_c) depth++;
            else if (*p == close_c) depth--;
            p++;
        }
        return p;
    }
    while (p < end && *p != ',' && *p != '}' && *p != ']' && *p != '\r' && *p != '\n') p++;
    return p;
}

static const char *sm_find_key(const char *obj_s, const char *obj_e, const char *key) {
    const char *p = sm_skip_ws(obj_s, obj_e);
    if (p >= obj_e || *p != '{') return NULL;
    p++;
    size_t klen = strlen(key);
    while (p < obj_e) {
        p = sm_skip_ws(p, obj_e);
        if (p >= obj_e || *p == '}') return NULL;
        if (*p == ',') { p++; continue; }
        if (*p != '"') return NULL;
        const char *ks = p + 1;
        const char *ke = ks;
        while (ke < obj_e && *ke != '"') {
            if (*ke == '\\' && ke + 1 < obj_e) ke += 2;
            else ke++;
        }
        if (ke >= obj_e) return NULL;
        const char *after_k = sm_skip_ws(ke + 1, obj_e);
        if (after_k >= obj_e || *after_k != ':') return NULL;
        const char *val_s = sm_skip_ws(after_k + 1, obj_e);
        if ((size_t)(ke - ks) == klen && memcmp(ks, key, klen) == 0) {
            return val_s;
        }
        p = sm_skip_value(val_s, obj_e);
    }
    return NULL;
}

static bool sm_read_str(const char *s, const char *e, const char *key, char *out, size_t cap) {
    const char *v = sm_find_key(s, e, key);
    if (!v || v >= e || *v != '"') return false;
    v++;
    size_t i = 0;
    while (v < e && *v != '"' && i + 1 < cap) {
        if (*v == '\\' && v + 1 < e) v++;
        out[i++] = *v++;
    }
    out[i] = '\0';
    return true;
}

static bool sm_read_float(const char *s, const char *e, const char *key, float *out) {
    const char *v = sm_find_key(s, e, key);
    if (!v || v >= e) return false;
    if (*v != '-' && *v != '+' && !isdigit((unsigned char)*v) && *v != '.') return false;
    *out = (float)strtod(v, NULL);
    return true;
}

static bool sm_read_int(const char *s, const char *e, const char *key, int *out) {
    float fv = 0.0f;
    if (!sm_read_float(s, e, key, &fv)) return false;
    *out = (int)llround((double)fv);
    return true;
}

static bool sm_read_bool(const char *s, const char *e, const char *key, bool *out) {
    const char *v = sm_find_key(s, e, key);
    if (!v || v >= e) return false;
    if (strncmp(v, "true", 4) == 0 || *v == '1') { *out = true; return true; }
    if (strncmp(v, "false", 5) == 0 || *v == '0') { *out = false; return true; }
    return false;
}

static bool sm_read_rgb(const char *s, const char *e, const char *key, float out[3]) {
    const char *v = sm_find_key(s, e, key);
    if (!v || v >= e) return false;
    if (*v == '"') {
        /* Support "#RRGGBB" hex color */
        v++;
        if (v < e && *v == '#') v++;
        if (v + 6 <= e) {
            char hx[7];
            memcpy(hx, v, 6); hx[6] = '\0';
            unsigned long rgb = strtoul(hx, NULL, 16);
            out[0] = (float)((rgb >> 16) & 0xFFu) / 255.0f;
            out[1] = (float)((rgb >> 8) & 0xFFu) / 255.0f;
            out[2] = (float)(rgb & 0xFFu) / 255.0f;
            return true;
        }
        return false;
    }
    if (*v != '[') return false;
    const char *p = v + 1;
    float tmp[3] = { 1.0f, 1.0f, 1.0f };
    for (int i = 0; i < 3; ++i) {
        while (p < e && (*p == ' ' || *p == '\t' || *p == '\r' || *p == '\n' || *p == ',')) p++;
        if (p >= e || *p == ']') return false;
        char *ep = NULL;
        tmp[i] = (float)strtod(p, &ep);
        if (ep == p) return false;
        p = ep;
    }
    /* Auto-normalize 0..255 inputs vs 0..1 inputs */
    if (tmp[0] > 1.5f || tmp[1] > 1.5f || tmp[2] > 1.5f) {
        tmp[0] /= 255.0f; tmp[1] /= 255.0f; tmp[2] /= 255.0f;
    }
    out[0] = fmaxf(0.0f, fminf(2.0f, tmp[0]));
    out[1] = fmaxf(0.0f, fminf(2.0f, tmp[1]));
    out[2] = fmaxf(0.0f, fminf(2.0f, tmp[2]));
    return true;
}

static int sm_parse_weather_type(const char *w) {
    if (!w || !w[0]) return 0;
    if (_stricmp(w, "rain") == 0) return 1;
    if (_stricmp(w, "snow") == 0) return 2;
    if (_stricmp(w, "embers") == 0 || _stricmp(w, "fire") == 0) return 3;
    if (_stricmp(w, "petals") == 0 || _stricmp(w, "sakura") == 0) return 4;
    if (_stricmp(w, "spirit_orbs") == 0 || _stricmp(w, "spirit") == 0) return 5;
    if (_stricmp(w, "lightning") == 0 || _stricmp(w, "storm") == 0) return 6;
    if (_stricmp(w, "sandstorm") == 0 || _stricmp(w, "dust") == 0) return 7;
    if (_stricmp(w, "matrix_rain") == 0 || _stricmp(w, "cyber") == 0) return 8;
    return 0;
}

static int sm_parse_gimmick_type(const char *t) {
    if (!t || !t[0]) return GIMMICK_NONE;
    if (_stricmp(t, "heal_zone") == 0)        return GIMMICK_HEAL_ZONE;
    if (_stricmp(t, "spirit_well") == 0)      return GIMMICK_SPIRIT_WELL;
    if (_stricmp(t, "hazard_burn") == 0)      return GIMMICK_HAZARD_BURN;
    if (_stricmp(t, "jump_pad") == 0)         return GIMMICK_JUMP_PAD;
    if (_stricmp(t, "lightning_strike") == 0) return GIMMICK_LIGHTNING;
    if (_stricmp(t, "speed_wind") == 0)       return GIMMICK_SPEED_WIND;
    if (_stricmp(t, "ice_slide") == 0)        return GIMMICK_ICE_SLIDE;
    if (_stricmp(t, "power_altar") == 0)      return GIMMICK_POWER_ALTAR;
    return GIMMICK_NONE;
}

static bool sm_load_wav_44100_stereo(const char *path, int16_t **out_pcm, size_t *out_frames) {
    *out_pcm = NULL;
    *out_frames = 0;
    FILE *f = yyh_fopen_utf8(path, "rb");
    if (!f) return false;
    fseek(f, 0, SEEK_END);
    long fsz = ftell(f);
    fseek(f, 0, SEEK_SET);
    if (fsz < 44 || fsz > 96 * 1024 * 1024) { fclose(f); return false; }
    uint8_t *buf = (uint8_t *)malloc((size_t)fsz);
    if (!buf) { fclose(f); return false; }
    if (fread(buf, 1, (size_t)fsz, f) != (size_t)fsz) { free(buf); fclose(f); return false; }
    fclose(f);
    if (memcmp(buf, "RIFF", 4) != 0 || memcmp(buf + 8, "WAVE", 4) != 0) { free(buf); return false; }

    uint16_t audio_fmt = 0, nch = 0, bps = 0;
    uint32_t srate = 0;
    const uint8_t *data_ptr = NULL;
    uint32_t data_sz = 0;
    size_t pos = 12;
    while (pos + 8 <= (size_t)fsz) {
        uint32_t csz = *(const uint32_t *)(buf + pos + 4);
        if (pos + 8 + csz > (size_t)fsz) break;
        if (memcmp(buf + pos, "fmt ", 4) == 0 && csz >= 16) {
            audio_fmt = *(const uint16_t *)(buf + pos + 8);
            nch       = *(const uint16_t *)(buf + pos + 10);
            srate     = *(const uint32_t *)(buf + pos + 12);
            bps       = *(const uint16_t *)(buf + pos + 22);
        } else if (memcmp(buf + pos, "data", 4) == 0) {
            data_ptr = buf + pos + 8;
            data_sz  = csz;
        }
        pos += 8 + csz + (csz & 1u);
    }
    if (audio_fmt != 1 || bps != 16 || (nch != 1 && nch != 2) || srate < 8000 || srate > 96000 || !data_ptr || data_sz < 4) {
        free(buf);
        return false;
    }
    size_t src_frames = data_sz / (size_t)(nch * 2);
    if (src_frames < 16) { free(buf); return false; }
    const int16_t *src = (const int16_t *)data_ptr;
    int dst_rate = 44100;
    size_t dst_frames = (size_t)llround((double)src_frames * (double)dst_rate / (double)srate);
    if (dst_frames < 16 || dst_frames > 24 * 1024 * 1024) { free(buf); return false; }
    int16_t *pcm = (int16_t *)malloc(dst_frames * 2 * sizeof(int16_t));
    if (!pcm) { free(buf); return false; }

    double ratio = (double)srate / (double)dst_rate;
    for (size_t i = 0; i < dst_frames; ++i) {
        double sf = (double)i * ratio;
        size_t i0 = (size_t)sf;
        size_t i1 = (i0 + 1 < src_frames) ? (i0 + 1) : i0;
        double frac = sf - (double)i0;
        if (nch == 2) {
            double l = src[i0 * 2 + 0] * (1.0 - frac) + src[i1 * 2 + 0] * frac;
            double r = src[i0 * 2 + 1] * (1.0 - frac) + src[i1 * 2 + 1] * frac;
            pcm[i * 2 + 0] = (int16_t)llround(l);
            pcm[i * 2 + 1] = (int16_t)llround(r);
        } else {
            double m = src[i0] * (1.0 - frac) + src[i1] * frac;
            int16_t v = (int16_t)llround(m);
            pcm[i * 2 + 0] = v;
            pcm[i * 2 + 1] = v;
        }
    }
    free(buf);
    *out_pcm = pcm;
    *out_frames = dst_frames;
    return true;
}

static bool load_stage_mod(const char *dir_u8) {
    stage_mod_free_resources();
    if (!dir_u8 || !dir_u8[0]) return false;

    memset(&g_stage_mod, 0, sizeof(g_stage_mod));
    stage_mod_set_defaults(&g_stage_mod);
    strncpy(g_stage_mod.dir_u8, dir_u8, YYH_PATH_MAX - 1);

    char p_json[YYH_PATH_MAX], p_b[YYH_PATH_MAX], p_a[YYH_PATH_MAX], p_ov[YYH_PATH_MAX], p_bgm[YYH_PATH_MAX];
    snprintf(p_json, sizeof(p_json), "%s/stage.json", dir_u8);
    snprintf(p_b,    sizeof(p_b),    "%s/plane_b.png", dir_u8);
    snprintf(p_a,    sizeof(p_a),    "%s/plane_a.png", dir_u8);
    snprintf(p_ov,   sizeof(p_ov),   "%s/overlay.png", dir_u8);
    snprintf(p_bgm,  sizeof(p_bgm),  "%s/bgm.wav", dir_u8);

    FILE *jf = yyh_fopen_utf8(p_json, "rb");
    if (!jf) {
        fprintf(stderr, "[YYH-HD] Custom Stage Mod missing stage.json: %s\n", p_json);
        return false;
    }
    fseek(jf, 0, SEEK_END);
    long jsz = ftell(jf);
    fseek(jf, 0, SEEK_SET);
    if (jsz <= 2 || jsz > 2 * 1024 * 1024) { fclose(jf); return false; }
    char *jbuf = (char *)malloc((size_t)jsz + 1);
    if (!jbuf) { fclose(jf); return false; }
    if (fread(jbuf, 1, (size_t)jsz, jf) != (size_t)jsz) { free(jbuf); fclose(jf); return false; }
    fclose(jf);
    jbuf[jsz] = '\0';

    const char *rs = jbuf, *re = jbuf + jsz;
    sm_read_str(rs, re, "id", g_stage_mod.id, sizeof(g_stage_mod.id));
    if (!sm_read_str(rs, re, "name", g_stage_mod.name, sizeof(g_stage_mod.name))) {
        strncpy(g_stage_mod.name, g_stage_mod.id[0] ? g_stage_mod.id : "Custom Stage", sizeof(g_stage_mod.name) - 1);
    }
    sm_read_int(rs, re, "base_stage_id", &g_stage_mod.base_stage_id);
    if (g_stage_mod.base_stage_id < 0 || g_stage_mod.base_stage_id > 14 || (g_stage_mod.base_stage_id & 1))
        g_stage_mod.base_stage_id = 0;

    /* Visual block */
    const char *vis_s = sm_find_key(rs, re, "visual");
    if (vis_s && *vis_s == '{') {
        const char *vis_e = sm_skip_value(vis_s, re);
        sm_read_float(vis_s, vis_e, "scroll_a_mul", &g_stage_mod.scroll_a_mul);
        sm_read_float(vis_s, vis_e, "scroll_b_mul", &g_stage_mod.scroll_b_mul);
        sm_read_float(vis_s, vis_e, "scroll_overlay_mul", &g_stage_mod.scroll_overlay_mul);
        sm_read_bool(vis_s, vis_e, "overlay_lock_y", &g_stage_mod.overlay_lock_y);
        sm_read_float(vis_s, vis_e, "auto_scroll_b_x", &g_stage_mod.auto_scroll_b_x);
        sm_read_rgb(vis_s, vis_e, "ambient_tint", g_stage_mod.tint);
        sm_read_float(vis_s, vis_e, "brightness", &g_stage_mod.brightness);
        sm_read_float(vis_s, vis_e, "contrast", &g_stage_mod.contrast);
        sm_read_float(vis_s, vis_e, "saturation", &g_stage_mod.saturation);
        sm_read_rgb(vis_s, vis_e, "fog_color", g_stage_mod.fog_color);
        sm_read_float(vis_s, vis_e, "fog_strength", &g_stage_mod.fog_strength);
        sm_read_float(vis_s, vis_e, "vignette", &g_stage_mod.vignette);
        char wt[32] = { 0 };
        if (sm_read_str(vis_s, vis_e, "weather_type", wt, sizeof(wt)))
            g_stage_mod.weather_type = sm_parse_weather_type(wt);
        sm_read_float(vis_s, vis_e, "weather_intensity", &g_stage_mod.weather_intensity);
        sm_read_float(vis_s, vis_e, "weather_speed", &g_stage_mod.weather_speed);
        sm_read_rgb(vis_s, vis_e, "weather_color", g_stage_mod.weather_color);
        sm_read_bool(vis_s, vis_e, "show_zone_overlays", &g_stage_mod.show_zone_overlays);
        sm_read_bool(vis_s, vis_e, "show_stage_banner", &g_stage_mod.show_stage_banner);
    }

    /* Audio block */
    const char *aud_s = sm_find_key(rs, re, "audio");
    if (aud_s && *aud_s == '{') {
        const char *aud_e = sm_skip_value(aud_s, re);
        char bm[32] = { 0 };
        if (sm_read_str(aud_s, aud_e, "bgm_mode", bm, sizeof(bm))) {
            if (_stricmp(bm, "mix") == 0) g_stage_mod.bgm_mode = 1;
            else if (_stricmp(bm, "override") == 0) g_stage_mod.bgm_mode = 2;
            else g_stage_mod.bgm_mode = 0;
        }
        sm_read_float(aud_s, aud_e, "bgm_volume", &g_stage_mod.bgm_volume);
        sm_read_float(aud_s, aud_e, "core_audio_mix", &g_stage_mod.core_audio_mix);
    }

    /* Rules / Physics block */
    const char *rul_s = sm_find_key(rs, re, "rules");
    if (rul_s && *rul_s == '{') {
        const char *rul_e = sm_skip_value(rul_s, re);
        char lm[32] = { 0 };
        if (sm_read_str(rul_s, rul_e, "lane_mode", lm, sizeof(lm))) {
            if (_stricmp(lm, "single_front") == 0) g_stage_mod.lane_mode = 1;
            else if (_stricmp(lm, "single_back") == 0) g_stage_mod.lane_mode = 2;
            else g_stage_mod.lane_mode = 0;
        }
        sm_read_float(rul_s, rul_e, "gravity_scale", &g_stage_mod.gravity_scale);
        sm_read_float(rul_s, rul_e, "wind_force", &g_stage_mod.wind_force);
        sm_read_float(rul_s, rul_e, "spirit_regen", &g_stage_mod.spirit_regen);
        sm_read_float(rul_s, rul_e, "hp_regen", &g_stage_mod.hp_regen);
        sm_read_bool(rul_s, rul_e, "hp_regen_lethal", &g_stage_mod.hp_regen_lethal);
        sm_read_int(rul_s, rul_e, "start_sp_pct", &g_stage_mod.start_sp_pct);
        sm_read_bool(rul_s, rul_e, "red_hp_mode", &g_stage_mod.red_hp_mode);
        sm_read_float(rul_s, rul_e, "arena_left_pct", &g_stage_mod.arena_left_pct);
        sm_read_float(rul_s, rul_e, "arena_right_pct", &g_stage_mod.arena_right_pct);
    }

    /* Clamp physics parameters into safe bounds */
    g_stage_mod.gravity_scale   = fmaxf(0.45f, fminf(1.85f, g_stage_mod.gravity_scale));
    g_stage_mod.wind_force      = fmaxf(-3.5f, fminf(3.5f, g_stage_mod.wind_force));
    g_stage_mod.spirit_regen    = fmaxf(-25.0f, fminf(60.0f, g_stage_mod.spirit_regen));
    g_stage_mod.hp_regen        = fmaxf(-20.0f, fminf(25.0f, g_stage_mod.hp_regen));
    g_stage_mod.arena_left_pct  = fmaxf(0.0f, fminf(0.38f, g_stage_mod.arena_left_pct));
    g_stage_mod.arena_right_pct = fmaxf(0.62f, fminf(1.0f, g_stage_mod.arena_right_pct));

    /* Gimmicks array */
    const char *gim_s = sm_find_key(rs, re, "gimmicks");
    if (gim_s && *gim_s == '[') {
        const char *gim_e = sm_skip_value(gim_s, re);
        const char *p = gim_s + 1;
        while (p < gim_e && g_stage_mod.gimmick_cnt < STAGE_MOD_MAX_GIMMICKS) {
            p = sm_skip_ws(p, gim_e);
            if (p >= gim_e || *p == ']') break;
            if (*p == ',') { p++; continue; }
            if (*p != '{') { p = sm_skip_value(p, gim_e); continue; }
            const char *obj_e = sm_skip_value(p, gim_e);
            bool enabled = true;
            sm_read_bool(p, obj_e, "enabled", &enabled);
            char gt[32] = { 0 };
            sm_read_str(p, obj_e, "type", gt, sizeof(gt));
            int gtype = sm_parse_gimmick_type(gt);
            if (enabled && gtype != GIMMICK_NONE) {
                StageModGimmick *g = &g_stage_mod.gimmicks[g_stage_mod.gimmick_cnt];
                memset(g, 0, sizeof(*g));
                g->type = gtype;
                sm_read_str(p, obj_e, "name", g->name, sizeof(g->name));
                g->x_min = 0.35f; g->x_max = 0.65f;
                sm_read_float(p, obj_e, "x_min", &g->x_min);
                sm_read_float(p, obj_e, "x_max", &g->x_max);
                if (g->x_max < g->x_min) { float tmp = g->x_min; g->x_min = g->x_max; g->x_max = tmp; }
                g->x_min = fmaxf(0.0f, fminf(0.98f, g->x_min));
                g->x_max = fmaxf(g->x_min + 0.02f, fminf(1.0f, g->x_max));
                char ln[16] = { 0 };
                if (sm_read_str(p, obj_e, "lane", ln, sizeof(ln))) {
                    if (_stricmp(ln, "front") == 0) g->lane = 1;
                    else if (_stricmp(ln, "back") == 0) g->lane = 2;
                    else g->lane = 0;
                }
                g->interval_frames = 0;
                g->active_frames = 120;
                sm_read_int(p, obj_e, "interval_frames", &g->interval_frames);
                sm_read_int(p, obj_e, "active_frames", &g->active_frames);
                g->power = 12.0f;
                sm_read_float(p, obj_e, "power", &g->power);
                g->color[0] = 0.25f; g->color[1] = 0.85f; g->color[2] = 1.0f;
                if (!sm_read_rgb(p, obj_e, "color", g->color)) {
                    if (gtype == GIMMICK_HEAL_ZONE)      { g->color[0]=0.18f; g->color[1]=0.95f; g->color[2]=0.48f; }
                    else if (gtype == GIMMICK_SPIRIT_WELL){ g->color[0]=0.22f; g->color[1]=0.82f; g->color[2]=1.00f; }
                    else if (gtype == GIMMICK_HAZARD_BURN){ g->color[0]=1.00f; g->color[1]=0.32f; g->color[2]=0.08f; }
                    else if (gtype == GIMMICK_JUMP_PAD)   { g->color[0]=0.98f; g->color[1]=0.82f; g->color[2]=0.15f; }
                    else if (gtype == GIMMICK_LIGHTNING)  { g->color[0]=0.68f; g->color[1]=0.88f; g->color[2]=1.00f; }
                    else if (gtype == GIMMICK_SPEED_WIND) { g->color[0]=0.45f; g->color[1]=0.96f; g->color[2]=0.86f; }
                    else if (gtype == GIMMICK_ICE_SLIDE)  { g->color[0]=0.62f; g->color[1]=0.92f; g->color[2]=1.00f; }
                    else if (gtype == GIMMICK_POWER_ALTAR){ g->color[0]=0.95f; g->color[1]=0.24f; g->color[2]=0.90f; }
                }
                g_stage_mod.gimmick_cnt++;
            }
            p = obj_e;
        }
    }
    free(jbuf);

    /* Load textures (plane_b RGB seamless + plane_a RGBA seamless + optional foreground overlay RGBA) */
    g_stage_mod.tex_b       = load_png_texture_opt(p_b, 3, GL_REPEAT);
    g_stage_mod.tex_a       = load_png_texture_opt(p_a, 4, GL_REPEAT);
    g_stage_mod.overlay_w   = 0;
    g_stage_mod.overlay_h   = 0;
    g_stage_mod.tex_overlay = load_png_texture_opt_dim(p_ov, 4, GL_CLAMP_TO_EDGE, GL_CLAMP_TO_EDGE,
                                                       &g_stage_mod.overlay_w, &g_stage_mod.overlay_h);
    if (g_stage_mod.tex_overlay && g_stage_mod.overlay_w > 1536) {
        /* 2048x1024 seamless world-space foreground plane wraps horizontally just like Plane A/B! */
        glBindTexture(GL_TEXTURE_2D, g_stage_mod.tex_overlay);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_REPEAT);
    }

    /* Optional custom looping WAV BGM */
    if (g_stage_mod.bgm_mode > 0) {
        sm_load_wav_44100_stereo(p_bgm, &g_stage_mod.bgm_pcm, &g_stage_mod.bgm_frames);
    }

    g_stage_mod.active = true;
    printf("[YYH-HD] Loaded Custom Stage Mod: id=%s name=\"%s\" base=%02d tex=(B:%d A:%d OV:%d[%dx%d]) weather=%d gimmicks=%d bgm=%zu\n",
           g_stage_mod.id, g_stage_mod.name, g_stage_mod.base_stage_id,
           g_stage_mod.tex_b ? 1 : 0, g_stage_mod.tex_a ? 1 : 0, g_stage_mod.tex_overlay ? 1 : 0,
           g_stage_mod.overlay_w, g_stage_mod.overlay_h,
           g_stage_mod.weather_type, g_stage_mod.gimmick_cnt, g_stage_mod.bgm_frames);
    return true;
}

static void load_active_stage_mod_if_any(void) {
    char target[YYH_PATH_MAX] = { 0 };
    if (g_cli_stage_mod_u8[0]) {
        strncpy(target, g_cli_stage_mod_u8, sizeof(target) - 1);
    } else if (g_ai.stage_mod_dir_utf8[0]) {
        strncpy(target, g_ai.stage_mod_dir_utf8, sizeof(target) - 1);
    }
    if (target[0]) {
        load_stage_mod(target);
        if (g_stage_mod.active && g_ai.stage < 0)
            g_ai.stage = g_stage_mod.base_stage_id;
    }
}

static GLuint compile_shader(GLenum type, const char *src) {
    GLuint s = glCreateShader(type);
    glShaderSource(s, 1, &src, NULL);
    glCompileShader(s);
    GLint ok = 0;
    glGetShaderiv(s, GL_COMPILE_STATUS, &ok);
    if (!ok) {
        char log[2048];
        glGetShaderInfoLog(s, sizeof(log), NULL, log);
        fprintf(stderr, "[YYH-HD] Shader compile error:\n%s\n", log);
        return 0;
    }
    return s;
}

static GLuint link_program(const char *vs_src, const char *fs_src) {
    GLuint vs = compile_shader(GL_VERTEX_SHADER, vs_src);
    GLuint fs = compile_shader(GL_FRAGMENT_SHADER, fs_src);
    if (!vs || !fs) return 0;
    GLuint p = glCreateProgram();
    glAttachShader(p, vs);
    glAttachShader(p, fs);
    glLinkProgram(p);
    glDeleteShader(vs);
    glDeleteShader(fs);
    GLint ok = 0;
    glGetProgramiv(p, GL_LINK_STATUS, &ok);
    if (!ok) {
        char log[2048];
        glGetProgramInfoLog(p, sizeof(log), NULL, log);
        fprintf(stderr, "[YYH-HD] Program link error:\n%s\n", log);
        return 0;
    }
    return p;
}

static GLuint load_png_texture(const char *path, int req_comp, GLenum wrap_mode) {
    FILE *f = yyh_fopen_utf8(path, "rb");
    if (!f) {
        fprintf(stderr, "[YYH-HD] Missing asset: %s\n", path);
        return 0;
    }
    int w = 0, h = 0, comp = 0;
    stbi_uc *data = stbi_load_from_file(f, &w, &h, &comp, req_comp);
    fclose(f);
    if (!data) {
        fprintf(stderr, "[YYH-HD] Failed decoding PNG: %s\n", path);
        return 0;
    }
    GLuint tex = 0;
    glGenTextures(1, &tex);
    glBindTexture(GL_TEXTURE_2D, tex);
    glPixelStorei(GL_UNPACK_ALIGNMENT, 1);
    GLenum fmt = (req_comp == 4) ? GL_RGBA : GL_RGB;
    GLenum ifmt = (req_comp == 4) ? GL_RGBA8 : GL_RGB8;
    glTexImage2D(GL_TEXTURE_2D, 0, ifmt, w, h, 0, fmt, GL_UNSIGNED_BYTE, data);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, wrap_mode);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, wrap_mode);
    stbi_image_free(data);
    return tex;
}

static GLuint load_png_texture_opt_dim(const char *path, int req_comp, GLenum wrap_s, GLenum wrap_t, int *out_w, int *out_h) {
    if (out_w) *out_w = 0;
    if (out_h) *out_h = 0;
    FILE *f = yyh_fopen_utf8(path, "rb");
    if (!f) return 0;
    int w = 0, h = 0, comp = 0;
    stbi_uc *data = stbi_load_from_file(f, &w, &h, &comp, req_comp);
    fclose(f);
    if (!data) return 0;
    if (out_w) *out_w = w;
    if (out_h) *out_h = h;
    GLuint tex = 0;
    glGenTextures(1, &tex);
    glBindTexture(GL_TEXTURE_2D, tex);
    glPixelStorei(GL_UNPACK_ALIGNMENT, 1);
    GLenum fmt = (req_comp == 4) ? GL_RGBA : GL_RGB;
    GLenum ifmt = (req_comp == 4) ? GL_RGBA8 : GL_RGB8;
    glTexImage2D(GL_TEXTURE_2D, 0, ifmt, w, h, 0, fmt, GL_UNSIGNED_BYTE, data);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, wrap_s);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, wrap_t);
    stbi_image_free(data);
    return tex;
}

static GLuint load_png_texture_opt(const char *path, int req_comp, GLenum wrap_mode) {
    return load_png_texture_opt_dim(path, req_comp, wrap_mode, wrap_mode, NULL, NULL);
}

static int l4_find_char_by_bank_color(uint32_t bank, uint8_t color_slot) {
    for (int i = 0; i < g_l4_char_cnt; ++i) {
        if (g_l4_chars[i].loaded && g_l4_chars[i].char_bank == bank && g_l4_chars[i].color_slot == color_slot)
            return i;
    }
    return -1;
}

static int l4_find_char_by_bank(uint32_t bank) {
    return l4_find_char_by_bank_color(bank, 0);
}

static void l4_free_atlas(L4CharBank *cb, int layer) {
    if (cb->textures[layer]) glDeleteTextures(1, &cb->textures[layer]);
    cb->textures[layer] = 0;
    stbi_image_free(cb->skins[layer].rgba);
    cb->skins[layer] = (L4SkinAtlas){0};
}

static void l4_disable_all_for_bank(uint32_t bank) {
    for (int i = 0; i < g_l4_char_cnt; ++i) {
        if (g_l4_chars[i].loaded && g_l4_chars[i].char_bank == bank) {
            for (int t = 0; t < g_l4_chars[i].tex_cnt; ++t) {
                l4_free_atlas(&g_l4_chars[i], t);
            }
            g_l4_chars[i].tex_cnt = 0;
            g_l4_chars[i].pose_cnt = 0;
            g_l4_chars[i].loaded = false;
        }
    }
}

static bool l4_load_atlas(const char *path_u8, const L4AtlasHdrV2 *hdr,
                          GLuint *texture, L4SkinAtlas *skin) {
    if (memcmp(hdr->magic, "YS42", 4) != 0) {
        *texture = load_png_texture_opt(path_u8, 4, GL_CLAMP_TO_EDGE);
        return *texture != 0;
    }
    FILE *f = yyh_fopen_utf8(path_u8, "rb");
    if (!f) return false;
    int w, h, channels;
    stbi_uc *pixels = NULL;
    if (stbi_info_from_file(f, &w, &h, &channels) && w > 0 && h > 0 &&
        w <= 4096 && h <= 4096 && w == (int)hdr->atlas_w && h == (int)hdr->atlas_h) {
        rewind(f);
        pixels = stbi_load_from_file(f, &w, &h, &channels, 4);
    }
    fclose(f);
    if (!pixels) return false;
    *skin = (L4SkinAtlas){pixels, w, h};
    return true;
}

static void l4_load_char_meta_ex(const char *meta_u8, uint32_t override_bank,
                                 bool use_override_bank, int override_color) {
    /* Derive sibling atlas PNG from *_l4_meta.bin OR l4_meta.bin */
    size_t ml = strlen(meta_u8);
    if (ml < 11) return;
    char atlas_u8[YYH_PATH_MAX];
    strncpy(atlas_u8, meta_u8, sizeof(atlas_u8) - 1);
    atlas_u8[sizeof(atlas_u8) - 1] = '\0';
    char *suf = strstr(atlas_u8, "_l4_meta.bin");
    if (suf) {
        strcpy(suf, "_l4_atlas.png");
    } else {
        suf = strstr(atlas_u8, "l4_meta.bin");
        if (!suf) return;
        strcpy(suf, "l4_atlas.png");
    }

    FILE *fm = yyh_fopen_utf8(meta_u8, "rb");
    if (!fm) return;
    L4AtlasHdrV2 hdr;
    if (fread(&hdr, sizeof(hdr), 1, fm) != 1 ||
        (memcmp(hdr.magic, "YL42", 4) != 0 &&
         (use_override_bank || memcmp(hdr.magic, "YS42", 4) != 0)) ||
        hdr.count == 0 || hdr.count > L4_MAX_POSES) {
        fclose(fm);
        return;
    }
    L4PoseV2 tmp_poses[L4_MAX_POSES];
    int n_read = (int)fread(tmp_poses, sizeof(L4PoseV2), hdr.count, fm);
    fclose(fm);
    if (n_read <= 0) return;

    uint32_t eff_bank = use_override_bank ? override_bank : hdr.char_bank;
    uint8_t color_slot = (uint8_t)(hdr.reserved & 3u);
    if (override_color >= 0 && override_color <= 3) {
        color_slot = (uint8_t)override_color;
    } else {
        if (strstr(meta_u8, "_p2_l4_meta.bin") || strstr(meta_u8, "p2_l4_meta.bin")) color_slot = 1;
        else if (strstr(meta_u8, "_p3_l4_meta.bin") || strstr(meta_u8, "p3_l4_meta.bin")) color_slot = 2;
        else if (strstr(meta_u8, "_p4_l4_meta.bin") || strstr(meta_u8, "p4_l4_meta.bin")) color_slot = 3;
    }

    /* Check if higher-priority pack already loaded this (bank, color_slot): merge ONLY unpatched poses! */
    int existing_idx = l4_find_char_by_bank_color(eff_bank, color_slot);
    if (existing_idx >= 0) {
        L4CharBank *cb = &g_l4_chars[existing_idx];
        if (cb->tex_cnt >= L4_MAX_LAYERS || cb->pose_cnt >= L4_MAX_POSES) return;
        int to_add_idx[L4_MAX_POSES];
        int add_cnt = 0;
        for (int i = 0; i < n_read; ++i) {
            bool dup = false;
            for (int j = 0; j < cb->pose_cnt; ++j) {
                if ((tmp_poses[i].rom_idx != 0 && cb->poses[j].rom_idx == tmp_poses[i].rom_idx) ||
                    (tmp_poses[i].hash_r != 0 && cb->poses[j].hash_r == tmp_poses[i].hash_r)) {
                    dup = true;
                    break;
                }
            }
            if (!dup && cb->pose_cnt + add_cnt < L4_MAX_POSES) {
                to_add_idx[add_cnt++] = i;
            }
        }
        if (add_cnt == 0) return;
        int t_idx = cb->tex_cnt;
        if (!l4_load_atlas(atlas_u8, &hdr, &cb->textures[t_idx], &cb->skins[t_idx])) return;
        cb->tex_cnt++;
        for (int k = 0; k < add_cnt; ++k) {
            int p = cb->pose_cnt++;
            cb->poses[p] = tmp_poses[to_add_idx[k]];
            cb->pose_tex_idx[p] = (uint8_t)t_idx;
        }
        printf("[YYH-HD] Mod Pack L4 Fighter merged +%d fallback poses (bank=0x%08X, col=%u, total=%d)\n",
               add_cnt, cb->char_bank, (unsigned)cb->color_slot, cb->pose_cnt);
        return;
    }

    /* Allocate new L4CharBank slot (reuse any disabled slot first) */
    int dst_idx = -1;
    for (int i = 0; i < g_l4_char_cnt; ++i) {
        if (!g_l4_chars[i].loaded) { dst_idx = i; break; }
    }
    if (dst_idx < 0) {
        if (g_l4_char_cnt >= L4_MAX_CHARS) return;
        dst_idx = g_l4_char_cnt++;
    }

    GLuint tex = 0;
    L4SkinAtlas skin = {0};
    if (!l4_load_atlas(atlas_u8, &hdr, &tex, &skin)) return;
    L4CharBank *cb = &g_l4_chars[dst_idx];
    memset(cb, 0, sizeof(*cb));
    cb->textures[0] = tex;
    cb->skins[0] = skin;
    cb->tex_cnt = 1;
    cb->char_bank = eff_bank;
    cb->color_slot = color_slot;
    cb->pose_cnt = n_read;
    for (int i = 0; i < n_read; ++i) {
        cb->poses[i] = tmp_poses[i];
        cb->pose_tex_idx[i] = 0;
    }
    cb->loaded = true;
    printf("[YYH-HD] Mod Pack L4 Fighter loaded (bank=0x%08X, col=%u, %d poses)\n",
           cb->char_bank, (unsigned)cb->color_slot, cb->pose_cnt);
}

static void l4_load_char_meta(const char *meta_u8) {
    l4_load_char_meta_ex(meta_u8, 0, false, -1);
}

static void l4_scan_meta_cb(const char *full_path_u8, void *ud) {
    (void)ud;
    l4_load_char_meta(full_path_u8);
}

static void l4_scan_fighters_dir(const char *fdir_u8) {
    yyh_scan_dir_suffix(fdir_u8, "_l4_meta.bin", l4_scan_meta_cb, NULL);
}

static void record_loaded_pack_dir(const char *pack_dir) {
    if (!pack_dir || !pack_dir[0] || g_loaded_pack_cnt >= 16) return;
    for (int i = 0; i < g_loaded_pack_cnt; ++i) {
        if (_stricmp(g_loaded_pack_dirs[i], pack_dir) == 0) return;
    }
    strncpy(g_loaded_pack_dirs[g_loaded_pack_cnt], pack_dir, YYH_PATH_MAX - 1);
    g_loaded_pack_dirs[g_loaded_pack_cnt][YYH_PATH_MAX - 1] = '\0';
    g_loaded_pack_cnt++;
}

static void load_one_hd_pack(const char *pack_dir) {
    if (!pack_dir || !pack_dir[0]) return;
    record_loaded_pack_dir(pack_dir);
    char p_a[YYH_PATH_MAX], p_b[YYH_PATH_MAX], p_p[YYH_PATH_MAX], p_f[YYH_PATH_MAX];

    /* 1. Optional Stages — independent per-plane override across stacked packs! */
    for (int s = 0; s < 8; ++s) {
        if (!g_tex_stage_b[s]) {
            snprintf(p_b, sizeof(p_b), "%s/stages/stage_%02d_plane_b.png", pack_dir, s * 2);
            GLuint tb = load_png_texture_opt(p_b, 3, GL_REPEAT);
            if (tb) g_tex_stage_b[s] = tb;
        }
        if (!g_tex_stage_a[s]) {
            snprintf(p_a, sizeof(p_a), "%s/stages/stage_%02d_plane_a.png", pack_dir, s * 2);
            GLuint ta = load_png_texture_opt(p_a, 4, GL_REPEAT);
            if (ta) g_tex_stage_a[s] = ta;
        }
        if (!g_tex_stage_fg[s]) {
            char p_fg[YYH_PATH_MAX];
            snprintf(p_fg, sizeof(p_fg), "%s/stages/stage_%02d_fg.png", pack_dir, s * 2);
            GLuint tfg = load_png_texture_opt_dim(p_fg, 4, GL_REPEAT, GL_CLAMP_TO_EDGE, NULL, NULL);
            if (tfg) g_tex_stage_fg[s] = tfg;
        }
    }

    /* 2. Optional Portraits (per-character override: missing portraits stay Procedural 4x ROM Portraits!) */
    for (int c = 1; c <= 11; ++c) {
        if (g_tex_portrait[c]) continue;
        snprintf(p_p, sizeof(p_p), "%s/portraits/portrait_%02d.png", pack_dir, c);
        GLuint tp = load_png_texture_opt(p_p, 4, GL_CLAMP_TO_EDGE);
        if (tp) {
            g_tex_portrait[c] = tp;
            g_mod_portrait_cnt++;
        }
    }

    /* 3. Optional L4 True-HD Fighters (auto-discovered *_l4_meta.bin in <pack>/fighters/ or <pack>/) */
    snprintf(p_f, sizeof(p_f), "%s/fighters", pack_dir);
    l4_scan_fighters_dir(p_f);
    l4_scan_fighters_dir(pack_dir);
}

static void load_hd_pack_list(const char *semi_list) {
    if (!semi_list || !semi_list[0]) return;
    char buf[4096];
    strncpy(buf, semi_list, sizeof(buf) - 1);
    buf[sizeof(buf) - 1] = '\0';
    char *p = buf;
    while (*p) {
        while (*p == ';' || *p == ' ' || *p == '\t') p++;
        if (!*p) break;
        char *end = p;
        while (*end && *end != ';') end++;
        char saved = *end;
        *end = '\0';
        size_t n = strlen(p);
        while (n > 0 && (p[n - 1] == ' ' || p[n - 1] == '\t' || p[n - 1] == '\\' || p[n - 1] == '/'))
            p[--n] = '\0';
        if (n > 0) load_one_hd_pack(p);
        p = saved ? (end + 1) : end;
    }
}

static void finalize_stage_mod_flags(void) {
    g_mod_stage_cnt = 0;
    for (int s = 0; s < 8; ++s) {
        if (g_tex_stage_b[s] && g_tex_stage_a[s]) {
            g_stage_has_mod[s] = true;
            g_mod_stage_cnt++;
        } else {
            g_stage_has_mod[s] = false;
        }
    }
}

static void load_hd_mod_packs(void) {
    g_loaded_pack_cnt = 0;
    /* 0. Packs passed via explicit CLI flag (`--hd-packs dir1;dir2`) */
    if (g_cli_hd_packs_u8[0]) load_hd_pack_list(g_cli_hd_packs_u8);
    /* 1. Packs passed via launcher AI/Replay config (`hd_packs=dir1;dir2`) */
    if (g_ai.hd_packs_utf8[0]) load_hd_pack_list(g_ai.hd_packs_utf8);
    /* 2. Packs passed via environment variable (`YYH_HD_PACKS=dir1;dir2`) */
    char env_buf[4096];
    if (yyh_getenv_utf8("YYH_HD_PACKS", env_buf, sizeof(env_buf))) load_hd_pack_list(env_buf);

    /* 3. Legacy standalone L4 directory env (`YYH_L4_DIR`) */
    if (yyh_getenv_utf8("YYH_L4_DIR", env_buf, sizeof(env_buf))) l4_scan_fighters_dir(env_buf);

    /* 4. Optional local fallback inside hd_client/assets (only if user placed files manually) */
    load_one_hd_pack(g_client_dir);
    finalize_stage_mod_flags();
    load_active_stage_mod_if_any();

    const char *en = getenv("YYH_L4_DEFAULT");
    if (en && en[0] == '0') g_l4_enable = false;

    int active_l4 = 0;
    for (int i = 0; i < g_l4_char_cnt; ++i) if (g_l4_chars[i].loaded) active_l4++;
    printf("[YYH-HD] Active HD Layers: Stages=%d/8 (%s) | Portraits=%d/11 (%s) | L4 Fighters=%d (%s)\n",
           g_mod_stage_cnt, g_mod_stage_cnt > 0 ? "Mod Pack + Procedural" : "Built-in Procedural HD-2D",
           g_mod_portrait_cnt, g_mod_portrait_cnt > 0 ? "Mod Pack + Procedural" : "Built-in Procedural 4x ROM",
           active_l4, active_l4 > 0 ? "L4 True-HD Active [F7]" : "Built-in Cel-4x GPU [F6]");
}

/* Bind independent HD portraits & L4 fighter atlases for Custom .yyhchar / Vanilla-Mod fighters!
 * Scans enabled HD packs in priority order for `custom_fighters/<mod_id>/portrait.png` and
 * `custom_fighters/<mod_id>/{l4_meta.bin,p2_l4_meta.bin,p3_l4_meta.bin,p4_l4_meta.bin}` and
 * binds them dynamically onto whichever ROM slot (`slot_bank`) the mod was mounted into! */
static void apply_custom_fighter_hd_packs(uint32_t patched_slot_mask) {
    for (int c = 1; c <= 11; ++c) {
        bool is_patched = (patched_slot_mask & (1u << c)) != 0;
        bool has_mod_id = (g_ai.mod_id_utf8[c][0] != '\0');
        if (!is_patched && !has_mod_id) continue;

        uint32_t slot_bank = 0x000E0000u + (uint32_t)(c - 1) * 0x00020000u;
        const char *mod_id = g_ai.mod_id_utf8[c];

        /* Check if any enabled pack provides custom portrait / L4 for this mod_id */
        GLuint custom_port = 0;
        bool has_custom_l4 = false;
        if (has_mod_id) {
            for (int pi = 0; pi < g_loaded_pack_cnt; ++pi) {
                char cf_dir[YYH_PATH_MAX], pp[YYH_PATH_MAX], pm[YYH_PATH_MAX];
                snprintf(cf_dir, sizeof(cf_dir), "%s/custom_fighters/%s", g_loaded_pack_dirs[pi], mod_id);
                if (!custom_port) {
                    snprintf(pp, sizeof(pp), "%s/portrait.png", cf_dir);
                    custom_port = load_png_texture_opt(pp, 4, GL_CLAMP_TO_EDGE);
                }
                snprintf(pm, sizeof(pm), "%s/l4_meta.bin", cf_dir);
                FILE *tf = yyh_fopen_utf8(pm, "rb");
                if (tf) { fclose(tf); has_custom_l4 = true; }
            }
        }

        /* Portrait: patched slots ALWAYS clear vanilla portrait so patched ROM portrait shows unless custom HD exists */
        if (is_patched || custom_port) {
            if (g_tex_portrait[c]) {
                glDeleteTextures(1, &g_tex_portrait[c]);
                g_tex_portrait[c] = 0;
            }
            if (custom_port) {
                g_tex_portrait[c] = custom_port;
                printf("[YYH-HD] Custom Mod Portrait loaded: slot=%d mod_id=%s\n", c, mod_id);
            }
        }

        /* L4 Fighter: patched slots clear vanilla L4; custom_fighters/<mod_id>/ overrides dynamically! */
        if (is_patched || has_custom_l4) {
            l4_disable_all_for_bank(slot_bank);
            if (has_mod_id) {
                static const char *cf_names[4] = {
                    "l4_meta.bin", "p2_l4_meta.bin", "p3_l4_meta.bin", "p4_l4_meta.bin"
                };
                for (int pi = 0; pi < g_loaded_pack_cnt; ++pi) {
                    for (int ci = 0; ci < 4; ++ci) {
                        char pm[YYH_PATH_MAX];
                        snprintf(pm, sizeof(pm), "%s/custom_fighters/%s/%s",
                                 g_loaded_pack_dirs[pi], mod_id, cf_names[ci]);
                        l4_load_char_meta_ex(pm, slot_bank, true, ci);
                    }
                }
            }
        }
    }
}

static void reload_hd_mod_packs(void) {
    for (int s = 0; s < 8; ++s) {
        if (g_tex_stage_b[s])  { glDeleteTextures(1, &g_tex_stage_b[s]);  g_tex_stage_b[s]  = 0; }
        if (g_tex_stage_a[s])  { glDeleteTextures(1, &g_tex_stage_a[s]);  g_tex_stage_a[s]  = 0; }
        if (g_tex_stage_fg[s]) { glDeleteTextures(1, &g_tex_stage_fg[s]); g_tex_stage_fg[s] = 0; }
        g_stage_has_mod[s] = false;
    }
    g_mod_stage_cnt = 0;
    for (int c = 1; c <= 11; ++c) {
        if (g_tex_portrait[c]) { glDeleteTextures(1, &g_tex_portrait[c]); g_tex_portrait[c] = 0; }
    }
    g_mod_portrait_cnt = 0;
    for (int i = 0; i < g_l4_char_cnt; ++i) {
        for (int t = 0; t < g_l4_chars[i].tex_cnt; ++t) {
            l4_free_atlas(&g_l4_chars[i], t);
        }
    }
    memset(g_l4_chars, 0, sizeof(g_l4_chars));
    g_l4_char_cnt = 0;
    load_hd_mod_packs();
    apply_custom_fighter_hd_packs(g_patched_slot_mask);
    printf("[YYH-HD] Hot-Reloaded all HD Mod Packs! (Ctrl+F7)\n");
}

/* Synthesize all 11 32x32 HUD portraits LIVE from the user's own loaded Mega Drive ROM
 * (0x260000 + (c-1)*512, 4bpp packed column-major 4x4 tiles, P1 palette from 0x00FCB8)
 * so base distribution requires ZERO copyrighted portrait image files! */
static void build_procedural_rom_portraits(const uint8_t *rom, size_t rom_sz) {
    if (!rom || rom_sz < 0x261600u) return;
    for (int c = 1; c <= 11; ++c) {
        int ci = c - 1;
        uint32_t pal_off = ((uint32_t)rom[0x00FCB8 + ci * 4 + 0] << 24) |
                           ((uint32_t)rom[0x00FCB8 + ci * 4 + 1] << 16) |
                           ((uint32_t)rom[0x00FCB8 + ci * 4 + 2] << 8)  |
                           ((uint32_t)rom[0x00FCB8 + ci * 4 + 3]);
        if (pal_off + 32u > rom_sz) continue;
        uint8_t pal[16][3];
        for (int i = 0; i < 16; ++i) {
            uint16_t w = (uint16_t)(((uint16_t)rom[pal_off + i * 2] << 8) | rom[pal_off + i * 2 + 1]);
            pal[i][0] = (uint8_t)(((w >> 1) & 7) * 36);
            pal[i][1] = (uint8_t)(((w >> 5) & 7) * 36);
            pal[i][2] = (uint8_t)(((w >> 9) & 7) * 36);
        }
        /* Clean deep royal-indigo backdrop behind transparent index 0 (matches classic YYH HUD card) */
        pal[0][0] = 56; pal[0][1] = 26; pal[0][2] = 124;

        uint8_t rgba[32 * 32 * 4];
        uint32_t base = 0x260000u + (uint32_t)ci * 512u;
        for (int tx = 0; tx < 4; ++tx) {
            for (int ty = 0; ty < 4; ++ty) {
                const uint8_t *td = rom + base + (uint32_t)(tx * 4 + ty) * 32u;
                for (int r = 0; r < 8; ++r) {
                    for (int col = 0; col < 4; ++col) {
                        uint8_t b = td[r * 4 + col];
                        uint8_t p0 = b >> 4, p1 = b & 0xF;
                        int yy = ty * 8 + r;
                        int xx = tx * 8 + col * 2;
                        uint8_t *d0 = &rgba[(yy * 32 + xx) * 4];
                        d0[0] = pal[p0][0]; d0[1] = pal[p0][1]; d0[2] = pal[p0][2]; d0[3] = 255;
                        uint8_t *d1 = d0 + 4;
                        d1[0] = pal[p1][0]; d1[1] = pal[p1][1]; d1[2] = pal[p1][2]; d1[3] = 255;
                    }
                }
            }
        }
        GLuint tex = 0;
        glGenTextures(1, &tex);
        glBindTexture(GL_TEXTURE_2D, tex);
        glPixelStorei(GL_UNPACK_ALIGNMENT, 1);
        glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA8, 32, 32, 0, GL_RGBA, GL_UNSIGNED_BYTE, rgba);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
        g_tex_portrait_proc[c] = tex;
    }
}

/* Cached RGB888 fighter palettes extracted directly from the user's loaded ROM (including any
 * volatile in-RAM .yyhpatch Character Mod):
 *   - g_rom_char_pals[1..11][0..3] : per-character 1P..4P CRAM palettes via 0x00FCB8 pointer table
 *   - g_rom_shared_pals[0..7]      : Treasure's 8 universal 4P palettes (color 4..11) @ 0x00283CC0
 *   - g_rom_char_best_p4[1..11]    : highest-contrast 4th color index (3 for custom mods with valid
 *                                    distinct p4; otherwise best shared palette 4..11 for vanilla chars)
 */
static uint8_t g_rom_char_pals[12][4][16][3];
static uint8_t g_rom_shared_pals[8][16][3];
static uint8_t g_rom_char_best_p4[12] = { 4, 11, 6, 9, 7, 4, 8, 5, 11, 9, 7, 5 };
static bool    g_rom_pals_loaded = false;

static void decode_rom_pal16(const uint8_t *src, uint8_t out[16][3]) {
    static const uint8_t lut36[8] = { 0, 36, 73, 109, 146, 182, 219, 255 };
    for (int i = 0; i < 16; ++i) {
        uint16_t w = (uint16_t)(((uint16_t)src[i * 2] << 8) | src[i * 2 + 1]);
        out[i][0] = lut36[(w >> 1) & 7];
        out[i][1] = lut36[(w >> 5) & 7];
        out[i][2] = lut36[(w >> 9) & 7];
    }
}

static int rom_pal_outfit_dist(const uint8_t a[16][3], const uint8_t b[16][3]) {
    int d = 0;
    for (int i = 6; i <= 13; ++i) {
        d += abs((int)a[i][0] - (int)b[i][0]) +
             abs((int)a[i][1] - (int)b[i][1]) +
             abs((int)a[i][2] - (int)b[i][2]);
    }
    return d;
}

static void load_rom_fighter_palettes(const uint8_t *rom, size_t rom_sz, uint32_t patched_slot_mask) {
    memset(g_rom_char_pals, 0, sizeof(g_rom_char_pals));
    memset(g_rom_shared_pals, 0, sizeof(g_rom_shared_pals));
    g_rom_pals_loaded = false;
    if (!rom || rom_sz < 0x283DC0u) return;

    for (int s = 0; s < 8; ++s) {
        decode_rom_pal16(rom + 0x283CC0u + (size_t)s * 32u, g_rom_shared_pals[s]);
    }

    int loaded_chars = 0;
    for (int c = 1; c <= 11; ++c) {
        int ci = c - 1;
        uint32_t pal_off = ((uint32_t)rom[0x00FCB8u + (size_t)ci * 4u + 0] << 24) |
                           ((uint32_t)rom[0x00FCB8u + (size_t)ci * 4u + 1] << 16) |
                           ((uint32_t)rom[0x00FCB8u + (size_t)ci * 4u + 2] << 8)  |
                           ((uint32_t)rom[0x00FCB8u + (size_t)ci * 4u + 3]);
        if (pal_off + 128u > rom_sz) continue;
        for (int p = 0; p < 4; ++p) {
            decode_rom_pal16(rom + pal_off + (size_t)p * 32u, g_rom_char_pals[c][p]);
        }
        loaded_chars++;

        /* Use Character Studio custom p4 (index 3) for any modded fighter slot when valid & distinct;
         * for vanilla fighters (where Pal 3 is an effect/duplicate palette), pick the official
         * Treasure shared palette (4..11 @ 0x283CC0) with maximum contrast against Pal 0..2. */
        bool skin_ok = true;
        for (int idx = 14; idx <= 15; ++idx) {
            for (int ch = 0; ch < 3; ++ch) {
                if (abs((int)g_rom_char_pals[c][3][idx][ch] - (int)g_rom_char_pals[c][0][idx][ch]) > 36)
                    skin_ok = false;
            }
        }
        int p3_min_d = 999999;
        for (int k = 0; k < 3; ++k) {
            int d = rom_pal_outfit_dist(g_rom_char_pals[c][3], g_rom_char_pals[c][k]);
            if (d < p3_min_d) p3_min_d = d;
        }
        if ((patched_slot_mask & (1u << c)) && skin_ok && p3_min_d >= 250) {
            g_rom_char_best_p4[c] = 3;
        } else {
            int best_sh = 0;
            int best_d  = -1;
            for (int sh = 0; sh < 8; ++sh) {
                int md = 999999;
                for (int k = 0; k < 3; ++k) {
                    int d = rom_pal_outfit_dist(g_rom_shared_pals[sh], g_rom_char_pals[c][k]);
                    if (d < md) md = d;
                }
                if (md > best_d) { best_d = md; best_sh = sh; }
            }
            g_rom_char_best_p4[c] = (uint8_t)(4 + best_sh);
        }
    }
    g_rom_pals_loaded = (loaded_chars == 11);
}

static void resolve_rom_fighter_pal(int cidx, uint8_t color_code, uint8_t out[16][3]) {
    if (color_code >= 4u) {
        memcpy(out, g_rom_shared_pals[(color_code - 4u) & 7u], 16 * 3);
    } else if (cidx >= 1 && cidx <= 11) {
        memcpy(out, g_rom_char_pals[cidx][color_code & 3u], 16 * 3);
    } else {
        memcpy(out, g_rom_shared_pals[0], 16 * 3);
    }
}

/* Assign distinct palette codes to duplicate characters across all 4 M68K fighter slots.
 * Visits hardware CRAM slots (0=Pal1, 1=Pal2, 3=Pal3) before Slot 2 (virtual 4th palette in HD-2D)
 * so native MD / CRT / Raw modes always receive the 3 authentic character palettes 0, 1, 2,
 * while HD-2D gives all 4 fighters 4 maximally contrasting palettes! */
static void ai_assign_distinct_palettes(const int chars[4], uint8_t pals[4]) {
    static const int ORDER[4] = { 0, 1, 3, 2 };
    int count_by_char[12] = { 0 };
    for (int s = 0; s < 4; ++s) pals[s] = 0;
    for (int k = 0; k < 4; ++k) {
        int s = ORDER[k];
        int c = chars[s];
        if (c < 1 || c > 11) continue;
        int occ = count_by_char[c]++;
        if (occ < 3) pals[s] = (uint8_t)occ;
        else         pals[s] = g_rom_char_best_p4[c];
    }
}

static bool init_gl_resources(void) {
    glGenVertexArrays(1, &g_vao);
    glBindVertexArray(g_vao);

    g_prog_stage         = link_program(VS_FULLSCREEN,     FS_STAGE);
    g_prog_stage_proc    = link_program(VS_FULLSCREEN,     FS_STAGE_PROC);
    g_prog_stage_overlay = link_program(VS_FULLSCREEN,     FS_STAGE_OVERLAY);
    g_prog_sprite        = link_program(VS_FULLSCREEN,     FS_SPRITE_XBRZ);
    g_prog_sprite_cel    = link_program(VS_FULLSCREEN_FBO, FS_SPRITE_CEL);
    g_prog_bloom_ext     = link_program(VS_FULLSCREEN,     FS_BLOOM_EXTRACT);
    g_prog_bloom_blur    = link_program(VS_FULLSCREEN_FBO, FS_BLOOM_BLUR);
    g_prog_hud           = link_program(VS_QUAD,           FS_HUD_QUAD);
    g_prog_l4_alt        = link_program(VS_QUAD_ALT,       FS_L4_ALT);
    g_prog_native        = link_program(VS_FULLSCREEN,     FS_NATIVE);
    g_prog_blit          = link_program(VS_FULLSCREEN_FBO, FS_BLIT);

    if (!g_prog_stage || !g_prog_stage_proc || !g_prog_stage_overlay || !g_prog_sprite || !g_prog_sprite_cel ||
        !g_prog_bloom_ext || !g_prog_bloom_blur || !g_prog_hud || !g_prog_l4_alt || !g_prog_native || !g_prog_blit)
        return false;

    /* Scene FBO (1280x768 RGBA8) */
    glGenFramebuffers(1, &g_fbo_scene);
    glGenTextures(1, &g_tex_scene);
    glBindTexture(GL_TEXTURE_2D, g_tex_scene);
    glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA8, VIRT_W, VIRT_H, 0, GL_RGBA, GL_UNSIGNED_BYTE, NULL);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
    glBindFramebuffer(GL_FRAMEBUFFER, g_fbo_scene);
    glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, g_tex_scene, 0);
    if (glCheckFramebufferStatus(GL_FRAMEBUFFER) != GL_FRAMEBUFFER_COMPLETE) return false;

    /* Intermediate HD Sprite FBO (1280x768 RGBA8 for 2-Pass xBRZ-4x -> Anime4K Cel-Ink Refinement) */
    glGenFramebuffers(1, &g_fbo_sprite_hd);
    glGenTextures(1, &g_tex_sprite_hd);
    glBindTexture(GL_TEXTURE_2D, g_tex_sprite_hd);
    glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA8, VIRT_W, VIRT_H, 0, GL_RGBA, GL_UNSIGNED_BYTE, NULL);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
    glBindFramebuffer(GL_FRAMEBUFFER, g_fbo_sprite_hd);
    glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, g_tex_sprite_hd, 0);
    if (glCheckFramebufferStatus(GL_FRAMEBUFFER) != GL_FRAMEBUFFER_COMPLETE) return false;

    /* Ping-pong Bloom FBOs (320x192 RGBA16F) */
    for (int i = 0; i < 2; ++i) {
        glGenFramebuffers(1, &g_fbo_bloom[i]);
        glGenTextures(1, &g_tex_bloom[i]);
        glBindTexture(GL_TEXTURE_2D, g_tex_bloom[i]);
        glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA16F, MD_W, ACT_H, 0, GL_RGBA, GL_FLOAT, NULL);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
        glBindFramebuffer(GL_FRAMEBUFFER, g_fbo_bloom[i]);
        glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, g_tex_bloom[i], 0);
        if (glCheckFramebufferStatus(GL_FRAMEBUFFER) != GL_FRAMEBUFFER_COMPLETE) return false;
    }
    glBindFramebuffer(GL_FRAMEBUFFER, 0);

    /* Dynamic streaming textures */
    glPixelStorei(GL_UNPACK_ALIGNMENT, 1);

    glGenTextures(1, &g_tex_native);
    glBindTexture(GL_TEXTURE_2D, g_tex_native);
    glTexImage2D(GL_TEXTURE_2D, 0, GL_RGB8, MD_W, MD_H, 0, GL_RGB, GL_UNSIGNED_BYTE, NULL);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);

    glGenTextures(1, &g_tex_sprite);
    glBindTexture(GL_TEXTURE_2D, g_tex_sprite);
    glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA8, MD_W, ACT_H, 0, GL_RGBA, GL_UNSIGNED_BYTE, NULL);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);

    glGenTextures(1, &g_tex_bg_sprite);
    glBindTexture(GL_TEXTURE_2D, g_tex_bg_sprite);
    glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA8, MD_W, ACT_H, 0, GL_RGBA, GL_UNSIGNED_BYTE, NULL);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);

    glGenTextures(1, &g_tex_ui_sprite);
    glBindTexture(GL_TEXTURE_2D, g_tex_ui_sprite);
    glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA8, MD_W, ACT_H, 0, GL_RGBA, GL_UNSIGNED_BYTE, NULL);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);

    glGenTextures(1, &g_tex_window);
    glBindTexture(GL_TEXTURE_2D, g_tex_window);
    glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA8, MD_W, 48, 0, GL_RGBA, GL_UNSIGNED_BYTE, NULL);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);

    glGenTextures(1, &g_tex_hscroll);
    glBindTexture(GL_TEXTURE_2D, g_tex_hscroll);
    glTexImage2D(GL_TEXTURE_2D, 0, GL_RG32F, MD_H, 1, 0, GL_RG, GL_FLOAT, NULL);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);

    glGenTextures(1, &g_tex_prio_a);
    glBindTexture(GL_TEXTURE_2D, g_tex_prio_a);
    glTexImage2D(GL_TEXTURE_2D, 0, GL_R8, 64, 32, 0, GL_RED, GL_UNSIGNED_BYTE, NULL);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_REPEAT);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_REPEAT);

    glGenTextures(1, &g_tex_prio_b);
    glBindTexture(GL_TEXTURE_2D, g_tex_prio_b);
    glTexImage2D(GL_TEXTURE_2D, 0, GL_R8, 64, 32, 0, GL_RED, GL_UNSIGNED_BYTE, NULL);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_REPEAT);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_REPEAT);

    /* Per-slot 320x192 R8 live MD CRAM index textures for real-time 2P/3P/4P L4 GPU palette remapping */
    glGenTextures(4, g_tex_l4_idx);
    for (int i = 0; i < 4; ++i) {
        glBindTexture(GL_TEXTURE_2D, g_tex_l4_idx[i]);
        glTexImage2D(GL_TEXTURE_2D, 0, GL_R8, MD_W, ACT_H, 0, GL_RED, GL_UNSIGNED_BYTE, NULL);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
    }

    /* Live VDP Plane B + Plane A RGB8 texture + Foreground pri=1 RGBA8 occluder texture for Procedural HD-2D */
    glGenTextures(1, &g_tex_live_bg);
    glBindTexture(GL_TEXTURE_2D, g_tex_live_bg);
    glTexImage2D(GL_TEXTURE_2D, 0, GL_RGB8, MD_W, ACT_H, 0, GL_RGB, GL_UNSIGNED_BYTE, NULL);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);

    glGenTextures(1, &g_tex_live_fg);
    glBindTexture(GL_TEXTURE_2D, g_tex_live_fg);
    glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA8, MD_W, ACT_H, 0, GL_RGBA, GL_UNSIGNED_BYTE, NULL);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);

    /* Load optional Modular HD Mod Packs (stages / portraits / L4 fighters);
     * zero packs installed -> 100% copyright-clean Built-in Procedural HD-2D! */
    stbi_set_flip_vertically_on_load(0);
    load_hd_mod_packs();

    init_font_atlas();
    return true;
}

/* ============================================================================
 * Libretro Callbacks
 * ==========================================================================*/
static void dummy_log_cb(int level, const char *fmt, ...) {
    (void)level; (void)fmt;
}

static bool cb_environment(unsigned cmd, void *data) {
    switch (cmd) {
        case RETRO_ENVIRONMENT_SET_PIXEL_FORMAT: {
            int fmt = *(const int *)data;
            return fmt == RETRO_PIXEL_FORMAT_RGB565;
        }
        case RETRO_ENVIRONMENT_GET_SYSTEM_DIRECTORY:
        case RETRO_ENVIRONMENT_GET_SAVE_DIRECTORY:
            *(const char **)data = g_sys_dir_utf8;
            return true;
        case RETRO_ENVIRONMENT_GET_VARIABLE: {
            retro_variable *v = (retro_variable *)data;
            if (!v || !v->key) return false;
            v->value = NULL;
            if (strcmp(v->key, "genesis_plus_gx_render") == 0) { v->value = "single field"; return true; }
            if (strcmp(v->key, "genesis_plus_gx_bram") == 0) { v->value = "per game"; return true; }
            if (strcmp(v->key, "genesis_plus_gx_overscan") == 0) { v->value = "disabled"; return true; }
            if (strcmp(v->key, "genesis_plus_gx_ym2612") == 0) { v->value = "mame (ym2612)"; return true; }
            if (strcmp(v->key, "genesis_plus_gx_sound_output") == 0) { v->value = "stereo"; return true; }
            return false;
        }
        case RETRO_ENVIRONMENT_GET_VARIABLE_UPDATE:
            *(bool *)data = false;
            return true;
        case RETRO_ENVIRONMENT_GET_LOG_INTERFACE: {
            void (**fn)(int, const char *, ...) = (void (**)(int, const char *, ...))data;
            *fn = dummy_log_cb;
            return true;
        }
        case RETRO_ENVIRONMENT_GET_AUDIO_VIDEO_ENABLE:
            *(int *)data = g_av_enable_mask;
            return true;
        case RETRO_ENVIRONMENT_GET_INPUT_BITMASKS:
            return true;
        case RETRO_ENVIRONMENT_GET_GAME_INFO_EXT:
            if (g_game_info_ext.data) {
                *(const retro_game_info_ext **)data = &g_game_info_ext;
                return true;
            }
            return false;
        default:
            return false;
    }
}

static void cb_video_refresh(const void *data, unsigned width, unsigned height, size_t pitch) {
    if (!data || width == 0 || height == 0) return;
    g_native_w = (width > MD_W) ? MD_W : (int)width;
    g_native_h = (height > MD_H) ? MD_H : (int)height;
    /* Unpack RGB565 -> 320x224 RGB888 (centered if 256px menu mode) */
    int x_off = (MD_W - g_native_w) / 2;
    int y_off = (MD_H - g_native_h) / 2;
    if (x_off > 0 || y_off > 0) memset(g_native_rgb, 0, sizeof(g_native_rgb));

    for (int y = 0; y < g_native_h; ++y) {
        const uint16_t *src = (const uint16_t *)((const uint8_t *)data + (size_t)y * pitch);
        uint8_t *dst = &g_native_rgb[((y + y_off) * MD_W + x_off) * 3];
        for (int x = 0; x < g_native_w; ++x) {
            uint16_t px = src[x];
            uint8_t r5 = (uint8_t)((px >> 11) & 0x1F);
            uint8_t g6 = (uint8_t)((px >> 5)  & 0x3F);
            uint8_t b5 = (uint8_t)(px & 0x1F);
            dst[x * 3 + 0] = (uint8_t)((r5 << 3) | (r5 >> 2));
            dst[x * 3 + 1] = (uint8_t)((g6 << 2) | (g6 >> 4));
            dst[x * 3 + 2] = (uint8_t)((b5 << 3) | (b5 >> 2));
        }
    }
}

static FILE   *g_cap_pcm = NULL;
static bool    g_cap_active = false;
static int     g_cap_audio_hz = 44100;
static size_t  g_cap_audio_frames = 0;

static inline int16_t sm_clamp_i16(int v) {
    if (v > 32767) return 32767;
    if (v < -32768) return -32768;
    return (int16_t)v;
}

static void sm_mix_bgm_stereo(const int16_t *in_pcm, int16_t *out_pcm, size_t frames) {
    /* mode 1 = Clean BGM Replace (SMPS-68K mutes vanilla BGM only, keeping 100% punch/voice SFX via core_audio_mix)
     * mode 2 = Pure Custom BGM Override (core audio completely muted) */
    float c_gain = (g_stage_mod.bgm_mode == 2) ? 0.0f : g_stage_mod.core_audio_mix;
    float b_gain = g_stage_mod.bgm_volume;
    size_t b_len = g_stage_mod.bgm_frames;
    size_t pos   = g_stage_mod.bgm_pos;
    for (size_t i = 0; i < frames; ++i) {
        if (pos >= b_len) pos = 0;
        int l = (int)llround((double)in_pcm[i * 2 + 0] * (double)c_gain + (double)g_stage_mod.bgm_pcm[pos * 2 + 0] * (double)b_gain);
        int r = (int)llround((double)in_pcm[i * 2 + 1] * (double)c_gain + (double)g_stage_mod.bgm_pcm[pos * 2 + 1] * (double)b_gain);
        out_pcm[i * 2 + 0] = sm_clamp_i16(l);
        out_pcm[i * 2 + 1] = sm_clamp_i16(r);
        pos++;
    }
    g_stage_mod.bgm_pos = pos;
}

static void cb_audio_sample(int16_t left, int16_t right) {
    int16_t stereo[2] = { left, right };
    if (g_stage_mod.active && g_stage_mod.bgm_pcm && g_stage_mod.bgm_frames > 0 && g_stage_mod.bgm_mode > 0 && g_stage_mod.was_battle) {
        sm_mix_bgm_stereo(stereo, stereo, 1);
    }
    if (g_cap_active && g_cap_pcm) {
        fwrite(stereo, 4, 1, g_cap_pcm);
        g_cap_audio_frames++;
    }
    if (g_mute_audio) return;
    winmm_audio_push(stereo, 1);
}

static size_t cb_audio_sample_batch(const int16_t *data, size_t frames) {
    static int16_t mix_buf[2048 * 2];
    bool use_bgm = (g_stage_mod.active && g_stage_mod.bgm_pcm && g_stage_mod.bgm_frames > 0 && g_stage_mod.bgm_mode > 0 && g_stage_mod.was_battle);
    if (use_bgm && frames > 0) {
        size_t done = 0;
        while (done < frames) {
            size_t chunk = frames - done;
            if (chunk > 2048) chunk = 2048;
            sm_mix_bgm_stereo(data + done * 2, mix_buf, chunk);
            if (g_cap_active && g_cap_pcm) {
                fwrite(mix_buf, 4, chunk, g_cap_pcm);
                g_cap_audio_frames += chunk;
            }
            if (!g_mute_audio) {
                winmm_audio_push(mix_buf, chunk);
            }
            done += chunk;
        }
        return frames;
    }
    if (g_cap_active && g_cap_pcm && frames > 0) {
        fwrite(data, 4, frames, g_cap_pcm);
        g_cap_audio_frames += frames;
    }
    if (!g_mute_audio && frames > 0) {
        winmm_audio_push(data, frames);
    }
    return frames;
}

static void cb_input_poll(void) { }

static int16_t cb_input_state(unsigned port, unsigned device, unsigned index, unsigned id) {
    (void)index;
    if (port >= 4 || (device & 0xFF) != RETRO_DEVICE_JOYPAD) return 0;
    uint16_t mask = g_override_input ? g_override_mask[port] : g_pad_mask[port];
    if (id == RETRO_DEVICE_ID_JOYPAD_MASK) return (int16_t)mask;
    if (id < 16) return (mask & (1u << id)) ? 1 : 0;
    return 0;
}

/* ============================================================================
 * M68K RAM & Live VDP Decoding Helpers
 * ==========================================================================*/
static inline uint8_t ram_u8(const uint8_t *ram, uint32_t addr) {
    return ram[(addr & 0xFFFFu) ^ 1u];
}
static inline void ram_write_u8(const uint8_t *ram, uint32_t addr, uint8_t val) {
    ((uint8_t *)ram)[(addr & 0xFFFFu) ^ 1u] = val;
}
static inline uint16_t ram_u16(const uint8_t *ram, uint32_t addr) {
    return *(const uint16_t *)(ram + (addr & 0xFFFEu));
}
static inline void ram_write_u16(const uint8_t *ram, uint32_t addr, uint16_t val) {
    *(uint16_t *)(((uint8_t *)ram) + (addr & 0xFFFEu)) = val;
}
static inline int16_t ram_i16(const uint8_t *ram, uint32_t addr) {
    return (int16_t)ram_u16(ram, addr);
}
static inline void ram_write_i16(const uint8_t *ram, uint32_t addr, int16_t val) {
    *(int16_t *)(((uint8_t *)ram) + (addr & 0xFFFEu)) = val;
}
static inline uint32_t ram_u32(const uint8_t *ram, uint32_t addr) {
    return ((uint32_t)ram_u16(ram, addr) << 16) | (uint32_t)ram_u16(ram, addr + 2u);
}
static inline int32_t ram_i32(const uint8_t *ram, uint32_t addr) {
    return (int32_t)ram_u32(ram, addr);
}
static inline void ram_write_i32(const uint8_t *ram, uint32_t addr, int32_t val) {
    uint32_t u = (uint32_t)val;
    ram_write_u16(ram, addr, (uint16_t)(u >> 16));
    ram_write_u16(ram, addr + 2u, (uint16_t)(u & 0xFFFFu));
}

static inline uint8_t rom_be_u8(uint32_t addr) {
    if (!g_rom_copy || addr >= g_rom_copy_sz) return 0u;
    return g_rom_copy[addr];
}
static inline uint16_t rom_be_u16(uint32_t addr) {
    if (!g_rom_copy || (size_t)addr + 1u >= g_rom_copy_sz) return 0u;
    return ((uint16_t)g_rom_copy[addr] << 8) | (uint16_t)g_rom_copy[addr + 1u];
}

/* Decode 64-entry GPGX CRAM (9-bit BBBGGGRRR in host uint16) to RGB888 */
static void decode_cram_rgb(const uint8_t *cram, uint8_t out_rgb[64][3], float out_34[64][3]) {
    static const uint8_t lut36[8] = { 0, 36, 73, 109, 146, 182, 219, 255 };
    for (int i = 0; i < 64; ++i) {
        uint16_t w = *(const uint16_t *)(cram + i * 2);
        int r = (w >> 0) & 7;
        int g = (w >> 3) & 7;
        int b = (w >> 6) & 7;
        out_rgb[i][0] = lut36[r];
        out_rgb[i][1] = lut36[g];
        out_rgb[i][2] = lut36[b];
        out_34[i][0]  = (float)(r * 34);
        out_34[i][1]  = (float)(g * 34);
        out_34[i][2]  = (float)(b * 34);
    }
}

/* Parse active fighters from M68K RAM (slots 0x8400, 0x8800, 0x8C00, 0x9000) */
static int parse_fighters(const uint8_t *ram, FighterInfo out[4]) {
    int count = 0;
    for (int s = 0; s < 4; ++s) {
        uint32_t base = 0x8400u + (uint32_t)s * 0x400u;
        memset(&out[s], 0, sizeof(FighterInfo));
        out[s].slot = s;
        if (ram_u16(ram, base + 0x04) != 0x0100) continue;
        uint16_t cid_raw = ram_u16(ram, base + 0x20);
        if (cid_raw < 14 || cid_raw > 34 || (cid_raw & 1) != 0) continue;
        int cidx = (int)(cid_raw - 12) / 2;
        if (cidx < 1 || cidx > 11) continue;
        uint8_t flags = ram_u8(ram, base + 0x5C);
        uint8_t mot   = ram_u8(ram, base + 0x5F);
        out[s].active   = true;
        out[s].char_idx = cidx;
        out[s].team     = ram_u8(ram, base + 0x6F);
        out[s].hp       = ram_i16(ram, base + 0x78);
        out[s].sp       = ram_i16(ram, base + 0xB8);
        out[s].x        = ram_i16(ram, base + 0x08);
        out[s].y        = ram_i16(ram, base + 0x0C);
        out[s].lane     = ram_i16(ram, base + 0x26);
        out[s].airborne = ((flags & 0x08) != 0) && (mot != 0x0F);
        count++;
    }
    return count;
}

/* Measure exact HUD bar pixel widths (0..56 MD px) directly from Window Plane VRAM tiles (immune to CRAM fade!) */
static bool measure_window_hud_bars(const YYH_VdpState *vdp, int *p1_hp_px, int *p1_sp_px, int *p2_hp_px, int *p2_sp_px) {
    const uint16_t *ntw = (const uint16_t *)(vdp->vram + vdp->ntwb);
    int total_bar_px = 0;
    const int cols[2] = { 9, 27 }; /* P1: x=72..127 (cols 9..15), P2: x=216..271 (cols 27..33) */
    int *out_hp[2] = { p1_hp_px, p2_hp_px };
    int *out_sp[2] = { p1_sp_px, p2_sp_px };

    for (int side = 0; side < 2; ++side) {
        for (int bar = 0; bar < 2; ++bar) {
            int ty = (bar == 0) ? 2 : 3; /* y=20 (row 2 suby 4) for HP, y=28 (row 3 suby 4) for SP */
            int fill = 0;
            for (int t = 0; t < 7; ++t) {
                uint16_t entry = ntw[ty * 64 + (cols[side] + t)];
                int tid = entry & 0x7FF;
                int hf  = (entry >> 11) & 1;
                int vf  = (entry >> 12) & 1;
                int ry  = vf ? (7 - 4) : 4;
                uint32_t off = ((uint32_t)tid << 5) | ((uint32_t)ry << 2);
                uint16_t w0 = *(const uint16_t *)(vdp->vram + off);
                uint16_t w1 = *(const uint16_t *)(vdp->vram + off + 2);
                uint8_t px[8] = {
                    (uint8_t)((w0 >> 12) & 0xF), (uint8_t)((w0 >> 8) & 0xF),
                    (uint8_t)((w0 >> 4)  & 0xF), (uint8_t)(w0 & 0xF),
                    (uint8_t)((w1 >> 12) & 0xF), (uint8_t)((w1 >> 8) & 0xF),
                    (uint8_t)((w1 >> 4)  & 0xF), (uint8_t)(w1 & 0xF)
                };
                for (int x = 0; x < 8; ++x) {
                    uint8_t ci = px[hf ? (7 - x) : x];
                    if (ci == 5 || ci == 4) { fill++; total_bar_px++; }
                    else if (ci == 3)       { total_bar_px++; }
                }
            }
            if (bar == 0) *out_hp[side] = fill;
            else          *out_sp[side] = fill;
        }
    }
    return total_bar_px >= 24;
}

/* Measure exact 4P/3P HUD bar pixel widths (0..56 MD px per slot) directly from Window Plane VRAM tiles.
 * Original MD 4P/3P HUD puts 4 equal 7-tile bars at cols {2, 11, 20, 29} with left border 0x001 at {1, 10, 19, 28}. */
static bool measure_window_hud_4p(const YYH_VdpState *vdp, int hp_px[4], int sp_px[4], bool slot_valid[4]) {
    const uint16_t *ntw = (const uint16_t *)(vdp->vram + vdp->ntwb);
    static const int cols[4] = { 2, 11, 20, 29 };
    int valid_cnt = 0;

    for (int s = 0; s < 4; ++s) {
        hp_px[s] = 0;
        sp_px[s] = 0;
        slot_valid[s] = false;
        /* Verify left border tile 0x001 at col-1 (strictly distinguishes 4P HUD from 2P HUD where col 1 is empty!) */
        if ((ntw[2 * 64 + (cols[s] - 1)] & 0x7FF) != 0x001) continue;
        int slot_bar_px = 0;
        for (int bar = 0; bar < 2; ++bar) {
            int ty = (bar == 0) ? 2 : 3;
            int fill = 0;
            for (int t = 0; t < 7; ++t) {
                uint16_t entry = ntw[ty * 64 + (cols[s] + t)];
                int tid = entry & 0x7FF;
                int hf  = (entry >> 11) & 1;
                int vf  = (entry >> 12) & 1;
                int ry  = vf ? (7 - 4) : 4;
                uint32_t off = ((uint32_t)tid << 5) | ((uint32_t)ry << 2);
                uint16_t w0 = *(const uint16_t *)(vdp->vram + off);
                uint16_t w1 = *(const uint16_t *)(vdp->vram + off + 2);
                uint8_t px[8] = {
                    (uint8_t)((w0 >> 12) & 0xF), (uint8_t)((w0 >> 8) & 0xF),
                    (uint8_t)((w0 >> 4)  & 0xF), (uint8_t)(w0 & 0xF),
                    (uint8_t)((w1 >> 12) & 0xF), (uint8_t)((w1 >> 8) & 0xF),
                    (uint8_t)((w1 >> 4)  & 0xF), (uint8_t)(w1 & 0xF)
                };
                for (int x = 0; x < 8; ++x) {
                    uint8_t ci = px[hf ? (7 - x) : x];
                    if (ci == 5 || ci == 4) { fill++; slot_bar_px++; }
                    else if (ci == 3)       { slot_bar_px++; }
                }
            }
            if (bar == 0) hp_px[s] = fill;
            else          sp_px[s] = fill;
        }
        if (slot_bar_px >= 24) {
            slot_valid[s] = true;
            valid_cnt++;
        }
    }
    return valid_cnt >= 2;
}

/* Decode transparent MD Window Plane HUD (rows 2..5 = y_scr 16..47 -> 320x32 RGBA) for 4P or F4=OFF fallback */
static void decode_window_plane_rgba(const YYH_VdpState *vdp, const uint8_t pal_rgb[64][3]) {
    memset(g_window_rgba, 0, sizeof(g_window_rgba));
    const uint16_t *ntw = (const uint16_t *)(vdp->vram + vdp->ntwb);
    for (int ty = 2; ty < 6; ++ty) {
        int dst_ty = (ty - 2) * 8;
        for (int tx = 0; tx < 40; ++tx) {
            uint16_t entry = ntw[ty * 64 + tx];
            int tid = entry & 0x7FF;
            if (tid == 0) continue;
            int hf  = (entry >> 11) & 1;
            int vf  = (entry >> 12) & 1;
            int pal = ((entry >> 13) & 3) * 16;
            for (int y = 0; y < 8; ++y) {
                int ry = vf ? (7 - y) : y;
                uint32_t off = ((uint32_t)tid << 5) | ((uint32_t)ry << 2);
                uint16_t w0 = *(const uint16_t *)(vdp->vram + off);
                uint16_t w1 = *(const uint16_t *)(vdp->vram + off + 2);
                uint8_t px[8] = {
                    (uint8_t)((w0 >> 12) & 0xF), (uint8_t)((w0 >> 8) & 0xF),
                    (uint8_t)((w0 >> 4)  & 0xF), (uint8_t)(w0 & 0xF),
                    (uint8_t)((w1 >> 12) & 0xF), (uint8_t)((w1 >> 8) & 0xF),
                    (uint8_t)((w1 >> 4)  & 0xF), (uint8_t)(w1 & 0xF)
                };
                uint8_t *dst = &g_window_rgba[((dst_ty + y) * MD_W + tx * 8) * 4];
                for (int x = 0; x < 8; ++x) {
                    uint8_t ci = px[hf ? (7 - x) : x];
                    if (ci != 0) {
                        dst[x * 4 + 0] = pal_rgb[pal + ci][0];
                        dst[x * 4 + 1] = pal_rgb[pal + ci][1];
                        dst[x * 4 + 2] = pal_rgb[pal + ci][2];
                        dst[x * 4 + 3] = 255;
                    }
                }
            }
        }
    }
}

/* Exact Mega Drive VDP pri=1 opaque pixel test against a 64x32 (512x256) background plane */
static inline bool plane_pri1_opaque_at(const YYH_VdpState *vdp, uint16_t nt_base,
                                        int hs, int vs, int x_md, int y_scr) {
    int px = (x_md - hs) & 511;
    int py = (y_scr + vs) & 255;
    uint16_t entry = ((const uint16_t *)(vdp->vram + nt_base))[(py >> 3) * 64 + (px >> 3)];
    if ((entry & 0x8000u) == 0) return false;
    int tid = entry & 0x7FF;
    int hf  = (entry >> 11) & 1;
    int vf  = (entry >> 12) & 1;
    int rx  = hf ? (7 - (px & 7)) : (px & 7);
    int ry  = vf ? (7 - (py & 7)) : (py & 7);
    uint32_t off = ((uint32_t)tid << 5) | ((uint32_t)ry << 2) | ((uint32_t)(rx >> 2) << 1);
    uint16_t word = *(const uint16_t *)(vdp->vram + off);
    uint8_t ci = (uint8_t)((word >> ((3 - (rx & 3)) * 4)) & 0xF);
    return ci != 0;
}

/* Fast 1-pass RGB border dilation on transparent pixels adjacent to opaque sprite pixels
 * (prevents black fringe bleed during diagonal edge interpolation in FS_SPRITE_HQ) */
static void dilate_sprite_rgba_border(const uint8_t *src, uint8_t *dst) {
    memcpy(dst, src, ACT_H * MD_W * 4);
    for (int y = 0; y < ACT_H; ++y) {
        for (int x = 0; x < MD_W; ++x) {
            int idx = (y * MD_W + x) * 4;
            if (src[idx + 3] != 0) continue;
            int r = 0, g = 0, b = 0, cnt = 0;
            const int dirs[4][2] = { {-1,0}, {1,0}, {0,-1}, {0,1} };
            for (int d = 0; d < 4; ++d) {
                int nx = x + dirs[d][0], ny = y + dirs[d][1];
                if (nx >= 0 && nx < MD_W && ny >= 0 && ny < ACT_H) {
                    int nidx = (ny * MD_W + nx) * 4;
                    if (src[nidx + 3] != 0) {
                        r += src[nidx + 0];
                        g += src[nidx + 1];
                        b += src[nidx + 2];
                        cnt++;
                    }
                }
            }
            if (cnt > 0) {
                dst[idx + 0] = (uint8_t)(r / cnt);
                dst[idx + 1] = (uint8_t)(g / cnt);
                dst[idx + 2] = (uint8_t)(b / cnt);
                dst[idx + 3] = 0;
            }
        }
    }
}

/* Decode exact live Mega Drive VDP Plane B + Plane A (y_scr 16..207 -> 320x192 RGB8)
 * with hardware H-Scroll, V-Scroll, backdrop & priority.
 * When split_fg is true (Stages 02/06/08/10/12/14 where fighters/shadows/sparks are SAT pri=0):
 *   - g_live_bg_rgb  receives Backdrop -> B(0) -> A(0) (background & playable floor)
 *   - g_live_fg_rgba receives B(1) -> A(1) (true foreground occluders: boulders/bushes/rocks/clouds!)
 *   so Pass 3 foreground renders ON TOP of fighters, shadows, sparks, projectiles & bloom! */
static void decode_live_stage_bg_rgb(const YYH_VdpState *vdp, const uint8_t pal_rgb[64][3],
                                     int vs_a_s, int vs_b_s, bool split_fg) {
    const uint16_t *nta = (const uint16_t *)(vdp->vram + vdp->ntab);
    const uint16_t *ntb = (const uint16_t *)(vdp->vram + vdp->ntbb);
    int bg_idx = (vdp->reg != NULL) ? (vdp->reg[7] & 0x3F) : 0;
    uint8_t bg_r = pal_rgb[bg_idx][0], bg_g = pal_rgb[bg_idx][1], bg_b = pal_rgb[bg_idx][2];
    g_has_live_fg = false;
    if (split_fg) {
        memset(g_live_fg_rgba, 0, sizeof(g_live_fg_rgba));
    }

    for (int dy = 0; dy < ACT_H; ++dy) {
        int y_scr = dy + 16;
        int hs_a = (int)roundf(g_hscroll_rg[y_scr * 2 + 0]);
        int hs_b = (int)roundf(g_hscroll_rg[y_scr * 2 + 1]);
        int py_a = (y_scr + vs_a_s) & 255;
        int py_b = (y_scr + vs_b_s) & 255;
        int row_a = (py_a >> 3) * 64;
        int row_b = (py_b >> 3) * 64;
        int suby_a = py_a & 7;
        int suby_b = py_b & 7;
        uint8_t *dst_row = &g_live_bg_rgb[dy * MD_W * 3];
        uint8_t *fg_row  = &g_live_fg_rgba[dy * MD_W * 4];

        for (int x = 0; x < MD_W; ++x) {
            /* Sample Plane B */
            int px_b = (x - hs_b) & 511;
            uint16_t eb = ntb[row_b + (px_b >> 3)];
            int tid_b = eb & 0x7FF;
            int rx_b = ((eb >> 11) & 1) ? (7 - (px_b & 7)) : (px_b & 7);
            int ry_b = ((eb >> 12) & 1) ? (7 - suby_b) : suby_b;
            uint32_t off_b = ((uint32_t)tid_b << 5) | ((uint32_t)ry_b << 2) | ((uint32_t)(rx_b >> 2) << 1);
            uint16_t wb = *(const uint16_t *)(vdp->vram + off_b);
            uint8_t cb = (uint8_t)((wb >> ((3 - (rx_b & 3)) * 4)) & 0xF);
            int pb = (eb >> 15) & 1;

            /* Sample Plane A */
            int px_a = (x - hs_a) & 511;
            uint16_t ea = nta[row_a + (px_a >> 3)];
            int tid_a = ea & 0x7FF;
            int rx_a = ((ea >> 11) & 1) ? (7 - (px_a & 7)) : (px_a & 7);
            int ry_a = ((ea >> 12) & 1) ? (7 - suby_a) : suby_a;
            uint32_t off_a = ((uint32_t)tid_a << 5) | ((uint32_t)ry_a << 2) | ((uint32_t)(rx_a >> 2) << 1);
            uint16_t wa = *(const uint16_t *)(vdp->vram + off_a);
            uint8_t ca = (uint8_t)((wa >> ((3 - (rx_a & 3)) * 4)) & 0xF);
            int pa = (ea >> 15) & 1;

            int ci = -1;
            if (split_fg) {
                /* Low-priority background: A(0) > B(0) > Backdrop */
                if (!pa && ca)      ci = (((ea >> 13) & 3) * 16) + ca;
                else if (!pb && cb) ci = (((eb >> 13) & 3) * 16) + cb;

                /* High-priority foreground occluders: A(1) > B(1) */
                int fg_ci = -1;
                if (pa && ca)      fg_ci = (((ea >> 13) & 3) * 16) + ca;
                else if (pb && cb) fg_ci = (((eb >> 13) & 3) * 16) + cb;
                if (fg_ci >= 0) {
                    fg_row[x * 4 + 0] = pal_rgb[fg_ci][0];
                    fg_row[x * 4 + 1] = pal_rgb[fg_ci][1];
                    fg_row[x * 4 + 2] = pal_rgb[fg_ci][2];
                    fg_row[x * 4 + 3] = 255;
                    g_has_live_fg = true;
                }
            } else {
                /* Unified VDP priority (Stage 00 & Stage 04 where fighters are SAT pri=1): A(1) > B(1) > A(0) > B(0) > Backdrop */
                if (pa && ca)      ci = (((ea >> 13) & 3) * 16) + ca;
                else if (pb && cb) ci = (((eb >> 13) & 3) * 16) + cb;
                else if (ca)       ci = (((ea >> 13) & 3) * 16) + ca;
                else if (cb)       ci = (((eb >> 13) & 3) * 16) + cb;
            }

            if (ci >= 0) {
                dst_row[x * 3 + 0] = pal_rgb[ci][0];
                dst_row[x * 3 + 1] = pal_rgb[ci][1];
                dst_row[x * 3 + 2] = pal_rgb[ci][2];
            } else {
                dst_row[x * 3 + 0] = bg_r;
                dst_row[x * 3 + 1] = bg_g;
                dst_row[x * 3 + 2] = bg_b;
            }
        }
    }
    if (g_has_live_fg) {
        dilate_sprite_rgba_border(g_live_fg_rgba, g_live_fg_dil);
    }
}

/* Resolve Stage 02 (Maze Castle) 1994 50% alpha-checkerboard drifting clouds into smooth true-alpha mist! */
static void dedither_stage02_clouds_rgba(const uint8_t *src, uint8_t *dst) {
    /* 3x3 box-average alpha + weighted RGB across opaque neighbors -> silky translucent mist */
    for (int y = 0; y < ACT_H; ++y) {
        for (int x = 0; x < MD_W; ++x) {
            int r = 0, g = 0, b = 0, w_rgb = 0, a_sum = 0, w_tot = 0;
            for (int dy = -1; dy <= 1; ++dy) {
                int ny = y + dy;
                if (ny < 0 || ny >= ACT_H) continue;
                for (int dx = -1; dx <= 1; ++dx) {
                    int nx = x + dx;
                    if (nx < 0 || nx >= MD_W) continue;
                    int w = (dx == 0 && dy == 0) ? 4 : ((dx == 0 || dy == 0) ? 2 : 1);
                    const uint8_t *p = &src[(ny * MD_W + nx) * 4];
                    w_tot += w;
                    if (p[3] > 0) {
                        r += p[0] * w;
                        g += p[1] * w;
                        b += p[2] * w;
                        w_rgb += w;
                        a_sum += p[3] * w;
                    }
                }
            }
            uint8_t *out = &dst[(y * MD_W + x) * 4];
            if (w_rgb > 0 && a_sum > 0) {
                out[0] = (uint8_t)(r / w_rgb);
                out[1] = (uint8_t)(g / w_rgb);
                out[2] = (uint8_t)(b / w_rgb);
                int a = (a_sum / w_tot);
                /* Boost slight transparency gently while keeping true 50% mist readability */
                if (a > 255) a = 255;
                out[3] = (uint8_t)a;
            } else {
                out[0] = out[1] = out[2] = out[3] = 0;
            }
        }
    }
}

static uint64_t l4_fnv1a_vbuf(const uint8_t *buf, int x0, int y0, int bw, int bh, bool vflip) {
    uint64_t h = 0xCBF29CE484222325ULL;
    const uint64_t prime = 0x100000001B3ULL;
    uint8_t dims[4] = { (uint8_t)(bw & 0xFF), (uint8_t)((bw >> 8) & 0xFF),
                        (uint8_t)(bh & 0xFF), (uint8_t)((bh >> 8) & 0xFF) };
    for (int i = 0; i < 4; ++i) { h ^= dims[i]; h *= prime; }
    for (int y = 0; y < bh; ++y) {
        int ry = vflip ? (bh - 1 - y) : y;
        const uint8_t *row = buf + (y0 + ry) * L4_VW + x0;
        for (int x = 0; x < bw; ++x) { h ^= row[x]; h *= prime; }
    }
    return h;
}

static uint32_t l4_ram_u32(const uint8_t *wram, uint32_t addr) {
    uint32_t hi = ((uint32_t)wram[addr ^ 1] << 8) | wram[(addr + 1) ^ 1];
    uint32_t lo = ((uint32_t)wram[(addr + 2) ^ 1] << 8) | wram[(addr + 3) ^ 1];
    return (hi << 16) | lo;
}

static float l4_compute_hit_flash(const uint8_t pal_rgb[64][3], int pal_idx) {
    static const int dark_slots[5] = { 6, 9, 10, 11, 12 };
    float min_lum = 1.0f;
    for (int k = 0; k < 5; ++k) {
        int idx = pal_idx + dark_slots[k];
        float lum = (0.299f * pal_rgb[idx][0] + 0.587f * pal_rgb[idx][1] + 0.114f * pal_rgb[idx][2]) / 255.0f;
        if (lum < min_lum) min_lum = lum;
    }
    if (min_lum <= 0.62f) return 0.0f;
    float t = (min_lum - 0.62f) / 0.30f;
    if (t > 1.0f) t = 1.0f;
    return t * 0.78f;
}

/* Resolve Slot 2's effective palette code (works for direct-built matches, manual Character Select,
 * and legacy pre-fix replays where 0xA10A may collide with another active copy of the same fighter). */
static uint8_t resolve_slot2_color(const uint8_t *ram, const FighterInfo fighters[4]) {
    int c2 = fighters[2].char_idx;
    if (!ram || c2 < 1 || c2 > 11) return 0;
    uint8_t col2 = ram_u8(ram, 0xA10Au);
    /* Preserve authentic vanilla Tag Match team uniform palette (shared palette 4..11 matching teammate Slot 3) */
    if (col2 >= 4u && col2 <= 11u && fighters[3].active &&
        fighters[2].team > 0 && fighters[2].team == fighters[3].team &&
        ram_u8(ram, 0xA10Bu) == col2) {
        return col2;
    }
    bool used_same[16];
    memset(used_same, 0, sizeof(used_same));
    bool has_same_other = false;
    for (int s = 0; s < 4; ++s) {
        if (s == 2 || !fighters[s].active) continue;
        if (fighters[s].char_idx == c2) {
            has_same_other = true;
            uint8_t cs = ram_u8(ram, 0xA108u + (uint32_t)s);
            if (cs < 16) used_same[cs] = true;
        }
    }
    if (!has_same_other) {
        /* Unique character in Slot 2: use authentic color (keep 0..2 if valid, avoid stale shared index) */
        return (col2 <= 2u) ? col2 : 0u;
    }
    if (col2 < 16 && !used_same[col2]) return col2;
    uint8_t cand[4] = { 0u, 1u, 2u, g_rom_char_best_p4[c2] };
    for (int i = 0; i < 4; ++i) {
        if (cand[i] < 16 && !used_same[cand[i]]) return cand[i];
    }
    return g_rom_char_best_p4[c2];
}

typedef struct {
    int sat_idx;
    int sat_step;
    int sx, sy, tw, th, vf, hf, tid_b;
    bool keep;
} L4SatCand;

static void l4_detect_all_fighters(const YYH_VdpState *vdp, const uint8_t pal_rgb[64][3],
                                   const FighterInfo fighters[4]) {
    memset(g_l4_draws, 0, sizeof(g_l4_draws));
    memset(g_l4_skin_draws, 0, sizeof(g_l4_skin_draws));
    memset(g_l4_sat_skin, 0, sizeof(g_l4_sat_skin));
    memset(g_l4_sat_replaced, 0, sizeof(g_l4_sat_replaced));
    memset(g_hd_insp, 0, sizeof(g_hd_insp));
    if (!vdp->work_ram) return;
    if ((!g_l4_enable || g_l4_char_cnt == 0) && !g_hd_inspector) return;

    const uint16_t *q0 = (const uint16_t *)vdp->sat;
    const uint16_t *p0 = (const uint16_t *)(vdp->vram + vdp->satb);

    for (int s = 0; s < 4; ++s) {
        uint32_t base = 0x8400u + (uint32_t)s * 0x400u;
        uint32_t bank = l4_ram_u32(vdp->work_ram, base + 0x20u);
        uint16_t cur_fidx   = ram_u16(vdp->work_ram, base + 0x3Cu);
        uint16_t prev_fidx  = g_l4_prev_fidx[s];
        g_l4_prev_fidx[s]   = cur_fidx;
        uint16_t cur_scale  = ram_u16(vdp->work_ram, base + 0x3Eu);
        uint16_t prev_scale = g_l4_prev_scale[s];
        g_l4_prev_scale[s]  = cur_scale;

        /* Layer 1: Track active & 1-frame-latched child projectile/sub-object VRAM bases (+0x100/+0x200/+0x300)
         * so projectiles sharing this fighter's palette and [vram_base, vram_base+0x80) range (e.g. Sensui's
         * kicked Spirit Ball at +0x60, Yusuke's Spirit Gun at +0x40, Itsuki's Shadow Portal at +0x60/+0x70)
         * are NEVER erased by L4 suppression and NEVER merged into the fighter's bounding box! */
        uint16_t vdp_attr = ram_u16(vdp->work_ram, base + 0x24u);
        int vram_base = (int)(vdp_attr & 0x07FFu);
        int pal_idx   = (int)((vdp_attr >> 13) & 3u) * 16;
        int body_tid_end = vram_base + 0x80;
        for (int j = 0; j < 3; ++j) {
            uint32_t ob = base + (uint32_t)(j + 1) * 0x100u;
            uint16_t cur_ovb = 0;
            if (ram_u16(vdp->work_ram, ob + 0x04u) != 0) {
                cur_ovb = (uint16_t)(ram_u16(vdp->work_ram, ob + 0x24u) & 0x07FFu);
            }
            uint16_t prev_ovb = g_l4_prev_child_ovb[s][j];
            g_l4_prev_child_ovb[s][j] = cur_ovb;
            if (cur_ovb > (uint16_t)vram_base && (int)cur_ovb < body_tid_end)
                body_tid_end = (int)cur_ovb;
            if (prev_ovb > (uint16_t)vram_base && (int)prev_ovb < body_tid_end)
                body_tid_end = (int)prev_ovb;
        }

        /* Support 1P default L4 AND optional 2P/3P/4P alternate L4 skins; mirror matches without alt skin stay L3 Cel-Ink! */
        uint8_t slot_col = (s == 2) ? resolve_slot2_color(vdp->work_ram, fighters)
                                    : ram_u8(vdp->work_ram, 0xA108u + (uint32_t)s);
        if (fighters[s].active && bank >= 0x000E0000u && bank <= 0x00240000u) {
            g_hd_insp[s].active   = true;
            g_hd_insp[s].bank     = bank;
            g_hd_insp[s].char_idx = fighters[s].char_idx;
            g_hd_insp[s].rom_idx  = (uint16_t)(cur_fidx >> 1);
            g_hd_insp[s].slot_col = slot_col;
            g_hd_insp[s].scale    = (cur_scale >= 0x0080u && cur_scale <= 0x0140u)
                                    ? ((cur_scale == 0x0100u) ? 1.0f : (((float)cur_scale + 64.0f) / 320.0f)) : 1.0f;
        }
        if (!g_l4_enable || g_l4_char_cnt == 0) continue;
        int cid = (slot_col < 4) ? l4_find_char_by_bank_color(bank, slot_col) : -1;
        bool alt_remap = false;
        if (cid < 0 && slot_col != 0) {
            /* No dedicated hand-drawn 2P/3P/4P L4 alt-skin installed: always reuse 1P L4 atlas
             * (with real-time GPU CRAM grouped-ramp palette remapping whenever ROM palettes loaded)
             * so vanilla-menu matches, Tag Match, Training, and mirror matches NEVER degrade to HD-2D! */
            cid = l4_find_char_by_bank_color(bank, 0);
            if (cid >= 0 && g_rom_pals_loaded &&
                fighters[s].char_idx >= 1 && fighters[s].char_idx <= 11) {
                alt_remap = true;
            }
        }
        if (cid < 0) continue;
        if (vram_base < 0x180 || pal_idx == 0) continue;

        /* Collect candidate SAT entries in [vram_base, body_tid_end) preserving original SAT link order */
        L4SatCand cands[80];
        int n_cands = 0;
        bool vis0[80]; memset(vis0, 0, sizeof(vis0));
        int c0 = 0, st0 = 0;
        while (c0 < 80 && !vis0[c0] && st0 < 80) {
            vis0[c0] = true; st0++;
            uint16_t w0 = q0[c0*4+0], w1 = q0[c0*4+1], w2 = p0[c0*4+2], w3 = q0[c0*4+3];
            int lnk = w1 & 0x7F;
            int pal = ((w2 >> 13) & 3) * 16;
            int tid_b = w2 & 0x7FF;
            if (pal == pal_idx && tid_b >= vram_base && tid_b < body_tid_end && !g_l4_sat_replaced[c0]) {
                cands[n_cands].sat_idx  = c0;
                cands[n_cands].sat_step = st0;
                cands[n_cands].sy       = (int)(w0 & 0x1FF) - 128;
                cands[n_cands].sx       = (int)(w3 & 0x1FF) - 128;
                cands[n_cands].tw       = ((w1 >> 10) & 3) + 1;
                cands[n_cands].th       = ((w1 >> 8) & 3) + 1;
                cands[n_cands].vf       = (w2 >> 12) & 1;
                cands[n_cands].hf       = (w2 >> 11) & 1;
                cands[n_cands].tid_b    = tid_b;
                cands[n_cands].keep     = false;
                n_cands++;
            }
            if (lnk == 0) break;
            c0 = lnk;
        }
        if (n_cands == 0) continue;

        /* Layer 2: Contiguous-Body Tile-ID Run Filter (sorted by tid_b).
         * Across all 11 ROM tables (1,145+ poses), every body starts at tid_b == vram_base + 0 and has
         * internal tile gap <= 18; any unused tile gap >= 24 marks a detached projectile/sub-object! */
        int ord[80];
        for (int i = 0; i < n_cands; ++i) ord[i] = i;
        for (int i = 1; i < n_cands; ++i) {
            int key = ord[i], j = i - 1;
            while (j >= 0 && cands[ord[j]].tid_b > cands[key].tid_b) {
                ord[j + 1] = ord[j];
                j--;
            }
            ord[j + 1] = key;
        }
        if (cands[ord[0]].tid_b > vram_base + 32) continue;
        int run_end = cands[ord[0]].tid_b + cands[ord[0]].tw * cands[ord[0]].th;
        int kb_x0 = cands[ord[0]].sx;
        int kb_y0 = cands[ord[0]].sy;
        int kb_x1 = cands[ord[0]].sx + cands[ord[0]].tw * 8;
        int kb_y1 = cands[ord[0]].sy + cands[ord[0]].th * 8;
        cands[ord[0]].keep = true;
        for (int i = 1; i < n_cands; ++i) {
            L4SatCand *cc = &cands[ord[i]];
            if (cc->tid_b - run_end >= 24) break;
            /* Layer 3: Connected-body spatial guard for high tile offsets (+0x40..+0x7F).
             * Tall/extended limbs & weapons (Toguro's feet at dy=80, Kurama's Rose Whip at dx=104,
             * Jin's Tornado, Kuwabara's Spirit Sword, Elder Toguro's Spear) always connect within
             * <= 32px of the growing body bbox; only detached flying projectiles sit further away! */
            if (cc->tid_b >= vram_base + 0x40) {
                int tx0 = cc->sx, ty0 = cc->sy;
                int tx1 = cc->sx + cc->tw * 8, ty1 = cc->sy + cc->th * 8;
                int gx = (tx1 < kb_x0) ? (kb_x0 - tx1) : ((tx0 > kb_x1) ? (tx0 - kb_x1) : 0);
                int gy = (ty1 < kb_y0) ? (kb_y0 - ty1) : ((ty0 > kb_y1) ? (ty0 - kb_y1) : 0);
                if (gx > 32 || gy > 32) continue;
            }
            cc->keep = true;
            int te = cc->tid_b + cc->tw * cc->th;
            if (te > run_end) run_end = te;
            if (cc->sx < kb_x0) kb_x0 = cc->sx;
            if (cc->sy < kb_y0) kb_y0 = cc->sy;
            if (cc->sx + cc->tw * 8 > kb_x1) kb_x1 = cc->sx + cc->tw * 8;
            if (cc->sy + cc->th * 8 > kb_y1) kb_y1 = cc->sy + cc->th * 8;
        }

        /* Rasterize ONLY accepted body SAT entries in exact original SAT link order */
        memset(g_l4_idx_buf, 0, sizeof(g_l4_idx_buf));
        int px0 = L4_VW, py0 = L4_VH, px1 = -1, py1 = -1;
        int first_step = 9999;
        int hf_votes_1 = 0, hf_votes_0 = 0;
        int vf_votes_1 = 0, vf_votes_0 = 0;
        for (int ci_k = 0; ci_k < n_cands; ++ci_k) {
            if (!cands[ci_k].keep) continue;
            const L4SatCand *cc = &cands[ci_k];
            if (cc->sat_step < first_step) first_step = cc->sat_step;
            if (cc->hf) hf_votes_1++; else hf_votes_0++;
            if (cc->vf) vf_votes_1++; else vf_votes_0++;
            int sw = cc->tw * 8, sh = cc->th * 8;
            for (int py = 0; py < sh; ++py) {
                int dy = cc->sy + py - 16 + L4_VOY;
                if (dy < 0 || dy >= L4_VH) continue;
                int src_y = cc->vf ? (sh - 1 - py) : py;
                int cy = src_y >> 3, ry = src_y & 7;
                for (int px = 0; px < sw; ++px) {
                    int dx = cc->sx + px + L4_VOX;
                    if (dx < 0 || dx >= L4_VW) continue;
                    if (g_l4_idx_buf[dy * L4_VW + dx] != 0) continue;
                    int src_x = cc->hf ? (sw - 1 - px) : px;
                    int cx = src_x >> 3, rx = src_x & 7;
                    int tid = cc->tid_b + cx * cc->th + cy;
                    if (tid >= 2048) continue;
                    uint32_t off = ((uint32_t)tid << 5) | ((uint32_t)ry << 2) | ((uint32_t)(rx >> 2) << 1);
                    uint16_t word = *(const uint16_t *)(vdp->vram + off);
                    uint8_t ci = (uint8_t)((word >> ((3 - (rx & 3)) * 4)) & 0xF);
                    if (ci != 0) {
                        g_l4_idx_buf[dy * L4_VW + dx] = ci;
                        if (dx < px0) px0 = dx; if (dx > px1) px1 = dx;
                        if (dy < py0) py0 = dy; if (dy > py1) py1 = dy;
                    }
                }
            }
        }

        if (px1 < px0 || py1 < py0) continue;
        int bw = px1 - px0 + 1, bh = py1 - py0 + 1;
        if (bw < 14 && bh < 14) continue;

        const L4CharBank *cb = &g_l4_chars[cid];
        uint64_t h64    = l4_fnv1a_vbuf(g_l4_idx_buf, px0, py0, bw, bh, false);
        uint64_t h64_vf = (vf_votes_1 > 0) ? l4_fnv1a_vbuf(g_l4_idx_buf, px0, py0, bw, bh, true) : 0ULL;
        g_hd_insp[s].hash_r = h64;
        const L4PoseV2 *matched = NULL;
        int matched_idx = -1;
        bool flip_l = false, flip_v = false;
        float lane_sc = 1.0f;

        for (int i = 0; i < cb->pose_cnt; ++i) {
            if (cb->poses[i].hash_r == h64) { matched = &cb->poses[i]; matched_idx = i; flip_l = false; flip_v = false; break; }
            if (cb->poses[i].hash_l == h64) { matched = &cb->poses[i]; matched_idx = i; flip_l = true;  flip_v = false; break; }
            if (h64_vf) {
                if (cb->poses[i].hash_r == h64_vf) { matched = &cb->poses[i]; matched_idx = i; flip_l = false; flip_v = true; break; }
                if (cb->poses[i].hash_l == h64_vf) { matched = &cb->poses[i]; matched_idx = i; flip_l = true;  flip_v = true; break; }
            }
        }
        if (!matched) {
            /* Treasure's exact 2-lane perspective & mid-jump scale register (Work RAM base+0x3E):
             * 0x0100 = 1.000 (front lane), 0x00D8 = 0.875 (back lane), 0x00BE..0x0100 smooth lane-jump arc! */
            float sc_prev = (prev_scale >= 0x0080u && prev_scale <= 0x0140u)
                            ? ((prev_scale == 0x0100u) ? 1.0f : (((float)prev_scale + 64.0f) / 320.0f)) : 1.0f;
            float sc_cur  = (cur_scale  >= 0x0080u && cur_scale  <= 0x0140u)
                            ? ((cur_scale  == 0x0100u) ? 1.0f : (((float)cur_scale  + 64.0f) / 320.0f)) : 1.0f;
            bool y_unclipped = (py0 - L4_VOY > 4) && (py1 - L4_VOY < ACT_H - 4);

            uint16_t try_ids[2] = { (uint16_t)(prev_fidx >> 1), (uint16_t)(cur_fidx >> 1) };
            float    try_sc[2]  = { sc_prev, sc_cur };
            for (int t = 0; t < 2 && !matched; ++t) {
                for (int i = 0; i < cb->pose_cnt; ++i) {
                    if (cb->poses[i].rom_idx == try_ids[t]) {
                        float sc = try_sc[t];
                        /* Snap immediately on 1-frame savestate discontinuity when sprite isn't vertically clipped */
                        if (t == 0 && prev_scale != cur_scale && y_unclipped && cb->poses[i].md_h >= 24) {
                            float rh = (float)bh / (float)cb->poses[i].md_h;
                            if (fabsf(rh - sc_cur) + 0.04f < fabsf(rh - sc_prev))
                                sc = sc_cur;
                        }
                        int exp_w = (int)roundf((float)cb->poses[i].md_w * sc);
                        int exp_h = (int)roundf((float)cb->poses[i].md_h * sc);
                        /* Layer 4 anti-teleport guard: reject leaked-projectile bloat (> +32px), while
                         * allowing long weapons/limbs clipped naturally at the screen border! */
                        bool edge_clip_x = (px0 - L4_VOX <= 4) || (px1 - L4_VOX >= MD_W - 5);
                        bool edge_clip_y = (py0 - L4_VOY <= 4) || (py1 - L4_VOY >= ACT_H - 5);
                        bool ok_w = (bw <= exp_w + 32) && (edge_clip_x || bw >= exp_w - 32);
                        bool ok_h = (bh <= exp_h + 32) && (edge_clip_y || bh >= exp_h - 32);
                        if (ok_w && ok_h) {
                            matched = &cb->poses[i];
                            matched_idx = i;
                            flip_l = (hf_votes_1 > hf_votes_0);
                            flip_v = (vf_votes_1 > vf_votes_0);
                            lane_sc = sc;
                        }
                        break;
                    }
                }
            }
        }

        if (matched && matched_idx >= 0) {
            int layer = cb->pose_tex_idx[matched_idx];
            const L4SkinAtlas *skin = &cb->skins[layer];
            if (skin->rgba) {
                /* Apply visual accents only on the fighter's opaque VDP pixels.
                 * The native SAT continues to handle body shape and sprite priority. */
                if (!(matched->u0 >= 0.0f && matched->v0 >= 0.0f &&
                      matched->u1 <= 1.0f && matched->v1 <= 1.0f &&
                      matched->u0 < matched->u1 && matched->v0 < matched->v1)) continue;
                int u0 = (int)roundf(matched->u0 * skin->width);
                int v0 = (int)roundf(matched->v0 * skin->height);
                int u1 = (int)roundf(matched->u1 * skin->width);
                int v1 = (int)roundf(matched->v1 * skin->height);
                if (u1 - u0 != matched->md_w || v1 - v0 != matched->md_h ||
                    fabsf(bw - matched->md_w * lane_sc) > 5.0f ||
                    fabsf(bh - matched->md_h * lane_sc) > 5.0f) continue;
                g_l4_skin_draws[s] = (L4SkinDraw){
                    skin, u0, v0, u1 - u0, v1 - v0,
                    px0 - L4_VOX, py0 - L4_VOY, bw, bh, flip_l, flip_v,
                    1.0f - l4_compute_hit_flash(pal_rgb, pal_idx)
                };
                for (int i = 0; i < n_cands; ++i) {
                    if (cands[i].keep) g_l4_sat_skin[cands[i].sat_idx] = (uint8_t)(s + 1);
                }
                g_hd_insp[s].l4_hit = true;
                g_hd_insp[s].rom_idx = matched->rom_idx;
                continue;
            }
            g_hd_insp[s].l4_hit  = true;
            g_hd_insp[s].rom_idx = matched->rom_idx;
            for (int ci_k = 0; ci_k < n_cands; ++ci_k) {
                if (cands[ci_k].keep) g_l4_sat_replaced[cands[ci_k].sat_idx] = true;
            }
            float sx0   = (float)(px0 - L4_VOX);
            float sy0   = (float)(py0 - L4_VOY);
            float sw_sc = matched->draw_w * lane_sc;
            float sh_sc = matched->draw_h * lane_sc;
            float ox_sc = matched->off_x  * lane_sc;
            float dy_sc = (matched->flags & 1u) ? (matched->off_y * lane_sc) : 0.0f;
            float ox = flip_l ? ((float)bw - ox_sc - sw_sc) : ox_sc;
            float oy = flip_v ? 0.0f : ((float)bh - sh_sc + dy_sc);
            g_l4_draws[s].active         = true;
            g_l4_draws[s].char_slot      = cid;
            g_l4_draws[s].tex_idx        = cb->pose_tex_idx[matched_idx];
            g_l4_draws[s].pal_idx        = pal_idx;
            g_l4_draws[s].vram_base      = vram_base;
            g_l4_draws[s].first_sat_step = first_step;
            g_l4_draws[s].rect[0]        = (sx0 + ox) * 4.0f;
            g_l4_draws[s].rect[1]        = (sy0 + oy) * 4.0f;
            g_l4_draws[s].rect[2]        = sw_sc * 4.0f;
            g_l4_draws[s].rect[3]        = sh_sc * 4.0f;
            g_l4_draws[s].uv[0]          = flip_l ? matched->u1 : matched->u0;
            g_l4_draws[s].uv[1]          = flip_v ? matched->v1 : matched->v0;
            g_l4_draws[s].uv[2]          = flip_l ? matched->u0 : matched->u1;
            g_l4_draws[s].uv[3]          = flip_v ? matched->v0 : matched->v1;
            g_l4_draws[s].hit_flash      = l4_compute_hit_flash(pal_rgb, pal_idx);
            g_l4_draws[s].alt_remap      = alt_remap;
            g_l4_draws[s].char_idx       = fighters[s].char_idx;
            g_l4_draws[s].slot_col       = slot_col;
            if (alt_remap) {
                int cw = (bw < MD_W)  ? bw : MD_W;
                int ch = (bh < ACT_H) ? bh : ACT_H;
                for (int r = 0; r < ch; ++r) {
                    memcpy(g_l4_idx_crop[s] + r * cw,
                           g_l4_idx_buf + (py0 + r) * L4_VW + px0,
                           (size_t)cw);
                }
                g_l4_draws[s].idx_w     = cw;
                g_l4_draws[s].idx_h     = ch;
                g_l4_draws[s].md_map[0] = ox;
                g_l4_draws[s].md_map[1] = oy;
                g_l4_draws[s].md_map[2] = sw_sc;
                g_l4_draws[s].md_map[3] = sh_sc;
            }
        }
    }
}


static void l4_blend_skin_pixel(const L4SkinDraw *draw, int x, int y, uint8_t rgb[3]) {
    int dx = x - draw->x, dy = y - draw->y;
    if (dx < 0 || dy < 0 || dx >= draw->md_w || dy >= draw->md_h) return;
    if (draw->flip_x) dx = draw->md_w - 1 - dx;
    if (draw->flip_y) dy = draw->md_h - 1 - dy;
    int u = draw->u + ((2 * dx + 1) * draw->width) / (2 * draw->md_w);
    int v = draw->v + ((2 * dy + 1) * draw->height) / (2 * draw->md_h);
    const uint8_t *ink = draw->atlas->rgba + ((size_t)v * draw->atlas->width + u) * 4;
    if (!ink[3]) return;
    float alpha = (ink[3] / 255.0f) * draw->opacity;
    for (int c = 0; c < 3; ++c)
        rgb[c] = (uint8_t)(rgb[c] + (ink[c] - rgb[c]) * alpha + 0.5f);
}

/* Decode SAT sprites into:
 *   - g_sprite_rgba    (gameplay sprites: fighters, hit sparks, dust, projectiles)
 *   - g_bg_sprite_rgba (Stage 00 pri=0 celestial orbs & Stage 10 trunk patches behind HUD)
 *   - g_ui_sprite_rgba (pri=1 UI overlays like PAUSE / ROUND / FIGHT! / K.O. / timer when foreground occluder is active)
 * & feed ground-locked shadows */
static void decode_sprites_and_shadows(const YYH_VdpState *vdp, const uint8_t pal_rgb[64][3],
                                       const FighterInfo fighters[4], int n_fighters, int st_idx,
                                       bool split_ui_pri1, bool force_fighters_below_fg) {
    memset(g_sprite_rgba, 0, sizeof(g_sprite_rgba));
    l4_detect_all_fighters(vdp, pal_rgb, fighters);
    memset(g_bg_sprite_rgba, 0, sizeof(g_bg_sprite_rgba));
    g_has_bg_sprites  = false;
    memset(g_ui_sprite_rgba, 0, sizeof(g_ui_sprite_rgba));
    g_has_ui_sprites  = false;
    g_stage00_orb_cnt = 0;

    /* Precompute fighter slot VRAM bases when routing Stage 00/04 custom-stage fighters below overlay.png */
    int f_vbase[4] = { 0, 0, 0, 0 };
    int f_pal[4]   = { -1, -1, -1, -1 };
    if (force_fighters_below_fg && vdp->work_ram) {
        for (int s = 0; s < 4; ++s) {
            if (!fighters[s].active) continue;
            uint32_t fb = 0x8400u + (uint32_t)s * 0x400u;
            uint16_t va = ram_u16(vdp->work_ram, fb + 0x24u);
            f_vbase[s] = (int)(va & 0x07FFu);
            f_pal[s]   = (int)((va >> 13) & 3u) * 16;
        }
    }

    /* Break Sega Mega Drive's 3-sprite-CRAM-line hardware limit in 4P HD-2D mode:
     * On real MD VDP, Slot 2 (0xFF8C00, tiles 0x300..0x36F) shares CRAM Line 3 with Slot 3 (0xFF9000,
     * tiles 0x380..0x3FF). Synthesize Slot 2's own true independent 4th palette directly from the
     * loaded ROM table (including any active .yyhpatch Character Mod) synced frame-for-frame with
     * CRAM Line 3's live fade-in / fade-out / super-dim / white hit-flash! */
    bool use_slot2_vpal = false;
    int  slot2_vbase = 0;
    int  slot2_pal   = 48;
    int  slot2_obj_vbase[3] = { 0, 0, 0 };
    uint8_t slot2_live[16][3];
    if (g_rom_pals_loaded && vdp->work_ram && fighters[2].active &&
        fighters[2].char_idx >= 1 && fighters[2].char_idx <= 11) {
        uint16_t v24_2 = ram_u16(vdp->work_ram, 0x8C24u);
        uint16_t v24_3 = ram_u16(vdp->work_ram, 0x9024u);
        int p2 = (int)((v24_2 >> 13) & 3u) * 16;
        int p3 = (int)((v24_3 >> 13) & 3u) * 16;
        int vb2 = (int)(v24_2 & 0x07FFu);
        if (p2 == 48 && p2 == p3 && vb2 >= 0x180) {
            int c2 = fighters[2].char_idx;
            uint8_t col2 = resolve_slot2_color(vdp->work_ram, fighters);
            int c3 = (fighters[3].active && fighters[3].char_idx >= 1 && fighters[3].char_idx <= 11)
                     ? fighters[3].char_idx : (int)ram_u8(vdp->work_ram, 0xA103u);
            uint8_t col3 = ram_u8(vdp->work_ram, 0xA10Bu);
            if (c2 != c3 || col2 != col3) {
                uint8_t s2_base[16][3], s3_base[16][3];
                resolve_rom_fighter_pal(c2, col2, s2_base);
                resolve_rom_fighter_pal((c3 >= 1 && c3 <= 11) ? c3 : c2, col3, s3_base);

                for (int i = 0; i < 6; ++i) {
                    slot2_live[i][0] = pal_rgb[48 + i][0];
                    slot2_live[i][1] = pal_rgb[48 + i][1];
                    slot2_live[i][2] = pal_rgb[48 + i][2];
                }
                float base_sum[3] = { 0, 0, 0 }, live_sum[3] = { 0, 0, 0 }, white_sum[3] = { 0, 0, 0 };
                for (int i = 6; i < 16; ++i) {
                    for (int ch = 0; ch < 3; ++ch) {
                        base_sum[ch]  += (float)s3_base[i][ch];
                        live_sum[ch]  += (float)pal_rgb[48 + i][ch];
                        white_sum[ch] += (float)(255 - (int)s3_base[i][ch]);
                    }
                }
                for (int i = 6; i < 16; ++i) {
                    for (int ch = 0; ch < 3; ++ch) {
                        float v;
                        if (live_sum[ch] <= base_sum[ch]) {
                            float sc = (base_sum[ch] > 1.0f) ? (live_sum[ch] / base_sum[ch]) : 1.0f;
                            v = (float)s2_base[i][ch] * sc;
                        } else {
                            float t = (white_sum[ch] > 1.0f) ? ((live_sum[ch] - base_sum[ch]) / white_sum[ch]) : 0.0f;
                            if (t > 1.0f) t = 1.0f;
                            v = (float)s2_base[i][ch] + (255.0f - (float)s2_base[i][ch]) * t;
                        }
                        int iv = (int)roundf(v);
                        if (iv < 0) iv = 0;
                        if (iv > 255) iv = 255;
                        slot2_live[i][ch] = (uint8_t)iv;
                    }
                }

                slot2_vbase = vb2;
                slot2_pal   = p2;
                for (int j = 0; j < 3; ++j) {
                    uint32_t ob = 0x8C00u + (uint32_t)(j + 1) * 0x100u;
                    if (ram_u16(vdp->work_ram, ob + 0x04u) == 0x0100u) {
                        uint16_t ov24 = ram_u16(vdp->work_ram, ob + 0x24u);
                        int op  = (int)((ov24 >> 13) & 3u) * 16;
                        int ovb = (int)(ov24 & 0x07FFu);
                        if (op == p2 && ovb >= 0x200 && !(ovb >= 0x380 && ovb < 0x400))
                            slot2_obj_vbase[j] = ovb;
                    }
                }
                use_slot2_vpal = true;
            }
        }
    }

    const int16_t *hs_src = (const int16_t *)(vdp->vram + vdp->hscb);
    int hs_a_cam = (int)hs_src[120 * 2 + 0];
    int vs_a = (int)((*(const uint16_t *)(vdp->vsram + 0)) & 0x3FFu);
    int vs_b = (int)((*(const uint16_t *)(vdp->vsram + 2)) & 0x3FFu);

    /* Collect shadow bounding box observations from tile 0x1A0..0x1AF */
    typedef struct { int x0, y0, x1, y1; } Box;
    Box sh_boxes[16];
    int n_sh_boxes = 0;

    const uint16_t *q = (const uint16_t *)vdp->sat;
    const uint16_t *p = (const uint16_t *)(vdp->vram + vdp->satb);

    bool visited[80];
    memset(visited, 0, sizeof(visited));
    int cur = 0;
    int steps = 0;

    while (cur < 80 && !visited[cur] && steps < 80) {
        visited[cur] = true;
        steps++;
        uint16_t w0 = q[cur * 4 + 0];
        uint16_t w1 = q[cur * 4 + 1];
        uint16_t w2 = p[cur * 4 + 2];
        uint16_t w3 = p[cur * 4 + 3];

        int sy = (int)(w0 & 0x1FF) - 128;
        int sx = (int)(w3 & 0x1FF) - 128;
        int tw = ((w1 >> 10) & 3) + 1;
        int th = ((w1 >> 8)  & 3) + 1;
        int lnk = w1 & 0x7F;
        int pri = (w2 >> 15) & 1;
        int pal = ((w2 >> 13) & 3) * 16;
        int vf  = (w2 >> 12) & 1;
        int hf  = (w2 >> 11) & 1;
        int tid_base = w2 & 0x7FF;
        int sw = tw * 8;
        int sh = th * 8;

        /* Stage 10 (Dark Forest) uses pal=0 pri=0 SAT sprites (tid 0x5D0..0x5FF) to patch tree trunk tops
         * behind the MD Window HUD; during high-altitude juggles the camera pans up and shifts them down to
         * sy ~ 50..88, so strip them across sy < 96 whenever an HD Mod Pack Stage 10 is active! */
        if (st_idx == 5 && g_stage_has_mod[5] && pal == 0 && pri == 0 && sy < 96 && tid_base >= 0x5C0) {
            if (lnk == 0) break;
            cur = lnk;
            continue;
        }

        /* Stage 00 (Dark Tournament) orbiting Day/Night Sun (0x5FC) & Moon (0x5F8):
         * Capture exact screen coordinates & live CRAM color for Mod Pack Stage 00;
         * in Built-in Procedural Stage 00, let native pri=0 celestial sprites render cleanly in g_bg_sprite_rgba! */
        if (st_idx == 0 && g_stage_has_mod[0] && pri == 0 && (tid_base == 0x5F8 || tid_base == 0x5FC)) {
            if (g_stage00_orb_cnt < 2 && sx > -32 && sx < MD_W + 32 && sy + sh > 0 && sy < 208) {
                int k = g_stage00_orb_cnt++;
                g_stage00_orbs[k * 4 + 0] = (float)sx + (float)sw * 0.5f;
                g_stage00_orbs[k * 4 + 1] = (float)sy + (float)sh * 0.5f;
                g_stage00_orbs[k * 4 + 2] = 7.8f;
                g_stage00_orbs[k * 4 + 3] = 0.0f;
                g_stage00_orb_col[k * 4 + 0] = (float)pal_rgb[pal + 2][0] / 255.0f;
                g_stage00_orb_col[k * 4 + 1] = (float)pal_rgb[pal + 2][1] / 255.0f;
                g_stage00_orb_col[k * 4 + 2] = (float)pal_rgb[pal + 2][2] / 255.0f;
                g_stage00_orb_col[k * 4 + 3] = 1.0f;
            }
            if (lnk == 0) break;
            cur = lnk;
            continue;
        }

        if (tid_base >= 0x1A0 && tid_base < 0x1B0) {
            /* Shadow sprite (60Hz flickering black oval) — capture bbox, do NOT draw into sprite tex! */
            if (sx > -48 && sx < MD_W + 48 && sy >= 16 && sy < 224) {
                /* Merge adjacent shadow pieces belonging to same shadow oval */
                bool merged = false;
                for (int b = 0; b < n_sh_boxes; ++b) {
                    if (sx <= sh_boxes[b].x1 + 8 && sx + sw >= sh_boxes[b].x0 - 8 &&
                        sy <= sh_boxes[b].y1 + 8 && sy + sh >= sh_boxes[b].y0 - 8) {
                        if (sx < sh_boxes[b].x0) sh_boxes[b].x0 = sx;
                        if (sy < sh_boxes[b].y0) sh_boxes[b].y0 = sy;
                        if (sx + sw > sh_boxes[b].x1) sh_boxes[b].x1 = sx + sw;
                        if (sy + sh > sh_boxes[b].y1) sh_boxes[b].y1 = sy + sh;
                        merged = true;
                        break;
                    }
                }
                if (!merged && n_sh_boxes < 16) {
                    sh_boxes[n_sh_boxes++] = (Box){ sx, sy, sx + sw, sy + sh };
                }
            }
        } else if (g_l4_sat_replaced[cur]) {
            /* Replaced by Modular L4 True-HD Anime Fighter Sprite (body tiles ONLY; projectiles stay visible!) */
        } else if (tid_base != 0 && sx > -32 && sx < MD_W && sy + sh > 16 && sy < 208) {
            /* Stage 00 (Dark Tournament) puts its orbiting Day/Night Sun (0x5FC) & Moon (0x5F8) on pri=0
             * behind Plane B pri=1 (clouds/pagoda roofs), Plane A pri=1 (stadium stands) & Window pri=1 HUD.
             * Stage 10 (Dark Forest) in Procedural mode also uses pal=0 pri=0 sprites at y<48 for tree trunk
             * tops behind the Window pri=1 HUD — route them to g_bg_sprite_rgba (Pass 1B, behind HD HUD!). */
            bool is_bg_pri0 = (pri == 0 && (st_idx == 0 ||
                (st_idx == 5 && !g_stage_has_mod[5] && pal == 0 && sy < 48 && tid_base >= 0x5C0)));
            bool is_ui_pri1 = false;
            if (!is_bg_pri0 && split_ui_pri1 && pri == 1) {
                if (!force_fighters_below_fg) {
                    /* Stages 02/06/08/10/12/14: authentic MD hardware uses SAT pri=1 strictly for PAUSE/ROUND/FIGHT/KO/HUD UI */
                    is_ui_pri1 = true;
                } else {
                    /* Stage 00/04 base with custom overlay.png: keep fighters/sparks/projectiles below overlay, route PAUSE/banners above! */
                    if (tid_base < 0x0C0) {
                        is_ui_pri1 = true;
                    } else if (pal == 48 && ((tid_base >= 0x250 && tid_base < 0x280) || (tid_base >= 0x2D0 && tid_base < 0x300))) {
                        bool owned_by_fighter = false;
                        for (int fs = 0; fs < 4; ++fs) {
                            if (f_vbase[fs] > 0 && pal == f_pal[fs] &&
                                tid_base >= f_vbase[fs] && tid_base < f_vbase[fs] + 0x80) {
                                owned_by_fighter = true;
                                break;
                            }
                        }
                        if (!owned_by_fighter) is_ui_pri1 = true;
                    }
                }
            }
            uint8_t *target_buf = is_bg_pri0 ? g_bg_sprite_rgba : (is_ui_pri1 ? g_ui_sprite_rgba : g_sprite_rgba);
            uint8_t skin_slot = g_l4_sat_skin[cur];

            bool sprite_uses_slot2_vpal = false;
            if (use_slot2_vpal && !is_bg_pri0 && pal == slot2_pal) {
                if (tid_base >= slot2_vbase && tid_base < slot2_vbase + 0x70) {
                    sprite_uses_slot2_vpal = true;
                } else {
                    for (int j = 0; j < 3; ++j) {
                        if (slot2_obj_vbase[j] > 0 &&
                            tid_base >= slot2_obj_vbase[j] && tid_base < slot2_obj_vbase[j] + 0x40) {
                            sprite_uses_slot2_vpal = true;
                            break;
                        }
                    }
                }
            }

            /* Draw non-shadow sprite in front-to-back order (only write unoccupied alpha==0 pixels) */
            for (int py = 0; py < sh; ++py) {
                int y_scr = sy + py;
                int dst_y = y_scr - 16; /* Active viewport y=0..191 */
                if (dst_y < 0 || dst_y >= ACT_H) continue;
                int src_y = vf ? (sh - 1 - py) : py;
                int cy = src_y >> 3;
                int ry = src_y & 7;
                int row_hs_a = (y_scr < 48) ? hs_a_cam : (int)hs_src[y_scr * 2 + 0];
                int row_hs_b = (int)hs_src[y_scr * 2 + 1];
                for (int px = 0; px < sw; ++px) {
                    int dst_x = sx + px;
                    if (dst_x < 0 || dst_x >= MD_W) continue;
                    uint8_t *dst = &target_buf[(dst_y * MD_W + dst_x) * 4];
                    if (dst[3] != 0) continue; /* Higher-priority sprite already drew here */
                    int src_x = hf ? (sw - 1 - px) : px;
                    int cx = src_x >> 3;
                    int rx = src_x & 7;
                    int tid = tid_base + cx * th + cy;
                    if (tid >= 2048) continue;
                    uint32_t off = ((uint32_t)tid << 5) | ((uint32_t)ry << 2) | ((uint32_t)(rx >> 2) << 1);
                    uint16_t word = *(const uint16_t *)(vdp->vram + off);
                    uint8_t ci = (uint8_t)((word >> ((3 - (rx & 3)) * 4)) & 0xF);
                    if (ci != 0) {
                        if (is_bg_pri0) {
                            /* Exact MD hardware Z-order: Plane B pri=1 & Plane A pri=1 occlude pri=0 sprites */
                            if (plane_pri1_opaque_at(vdp, vdp->ntbb, row_hs_b, vs_b, dst_x, y_scr)) continue;
                            if (plane_pri1_opaque_at(vdp, vdp->ntab, row_hs_a, vs_a, dst_x, y_scr)) continue;
                            g_has_bg_sprites = true;
                        } else if (is_ui_pri1) {
                            g_has_ui_sprites = true;
                        }
                        const uint8_t *rgb = sprite_uses_slot2_vpal ? slot2_live[ci] : pal_rgb[pal + ci];
                        dst[0] = rgb[0];
                        dst[1] = rgb[1];
                        dst[2] = rgb[2];
                        if (skin_slot) l4_blend_skin_pixel(&g_l4_skin_draws[skin_slot - 1], dst_x, dst_y, dst);
                        dst[3] = 255;
                    }
                }
            }
        }

        if (lnk == 0) {
            /* Defense-in-depth: if dummy mask sprite [0] temporarily has lnk==0 while [1] chains onward, keep walking */
            if (cur == 0 && tid_base == 0 && (q[4 + 1] & 0x7F) != 0) {
                cur = 1;
                continue;
            }
            break;
        }
        cur = lnk;
    }

    /* Update ground-locked shadow tracker (eliminates 60Hz flicker & keeps shadow locked to floor while jumping!) */
    int16_t cam_hs = *(const int16_t *)(vdp->vram + vdp->hscb + 120 * 4);
    (void)cam_hs;
    for (int i = 0; i < 4; ++i) {
        if (!fighters[i].active) { g_shadow_slots[i].valid = false; continue; }
        g_shadow_slots[i].age++;
    }

    /* Match observed shadow ellipses to fighter slots using 2D distance (X + 2.5*Y) + round-robin recency
     * so close-range & multi-lane fighters NEVER merge into one slot! */
    for (int b = 0; b < n_sh_boxes; ++b) {
        float bcx = 0.5f * (float)(sh_boxes[b].x0 + sh_boxes[b].x1);
        float bcy = 0.5f * (float)(sh_boxes[b].y0 + sh_boxes[b].y1);
        float brx = fmaxf(17.0f, 0.56f * (float)(sh_boxes[b].x1 - sh_boxes[b].x0));
        float bry = fmaxf(6.5f,  0.48f * (float)(sh_boxes[b].y1 - sh_boxes[b].y0));

        int empty_slot = -1;
        for (int i = 0; i < 4; ++i) {
            if (fighters[i].active && !g_shadow_slots[i].valid) { empty_slot = i; break; }
        }

        int best = -1;
        float best_score = 1e9f;
        float best_raw_d = 1e9f;
        for (int i = 0; i < 4; ++i) {
            if (!fighters[i].active || !g_shadow_slots[i].valid) continue;
            float dx = g_shadow_slots[i].cx - bcx;
            float dy = (g_shadow_slots[i].ground_y - bcy) * 2.5f;
            float raw_d = sqrtf(dx * dx + dy * dy);
            /* Penalize a slot updated just 1 frame ago since MD alternates 1 shadow/frame across fighters */
            float score = raw_d + ((n_fighters >= 2 && g_shadow_slots[i].age <= 1) ? 24.0f : 0.0f);
            if (score < best_score) { best_score = score; best_raw_d = raw_d; best = i; }
        }

        if (empty_slot >= 0 && (best < 0 || best_raw_d > 10.0f)) {
            best = empty_slot;
        } else if (best < 0 || best_raw_d > 72.0f) {
            /* Fall back to oldest active fighter slot */
            int oldest = -1, max_age = -1;
            for (int i = 0; i < 4; ++i) {
                if (fighters[i].active && g_shadow_slots[i].age > max_age) {
                    max_age = g_shadow_slots[i].age;
                    oldest = i;
                }
            }
            if (oldest >= 0) best = oldest;
        }

        if (best >= 0) {
            g_shadow_slots[best].valid = true;
            g_shadow_slots[best].cx    = bcx;
            g_shadow_slots[best].rx    = brx;
            g_shadow_slots[best].ry    = bry;
            g_shadow_slots[best].age   = 0;
            g_shadow_slots[best].ground_y = bcy;
        }
    }
    /* Expire stale shadow slots if a fighter disappears */
    for (int i = 0; i < 4; ++i) {
        if (g_shadow_slots[i].age > 8 || n_fighters == 0)
            g_shadow_slots[i].valid = false;
    }

    /* Fast 1-pass RGB border dilation on transparent pixels adjacent to opaque sprite pixels */
    dilate_sprite_rgba_border(g_sprite_rgba, g_sprite_dil);
    if (g_has_bg_sprites) {
        dilate_sprite_rgba_border(g_bg_sprite_rgba, g_bg_sprite_dil);
    }
    if (g_has_ui_sprites) {
        dilate_sprite_rgba_border(g_ui_sprite_rgba, g_ui_sprite_dil);
    }
}

/* ============================================================================
 * GPU HUD Quad & Text Helpers (1280x768 Virtual Space)
 * ==========================================================================*/
static GLint g_hud_uRect, g_hud_uUV, g_hud_uTex, g_hud_uMode, g_hud_uColTop, g_hud_uColBot, g_hud_uGain;

static void hud_begin(const float gain[3]) {
    glUseProgram(g_prog_hud);
    g_hud_uRect   = glGetUniformLocation(g_prog_hud, "uRect");
    g_hud_uUV     = glGetUniformLocation(g_prog_hud, "uUV");
    g_hud_uTex    = glGetUniformLocation(g_prog_hud, "uTex");
    g_hud_uMode   = glGetUniformLocation(g_prog_hud, "uMode");
    g_hud_uColTop = glGetUniformLocation(g_prog_hud, "uColorTop");
    g_hud_uColBot = glGetUniformLocation(g_prog_hud, "uColorBot");
    g_hud_uGain   = glGetUniformLocation(g_prog_hud, "uGain");
    glUniform3f(g_hud_uGain, gain[0], gain[1], gain[2]);
    glUniform1i(g_hud_uTex, 0);
    glEnable(GL_BLEND);
    glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA);
}

static void hud_rect_solid(float x, float y, float w, float h, float r, float g, float b, float a) {
    if (w <= 0.0f || h <= 0.0f) return;
    glUniform1i(g_hud_uMode, 0);
    glUniform4f(g_hud_uRect, x, y, w, h);
    glUniform4f(g_hud_uUV, 0.0f, 0.0f, 1.0f, 1.0f);
    glUniform4f(g_hud_uColTop, r, g, b, a);
    glDrawArrays(GL_TRIANGLE_STRIP, 0, 4);
}

static void hud_rect_grad(float x, float y, float w, float h,
                          float r0, float g0, float b0,
                          float r1, float g1, float b1) {
    if (w <= 0.0f || h <= 0.0f) return;
    glUniform1i(g_hud_uMode, 2);
    glUniform4f(g_hud_uRect, x, y, w, h);
    glUniform4f(g_hud_uUV, 0.0f, 0.0f, 1.0f, 1.0f);
    glUniform4f(g_hud_uColTop, r0, g0, b0, 1.0f);
    glUniform4f(g_hud_uColBot, r1, g1, b1, 1.0f);
    glDrawArrays(GL_TRIANGLE_STRIP, 0, 4);
}

static void hud_rect_anime_band(float x, float y, float w, float h,
                                float r0, float g0, float b0, float a0,
                                float r1, float g1, float b1, float a1) {
    if (w <= 0.0f || h <= 0.0f) return;
    glUniform1i(g_hud_uMode, 6);
    glUniform4f(g_hud_uRect, x, y, w, h);
    glUniform4f(g_hud_uUV, 0.0f, 0.0f, 1.0f, 1.0f);
    glUniform4f(g_hud_uColTop, r0, g0, b0, a0);
    glUniform4f(g_hud_uColBot, r1, g1, b1, a1);
    glDrawArrays(GL_TRIANGLE_STRIP, 0, 4);
}

static void hud_rect_trim_line(float x, float y, float w, float h,
                               float r0, float g0, float b0, float a0,
                               float r1, float g1, float b1) {
    if (w <= 0.0f || h <= 0.0f) return;
    glUniform1i(g_hud_uMode, 9);
    glUniform4f(g_hud_uRect, x, y, w, h);
    glUniform4f(g_hud_uUV, 0.0f, 0.0f, 1.0f, 1.0f);
    glUniform4f(g_hud_uColTop, r0, g0, b0, a0);
    glUniform4f(g_hud_uColBot, r1, g1, b1, a0);
    glDrawArrays(GL_TRIANGLE_STRIP, 0, 4);
}

static void hud_draw_spirit_orb(float cx, float cy, float radius, bool lit, bool is_gold, float alpha) {
    if (radius <= 0.5f || alpha <= 0.001f) return;
    glUniform1i(g_hud_uMode, 8);
    glUniform4f(g_hud_uRect, cx - radius, cy - radius, radius * 2.0f, radius * 2.0f);
    glUniform4f(g_hud_uUV, 0.0f, 0.0f, 1.0f, 1.0f);
    if (lit) {
        if (is_gold) {
            glUniform4f(g_hud_uColTop, 1.00f, 0.98f, 0.56f, alpha);
            glUniform4f(g_hud_uColBot, 0.96f, 0.58f, 0.04f, 0.95f);
        } else {
            glUniform4f(g_hud_uColTop, 0.78f, 1.00f, 1.00f, alpha);
            glUniform4f(g_hud_uColBot, 0.06f, 0.68f, 0.98f, 0.95f);
        }
    } else {
        glUniform4f(g_hud_uColTop, 0.18f, 0.14f, 0.34f, alpha * 0.92f);
        glUniform4f(g_hud_uColBot, 0.08f, 0.06f, 0.16f, 0.12f);
    }
    glDrawArrays(GL_TRIANGLE_STRIP, 0, 4);
}

static void hud_draw_text_grad_cps(const uint32_t *cps, int px_size, float x, float baseline_y,
                                   float r0, float g0, float b0,
                                   float r1, float g1, float b1,
                                   float alpha, float scale_x, float scale_y, bool shadow) {
    if (!g_tex_atlas || !cps || alpha <= 0.005f) return;
    glActiveTexture(GL_TEXTURE0);
    glBindTexture(GL_TEXTURE_2D, g_tex_atlas);

    /* Pass 0: Crisp arcade drop shadow */
    if (shadow) {
        glUniform1i(g_hud_uMode, 3);
        glUniform4f(g_hud_uColTop, 0.02f, 0.01f, 0.06f, 0.62f * alpha);
        float pen = x + 4.0f * scale_x;
        float sy_off = baseline_y + 4.0f * scale_y;
        for (int i = 0; cps[i] != 0; ++i) {
            const GlyphEntry *gl = find_glyph(cps[i], px_size);
            if (!gl) continue;
            if (gl->ow > 0 && gl->oh > 0) {
                int pad = (gl->ow - gl->w) / 2;
                float gx = pen + (float)(gl->xoff - pad) * scale_x;
                float gy = sy_off + (float)(gl->yoff - pad) * scale_y;
                glUniform4f(g_hud_uRect, gx, gy, (float)gl->ow * scale_x, (float)gl->oh * scale_y);
                glUniform4f(g_hud_uUV, gl->ou0, gl->ov0, gl->ou1, gl->ov1);
                glDrawArrays(GL_TRIANGLE_STRIP, 0, 4);
            }
            pen += (float)gl->advance * scale_x;
        }
    }

    /* Pass 1: Thick circular jet-black anime ink outline */
    glUniform1i(g_hud_uMode, 3);
    glUniform4f(g_hud_uColTop, 0.03f, 0.03f, 0.06f, 0.98f * alpha);
    float pen = x;
    for (int i = 0; cps[i] != 0; ++i) {
        const GlyphEntry *gl = find_glyph(cps[i], px_size);
        if (!gl) continue;
        if (gl->ow > 0 && gl->oh > 0) {
            int pad = (gl->ow - gl->w) / 2;
            float gx = pen + (float)(gl->xoff - pad) * scale_x;
            float gy = baseline_y + (float)(gl->yoff - pad) * scale_y;
            glUniform4f(g_hud_uRect, gx, gy, (float)gl->ow * scale_x, (float)gl->oh * scale_y);
            glUniform4f(g_hud_uUV, gl->ou0, gl->ov0, gl->ou1, gl->ov1);
            glDrawArrays(GL_TRIANGLE_STRIP, 0, 4);
        }
        pen += (float)gl->advance * scale_x;
    }

    /* Pass 2: Metallic vertical anime gradient fill */
    glUniform1i(g_hud_uMode, 7);
    glUniform4f(g_hud_uColTop, r0, g0, b0, alpha);
    glUniform4f(g_hud_uColBot, r1, g1, b1, alpha);
    pen = x;
    for (int i = 0; cps[i] != 0; ++i) {
        const GlyphEntry *gl = find_glyph(cps[i], px_size);
        if (!gl) continue;
        if (gl->w > 0 && gl->h > 0) {
            float gx = pen + (float)gl->xoff * scale_x;
            float gy = baseline_y + (float)gl->yoff * scale_y;
            glUniform4f(g_hud_uRect, gx, gy, (float)gl->w * scale_x, (float)gl->h * scale_y);
            glUniform4f(g_hud_uUV, gl->u0, gl->v0, gl->u1, gl->v1);
            glDrawArrays(GL_TRIANGLE_STRIP, 0, 4);
        }
        pen += (float)gl->advance * scale_x;
    }
}

static void hud_rect_tex(float x, float y, float w, float h, GLuint tex, float v0, float v1) {
    if (!tex || w <= 0.0f || h <= 0.0f) return;
    glActiveTexture(GL_TEXTURE0);
    glBindTexture(GL_TEXTURE_2D, tex);
    glUniform1i(g_hud_uMode, 1);
    glUniform4f(g_hud_uRect, x, y, w, h);
    glUniform4f(g_hud_uUV, 0.0f, v0, 1.0f, v1);
    glUniform4f(g_hud_uColTop, 1.0f, 1.0f, 1.0f, 1.0f);
    glDrawArrays(GL_TRIANGLE_STRIP, 0, 4);
}

static float hud_measure_text_cps(const uint32_t *cps, int px_size) {
    float tw = 0.0f;
    for (int i = 0; cps[i] != 0; ++i) {
        const GlyphEntry *gl = find_glyph(cps[i], px_size);
        if (gl) tw += (float)gl->advance;
    }
    return tw;
}

static void hud_rect_proc_portrait(float x, float y, float w, float h, GLuint tex) {
    glActiveTexture(GL_TEXTURE0);
    glBindTexture(GL_TEXTURE_2D, tex);
    glUniform1i(g_hud_uMode, 5);
    glUniform4f(g_hud_uRect, x, y, w, h);
    /* Trim 2px original 16-bit portrait border so the live-ROM 4x portrait fills our HD frame cleanly */
    glUniform4f(g_hud_uUV, 2.0f / 32.0f, 2.0f / 32.0f, 30.0f / 32.0f, 30.0f / 32.0f);
    glUniform4f(g_hud_uColTop, 1.0f, 1.0f, 1.0f, 1.0f);
    glDrawArrays(GL_TRIANGLE_STRIP, 0, 4);
}

static void hud_draw_text_cps_ex(const uint32_t *cps, int px_size, float x, float baseline_y,
                                 float r, float g, float b, float scale_x, float scale_y) {
    if (!g_tex_atlas) return;
    glActiveTexture(GL_TEXTURE0);
    glBindTexture(GL_TEXTURE_2D, g_tex_atlas);
    glUniform1i(g_hud_uMode, 3);

    /* Pass 1: Thick black outline for 1994 arcade pop */
    float pen = x;
    glUniform4f(g_hud_uColTop, 0.04f, 0.04f, 0.06f, 0.98f);
    for (int i = 0; cps[i] != 0; ++i) {
        const GlyphEntry *gl = find_glyph(cps[i], px_size);
        if (!gl) continue;
        if (gl->ow > 0 && gl->oh > 0) {
            int pad = (gl->ow - gl->w) / 2;
            float gx = pen + (float)(gl->xoff - pad) * scale_x;
            float gy = baseline_y + (float)(gl->yoff - pad) * scale_y;
            glUniform4f(g_hud_uRect, gx, gy, (float)gl->ow * scale_x, (float)gl->oh * scale_y);
            glUniform4f(g_hud_uUV, gl->ou0, gl->ov0, gl->ou1, gl->ov1);
            glDrawArrays(GL_TRIANGLE_STRIP, 0, 4);
        }
        pen += (float)gl->advance * scale_x;
    }

    /* Pass 2: Crisp foreground fill */
    pen = x;
    glUniform4f(g_hud_uColTop, r, g, b, 1.0f);
    for (int i = 0; cps[i] != 0; ++i) {
        const GlyphEntry *gl = find_glyph(cps[i], px_size);
        if (!gl) continue;
        if (gl->w > 0 && gl->h > 0) {
            float gx = pen + (float)gl->xoff * scale_x;
            float gy = baseline_y + (float)gl->yoff * scale_y;
            glUniform4f(g_hud_uRect, gx, gy, (float)gl->w * scale_x, (float)gl->h * scale_y);
            glUniform4f(g_hud_uUV, gl->u0, gl->v0, gl->u1, gl->v1);
            glDrawArrays(GL_TRIANGLE_STRIP, 0, 4);
        }
        pen += (float)gl->advance * scale_x;
    }
}

static void hud_draw_text_cps(const uint32_t *cps, int px_size, float x, float baseline_y,
                              float r, float g, float b, float scale_x) {
    hud_draw_text_cps_ex(cps, px_size, x, baseline_y, r, g, b, scale_x, 1.0f);
}

/* Draw crisp bordered AI version badge pill (e.g. [V6.4], [V5.0]) matching play_vs_ai.lua aesthetic!
 * Returns pixel width of the drawn pill so caller can align adjacent character name cleanly. */
static float hud_draw_version_badge_ex(float bx, float by, float scale, const char *label, bool is_gold) {
    if (!label || !label[0]) label = "AI";
    uint32_t cps[16];
    int n = 0;
    float tw = 0.0f;
    for (int i = 0; label[i] && n < 14; ++i) {
        uint32_t cp = (uint32_t)toupper((unsigned char)label[i]);
        const GlyphEntry *gl = find_glyph(cp, 22);
        if (gl) {
            cps[n++] = cp;
            tw += (float)gl->advance * scale;
        }
    }
    cps[n] = 0;
    if (n == 0) return 0.0f;

    float bw = fmaxf(58.0f * scale, tw + 16.0f * scale);
    float bh = 30.0f * scale;
    float br = is_gold ? 0.85f : 0.16f;
    float bg = is_gold ? 0.61f : 0.60f;
    float bb = is_gold ? 0.12f : 0.78f;
    float tr = is_gold ? 1.00f : 0.34f;
    float tg = is_gold ? 0.88f : 0.96f;
    float tb = is_gold ? 0.28f : 1.00f;

    /* Outer dark outline -> colored arcade border -> dark navy fill -> centered crisp text */
    hud_rect_solid(bx - 2.0f, by - 2.0f, bw + 4.0f, bh + 4.0f, 0.02f, 0.03f, 0.05f, 0.96f);
    hud_rect_solid(bx,        by,        bw,        bh,        br,    bg,    bb,    1.00f);
    hud_rect_solid(bx + 2.5f, by + 2.5f, bw - 5.0f, bh - 5.0f, 0.05f, 0.08f, 0.15f, 0.94f);

    float tx = bx + (bw - tw) * 0.5f;
    float ty = by + 22.0f * scale;
    hud_draw_text_cps_ex(cps, 22, tx, ty, tr, tg, tb, scale, scale);
    return bw;
}

static float hud_draw_version_badge(float bx, float by, const char *label, bool is_gold) {
    return hud_draw_version_badge_ex(bx, by, 1.0f, label, is_gold);
}

/* Render exact original-layout 2P HD HUD (user-approved layout: non-mirrored P2, 56px->224px bars,
 * hardware-synced low-HP / super-ready flashing, and crisp [V6.4] version badges!) */
static void render_hd_hud_2p(const YYH_VdpState *vdp, const FighterInfo f[2],
                             int p1_hp_px, int p1_sp_px, int p2_hp_px, int p2_sp_px,
                             const float hud_gain[3]) {
    hud_begin(hud_gain);

    const uint16_t *ntw = (const uint16_t *)(vdp->vram + vdp->ntwb);
    int hp_px[2] = { p1_hp_px, p2_hp_px };
    int sp_px[2] = { p1_sp_px, p2_sp_px };
    const float port_x[2] = { 160.0f, 736.0f };
    const float bar_x[2]  = { 288.0f, 864.0f };
    const float lbl_x[2]  = { 518.0f, 1094.0f };
    const float tag_x[2]  = { 290.0f, 866.0f };
    const float name_x[2] = { 348.0f, 924.0f };
    const int   lbl_col[2]= { 16, 34 }; /* Window tile col of 体 / 霊 */

    /* Detect active 2P fighter slots (usually 0 & 3, scanned dynamically for full vanilla-mode safety) */
    int slot_idx[2] = { 0, 3 };
    {
        static const uint32_t SB2[4] = { 0x8400, 0x8800, 0x8C00, 0x9000 };
        int k = 0;
        for (int s = 0; s < 4 && k < 2; ++s) {
            if (ram_u16(vdp->work_ram, SB2[s] + 0x04) == 0x0100 && ram_u8(vdp->work_ram, SB2[s] + 0x6F) > 0)
                slot_idx[k++] = s;
        }
    }

    /* Detect P1/P2 control type from M68K RAM 0xA10C/0xA10D (1=1P, 4=2P, 2=CPU) */
    uint8_t ctrl[2] = { ram_u8(vdp->work_ram, 0xA10C), ram_u8(vdp->work_ram, 0xA10D) };

    for (int side = 0; side < 2; ++side) {
        int cidx = f[side].char_idx;
        if (cidx < 1 || cidx > 11) continue;

        /* Hardware-exact Low-HP (<=50%) & Super-Ready flashing detection from VRAM Window tiles!
         * ROM toggles 体 (0x00E lit <-> 0x002 dark) when HP<=50%, and 霊 (0x00F lit <-> 0x003 dark) when SP is full! */
        int tai_tid = ntw[2 * 64 + lbl_col[side]] & 0x7FF;
        int rei_tid = ntw[3 * 64 + lbl_col[side]] & 0x7FF;
        bool low_hp      = (f[side].hp > 0 && f[side].hp <= 111);
        bool super_sp    = (cidx == 6) ? (f[side].sp >= 50) : (f[side].sp >= 200);
        bool tai_lit     = (tai_tid == 0x00E);
        bool rei_lit     = (rei_tid == 0x00F);
        bool super_ready = low_hp && super_sp;

        /* 1. Portrait Frame (white bevel pulses warm gold-orange on Super-Ready lit frames!) */
        float px = port_x[side];
        hud_rect_solid(px - 2.0f, 0.0f, 132.0f, 130.0f, 0.04f, 0.04f, 0.06f, 0.96f);
        if (super_ready && tai_lit)
            hud_rect_solid(px, 2.0f, 128.0f, 124.0f, 1.00f, 0.86f, 0.24f, 1.00f);
        else
            hud_rect_solid(px, 2.0f, 128.0f, 124.0f, 0.95f, 0.96f, 1.00f, 1.00f);
        hud_rect_solid(px + 4.0f, 6.0f, 120.0f, 116.0f, 0.08f, 0.08f, 0.12f, 1.00f);
        if (g_tex_portrait[cidx])
            hud_rect_tex(px + 6.0f, 8.0f, 116.0f, 112.0f, g_tex_portrait[cidx], 0.0f, 1.0f);
        else if (g_tex_portrait_proc[cidx])
            hud_rect_proc_portrait(px + 6.0f, 8.0f, 116.0f, 112.0f, g_tex_portrait_proc[cidx]);

        /* 2. HP Bar (exact MD 56px -> 224px; pulses warm gold/crimson highlight when low-HP super threshold reached!) */
        float bx = bar_x[side];
        if (low_hp && tai_lit)
            hud_rect_solid(bx - 3.0f, 5.0f, 230.0f, 26.0f, 0.96f, 0.34f, 0.12f, 0.98f);
        else
            hud_rect_solid(bx - 3.0f, 5.0f, 230.0f, 26.0f, 0.04f, 0.04f, 0.06f, 0.96f);
        hud_rect_grad(bx, 8.0f, 224.0f, 20.0f, 0.90f, 0.08f, 0.08f, 0.68f, 0.03f, 0.04f);
        float hp_w = (float)(hp_px[side] * 4);
        if (hp_w > 224.0f) hp_w = 224.0f;
        if (hp_w > 0.0f) {
            if (low_hp && tai_lit)
                hud_rect_grad(bx, 8.0f, hp_w, 20.0f, 1.00f, 1.00f, 0.68f, 1.00f, 0.86f, 0.22f);
            else
                hud_rect_grad(bx, 8.0f, hp_w, 20.0f, 1.00f, 0.97f, 0.24f, 0.96f, 0.78f, 0.05f);
        }

        /* 3. Spirit (SP) Bar (exact MD 56px -> 224px; pulses bright electric cyan-white when full SP!) */
        if (super_sp && rei_lit)
            hud_rect_solid(bx - 3.0f, 37.0f, 230.0f, 26.0f, 0.28f, 0.88f, 1.00f, 0.98f);
        else
            hud_rect_solid(bx - 3.0f, 37.0f, 230.0f, 26.0f, 0.04f, 0.04f, 0.06f, 0.96f);
        hud_rect_grad(bx, 40.0f, 224.0f, 20.0f, 0.06f, 0.24f, 0.86f, 0.03f, 0.14f, 0.62f);
        float sp_w = (float)(sp_px[side] * 4);
        if (sp_w > 224.0f) sp_w = 224.0f;
        if (sp_w > 0.0f) {
            if (super_sp && rei_lit)
                hud_rect_grad(bx, 40.0f, sp_w, 20.0f, 0.80f, 1.00f, 1.00f, 0.36f, 0.94f, 1.00f);
            else
                hud_rect_grad(bx, 40.0f, sp_w, 20.0f, 0.42f, 0.98f, 1.00f, 0.12f, 0.80f, 0.96f);
        }

        /* 4. Bar labels 体 & 霊 (exact hardware flashing sync for Low-HP & Full-Spirit super indicator!) */
        uint32_t tai[2] = { 0x4F53, 0 };
        uint32_t rei[2] = { 0x970A, 0 };
        if (low_hp || tai_lit) {
            if (tai_lit) hud_draw_text_cps(tai, 26, lbl_x[side], 27.0f, 1.00f, 0.95f, 0.38f, 1.0f);
            else         hud_draw_text_cps(tai, 26, lbl_x[side], 27.0f, 0.38f, 0.12f, 0.12f, 1.0f);
        } else {
            hud_draw_text_cps(tai, 26, lbl_x[side], 27.0f, 1.00f, 1.00f, 1.00f, 1.0f);
        }
        if (super_sp || rei_lit) {
            if (rei_lit) hud_draw_text_cps(rei, 26, lbl_x[side], 59.0f, 0.90f, 1.00f, 1.00f, 1.0f);
            else         hud_draw_text_cps(rei, 26, lbl_x[side], 59.0f, 0.16f, 0.30f, 0.50f, 1.0f);
        } else {
            hud_draw_text_cps(rei, 26, lbl_x[side], 59.0f, 0.68f, 0.95f, 1.00f, 1.0f);
        }

        /* 5. Player Tag (or crisp bordered Version Badge [V2.4] / [V6.4] / [V5.0] when AI-controlled!) */
        int fslot = slot_idx[side];
        int live_pp = (g_ai.enabled && !g_ai.replay_mode) ? g_ai.live_slot_pad_port[fslot] : -1;
        bool is_ai_side = false;
        const char *btxt = g_ai.ai_badge;
        if (g_ai.enabled && !g_ai.replay_mode) {
            if (live_pp >= 0 && live_pp < 4 && g_ai.live_ai_port[live_pp]) {
                is_ai_side = true;
                if (g_ai.live_slot_badge[fslot][0]) btxt = g_ai.live_slot_badge[fslot];
            }
        } else if (g_ai.enabled && g_ai.replay_mode) {
            is_ai_side = g_ai.flexible_roster ? g_ai.ai_port[side] : ((side == 0 && g_ai.ai_p1) || (side == 1 && g_ai.ai_p2));
            if (g_ai.flexible_roster && g_ai.slot_badge[fslot][0]) btxt = g_ai.slot_badge[fslot];
        }
        float name_shift = 0.0f;
        if (is_ai_side) {
            bool use_gold = (side == 1); /* Matches play_vs_ai.lua: P1=Cyan, P2=Gold in 2P */
            float bw = hud_draw_version_badge(bar_x[side], 68.0f, btxt, use_gold);
            if (bw > 56.0f) name_shift = bw - 56.0f + 4.0f;
        } else {
            uint32_t tag[3] = { 0, 'P', 0 };
            float tr = 0.25f, tg = 0.98f, tb = 0.30f;
            if (g_net.cfg.enabled) {
                if (side == 0) { tag[0] = '1'; }
                else           { tag[0] = '2'; tr = 0.28f; tg = 0.95f; tb = 0.92f; }
            } else if (g_ai.enabled && !g_ai.replay_mode && !g_ai.match_from_builder) {
                if (live_pp >= 0 && live_pp < 4) {
                    tag[0] = (uint32_t)('1' + live_pp);
                    if (live_pp == 0)      { tr = 0.25f; tg = 0.98f; tb = 0.30f; }
                    else if (live_pp == 1) { tr = 0.28f; tg = 0.95f; tb = 0.92f; }
                    else if (live_pp == 2) { tr = 1.00f; tg = 0.82f; tb = 0.25f; }
                    else                   { tr = 0.86f; tg = 0.55f; tb = 1.00f; }
                } else {
                    tag[0] = 'C'; tr = 0.85f; tg = 0.90f; tb = 1.00f;
                }
            } else if (g_ai.enabled && g_ai.flexible_roster) {
                if (g_ai.slot_brain[fslot] == BRAIN_ROM_CPU) {
                    tag[0] = 'C'; tr = 0.85f; tg = 0.90f; tb = 1.00f;
                } else if (side == 0) {
                    tag[0] = '1';
                } else {
                    tag[0] = '2'; tr = 0.28f; tg = 0.95f; tb = 0.92f;
                }
            } else if (side == 0) {
                if (ctrl[0] == 2) { tag[0] = 'C'; tr = 0.85f; tg = 0.90f; tb = 1.00f; }
                else              { tag[0] = '1'; }
            } else {
                if (ctrl[1] == 4) { tag[0] = '2'; }
                else              { tag[0] = 'C'; tr = 0.85f; tg = 0.90f; tb = 1.00f; }
            }
            hud_draw_text_cps(tag, 30, tag_x[side], 96.0f, tr, tg, tb, 1.0f);
        }

        /* 6. Character Kanji Name (Mod custom name when mounted, otherwise exact ROM name) */
        const uint32_t *name_cps = (g_mod_names_cp[cidx][0] != 0) ? g_mod_names_cp[cidx] : CHAR_NAMES_CP[cidx];
        int nlen = 0;
        while (name_cps[nlen] != 0) nlen++;
        int name_px = (nlen > 3) ? 34 : 44;
        float base_y = (nlen > 3) ? 105.0f : 110.0f;
        float sx = (nlen > 3) ? 0.90f : 1.0f;
        hud_draw_text_cps(name_cps, name_px, name_x[side] + name_shift, base_y, 1.00f, 1.00f, 1.00f, sx);
    }
}

/* Render crisp 4P / 3P HD HUD (2v2, 1v3, 4P Battle Royale, Tag) with compact 4x HD anime portraits,
 * hardware-exact VRAM HP/SP bars, low-HP/full-SP super-ready flashing, team accent strips, KO dimming,
 * and [V5.0]/[V6.4] AI version badges — all strictly inside the 128px top HUD band! */
static void render_hd_hud_4p(const YYH_VdpState *vdp, const FighterInfo fighters[4],
                             const int hp_px[4], const int sp_px[4], const bool slot_valid[4],
                             const float hud_gain[3]) {
    hud_begin(hud_gain);

    const uint16_t *ntw = (const uint16_t *)(vdp->vram + vdp->ntwb);
    static const int bar_col[4] = { 2, 11, 20, 29 };
    static const int lbl_col[4] = { 9, 18, 27, 36 };
    const float card_w = 304.0f;
    const float bar_w  = 182.0f;

    for (int s = 0; s < 4; ++s) {
        if (!slot_valid[s]) continue;
        int cidx = fighters[s].active ? fighters[s].char_idx : (int)ram_u8(vdp->work_ram, 0xA100u + (uint32_t)s);
        if (cidx < 1 || cidx > 11) continue;

        float x0 = 14.0f + (float)s * 316.0f;
        float bx = x0 + 96.0f;
        float lx = bx + bar_w + 5.0f;

        /* Hardware-exact Low-HP & Full-SP super-ready flash detection from VRAM Window tiles */
        int tai_tid = ntw[2 * 64 + lbl_col[s]] & 0x7FF;
        int rei_tid = ntw[3 * 64 + lbl_col[s]] & 0x7FF;
        bool is_ko       = (!fighters[s].active) || (fighters[s].hp <= 0 && hp_px[s] == 0);
        bool low_hp      = !is_ko && (fighters[s].hp > 0 && fighters[s].hp <= 111);
        bool super_sp    = !is_ko && ((cidx == 6) ? (fighters[s].sp >= 50) : (fighters[s].sp >= 200));
        bool tai_lit     = (tai_tid == 0x00E);
        bool rei_lit     = (rei_tid == 0x00F);
        bool super_ready = low_hp && super_sp;

        /* 1. Compact 4x HD Anime Portrait (88x84 outer frame + 4px team color accent strip) */
        hud_rect_solid(x0 - 2.0f, 2.0f, 92.0f, 92.0f, 0.03f, 0.04f, 0.06f, 0.96f);
        if (super_ready && tai_lit)
            hud_rect_solid(x0, 4.0f, 88.0f, 84.0f, 1.00f, 0.86f, 0.24f, 1.00f);
        else if (is_ko)
            hud_rect_solid(x0, 4.0f, 88.0f, 84.0f, 0.42f, 0.44f, 0.50f, 1.00f);
        else
            hud_rect_solid(x0, 4.0f, 88.0f, 84.0f, 0.95f, 0.96f, 1.00f, 1.00f);
        hud_rect_solid(x0 + 3.0f, 7.0f, 82.0f, 78.0f, 0.08f, 0.08f, 0.12f, 1.00f);
        if (g_tex_portrait[cidx])
            hud_rect_tex(x0 + 5.0f, 9.0f, 78.0f, 74.0f, g_tex_portrait[cidx], 0.0f, 1.0f);
        else if (g_tex_portrait_proc[cidx])
            hud_rect_proc_portrait(x0 + 5.0f, 9.0f, 78.0f, 74.0f, g_tex_portrait_proc[cidx]);
        if (is_ko)
            hud_rect_solid(x0 + 5.0f, 9.0f, 78.0f, 74.0f, 0.03f, 0.04f, 0.07f, 0.58f);

        /* Team accent strip below portrait (1=Sky Cyan, 2=Coral Red, 3=Amber, 4=Emerald) */
        uint8_t tm = fighters[s].active ? fighters[s].team : (uint8_t)((s == 0) ? 1 : 2);
        float tmr = 0.22f, tmg = 0.76f, tmb = 0.98f;
        if (tm == 2)      { tmr = 0.96f; tmg = 0.28f; tmb = 0.38f; }
        else if (tm == 3) { tmr = 0.98f; tmg = 0.72f; tmb = 0.16f; }
        else if (tm == 4) { tmr = 0.24f; tmg = 0.86f; tmb = 0.46f; }
        if (is_ko) { tmr *= 0.45f; tmg *= 0.45f; tmb *= 0.45f; }
        hud_rect_solid(x0, 88.0f, 88.0f, 4.0f, tmr, tmg, tmb, 1.00f);

        /* 2. HD Gradient HP Bar (182x18 px, scaled cleanly from 0..56 MD px) */
        if (low_hp && tai_lit)
            hud_rect_solid(bx - 3.0f, 3.0f, bar_w + 6.0f, 24.0f, 0.96f, 0.34f, 0.12f, 0.98f);
        else
            hud_rect_solid(bx - 3.0f, 3.0f, bar_w + 6.0f, 24.0f, 0.04f, 0.04f, 0.06f, 0.96f);
        hud_rect_grad(bx, 6.0f, bar_w, 18.0f, 0.90f, 0.08f, 0.08f, 0.68f, 0.03f, 0.04f);
        float hw = (float)hp_px[s] * (bar_w / 56.0f);
        if (hw > bar_w) hw = bar_w;
        if (hw > 0.0f) {
            if (low_hp && tai_lit)
                hud_rect_grad(bx, 6.0f, hw, 18.0f, 1.00f, 1.00f, 0.68f, 1.00f, 0.86f, 0.22f);
            else
                hud_rect_grad(bx, 6.0f, hw, 18.0f, 1.00f, 0.97f, 0.24f, 0.96f, 0.78f, 0.05f);
        }

        /* 3. HD Gradient SP Bar (182x18 px, scaled cleanly from 0..56 MD px) */
        if (super_sp && rei_lit)
            hud_rect_solid(bx - 3.0f, 29.0f, bar_w + 6.0f, 24.0f, 0.28f, 0.88f, 1.00f, 0.98f);
        else
            hud_rect_solid(bx - 3.0f, 29.0f, bar_w + 6.0f, 24.0f, 0.04f, 0.04f, 0.06f, 0.96f);
        hud_rect_grad(bx, 32.0f, bar_w, 18.0f, 0.06f, 0.24f, 0.86f, 0.03f, 0.14f, 0.62f);
        float sw = (float)sp_px[s] * (bar_w / 56.0f);
        if (sw > bar_w) sw = bar_w;
        if (sw > 0.0f) {
            if (super_sp && rei_lit)
                hud_rect_grad(bx, 32.0f, sw, 18.0f, 0.80f, 1.00f, 1.00f, 0.36f, 0.94f, 1.00f);
            else
                hud_rect_grad(bx, 32.0f, sw, 18.0f, 0.42f, 0.98f, 1.00f, 0.12f, 0.80f, 0.96f);
        }

        /* 4. Bar labels 体 & 霊 (hardware-synced low-HP / full-SP flash) */
        uint32_t tai[2] = { 0x4F53, 0 };
        uint32_t rei[2] = { 0x970A, 0 };
        if (low_hp || tai_lit) {
            if (tai_lit) hud_draw_text_cps_ex(tai, 26, lx, 22.0f, 1.00f, 0.95f, 0.38f, 0.84f, 0.84f);
            else         hud_draw_text_cps_ex(tai, 26, lx, 22.0f, 0.38f, 0.12f, 0.12f, 0.84f, 0.84f);
        } else {
            hud_draw_text_cps_ex(tai, 26, lx, 22.0f, is_ko ? 0.55f : 1.00f, is_ko ? 0.55f : 1.00f, is_ko ? 0.58f : 1.00f, 0.84f, 0.84f);
        }
        if (super_sp || rei_lit) {
            if (rei_lit) hud_draw_text_cps_ex(rei, 26, lx, 48.0f, 0.90f, 1.00f, 1.00f, 0.84f, 0.84f);
            else         hud_draw_text_cps_ex(rei, 26, lx, 48.0f, 0.16f, 0.30f, 0.50f, 0.84f, 0.84f);
        } else {
            hud_draw_text_cps_ex(rei, 26, lx, 48.0f, is_ko ? 0.42f : 0.68f, is_ko ? 0.52f : 0.95f, is_ko ? 0.60f : 1.00f, 0.84f, 0.84f);
        }

        /* 5. Hardware-exact Player Tag (1P/2P/3P/4P/CP) OR crisp per-slot AI Version Badge [V5.0]/[V2.4]/[V6.4] */
        uint16_t t0 = ntw[4 * 64 + bar_col[s]] & 0x7FF;
        bool is_p1_tag = (t0 == 0x005);
        bool is_p2_tag = (t0 == 0x006);
        bool is_ai_slot = false;
        const char *btxt = g_ai.ai_badge;
        bool badge_gold = is_p1_tag;
        int live_pp = (g_ai.enabled && !g_ai.replay_mode) ? g_ai.live_slot_pad_port[s] : -1;
        if (g_ai.enabled && !g_ai.replay_mode) {
            if (live_pp >= 0 && live_pp < 4 && g_ai.live_ai_port[live_pp]) {
                is_ai_slot = true;
                if (g_ai.live_slot_badge[s][0]) btxt = g_ai.live_slot_badge[s];
                badge_gold = (tm == 2 || tm == 3);
            }
        } else if (g_ai.enabled && g_ai.flexible_roster) {
            int pp = g_ai.slot_pad_port[s];
            if (pp >= 0 && pp < 4 && g_ai.ai_port[pp]) {
                is_ai_slot = true;
                if (g_ai.slot_badge[s][0]) btxt = g_ai.slot_badge[s];
                badge_gold = (tm == 2 || tm == 3);
            }
        } else {
            is_ai_slot = g_ai.enabled && ((is_p1_tag && g_ai.ai_p1) || (is_p2_tag && g_ai.ai_p2));
        }
        float name_x = bx;
        if (is_ai_slot) {
            float bw = hud_draw_version_badge_ex(bx, 58.0f, 0.84f, btxt, badge_gold);
            name_x = bx + bw + 6.0f;
        } else {
            uint32_t tag[3] = { 'C', 'P', 0 };
            float tr = 0.85f, tg = 0.90f, tb = 1.00f;
            if (g_net.cfg.enabled) {
                int pnum = (g_net.cfg.player_count == 2 && s == 3) ? 2 : (s + 1);
                tag[0] = (uint32_t)('0' + pnum);
                if (pnum == 1)      { tr = 0.25f; tg = 0.98f; tb = 0.30f; }
                else if (pnum == 2) { tr = 0.28f; tg = 0.95f; tb = 0.92f; }
                else if (pnum == 3) { tr = 1.00f; tg = 0.82f; tb = 0.25f; }
                else                { tr = 0.86f; tg = 0.55f; tb = 1.00f; }
            } else if (g_ai.enabled && !g_ai.replay_mode && !g_ai.match_from_builder) {
                if (live_pp >= 0 && live_pp < 4) {
                    tag[0] = (uint32_t)('1' + live_pp);
                    if (live_pp == 0)      { tr = 0.25f; tg = 0.98f; tb = 0.30f; }
                    else if (live_pp == 1) { tr = 0.28f; tg = 0.95f; tb = 0.92f; }
                    else if (live_pp == 2) { tr = 1.00f; tg = 0.82f; tb = 0.25f; }
                    else                   { tr = 0.86f; tg = 0.55f; tb = 1.00f; }
                }
            } else if (g_ai.enabled && g_ai.flexible_roster) {
                if (g_ai.slot_brain[s] == BRAIN_HUMAN) {
                    tag[0] = (uint32_t)('1' + s);
                    if (s == 0)      { tr = 0.25f; tg = 0.98f; tb = 0.30f; }
                    else if (s == 1) { tr = 0.28f; tg = 0.95f; tb = 0.92f; }
                    else if (s == 2) { tr = 1.00f; tg = 0.82f; tb = 0.25f; }
                    else             { tr = 0.86f; tg = 0.55f; tb = 1.00f; }
                }
            } else {
                if (t0 == 0x005)      { tag[0] = '1'; tr = 0.25f; tg = 0.98f; tb = 0.30f; }
                else if (t0 == 0x006) { tag[0] = '2'; tr = 0.28f; tg = 0.95f; tb = 0.92f; }
                else if (t0 == 0x007) { tag[0] = '3'; tr = 1.00f; tg = 0.82f; tb = 0.25f; }
                else if (t0 == 0x008) { tag[0] = '4'; tr = 0.86f; tg = 0.55f; tb = 1.00f; }
            }
            if (is_ko) { tr *= 0.55f; tg *= 0.55f; tb *= 0.55f; }
            hud_draw_text_cps_ex(tag, 30, bx, 83.0f, tr, tg, tb, 0.82f, 0.82f);
            name_x = bx + 40.0f;
        }

        /* 6. Crisp Auto-Fitted Kanji Character Name (Mod custom name when mounted, zero overflow!) */
        const uint32_t *name_cps = (g_mod_names_cp[cidx][0] != 0) ? g_mod_names_cp[cidx] : CHAR_NAMES_CP[cidx];
        int nlen = 0;
        while (name_cps[nlen] != 0) nlen++;
        int name_px = (nlen > 3) ? 34 : 44;
        float sy = (nlen > 3) ? 0.78f : 0.74f;
        float raw_w = hud_measure_text_cps(name_cps, name_px);
        float avail_w = (x0 + card_w) - name_x - 2.0f;
        float sx = sy;
        if (raw_w > 1.0f && raw_w * sx > avail_w)
            sx = avail_w / raw_w;
        float nr = is_ko ? 0.58f : 1.00f;
        float ng = is_ko ? 0.60f : 1.00f;
        float nb = is_ko ? 0.65f : 1.00f;
        hud_draw_text_cps_ex(name_cps, name_px, name_x, 86.0f, nr, ng, nb, sx, sy);
    }
}

/* ============================================================================
 * Main Frame Renderer (OpenGL 3.3 Core)
 * ==========================================================================*/
static int  g_active_stage_idx = -1;
static bool g_in_battle_now    = false;

static void l4_build_alt_ramps(int char_idx, uint8_t slot_col,
                               float src_lo[28], float src_mid[28], float src_hi[28],
                               float dst_lo[28], float dst_mid[28], float dst_hi[28]) {
    static const int GRP_IDX[7][3] = {
        { 1,  1,  1 }, /* 0: outline */
        { 2,  2,  2 }, /* 1: white */
        { 3,  4,  5 }, /* 2: FX / energy */
        { 6,  7,  8 }, /* 3: outfit A */
        { 9, 10, 11 }, /* 4: outfit B */
        {12, 13, 13 }, /* 5: hair / accent */
        {14, 15, 15 }, /* 6: skin */
    };
    static const int GRP_CNT[7] = { 1, 1, 3, 3, 3, 2, 2 };

    uint8_t p_src[16][3], p_dst[16][3];
    resolve_rom_fighter_pal(char_idx, 0, p_src);
    resolve_rom_fighter_pal(char_idx, slot_col, p_dst);

    for (int g = 0; g < 7; ++g) {
        int cnt = GRP_CNT[g];
        float sc[3][3], dc[3][3], ls[3];
        float max_diff = 0.0f;
        for (int i = 0; i < cnt; ++i) {
            int idx = GRP_IDX[g][i];
            for (int c = 0; c < 3; ++c) {
                sc[i][c] = (float)p_src[idx][c] / 255.0f;
                dc[i][c] = (float)p_dst[idx][c] / 255.0f;
                float d = fabsf(sc[i][c] - dc[i][c]);
                if (d > max_diff) max_diff = d;
            }
            ls[i] = 0.299f * sc[i][0] + 0.587f * sc[i][1] + 0.114f * sc[i][2];
        }
        /* Sort entries by source luminance ascending */
        int ord[3] = { 0, 1, 2 };
        for (int i = 0; i < cnt; ++i) {
            for (int j = i + 1; j < cnt; ++j) {
                if (ls[ord[j]] < ls[ord[i]]) {
                    int t = ord[i]; ord[i] = ord[j]; ord[j] = t;
                }
            }
        }
        float s0[3], s1[3], s2[3], d0[3], d1[3], d2[3];
        float l0, l2;
        if (cnt == 1) {
            for (int c = 0; c < 3; ++c) {
                s0[c] = s1[c] = s2[c] = sc[0][c];
                d0[c] = d1[c] = d2[c] = dc[0][c];
            }
            l0 = l2 = ls[0];
        } else if (cnt == 2) {
            int a = ord[0], b = ord[1];
            for (int c = 0; c < 3; ++c) {
                s0[c] = sc[a][c]; s2[c] = sc[b][c]; s1[c] = 0.5f * (s0[c] + s2[c]);
                d0[c] = dc[a][c]; d2[c] = dc[b][c]; d1[c] = 0.5f * (d0[c] + d2[c]);
            }
            l0 = ls[a]; l2 = ls[b];
        } else {
            int a = ord[0], b = ord[1], k = ord[2];
            for (int c = 0; c < 3; ++c) {
                s0[c] = sc[a][c]; s1[c] = sc[b][c]; s2[c] = sc[k][c];
                d0[c] = dc[a][c]; d1[c] = dc[b][c]; d2[c] = dc[k][c];
            }
            l0 = ls[a]; l2 = ls[k];
        }
        bool changed = (g != 0 && g != 1 && g != 6) && (max_diff > 0.08f);
        float span = fmaxf(0.18f, l2 - l0);
        int o = g * 4;
        src_lo[o+0]  = s0[0]; src_lo[o+1]  = s0[1]; src_lo[o+2]  = s0[2]; src_lo[o+3]  = l0;
        src_mid[o+0] = s1[0]; src_mid[o+1] = s1[1]; src_mid[o+2] = s1[2]; src_mid[o+3] = span;
        src_hi[o+0]  = s2[0]; src_hi[o+1]  = s2[1]; src_hi[o+2]  = s2[2]; src_hi[o+3]  = changed ? 1.0f : 0.0f;
        dst_lo[o+0]  = d0[0]; dst_lo[o+1]  = d0[1]; dst_lo[o+2]  = d0[2]; dst_lo[o+3]  = 0.0f;
        dst_mid[o+0] = d1[0]; dst_mid[o+1] = d1[1]; dst_mid[o+2] = d1[2]; dst_mid[o+3] = 0.0f;
        dst_hi[o+0]  = d2[0]; dst_hi[o+1]  = d2[1]; dst_hi[o+2]  = d2[2]; dst_hi[o+3]  = 0.0f;
    }
}

static void l4_render_fighters_pass(const float stage_gain[3]) {
    int order[4];
    int n = 0;
    for (int s = 0; s < 4; ++s) {
        if (g_l4_draws[s].active) order[n++] = s;
    }
    if (n == 0) return;

    for (int i = 0; i < n; ++i) {
        for (int j = i + 1; j < n; ++j) {
            if (g_l4_draws[order[j]].first_sat_step > g_l4_draws[order[i]].first_sat_step) {
                int tmp = order[i]; order[i] = order[j]; order[j] = tmp;
            }
        }
    }

    float l4_gain[3];
    for (int c = 0; c < 3; ++c) {
        if (stage_gain[c] < 0.25f) l4_gain[c] = stage_gain[c] * 3.2f;
        else l4_gain[c] = fminf(1.06f, 0.74f + 0.26f * stage_gain[c]);
    }
    glEnable(GL_BLEND);
    glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA);
    int cur_prog = 0; /* 1 = g_prog_hud (1P / explicit alt), 2 = g_prog_l4_alt (real-time GPU CRAM remap) */

    for (int k = 0; k < n; ++k) {
        int slot = order[k];
        const L4SlotDraw *d = &g_l4_draws[slot];
        const L4CharBank *cb = &g_l4_chars[d->char_slot];
        GLuint tex = (d->tex_idx < cb->tex_cnt) ? cb->textures[d->tex_idx] : cb->textures[0];

        if (!d->alt_remap) {
            if (cur_prog != 1) {
                hud_begin(l4_gain);
                glUniform1i(g_hud_uMode, 4);
                cur_prog = 1;
            }
            glActiveTexture(GL_TEXTURE0);
            glBindTexture(GL_TEXTURE_2D, tex);
            glUniform4f(g_hud_uRect, d->rect[0], d->rect[1], d->rect[2], d->rect[3]);
            glUniform4f(g_hud_uUV,   d->uv[0],   d->uv[1],   d->uv[2],   d->uv[3]);
            glUniform4f(g_hud_uColTop, 1.0f, 1.0f, 1.0f, 1.0f);
            glUniform4f(g_hud_uColBot, 1.0f, 0.98f, 0.94f, d->hit_flash);
            glDrawArrays(GL_TRIANGLE_STRIP, 0, 4);
        } else {
            if (cur_prog != 2) {
                glUseProgram(g_prog_l4_alt);
                glUniform1i(glGetUniformLocation(g_prog_l4_alt, "uTex"),    0);
                glUniform1i(glGetUniformLocation(g_prog_l4_alt, "uIdxTex"), 1);
                glUniform3f(glGetUniformLocation(g_prog_l4_alt, "uGain"),   l4_gain[0], l4_gain[1], l4_gain[2]);
                cur_prog = 2;
            }
            float src_lo[28], src_mid[28], src_hi[28], dst_lo[28], dst_mid[28], dst_hi[28];
            l4_build_alt_ramps(d->char_idx, d->slot_col, src_lo, src_mid, src_hi, dst_lo, dst_mid, dst_hi);

            glActiveTexture(GL_TEXTURE1);
            glBindTexture(GL_TEXTURE_2D, g_tex_l4_idx[slot]);
            glTexSubImage2D(GL_TEXTURE_2D, 0, 0, 0, d->idx_w, d->idx_h, GL_RED, GL_UNSIGNED_BYTE, g_l4_idx_crop[slot]);

            glActiveTexture(GL_TEXTURE0);
            glBindTexture(GL_TEXTURE_2D, tex);

            glUniform4f(glGetUniformLocation(g_prog_l4_alt, "uRect"),     d->rect[0], d->rect[1], d->rect[2], d->rect[3]);
            glUniform4f(glGetUniformLocation(g_prog_l4_alt, "uUV"),       d->uv[0],   d->uv[1],   d->uv[2],   d->uv[3]);
            glUniform2f(glGetUniformLocation(g_prog_l4_alt, "uIdxSize"),  (float)d->idx_w, (float)d->idx_h);
            glUniform4f(glGetUniformLocation(g_prog_l4_alt, "uMdMap"),    d->md_map[0], d->md_map[1], d->md_map[2], d->md_map[3]);
            glUniform4fv(glGetUniformLocation(g_prog_l4_alt, "uSrcLo"),   7, src_lo);
            glUniform4fv(glGetUniformLocation(g_prog_l4_alt, "uSrcMid"),  7, src_mid);
            glUniform4fv(glGetUniformLocation(g_prog_l4_alt, "uSrcHi"),   7, src_hi);
            glUniform4fv(glGetUniformLocation(g_prog_l4_alt, "uDstLo"),   7, dst_lo);
            glUniform4fv(glGetUniformLocation(g_prog_l4_alt, "uDstMid"),  7, dst_mid);
            glUniform4fv(glGetUniformLocation(g_prog_l4_alt, "uDstHi"),   7, dst_hi);
            glUniform4f(glGetUniformLocation(g_prog_l4_alt, "uFlashCol"), 1.0f, 0.98f, 0.94f, d->hit_flash);
            glDrawArrays(GL_TRIANGLE_STRIP, 0, 4);
        }
    }
    glActiveTexture(GL_TEXTURE0);
}

/* ============================================================================
 * Custom Stage Mod Live Mechanics & Visual Terrain Zone Renderer (.yyhstage)
 * Executes real-time arena rules & interactive terrain zones on 68000 WRAM!
 * ==========================================================================*/
static bool is_stage_mod_active_for_stage(int st_idx) {
    if (!g_stage_mod.active) return false;
    if (g_ai.enabled && !g_ai.replay_mode && !g_ai.match_from_builder) {
        return (st_idx >= 0 && st_idx < 8 && (st_idx * 2) == g_stage_mod.base_stage_id);
    }
    return true;
}

static void stage_mod_reset_round(void) {
    g_stage_mod.round_frame = 0;
    g_stage_mod.calibrated = false;
    g_stage_mod.strike_flash = 0.0f;
    memset(g_stage_mod.hp_acc, 0, sizeof(g_stage_mod.hp_acc));
    memset(g_stage_mod.sp_acc, 0, sizeof(g_stage_mod.sp_acc));
    memset(g_stage_mod.wind_acc, 0, sizeof(g_stage_mod.wind_acc));
    memset(g_stage_mod.pad_cd, 0, sizeof(g_stage_mod.pad_cd));
    memset(g_stage_mod.strike_cd, 0, sizeof(g_stage_mod.strike_cd));
}

static void stage_mod_tick_mechanics(void) {
    if (!g_stage_mod.active) return;
    YYH_VdpState vdp;
    memset(&vdp, 0, sizeof(vdp));
    g_core.get_vdp_state(&vdp);
    if (!vdp.work_ram) return;

    FighterInfo fighters[4];
    int nf = parse_fighters(vdp.work_ram, fighters);
    uint8_t st_raw = ram_u8(vdp.work_ram, 0xA061);
    int st_idx = ((st_raw & 1) == 0 && st_raw <= 14) ? (st_raw / 2) : -1;
    bool battle_vdp = (vdp.ntab == 0xC000 && vdp.ntbb == 0xE000 && vdp.hscb == 0xF000);
    bool in_battle = battle_vdp && (nf >= 2) && is_stage_mod_active_for_stage(st_idx);
    if (!in_battle) {
        if (g_stage_mod.was_battle) stage_mod_reset_round();
        g_stage_mod.was_battle = false;
        return;
    }
    if (!g_stage_mod.was_battle) {
        stage_mod_reset_round();
        g_stage_mod.was_battle = true;
    }
    g_stage_mod.round_frame++;

    /* SMPS-68K Native BGM-Only Silence: when custom bgm.wav is active, silence ONLY the 10 ROM BGM
     * channels ($F840..$F9F0) via the driver's native 1-frame fade completion ($F804=1,$F806=0 -> 0x038A4C)
     * and block song start codes (0x81..0x9F) in $F80A..$F80D — preserving 100% of FM/PSG SFX & Z80 voices! */
    if (g_stage_mod.bgm_mode > 0 && g_stage_mod.bgm_pcm && g_stage_mod.bgm_frames > 0) {
        for (uint32_t qa = 0xF80Au; qa <= 0xF80Du; ++qa) {
            uint8_t cmd = ram_u8(vdp.work_ram, qa);
            if (cmd >= 0x81u && cmd <= 0x9Fu) {
                ram_write_u8(vdp.work_ram, qa, 0x00u);
            }
        }
        bool any_bgm_active = false;
        for (uint32_t ch = 0xF840u; ch <= 0xF9F0u; ch += 0x30u) {
            if (ram_u8(vdp.work_ram, ch) & 0x80u) {
                any_bgm_active = true;
                break;
            }
        }
        if (any_bgm_active) {
            ram_write_u8(vdp.work_ram, 0xF840u, 0x00u); /* Stop BGM DAC immediately */
            ram_write_u8(vdp.work_ram, 0xF804u, 0x01u); /* Trigger native BGM-only fade stop (0x038A4C) */
            ram_write_u8(vdp.work_ram, 0xF806u, 0x00u); /* Execute on next tick */
        }
    }
    if (g_stage_mod.strike_flash > 0.0f) {
        g_stage_mod.strike_flash = fmaxf(0.0f, g_stage_mod.strike_flash - 0.07f);
    }

    /* Calibrate arena center world_x symmetrically from initial spawn positions */
    float min_wx = 1e9f, max_wx = -1e9f;
    bool got_cam = false;
    for (int s = 0; s < 4; ++s) {
        if (!fighters[s].active) continue;
        uint32_t base = 0x8400u + (uint32_t)s * 0x400u;
        float wx = (float)ram_u16(vdp.work_ram, base + 0x40u);
        float sx = (float)((int)ram_i16(vdp.work_ram, base + 0x08u) - 128);
        if (wx > 32.0f && wx < 4000.0f) {
            if (wx < min_wx) min_wx = wx;
            if (wx > max_wx) max_wx = wx;
            if (!got_cam && sx > -64.0f && sx < 384.0f) {
                g_stage_mod.cam_world_x = wx - sx;
                got_cam = true;
            }
        }
    }
    if (!g_stage_mod.calibrated && min_wx < max_wx) {
        g_stage_mod.arena_center_wx = 0.5f * (min_wx + max_wx);
        g_stage_mod.arena_half_w = 220.0f;
        g_stage_mod.calibrated = true;
    }

    float arena_l = g_stage_mod.arena_center_wx - g_stage_mod.arena_half_w;
    float arena_w = g_stage_mod.arena_half_w * 2.0f;
    float cage_l  = arena_l + g_stage_mod.arena_left_pct * arena_w;
    float cage_r  = arena_l + g_stage_mod.arena_right_pct * arena_w;

    /* Round start SP / Red-HP mode setup (apply during early intro frames 2..8) */
    if (g_stage_mod.round_frame >= 2 && g_stage_mod.round_frame <= 8) {
        for (int s = 0; s < 4; ++s) {
            if (!fighters[s].active) continue;
            uint32_t base = 0x8400u + (uint32_t)s * 0x400u;
            if (g_stage_mod.start_sp_pct > 0) {
                int want_sp = (g_stage_mod.start_sp_pct * 223) / 100;
                if (want_sp > 223) want_sp = 223;
                if (ram_i16(vdp.work_ram, base + 0xB8u) < want_sp)
                    ram_write_i16(vdp.work_ram, base + 0xB8u, (int16_t)want_sp);
            }
            if (g_stage_mod.red_hp_mode) {
                if (ram_i16(vdp.work_ram, base + 0x78u) > 110) {
                    ram_write_i16(vdp.work_ram, base + 0x78u, 110);
                    ram_write_i16(vdp.work_ram, base + 0x7Au, 110);
                }
            }
        }
    }

    /* Update gimmick active/telegraph phases */
    for (int gi = 0; gi < g_stage_mod.gimmick_cnt; ++gi) {
        StageModGimmick *g = &g_stage_mod.gimmicks[gi];
        if (g->interval_frames <= 0) {
            g->active_now = true;
            g->telegraph_now = false;
            g->telegraph_pct = 0.0f;
        } else {
            int iv = g->interval_frames;
            int af = g->active_frames > 0 ? g->active_frames : 30;
            if (af > iv) af = iv;
            int ph = (int)(g_stage_mod.round_frame % (uint32_t)iv);
            int tel = (g->type == GIMMICK_LIGHTNING || g->type == GIMMICK_HAZARD_BURN) ? 45 : 24;
            if (tel > iv - af) tel = iv - af;
            g->active_now = (ph < af);
            g->telegraph_now = (!g->active_now && tel > 0 && ph >= iv - tel);
            g->telegraph_pct = g->telegraph_now ? ((float)(ph - (iv - tel)) / (float)tel) : 0.0f;
            if (g->type == GIMMICK_LIGHTNING && ph == 0 && g_stage_mod.round_frame > 20) {
                g_stage_mod.strike_flash = 0.65f;
            }
        }
    }

    if (g_stage_mod.round_frame < 12) return;

    /* Per-fighter arena rules & gimmick zone evaluation */
    for (int s = 0; s < 4; ++s) {
        if (g_stage_mod.pad_cd[s] > 0) g_stage_mod.pad_cd[s]--;
        if (g_stage_mod.strike_cd[s] > 0) g_stage_mod.strike_cd[s]--;
        if (!fighters[s].active) continue;
        uint32_t base = 0x8400u + (uint32_t)s * 0x400u;
        int16_t hp = ram_i16(vdp.work_ram, base + 0x78u);
        if (hp <= 0) continue;

        /* 1. Lane lock mode */
        if (g_stage_mod.lane_mode == 1) {
            if (ram_u8(vdp.work_ram, base + 0x5Fu) == 0x0Fu) {
                ram_write_u8(vdp.work_ram, base + 0x5Fu, 0x00u);
            }
            if (ram_i16(vdp.work_ram, base + 0x26u) < 0)
                ram_write_i16(vdp.work_ram, base + 0x26u, 0);
        } else if (g_stage_mod.lane_mode == 2) {
            if (ram_i16(vdp.work_ram, base + 0x26u) >= 0)
                ram_write_i16(vdp.work_ram, base + 0x26u, -16);
        }

        /* 2. Gravity scale when airborne */
        if (fabsf(g_stage_mod.gravity_scale - 1.0f) > 0.02f && fighters[s].airborne) {
            uint16_t wy = ram_u16(vdp.work_ram, base + 0x44u);
            uint16_t gy = ram_u16(vdp.work_ram, base + 0x9Cu);
            if (wy + 2u < gy) {
                int32_t vy = ram_i32(vdp.work_ram, base + 0x14u);
                int32_t dv = (int32_t)llround((double)(g_stage_mod.gravity_scale - 1.0f) * 13000.0);
                vy += dv;
                if (vy < -65536 * 10) vy = -65536 * 10;
                if (vy >  65536 * 10) vy =  65536 * 10;
                ram_write_i32(vdp.work_ram, base + 0x14u, vy);
            }
        }

        /* 3. Global wind force + Arena cage bounds */
        float wx = (float)ram_u16(vdp.work_ram, base + 0x40u);
        if (fabsf(g_stage_mod.wind_force) > 0.02f) {
            g_stage_mod.wind_acc[s] += g_stage_mod.wind_force * 0.28f;
            int dx = (int)truncf(g_stage_mod.wind_acc[s]);
            if (dx != 0) {
                g_stage_mod.wind_acc[s] -= (float)dx;
                float nwx = fmaxf(cage_l + 8.0f, fminf(cage_r - 8.0f, wx + (float)dx));
                ram_write_u16(vdp.work_ram, base + 0x40u, (uint16_t)llround((double)nwx));
                wx = nwx;
            }
        }
        if (g_stage_mod.arena_left_pct > 0.005f || g_stage_mod.arena_right_pct < 0.995f) {
            if (wx < cage_l) {
                ram_write_u16(vdp.work_ram, base + 0x40u, (uint16_t)llround((double)cage_l));
                wx = cage_l;
            } else if (wx > cage_r) {
                ram_write_u16(vdp.work_ram, base + 0x40u, (uint16_t)llround((double)cage_r));
                wx = cage_r;
            }
        }

        /* 4. Global HP & SP regeneration */
        float hp_delta_f = g_stage_mod.hp_regen / 60.0f;
        float sp_delta_f = g_stage_mod.spirit_regen / 60.0f;
        bool is_back_lane = (fighters[s].lane < 0);

        /* 5. Interactive Terrain Gimmick Zones */
        for (int gi = 0; gi < g_stage_mod.gimmick_cnt; ++gi) {
            StageModGimmick *g = &g_stage_mod.gimmicks[gi];
            if (!g->active_now) continue;
            if (g->lane == 1 && is_back_lane) continue;
            if (g->lane == 2 && !is_back_lane) continue;
            float zx0 = arena_l + g->x_min * arena_w;
            float zx1 = arena_l + g->x_max * arena_w;
            if (wx < zx0 || wx > zx1) continue;

            if (g->type == GIMMICK_HEAL_ZONE) {
                hp_delta_f += fabsf(g->power) / 60.0f;
                g_stage_mod.trigger_count++;
            } else if (g->type == GIMMICK_SPIRIT_WELL) {
                sp_delta_f += fabsf(g->power) / 60.0f;
                g_stage_mod.trigger_count++;
            } else if (g->type == GIMMICK_HAZARD_BURN) {
                hp_delta_f -= fabsf(g->power) / 60.0f;
                g_stage_mod.trigger_count++;
            } else if (g->type == GIMMICK_JUMP_PAD) {
                if (!fighters[s].airborne && g_stage_mod.pad_cd[s] == 0) {
                    float launch = fmaxf(3.0f, fminf(10.5f, fabsf(g->power)));
                    uint16_t wy = ram_u16(vdp.work_ram, base + 0x44u);
                    if (wy > 80u) ram_write_u16(vdp.work_ram, base + 0x44u, (uint16_t)(wy - 6u));
                    ram_write_i32(vdp.work_ram, base + 0x14u, -(int32_t)llround((double)launch * 65536.0));
                    uint8_t flg = ram_u8(vdp.work_ram, base + 0x5Cu);
                    ram_write_u8(vdp.work_ram, base + 0x5Cu, (uint8_t)(flg | 0x08u));
                    g_stage_mod.pad_cd[s] = 36;
                    g_stage_mod.trigger_count++;
                }
            } else if (g->type == GIMMICK_LIGHTNING) {
                if (g_stage_mod.strike_cd[s] == 0) {
                    int dmg = (int)fmaxf(2.0f, fminf(45.0f, fabsf(g->power)));
                    int nhp = (int)hp - dmg;
                    if (!g_stage_mod.hp_regen_lethal && nhp < 1) nhp = 1;
                    if (nhp < 0) nhp = 0;
                    ram_write_i16(vdp.work_ram, base + 0x78u, (int16_t)nhp);
                    ram_write_i16(vdp.work_ram, base + 0x7Au, (int16_t)nhp);
                    hp = (int16_t)nhp;
                    ram_write_i32(vdp.work_ram, base + 0x14u, -(int32_t)(4.5 * 65536.0));
                    uint8_t flg = ram_u8(vdp.work_ram, base + 0x5Cu);
                    ram_write_u8(vdp.work_ram, base + 0x5Cu, (uint8_t)(flg | 0x08u));
                    g_stage_mod.strike_cd[s] = 42;
                    g_stage_mod.strike_flash = 0.72f;
                    g_stage_mod.trigger_count++;
                }
            } else if (g->type == GIMMICK_SPEED_WIND) {
                g_stage_mod.wind_acc[s] += g->power * 0.35f;
                int dx = (int)truncf(g_stage_mod.wind_acc[s]);
                if (dx != 0) {
                    g_stage_mod.wind_acc[s] -= (float)dx;
                    float nwx = fmaxf(cage_l + 8.0f, fminf(cage_r - 8.0f, wx + (float)dx));
                    ram_write_u16(vdp.work_ram, base + 0x40u, (uint16_t)llround((double)nwx));
                    wx = nwx;
                }
                g_stage_mod.trigger_count++;
            } else if (g->type == GIMMICK_ICE_SLIDE) {
                int16_t vx_i = ram_i16(vdp.work_ram, base + 0x10u);
                if (vx_i != 0) {
                    float slide = fmaxf(-3.0f, fminf(3.0f, (float)vx_i * 0.25f * fmaxf(0.4f, fabsf(g->power) * 0.1f)));
                    g_stage_mod.wind_acc[s] += slide;
                    int dx = (int)truncf(g_stage_mod.wind_acc[s]);
                    if (dx != 0) {
                        g_stage_mod.wind_acc[s] -= (float)dx;
                        float nwx = fmaxf(cage_l + 8.0f, fminf(cage_r - 8.0f, wx + (float)dx));
                        ram_write_u16(vdp.work_ram, base + 0x40u, (uint16_t)llround((double)nwx));
                    }
                    g_stage_mod.trigger_count++;
                }
            } else if (g->type == GIMMICK_POWER_ALTAR) {
                sp_delta_f += fmaxf(6.0f, fabsf(g->power)) / 60.0f;
                uint8_t am = ram_u8(vdp.work_ram, base + 0x65u);
                if (am < 2u) ram_write_u8(vdp.work_ram, base + 0x65u, 2u);
                g_stage_mod.trigger_count++;
            }
        }

        /* Apply accumulated fractional HP / SP deltas */
        if (fabsf(hp_delta_f) > 0.0001f) {
            g_stage_mod.hp_acc[s] += hp_delta_f;
            int dhp = (int)truncf(g_stage_mod.hp_acc[s]);
            if (dhp != 0) {
                g_stage_mod.hp_acc[s] -= (float)dhp;
                int max_hp = g_stage_mod.red_hp_mode ? 110 : 223;
                int min_hp = g_stage_mod.hp_regen_lethal ? 0 : 1;
                int nhp = (int)hp + dhp;
                if (nhp > max_hp) nhp = max_hp;
                if (nhp < min_hp) nhp = min_hp;
                ram_write_i16(vdp.work_ram, base + 0x78u, (int16_t)nhp);
                if (dhp > 0 || ram_i16(vdp.work_ram, base + 0x7Au) > nhp)
                    ram_write_i16(vdp.work_ram, base + 0x7Au, (int16_t)nhp);
            }
        }
        if (fabsf(sp_delta_f) > 0.0001f) {
            g_stage_mod.sp_acc[s] += sp_delta_f;
            int dsp = (int)truncf(g_stage_mod.sp_acc[s]);
            if (dsp != 0) {
                g_stage_mod.sp_acc[s] -= (float)dsp;
                int sp = (int)ram_i16(vdp.work_ram, base + 0xB8u) + dsp;
                if (sp < 0) sp = 0;
                if (sp > 223) sp = 223;
                ram_write_i16(vdp.work_ram, base + 0xB8u, (int16_t)sp);
            }
        }
    }
}

static void render_stage_mod_ground_zones(const float stage_gain[3], float t_sec, int st_idx, int vs_a_s) {
    if (!g_stage_mod.active || !g_stage_mod.show_zone_overlays) return;

    glEnable(GL_BLEND);
    glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA);
    hud_begin(stage_gain);

    float arena_l = g_stage_mod.arena_center_wx - g_stage_mod.arena_half_w;
    float arena_w = g_stage_mod.arena_half_w * 2.0f;
    float cam_wx  = g_stage_mod.cam_world_x;
    int vs_a_base = (st_idx <= 1) ? 40 : 32;
    float dy_floor = (float)(vs_a_base - vs_a_s) * 4.0f;

    /* 1. Custom Cage Bounds Energy Walls (if narrower than full arena) */
    if (g_stage_mod.arena_left_pct > 0.005f) {
        float sx = (arena_l + g_stage_mod.arena_left_pct * arena_w - cam_wx) * 4.0f;
        if (sx > -30.0f && sx < (float)VIRT_W + 30.0f) {
            hud_rect_solid(sx - 6.0f, 140.0f, 12.0f, 590.0f, 0.25f, 0.85f, 1.0f, 0.24f);
            hud_rect_solid(sx - 2.0f, 140.0f, 4.0f,  590.0f, 0.72f, 0.96f, 1.0f, 0.72f);
        }
    }
    if (g_stage_mod.arena_right_pct < 0.995f) {
        float sx = (arena_l + g_stage_mod.arena_right_pct * arena_w - cam_wx) * 4.0f;
        if (sx > -30.0f && sx < (float)VIRT_W + 30.0f) {
            hud_rect_solid(sx - 6.0f, 140.0f, 12.0f, 590.0f, 0.25f, 0.85f, 1.0f, 0.24f);
            hud_rect_solid(sx - 2.0f, 140.0f, 4.0f,  590.0f, 0.72f, 0.96f, 1.0f, 0.72f);
        }
    }

    /* 2. Glowing Ground Terrain Gimmick Zones (world-locked to arena floor Y!) */
    for (int gi = 0; gi < g_stage_mod.gimmick_cnt; ++gi) {
        const StageModGimmick *g = &g_stage_mod.gimmicks[gi];
        float sx0 = (arena_l + g->x_min * arena_w - cam_wx) * 4.0f;
        float sx1 = (arena_l + g->x_max * arena_w - cam_wx) * 4.0f;
        if (sx1 < 0.0f || sx0 > (float)VIRT_W) continue;
        float cx0 = fmaxf(0.0f, sx0);
        float cx1 = fminf((float)VIRT_W, sx1);
        float w = cx1 - cx0;
        if (w < 4.0f) continue;

        float y0 = ((g->lane == 2) ? 568.0f : ((g->lane == 1) ? 658.0f : 582.0f)) + dy_floor;
        float y1 = ((g->lane == 2) ? 618.0f : ((g->lane == 1) ? 726.0f : 724.0f)) + dy_floor;
        float pulse = 0.65f + 0.35f * sinf(t_sec * 5.2f + (float)gi * 1.3f);
        float r = g->color[0], gr = g->color[1], b = g->color[2];

        if (g->active_now) {
            /* Sleek low-profile ground energy rune strip so hand-painted anime floors shine through cleanly */
            float fill_a = (g->type == GIMMICK_LIGHTNING) ? 0.24f : (0.07f + 0.05f * pulse);
            hud_rect_solid(cx0, y0, w, y1 - y0, r, gr, b, fill_a);
            hud_rect_solid(cx0 + w * 0.06f, y1 - 14.0f, w * 0.88f, 10.0f, r, gr, b, fill_a * 1.25f);
            hud_rect_solid(cx0, y1 - 4.0f, w, 3.0f, r, gr, b, 0.58f + 0.28f * pulse);
            hud_rect_solid(cx0 + w * 0.10f, y0, w * 0.80f, 2.0f, r, gr, b, 0.36f + 0.22f * pulse);
            if (g->type == GIMMICK_LIGHTNING) {
                float mid = 0.5f * (cx0 + cx1);
                hud_rect_solid(cx0, 120.0f, w, y1 - 120.0f, r, gr, b, 0.18f * pulse);
                hud_rect_solid(mid - 12.0f, 120.0f, 24.0f, y1 - 120.0f, 0.95f, 0.98f, 1.0f, 0.78f * pulse);
            } else if (g->type == GIMMICK_JUMP_PAD) {
                float rise = fmodf(t_sec * 90.0f, 40.0f);
                hud_rect_solid(cx0 + w * 0.22f, y0 - rise, w * 0.56f, 3.0f, r, gr, b, (1.0f - rise / 40.0f) * 0.68f);
            } else if (g->type == GIMMICK_SPIRIT_WELL || g->type == GIMMICK_HEAL_ZONE || g->type == GIMMICK_POWER_ALTAR) {
                hud_rect_solid(cx0 + w * 0.12f, y0 - 44.0f, w * 0.76f, 22.0f, r, gr, b, 0.04f * pulse);
                hud_rect_solid(cx0 + w * 0.08f, y0 - 22.0f, w * 0.84f, 22.0f, r, gr, b, 0.08f * pulse);
            }
        } else if (g->telegraph_now) {
            float blink = 0.5f + 0.5f * sinf(t_sec * 24.0f);
            float a = (0.06f + 0.14f * g->telegraph_pct) * (0.55f + 0.45f * blink);
            hud_rect_solid(cx0, y0, w, y1 - y0, r, gr, b, a);
            hud_rect_solid(cx0, y1 - 3.0f, w, 3.0f, 1.0f, 0.92f, 0.35f, 0.75f * blink);
            if (g->type == GIMMICK_LIGHTNING) {
                float mid = 0.5f * (cx0 + cx1);
                hud_rect_solid(mid - 3.0f, 120.0f, 6.0f, y1 - 120.0f, 1.0f, 0.95f, 0.45f, 0.50f * g->telegraph_pct * blink);
            }
        } else {
            hud_rect_solid(cx0 + w * 0.10f, y1 - 3.0f, w * 0.80f, 2.0f, r, gr, b, 0.18f);
        }
    }

    glDisable(GL_BLEND);
}

static void render_stage_mod_banner(const float stage_gain[3]) {
    if (!g_stage_mod.active || !g_stage_mod.show_stage_banner) return;
    if (g_stage_mod.round_frame < 5 || g_stage_mod.round_frame > 165) return;

    float alpha = 1.0f;
    if (g_stage_mod.round_frame < 25) alpha = (float)(g_stage_mod.round_frame - 5) / 20.0f;
    else if (g_stage_mod.round_frame > 135) alpha = (float)(165 - g_stage_mod.round_frame) / 30.0f;
    if (alpha <= 0.02f) return;

    glEnable(GL_BLEND);
    glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA);
    hud_begin(stage_gain);
    char btxt[128];
    snprintf(btxt, sizeof(btxt), "STAGE MOD: %s", g_stage_mod.id[0] ? g_stage_mod.id : "CUSTOM");
    uint32_t cps[128];
    int n = 0;
    for (; btxt[n] && n < 126; ++n) cps[n] = (uint32_t)(unsigned char)toupper((unsigned char)btxt[n]);
    cps[n] = 0;
    float bw = fmaxf(260.0f, (float)n * 11.5f + 36.0f);
    float bx = ((float)VIRT_W - bw) * 0.5f;
    float by = 132.0f;
    hud_rect_solid(bx, by, bw, 28.0f, 0.04f, 0.07f, 0.14f, 0.74f * alpha);
    hud_rect_solid(bx, by, bw, 2.0f, 0.30f, 0.82f, 1.0f, 0.88f * alpha);
    hud_draw_text_cps_ex(cps, 22, bx + 16.0f, by + 20.0f, 0.72f, 0.94f, 1.0f, 0.74f, 0.74f);
    glDisable(GL_BLEND);
}

/* Pass 3 Foreground Occluder Layer:
 * Draws authentic foreground scenery ON TOP of shadows, fighters (L3 & L4), hit sparks, projectiles & HDR bloom,
 * while staying BEHIND Top HUD & pri=1 UI sprites (PAUSE / ROUND / FIGHT! / K.O. / Timer)! */
static void render_foreground_occluder_pass(int st_idx, bool stage_mod_on, bool use_custom_stage_tex,
                                            float cam_x_eff, int vs_a_s, int vs_b_s,
                                            const float stage_gain[3], const float stage_flash[3]) {
    glBindFramebuffer(GL_FRAMEBUFFER, g_fbo_scene);
    glViewport(0, 0, VIRT_W, VIRT_H);
    glEnable(GL_BLEND);
    glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA);

    if (stage_mod_on && g_stage_mod.tex_overlay) {
        /* Custom Stage Mod foreground overlay.png:
         *  - 2048x1024 (overlay_w > 1536): seamless world-space foreground parallax plane (tracks X & VScroll Y!)
         *  - 1280x768  (legacy viewport):  world-Y-locked via (vs_a_base - vs_a_s) * 4 so rocks never float with jumpers! */
        int vs_a_base = (st_idx <= 1) ? 40 : 32;
        bool is_world = (g_stage_mod.overlay_w > 1536);
        glUseProgram(g_prog_stage_overlay);
        glActiveTexture(GL_TEXTURE0); glBindTexture(GL_TEXTURE_2D, g_stage_mod.tex_overlay);
        glActiveTexture(GL_TEXTURE1); glBindTexture(GL_TEXTURE_2D, g_tex_hscroll);
        glUniform1i(glGetUniformLocation(g_prog_stage_overlay, "uOverlayTex"), 0);
        glUniform1i(glGetUniformLocation(g_prog_stage_overlay, "uHScroll"), 1);
        glUniform1i(glGetUniformLocation(g_prog_stage_overlay, "uWorldMode"), is_world ? 1 : 0);
        glUniform1i(glGetUniformLocation(g_prog_stage_overlay, "uUseHScrollTex"), 0);
        if (is_world) {
            float eff_mul = (g_stage_mod.scroll_overlay_mul >= 0.0f) ? g_stage_mod.scroll_overlay_mul : g_stage_mod.scroll_a_mul;
            float hs_ov = -cam_x_eff * eff_mul;
            float vs_ov = g_stage_mod.overlay_lock_y ? (float)vs_a_s : (float)vs_a_base;
            glUniform1f(glGetUniformLocation(g_prog_stage_overlay, "uScrollX"), hs_ov);
            glUniform1f(glGetUniformLocation(g_prog_stage_overlay, "uVScrollY"), vs_ov);
            glUniform2f(glGetUniformLocation(g_prog_stage_overlay, "uOffsetPx"), 0.0f, 0.0f);
        } else {
            float dy = g_stage_mod.overlay_lock_y ? ((float)(vs_a_base - vs_a_s) * 4.0f) : 0.0f;
            float dx = 0.0f;
            if (g_stage_mod.scroll_overlay_mul > 0.001f) {
                float cam_ref = g_stage_mod.calibrated ? (g_stage_mod.arena_center_wx - 160.0f) : 96.0f;
                dx = -(cam_x_eff - cam_ref) * 4.0f * g_stage_mod.scroll_overlay_mul;
            }
            glUniform1f(glGetUniformLocation(g_prog_stage_overlay, "uScrollX"), 0.0f);
            glUniform1f(glGetUniformLocation(g_prog_stage_overlay, "uVScrollY"), 0.0f);
            glUniform2f(glGetUniformLocation(g_prog_stage_overlay, "uOffsetPx"), dx, dy);
        }
        glUniform3f(glGetUniformLocation(g_prog_stage_overlay, "uGain"), stage_gain[0], stage_gain[1], stage_gain[2]);
        glUniform3f(glGetUniformLocation(g_prog_stage_overlay, "uFlash"), stage_flash[0], stage_flash[1], stage_flash[2]);
        glUniform1i(glGetUniformLocation(g_prog_stage_overlay, "uApplyGrade"), 1);
        glUniform3f(glGetUniformLocation(g_prog_stage_overlay, "uTint"), g_stage_mod.tint[0], g_stage_mod.tint[1], g_stage_mod.tint[2]);
        glUniform3f(glGetUniformLocation(g_prog_stage_overlay, "uGrade"), g_stage_mod.brightness, g_stage_mod.contrast, g_stage_mod.saturation);
        glUniform4f(glGetUniformLocation(g_prog_stage_overlay, "uFog"), g_stage_mod.fog_color[0], g_stage_mod.fog_color[1], g_stage_mod.fog_color[2], g_stage_mod.fog_strength);
        glUniform1f(glGetUniformLocation(g_prog_stage_overlay, "uVignette"), g_stage_mod.vignette);
        glDrawArrays(GL_TRIANGLES, 0, 3);
    } else if (!use_custom_stage_tex && g_stage_has_mod[st_idx] && g_tex_stage_fg[st_idx]) {
        /* Optional HD Mod Pack stage_XX_fg.png (2048x1024 RGBA, follows exact MD Plane B H-Scroll & V-Scroll!) */
        glUseProgram(g_prog_stage_overlay);
        glActiveTexture(GL_TEXTURE0); glBindTexture(GL_TEXTURE_2D, g_tex_stage_fg[st_idx]);
        glActiveTexture(GL_TEXTURE1); glBindTexture(GL_TEXTURE_2D, g_tex_hscroll);
        glUniform1i(glGetUniformLocation(g_prog_stage_overlay, "uOverlayTex"), 0);
        glUniform1i(glGetUniformLocation(g_prog_stage_overlay, "uHScroll"), 1);
        glUniform1i(glGetUniformLocation(g_prog_stage_overlay, "uWorldMode"), 1);
        glUniform1i(glGetUniformLocation(g_prog_stage_overlay, "uUseHScrollTex"), 1);
        glUniform1f(glGetUniformLocation(g_prog_stage_overlay, "uScrollX"), 0.0f);
        glUniform1f(glGetUniformLocation(g_prog_stage_overlay, "uVScrollY"), (float)vs_b_s);
        glUniform2f(glGetUniformLocation(g_prog_stage_overlay, "uOffsetPx"), 0.0f, 0.0f);
        glUniform3f(glGetUniformLocation(g_prog_stage_overlay, "uGain"), stage_gain[0], stage_gain[1], stage_gain[2]);
        glUniform3f(glGetUniformLocation(g_prog_stage_overlay, "uFlash"), stage_flash[0], stage_flash[1], stage_flash[2]);
        glUniform1i(glGetUniformLocation(g_prog_stage_overlay, "uApplyGrade"), 0);
        glDrawArrays(GL_TRIANGLES, 0, 3);
    } else if (!use_custom_stage_tex && !g_stage_has_mod[st_idx] && g_has_live_fg) {
        /* Official Built-in Procedural HD-2D VDP pri=1 Foreground Occluders
         * (Stage 02 translucent drifting mist, Stage 08 cave boulders, Stage 10 jungle bushes, Stage 14 rocks!) */
        if (st_idx == 1) {
            glBindTexture(GL_TEXTURE_2D, g_tex_live_fg);
            glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR);
            glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR);
            float one[3] = { 1.0f, 1.0f, 1.0f };
            hud_begin(one);
            hud_rect_tex(0.0f, 0.0f, (float)VIRT_W, (float)VIRT_H, g_tex_live_fg, 0.0f, 1.0f);
        } else {
            glActiveTexture(GL_TEXTURE0);
            glBindTexture(GL_TEXTURE_2D, g_tex_live_fg);
            glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST);
            glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST);
            glUseProgram(g_prog_sprite);
            glUniform1i(glGetUniformLocation(g_prog_sprite, "uSpriteTex"), 0);
            glUniform1i(glGetUniformLocation(g_prog_sprite, "uCrispMode"), 0);
            glDrawArrays(GL_TRIANGLES, 0, 3);
        }
    }

    glDisable(GL_BLEND);
}

static void render_hd_inspector_overlay(int st_idx) {
    static const char *VAN_SLUGS[12] = {
        "NONE", "GENKAI", "KURAMA", "KUWABARA", "YUSUKE", "HIEI",
        "SENSUI", "JIN", "ITSUKI", "ELDER", "CHU", "TOGURO"
    };
    float gain1[3] = { 1.0f, 1.0f, 1.0f };
    hud_begin(gain1);
    float panel_x = 14.0f, panel_y = 668.0f, panel_w = 1252.0f, panel_h = 88.0f;
    hud_rect_solid(panel_x, panel_y, panel_w, panel_h, 0.04f, 0.06f, 0.12f, 0.84f);
    hud_rect_solid(panel_x, panel_y, panel_w, 2.0f, 0.25f, 0.72f, 1.00f, 0.90f);

    char hdr[192];
    if (is_stage_mod_active_for_stage(st_idx)) {
        snprintf(hdr, sizeof(hdr),
                 "[HD INSPECTOR] STAGE=CUSTOM:%s (BASE=%02d GIM=%d TRIG=%u W=%d) | [CTRL+F7]RELOAD [CTRL+F8]HIDE",
                 g_stage_mod.id[0] ? g_stage_mod.id : "MOD",
                 g_stage_mod.base_stage_id, g_stage_mod.gimmick_cnt, (unsigned)g_stage_mod.trigger_count,
                 g_stage_mod.weather_type);
    } else {
        snprintf(hdr, sizeof(hdr),
                 "[HD INSPECTOR] STAGE=%02d (%s) | PACKS=%d | [CTRL+F7]HOT-RELOAD [CTRL+F8]HIDE",
                 (st_idx >= 0 && st_idx < 8) ? (st_idx * 2) : 0,
                 (st_idx >= 0 && st_idx < 8 && g_stage_has_mod[st_idx]) ? "L3 MOD" : "PROC",
                 g_loaded_pack_cnt);
    }
    uint32_t cps[192];
    int n = 0;
    for (; hdr[n] && n < 190; ++n) cps[n] = (uint32_t)(unsigned char)toupper((unsigned char)hdr[n]);
    cps[n] = 0;
    hud_draw_text_cps_ex(cps, 22, panel_x + 12.0f, panel_y + 26.0f, 0.45f, 0.88f, 1.0f, 0.76f, 0.76f);

    float row_y = panel_y + 54.0f;
    int shown = 0;
    for (int s = 0; s < 4; ++s) {
        if (!g_hd_insp[s].active) continue;
        int cidx = g_hd_insp[s].char_idx;
        const char *tag = (cidx >= 1 && cidx <= 11 && g_ai.mod_id_utf8[cidx][0])
                          ? g_ai.mod_id_utf8[cidx]
                          : ((cidx >= 1 && cidx <= 11) ? VAN_SLUGS[cidx] : "UNK");
        char line[160];
        snprintf(line, sizeof(line), "S%d:%s POSE=%03u COL=P%u %s",
                 s + 1, tag, (unsigned)g_hd_insp[s].rom_idx, (unsigned)(g_hd_insp[s].slot_col + 1),
                 g_hd_insp[s].l4_hit ? "L4:HIT" : "L4:MISS");
        int ln = 0;
        for (; line[ln] && ln < 158; ++ln) cps[ln] = (uint32_t)(unsigned char)toupper((unsigned char)line[ln]);
        cps[ln] = 0;
        float lx = panel_x + 12.0f + (float)(shown % 2) * 620.0f;
        float ly = row_y + (float)(shown / 2) * 24.0f;
        float r = g_hd_insp[s].l4_hit ? 0.35f : 1.00f;
        float g = g_hd_insp[s].l4_hit ? 0.96f : 0.72f;
        float b = g_hd_insp[s].l4_hit ? 0.58f : 0.30f;
        hud_draw_text_cps_ex(cps, 22, lx, ly, r, g, b, 0.74f, 0.74f);
        shown++;
    }
}

/* ============================================================================
 * Real-Time 68000 Hardware Hitbox Debug Overlay (F10 / Launcher Advanced Debug Mode)
 * Reads live M68K fighter & projectile tables straight from Work RAM + patched ROM:
 *   Green = Pushbox, Blue = Hurtbox, Yellow = Guard Sensor, Red/Orange = Attack Box
 * Works identically across HD-2D, CRT, and MD Raw modes, in 1v1 / 2v2 / 4P & Replays!
 * ==========================================================================*/
typedef struct {
    float x0, y0, x1, y1; /* Virtual 1280x768 screen coords */
    uint8_t kind;         /* 0=push, 1=hurt, 2=guard, 3=fighter_atk, 4=proj_atk */
} DebugHitboxRect;

static void debug_draw_box_outline(float x0, float y0, float x1, float y1,
                                   float r, float g, float b, float fill_a, float border_a, float bw) {
    if (x1 <= 0.0f || x0 >= (float)VIRT_W || y1 <= 0.0f || y0 >= (float)VIRT_H) return;
    if (x0 < 0.0f) x0 = 0.0f;
    if (y0 < 0.0f) y0 = 0.0f;
    if (x1 > (float)VIRT_W) x1 = (float)VIRT_W;
    if (y1 > (float)VIRT_H) y1 = (float)VIRT_H;
    float w = x1 - x0;
    float h = y1 - y0;
    if (w < 2.0f || h < 2.0f) return;

    /* Translucent fill */
    if (fill_a > 0.001f)
        hud_rect_solid(x0, y0, w, h, r, g, b, fill_a);
    /* Sharp 4-edge outline */
    float t = bw;
    if (t * 2.0f > w) t = w * 0.5f;
    if (t * 2.0f > h) t = h * 0.5f;
    hud_rect_solid(x0,      y0,      w, t,        r, g, b, border_a); /* top */
    hud_rect_solid(x0,      y1 - t,  w, t,        r, g, b, border_a); /* bottom */
    hud_rect_solid(x0,      y0 + t,  t, h - 2*t,  r, g, b, border_a); /* left */
    hud_rect_solid(x1 - t,  y0 + t,  t, h - 2*t,  r, g, b, border_a); /* right */
}

static void debug_collect_obj_hitboxes(const uint8_t *ram, uint32_t base, bool is_sub,
                                       DebugHitboxRect *out, int *cnt, int cap) {
    if (ram_u16(ram, base + 0x04u) != 0x0100u) return;
    uint32_t htbl = ram_u32(ram, base + 0x8Cu);
    uint32_t atbl = ram_u32(ram, base + 0x50u);
    if (htbl < 0x10000u || atbl < 0x10000u) return;
    if ((size_t)htbl + 8u >= g_rom_copy_sz || (size_t)atbl + 8u >= g_rom_copy_sz) return;

    uint8_t  mot  = ram_u8(ram, base + 0x5Fu);
    uint8_t  aidx = ram_u8(ram, base + 0x59u);
    uint32_t aoff_addr = atbl + (uint32_t)mot * 2u;
    if ((size_t)aoff_addr + 2u > g_rom_copy_sz) return;
    uint16_t aoff = rom_be_u16(aoff_addr);
    uint32_t slot_addr = atbl + (uint32_t)aoff + (uint32_t)aidx * 8u + 1u;
    if ((size_t)slot_addr + 1u > g_rom_copy_sz) return;
    uint8_t  hb_slot = rom_be_u8(slot_addr);

    uint32_t ent_addr = htbl + (uint32_t)hb_slot * 4u;
    if ((size_t)ent_addr + 4u > g_rom_copy_sz) return;
    uint8_t  flg = rom_be_u8(ent_addr);
    uint16_t off = rom_be_u16(ent_addr + 2u);
    if (flg == 0u || off >= 0x4000u) return;

    /* Treasure's exact 68000 hitbox origin (verified from ROM 0x01EBA4..0x01ED60):
     *   screen anchor = (x08 - 128, y0C - 128) + (draw_dx [+0x28], draw_dy [+0x2A])
     *   box offset    = (b1 - 0x80, b3 - 0x80) with H/V flip from vdp_attr (+0x24 bits 11/12)
     *   lane depth    = scale (+0x3E / 256.0) */
    float sx_md = (float)((int)ram_i16(ram, base + 0x08u) - 128);
    float sy_md = (float)((int)ram_i16(ram, base + 0x0Cu) - 128);
    if (sx_md < -96.0f || sx_md > 416.0f || sy_md < -64.0f || sy_md > 288.0f) return;

    float draw_dx = (float)ram_i16(ram, base + 0x28u);
    float draw_dy = (float)ram_i16(ram, base + 0x2Au);
    uint16_t sc_raw = ram_u16(ram, base + 0x3Eu);
    float scale = (sc_raw >= 0x80u && sc_raw <= 0x140u) ? ((float)sc_raw / 256.0f) : 1.0f;
    uint8_t attr_hi = ram_u8(ram, base + 0x24u);
    bool hflip = (attr_hi & 0x08u) != 0u;
    bool vflip = (attr_hi & 0x10u) != 0u;

    uint32_t p = htbl + (uint32_t)off;
    #define EMIT_BOX_LIST(KIND_ID, MAX_N) do { \
        for (int _k = 0; _k < (MAX_N); ++_k) { \
            if ((size_t)p + 4u > g_rom_copy_sz) break; \
            uint8_t b0 = rom_be_u8(p); \
            uint8_t b1 = rom_be_u8(p + 1u); \
            uint8_t b2 = rom_be_u8(p + 2u); \
            uint8_t b3 = rom_be_u8(p + 3u); \
            p += 4u; \
            float hw = (float)(b0 & 0x7Fu) * scale; \
            float cx = (float)((int)b1 - 0x80); \
            if (hflip) cx = -cx; \
            float hh = (float)b2 * scale; \
            float cy = (float)((int)b3 - 0x80); \
            if (vflip) cy = -cy; \
            float bx_c = sx_md + (draw_dx + cx) * scale; \
            float by_c = sy_md + (draw_dy + cy) * scale; \
            if (hw >= 1.0f && hh >= 1.0f && *cnt < cap) { \
                float bx0 = (bx_c - hw) * 4.0f; \
                float bx1 = (bx_c + hw) * 4.0f; \
                float by0 = (by_c - hh - 16.0f) * 4.0f; \
                float by1 = (by_c + hh - 16.0f) * 4.0f; \
                out[*cnt].x0 = bx0; out[*cnt].y0 = by0; \
                out[*cnt].x1 = bx1; out[*cnt].y1 = by1; \
                out[*cnt].kind = (uint8_t)(KIND_ID); \
                (*cnt)++; \
            } \
            if ((b0 & 0x80u) != 0u) break; \
        } \
    } while (0)

    if ((flg & 0x40u) != 0u) {
        p += 4u; /* Skip 4-byte attack header (damage, stun, prop, flag) */
        EMIT_BOX_LIST(is_sub ? 4 : 3, 6);
    }
    if ((flg & 0x20u) != 0u) {
        EMIT_BOX_LIST(2, 6);
    }
    if ((flg & 0x10u) != 0u) {
        EMIT_BOX_LIST(1, 6);
    }
    if ((flg & 0x08u) != 0u && !is_sub) {
        EMIT_BOX_LIST(0, 1);
    }
    #undef EMIT_BOX_LIST
}

static void render_debug_hitboxes_overlay(const YYH_VdpState *vdp) {
    if (!g_debug_hitboxes || !vdp || !vdp->work_ram || !g_rom_copy) return;

    DebugHitboxRect rects[192];
    int n_rects = 0;
    for (int s = 0; s < 4; ++s) {
        uint32_t fbase = 0x8400u + (uint32_t)s * 0x400u;
        debug_collect_obj_hitboxes(vdp->work_ram, fbase, false, rects, &n_rects, 192);
        for (int sub = 1; sub <= 3; ++sub) {
            debug_collect_obj_hitboxes(vdp->work_ram, fbase + (uint32_t)sub * 0x100u, true, rects, &n_rects, 192);
        }
    }

    glBindFramebuffer(GL_FRAMEBUFFER, g_fbo_scene);
    glViewport(0, 0, VIRT_W, VIRT_H);
    glEnable(GL_BLEND);
    glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA);
    float one[3] = { 1.0f, 1.0f, 1.0f };
    hud_begin(one);

    /* Draw in clean Z-order: Pushbox -> Hurtbox -> Guard -> Attack (Fighter + Projectile) */
    static const float COLS[5][5] = {
        /* R,     G,     B,     fillA, borderA */
        { 0.20f, 0.93f, 0.53f, 0.16f, 0.88f }, /* 0: Pushbox (Green) */
        { 0.20f, 0.67f, 1.00f, 0.22f, 0.92f }, /* 1: Hurtbox (Blue) */
        { 1.00f, 0.87f, 0.20f, 0.14f, 0.82f }, /* 2: Guard Sensor (Yellow) */
        { 1.00f, 0.20f, 0.27f, 0.36f, 1.00f }, /* 3: Fighter Attack (Crimson Red) */
        { 1.00f, 0.42f, 0.12f, 0.36f, 1.00f }, /* 4: Projectile Attack (Orange-Red) */
    };
    for (int k = 0; k < 5; ++k) {
        for (int i = 0; i < n_rects; ++i) {
            if (rects[i].kind != k) continue;
            debug_draw_box_outline(rects[i].x0, rects[i].y0, rects[i].x1, rects[i].y1,
                                   COLS[k][0], COLS[k][1], COLS[k][2], COLS[k][3], COLS[k][4],
                                   (k >= 3) ? 3.5f : 2.5f);
        }
    }

    /* Compact non-intrusive bottom-right color legend pill ([F10] toggle) */
    const float lx = 780.0f, ly = 724.0f, lw = 486.0f, lh = 32.0f;
    hud_rect_solid(lx, ly, lw, lh, 0.04f, 0.06f, 0.12f, 0.86f);
    debug_draw_box_outline(lx, ly, lx + lw, ly + lh, 0.35f, 0.56f, 0.88f, 0.0f, 0.82f, 1.5f);

    static const struct { uint32_t zh; const char *lbl; int ci; float off_x; } items[5] = {
        { 0x653B, "ATK",    3,  12.0f }, /* 攻 */
        { 0x9632, "GRD",    2, 108.0f }, /* 防 */
        { 0x53D7, "HRT",    1, 204.0f }, /* 受 */
        { 0x63A8, "PSH",    0, 298.0f }, /* 推 */
        { 0,      "[F10]", -1, 404.0f },
    };
    for (int j = 0; j < 5; ++j) {
        float ix = lx + items[j].off_x;
        if (items[j].ci >= 0) {
            int ci = items[j].ci;
            hud_rect_solid(ix, ly + 9.0f, 13.0f, 13.0f, COLS[ci][0], COLS[ci][1], COLS[ci][2], 0.96f);
            ix += 18.0f;
        }
        uint32_t cps[20];
        int ncp = 0;
        if (items[j].zh != 0) {
            cps[ncp++] = items[j].zh;
            cps[ncp++] = ' ';
        }
        for (const char *s = items[j].lbl; *s && ncp < 19; ++s) cps[ncp++] = (uint32_t)(unsigned char)(*s);
        cps[ncp] = 0;
        float tr = (items[j].ci < 0) ? 0.58f : 0.96f;
        float tg = (items[j].ci < 0) ? 0.86f : 0.98f;
        float tb = 1.00f;
        hud_draw_text_cps_ex(cps, 22, ix, ly + 23.0f, tr, tg, tb, 0.78f, 0.78f);
    }
    glDisable(GL_BLEND);
}

static void render_netplay_hud_overlay(void);
static void present_fbo_to_window(int win_w, int win_h);

/* Decode UTF-8 text into Unicode codepoints for our 22px HUD/OSD font atlas (uppercases ASCII a..z). */
static int osd_utf8_to_cps(const char *utf8, uint32_t *out, int cap) {
    return yyh_utf8_to_codepoints(utf8, out, cap, true);
}

static void osd_set_toast_utf8(const char *utf8, bool is_gold, int frames) {
    if (!utf8 || !utf8[0] || frames <= 0) {
        g_ai.osd_toast_cps[0] = 0;
        g_ai.osd_toast_frames = 0;
        return;
    }
    osd_utf8_to_cps(utf8, g_ai.osd_toast_cps, (int)(sizeof(g_ai.osd_toast_cps) / sizeof(g_ai.osd_toast_cps[0])));
    g_ai.osd_toast_gold = is_gold;
    g_ai.osd_toast_frames = frames;
}

/* Canonical 1994 M68K master scene ID at 0xFFF580 (verified identical on JP 71CEAC6F & BR FE3FB8EE ROMs):
 *   0x001A = Title Screen Attract Demo (CPU vs CPU — NEVER hijack or lock out player Start!)
 *   0x0034 = 1P Story | 0x0038 = Battle Royal | 0x003C = Tag Match | 0x0040 = Training | 0x0044 = Tournament */
static inline uint16_t yyh_scene_id(const uint8_t *ram) {
    return ram ? ram_u16(ram, 0xF580) : 0u;
}
static inline bool yyh_is_training_scene(const uint8_t *ram) {
    return yyh_scene_id(ram) == 0x0040u;
}
static inline bool yyh_is_attract_demo(const uint8_t *ram) {
    return yyh_scene_id(ram) == 0x001Au;
}
/* Canonical 1994 M68K hardware PAUSE flag at 0xFFF550 bit 7 (0x80; identical on JP 71CEAC6F & BR FE3FB8EE ROMs at 0x3A86..0x3AFC). */
static inline bool yyh_is_game_paused(const uint8_t *ram) {
    return ram && ((ram_u8(ram, 0xF550) & 0x80u) != 0);
}

/* Top vanilla-menu AI takeover OSD banner + transient in-battle notification pill */
static void render_vanilla_menu_osd(const YYH_VdpState *vdp, bool in_battle) {
    if (!g_ai.enabled || g_ai.replay_mode || g_net.cfg.enabled) return;

    uint32_t cps_local[128];
    const uint32_t *draw_cps = NULL;
    bool is_gold = false;
    bool orb_lit = true;
    float alpha = 1.0f;
    float py = 6.0f;
    float ph = 34.0f;

    if (!in_battle) {
        if (g_ai.match_from_builder || !g_ai.has_launcher_ai || !vdp || !vdp->work_ram) return;
        if (yyh_is_attract_demo(vdp->work_ram)) return;

        bool is_en = (strcmp(g_ai.lang, "en") == 0);
        uint8_t m   = ram_u8(vdp->work_ram, 0xA063);
        uint8_t cnt = ram_u8(vdp->work_ram, 0xA067);
        uint8_t a71 = ram_u8(vdp->work_ram, 0xA071);
        uint8_t a7c = ram_u8(vdp->work_ram, 0xA07C);
        const char *duel_b  = g_ai.duel_ai_badge[0]  ? g_ai.duel_ai_badge  : "AI";
        const char *crowd_b = g_ai.crowd_ai_badge[0] ? g_ai.crowd_ai_badge : duel_b;

        char line[256];
        line[0] = '\0';
        if (yyh_is_training_scene(vdp->work_ram)) {
            orb_lit = false;
            is_gold = false;
            snprintf(line, sizeof(line), "%s",
                     is_en ? "TRAINING MODE | DUMMY STAYS VANILLA"
                           : "训练模式 · 木桩保持原版不接管");
        } else if (!g_ai.vanilla_ai_takeover) {
            orb_lit = false;
            is_gold = true;
            snprintf(line, sizeof(line), "%s",
                     is_en ? "1994 ROM CPU MODE | AI PAUSED | [F11] ENABLE AI"
                           : "原版 1994 CPU 模式 · AI 已暂停 · [F11] 开启AI托管");
        } else if (m == 0 && a71 == 2) {
            orb_lit = true;
            is_gold = false;
            if (is_en) snprintf(line, sizeof(line), "AI TAKEOVER: P2 [%s] | [F11] ROM CPU", duel_b);
            else       snprintf(line, sizeof(line), "AI 即将托管: P2 [%s] · [F11] 切原版CPU", duel_b);
        } else if (g_ai.menu_entry_seen && cnt >= 2 && cnt <= 4) {
            char seats[32];
            seats[0] = '\0';
            int n_cpu = 0;
            for (int i = 0; i < (int)cnt; ++i) {
                if (((a7c >> i) & 1u) == 0) {
                    if (n_cpu > 0) strncat(seats, "/", sizeof(seats) - strlen(seats) - 1);
                    char pt[8];
                    snprintf(pt, sizeof(pt), "P%d", i + 1);
                    strncat(seats, pt, sizeof(seats) - strlen(seats) - 1);
                    n_cpu++;
                }
            }
            const char *badge = (m != 4 && cnt >= 3) ? crowd_b : duel_b;
            if (n_cpu == 0) {
                orb_lit = false;
                is_gold = false;
                snprintf(line, sizeof(line), "%s",
                         is_en ? "ALL HUMAN MATCH | AI STANDBY | [F11] TOGGLE"
                               : "全员真人对战 · AI 待机 · [F11] 开关");
            } else if (m == 4) {
                orb_lit = true;
                is_gold = true;
                if (is_en) snprintf(line, sizeof(line), "TOURNAMENT AI: %s [%s] | [F11] ROM CPU", seats, duel_b);
                else       snprintf(line, sizeof(line), "锦标赛 AI 即将托管: %s [%s] · [F11] 切原版CPU", seats, duel_b);
            } else if (a7c == 0) {
                orb_lit = true;
                is_gold = false;
                if (is_en) snprintf(line, sizeof(line), "AI TAKEOVER: %s [%s] (PRESS JOIN) | [F11] ROM CPU", seats, badge);
                else       snprintf(line, sizeof(line), "AI 即将托管: %s [%s] (按确认加入真人) · [F11] 切原版CPU", seats, badge);
            } else {
                orb_lit = true;
                is_gold = false;
                if (is_en) snprintf(line, sizeof(line), "AI TAKEOVER: %s [%s] | [F11] ROM CPU", seats, badge);
                else       snprintf(line, sizeof(line), "AI 即将托管: %s [%s] · [F11] 切原版CPU", seats, badge);
            }
        } else {
            orb_lit = true;
            is_gold = false;
            char pair_b[68];
            if (strcmp(duel_b, crowd_b) == 0) snprintf(pair_b, sizeof(pair_b), "%s", duel_b);
            else                             snprintf(pair_b, sizeof(pair_b), "%s/%s", duel_b, crowd_b);
            if (is_en) snprintf(line, sizeof(line), "AI AUTO-PILOT ON | CPU SEATS -> [%s] | [F11] ROM CPU", pair_b);
            else       snprintf(line, sizeof(line), "AI 自动托管已开启 · CPU 席位将由 [%s] 接管 · [F11] 切原版CPU", pair_b);
        }
        if (osd_utf8_to_cps(line, cps_local, 128) <= 0) return;
        draw_cps = cps_local;
        py = 6.0f;
        ph = 34.0f;
    } else {
        if (g_ai.osd_toast_frames <= 0 || g_ai.osd_toast_cps[0] == 0) return;
        draw_cps = g_ai.osd_toast_cps;
        is_gold = g_ai.osd_toast_gold;
        orb_lit = !is_gold;
        alpha = (g_ai.osd_toast_frames < 30) ? ((float)g_ai.osd_toast_frames / 30.0f) : 1.0f;
        py = 134.0f;
        ph = 32.0f;
    }

    float raw_w = hud_measure_text_cps(draw_cps, 22);
    if (raw_w <= 1.0f) return;

    float sc = 0.88f;
    float max_text_w = 1160.0f;
    if (raw_w * sc > max_text_w) sc = max_text_w / raw_w;
    float tw = raw_w * sc;
    float orb_w = 24.0f;
    float pad_x = 18.0f;
    float pw = orb_w + tw + pad_x * 2.0f;
    if (pw > 1244.0f) pw = 1244.0f;
    float px = (1280.0f - pw) * 0.5f;

    float br = is_gold ? 0.94f : (orb_lit ? 0.22f : 0.48f);
    float bg = is_gold ? 0.68f : (orb_lit ? 0.80f : 0.62f);
    float bb = is_gold ? 0.16f : (orb_lit ? 1.00f : 0.78f);

    float one[3] = { 1.0f, 1.0f, 1.0f };
    hud_begin(one);
    /* Outer dark halo + crisp glowing border + frosted dark glass fill + top accent gleam */
    hud_rect_solid(px - 2.0f, py - 2.0f, pw + 4.0f, ph + 4.0f, 0.01f, 0.02f, 0.05f, 0.78f * alpha);
    hud_rect_solid(px,        py,        pw,        ph,        br,    bg,    bb,    0.92f * alpha);
    hud_rect_solid(px + 2.0f, py + 2.0f, pw - 4.0f, ph - 4.0f, 0.04f, 0.07f, 0.14f, 0.88f * alpha);
    hud_rect_solid(px + 6.0f, py + 2.0f, pw - 12.0f, 1.5f,     br,    bg,    bb,    0.55f * alpha);

    hud_draw_spirit_orb(px + pad_x + 5.0f, py + ph * 0.5f, 6.5f, orb_lit, is_gold, alpha);

    float tx = px + pad_x + orb_w;
    float ty = py + ph * 0.5f + 7.5f * sc;
    if (is_gold) {
        hud_draw_text_grad_cps(draw_cps, 22, tx, ty,
                               1.00f, 0.96f, 0.78f,
                               0.98f, 0.78f, 0.28f,
                               alpha, sc, sc, false);
    } else if (orb_lit) {
        hud_draw_text_grad_cps(draw_cps, 22, tx, ty,
                               0.96f, 1.00f, 1.00f,
                               0.58f, 0.92f, 1.00f,
                               alpha, sc, sc, false);
    } else {
        hud_draw_text_grad_cps(draw_cps, 22, tx, ty,
                               0.92f, 0.96f, 1.00f,
                               0.72f, 0.80f, 0.92f,
                               alpha, sc, sc, false);
    }
    glDisable(GL_BLEND);
}

static void render_frame_to_fbo(void) {
    YYH_VdpState vdp;
    memset(&vdp, 0, sizeof(vdp));
    g_core.get_vdp_state(&vdp);

    /* Upload native 320x224 framebuffer */
    glActiveTexture(GL_TEXTURE0);
    glBindTexture(GL_TEXTURE_2D, g_tex_native);
    glPixelStorei(GL_UNPACK_ALIGNMENT, 1);
    glTexSubImage2D(GL_TEXTURE_2D, 0, 0, 0, MD_W, MD_H, GL_RGB, GL_UNSIGNED_BYTE, g_native_rgb);

    /* Detect live battle state */
    FighterInfo fighters[4];
    int n_fighters = (vdp.work_ram != NULL) ? parse_fighters(vdp.work_ram, fighters) : 0;
    uint8_t st_raw = (vdp.work_ram != NULL) ? ram_u8(vdp.work_ram, 0xA061) : 255;
    bool valid_stage = ((st_raw & 1) == 0) && (st_raw <= 14);
    int st_idx = valid_stage ? (st_raw / 2) : -1;
    /* Note: Treasure's H-INT turns off reg[1] bit 6 at scanline 208 for the bottom letterbox bar,
     * so at VBlank end-of-frame reg[1] & 0x40 is 0 during active battle! Battle VDP addresses + active
     * fighter slots + valid stage ID uniquely identify live gameplay; CRAM Pal 0/1 handles black fades. */
    bool battle_vdp = (vdp.ntab == 0xC000 && vdp.ntbb == 0xE000 && vdp.hscb == 0xF000);

    bool in_battle = valid_stage && battle_vdp && (n_fighters >= 2) && (st_idx >= 0 && st_idx < 8);
    g_in_battle_now    = in_battle;
    g_active_stage_idx = in_battle ? st_idx : -1;

    glBindVertexArray(g_vao);
    glBindFramebuffer(GL_FRAMEBUFFER, g_fbo_scene);
    glViewport(0, 0, VIRT_W, VIRT_H);
    glDisable(GL_DEPTH_TEST);
    glDisable(GL_BLEND);

    /* Non-battle screens (Title / Menus / Char Select) OR F1 CRT / Raw mode -> FS_NATIVE */
    if (!in_battle || g_render_mode != 0) {
        glUseProgram(g_prog_native);
        glActiveTexture(GL_TEXTURE0);
        glBindTexture(GL_TEXTURE_2D, g_tex_native);
        glUniform1i(glGetUniformLocation(g_prog_native, "uNativeTex"), 0);
        int fmode = in_battle ? g_render_mode : ((g_render_mode == 0) ? 0 : g_render_mode);
        glUniform1i(glGetUniformLocation(g_prog_native, "uFilterMode"), fmode);
        if (in_battle)
            glUniform2f(glGetUniformLocation(g_prog_native, "uCropY"), 16.0f / 224.0f, 208.0f / 224.0f);
        else
            glUniform2f(glGetUniformLocation(g_prog_native, "uCropY"), 0.0f, 1.0f);
        glDrawArrays(GL_TRIANGLES, 0, 3);
        if (in_battle && g_debug_hitboxes) {
            render_debug_hitboxes_overlay(&vdp);
        }
        render_vanilla_menu_osd(&vdp, in_battle);
        return;
    }

    /* ======================================================================
     * L3 HYBRID HD-2D LIVE GPU PIPELINE
     * ====================================================================*/
    uint8_t pal_rgb[64][3];
    float   pal_34[64][3];
    decode_cram_rgb(vdp.cram, pal_rgb, pal_34);

    /* 1. Compute live CRAM Pal 0 fade/dim/white-flash & Pal 1 HUD fade */
    float mean0[3] = { 0, 0, 0 }, mean1[3] = { 0, 0, 0 };
    for (int i = 1; i < 16; ++i) {
        for (int c = 0; c < 3; ++c) {
            mean0[c] += pal_34[i][c];
            mean1[c] += pal_34[16 + i][c];
        }
    }
    for (int c = 0; c < 3; ++c) { mean0[c] /= 15.0f; mean1[c] /= 15.0f; }

    float stage_gain[3], stage_flash[3], hud_gain[3];
    const float *ref0 = STAGE_REF_PAL0[st_idx];
    for (int c = 0; c < 3; ++c) {
        float ratio = mean0[c] / fmaxf(ref0[c], 12.0f);
        if (ratio > 1.35f) {
            /* Hit / super white flash! */
            stage_gain[c]  = 1.15f;
            stage_flash[c] = fminf(0.85f, (ratio - 1.35f) * 0.55f);
        } else {
            stage_gain[c]  = fminf(1.22f, fmaxf(0.0f, ratio));
            stage_flash[c] = 0.0f;
        }
        float hratio = mean1[c] / REF_PAL1[c];
        hud_gain[c] = fminf(1.08f, fmaxf(0.0f, hratio));
    }

    /* 2. Extract signed V-Scroll + 224-line H-Scroll.
     * In the 1994 MD ROM, rows above each stage's active Plane A nametable start (nt_y < top_nt,
     * i.e. y < top_nt - vs_a) are left at hs_a = 0 because original MD tiles above that line are blank
     * or covered by the HUD window. When fighters jump high / juggle near the ceiling, vs_a drops from
     * ~30 down to 0..16, pushing (top_nt - vs_a) down to y = 64..80! For HD stages whose Plane A art
     * extends upward (Stage 10 giant tree trunks nt_y=0..255, Stage 12 top ruins nt_y=74..239), we MUST
     * carry the active Plane A camera H-Scroll smoothly upward dynamically based on live vs_a (not a
     * fixed y<56 cutoff!) so zero horizontal shear bands ever appear at any jump height! */
    uint16_t vs_a_raw = (*(const uint16_t *)(vdp.vsram + 0)) & 0x3FFu;
    uint16_t vs_b_raw = (*(const uint16_t *)(vdp.vsram + 2)) & 0x3FFu;
    int vs_a_s = (vs_a_raw >= 512) ? ((int)vs_a_raw - 1024) : (int)vs_a_raw;
    int vs_b_s = (vs_b_raw >= 512) ? ((int)vs_b_raw - 1024) : (int)vs_b_raw;

    const int16_t *hs_src = (const int16_t *)(vdp.vram + vdp.hscb);
    int split_y;
    float hs_a_top;
    if (st_idx == 5) {
        /* Stage 10 Dark Forest: entire giant trunks + upper bushes (nt_y = 0..183) share one rigid
         * camera H-Scroll; floor perspective starts at nt_y = 185. Anchoring at nt_y = 136 is always
         * dead-center in the rigid band and immune to any 1-2 line VSRAM/HScroll DMA lag! */
        int y_mid = 136 - vs_a_s;
        if (y_mid < 48) y_mid = 48;
        if (y_mid > 176) y_mid = 176;
        split_y = y_mid;
        hs_a_top = (float)hs_src[y_mid * 2 + 0];
    } else {
        int top_nt = (st_idx <= 1) ? 88 : ((st_idx == 3) ? 112 : 80);
        split_y = top_nt - vs_a_s;
        if (split_y < 48) split_y = 48;
        if (split_y > 176) split_y = 176;
        /* Absorb any 1-4 scanline VSRAM/HScroll DMA transition lag where hs_src still reads 0 */
        for (int lag = 0; lag < 4 && split_y < 176; ++lag) {
            if (hs_src[split_y * 2 + 0] == 0 && hs_src[(split_y + 1) * 2 + 0] != 0)
                split_y++;
            else
                break;
        }
        hs_a_top = (float)hs_src[split_y * 2 + 0];
    }
    for (int y = 0; y < MD_H; ++y) {
        if (y < split_y)
            g_hscroll_rg[y * 2 + 0] = hs_a_top;
        else
            g_hscroll_rg[y * 2 + 0] = (float)hs_src[y * 2 + 0];
        g_hscroll_rg[y * 2 + 1] = (float)hs_src[y * 2 + 1];
    }
    glBindTexture(GL_TEXTURE_2D, g_tex_hscroll);
    glTexSubImage2D(GL_TEXTURE_2D, 0, 0, 0, MD_H, 1, GL_RG, GL_FLOAT, g_hscroll_rg);

    /* 3. Stage 00 priority cutouts */
    if (st_idx == 0) {
        const uint16_t *nta = (const uint16_t *)(vdp.vram + vdp.ntab);
        const uint16_t *ntb = (const uint16_t *)(vdp.vram + vdp.ntbb);
        for (int i = 0; i < 32 * 64; ++i) {
            g_prio_a[i] = (nta[i] & 0x8000u) ? 255 : 0;
            g_prio_b[i] = (ntb[i] & 0x8000u) ? 255 : 0;
        }
    } else {
        memset(g_prio_a, 0, sizeof(g_prio_a));
        memset(g_prio_b, 0, sizeof(g_prio_b));
    }
    glBindTexture(GL_TEXTURE_2D, g_tex_prio_a);
    glTexSubImage2D(GL_TEXTURE_2D, 0, 0, 0, 64, 32, GL_RED, GL_UNSIGNED_BYTE, g_prio_a);
    glBindTexture(GL_TEXTURE_2D, g_tex_prio_b);
    glTexSubImage2D(GL_TEXTURE_2D, 0, 0, 0, 64, 32, GL_RED, GL_UNSIGNED_BYTE, g_prio_b);

    /* 4. Determine Stage Mode & Foreground Occluder availability BEFORE sprite decoding */
    static uint32_t s_render_tick = 0;
    s_render_tick++;
    float t_sec_now = (float)(s_render_tick % 360000u) / 60.0f;
    bool stage_mod_on = is_stage_mod_active_for_stage(st_idx);
    bool use_custom_stage_tex = (stage_mod_on && g_stage_mod.tex_b && g_stage_mod.tex_a);
    bool has_custom_overlay = (stage_mod_on && g_stage_mod.tex_overlay != 0);
    bool has_pack_fg = (!use_custom_stage_tex && g_stage_has_mod[st_idx] && g_tex_stage_fg[st_idx] != 0);
    bool use_proc_stage = (!use_custom_stage_tex && !g_stage_has_mod[st_idx]);
    bool proc_split_fg = (use_proc_stage && st_idx != 0 && st_idx != 2);

    if (use_proc_stage) {
        /* Decode live VDP Plane B + Plane A (splitting pri=1 foreground boulders/bushes/rocks/clouds on Stages 02/08/10/14!) */
        decode_live_stage_bg_rgb(&vdp, pal_rgb, vs_a_s, vs_b_s, proc_split_fg);
        glBindTexture(GL_TEXTURE_2D, g_tex_live_bg);
        glPixelStorei(GL_UNPACK_ALIGNMENT, 1);
        glTexSubImage2D(GL_TEXTURE_2D, 0, 0, 0, MD_W, ACT_H, GL_RGB, GL_UNSIGNED_BYTE, g_live_bg_rgb);
        if (g_has_live_fg) {
            if (st_idx == 1) {
                dedither_stage02_clouds_rgba(g_live_fg_rgba, g_live_fg_dil);
            }
            glBindTexture(GL_TEXTURE_2D, g_tex_live_fg);
            glTexSubImage2D(GL_TEXTURE_2D, 0, 0, 0, MD_W, ACT_H, GL_RGBA, GL_UNSIGNED_BYTE, g_live_fg_dil);
        }
    } else {
        g_has_live_fg = false;
    }

    bool has_fg_occluder = has_custom_overlay || has_pack_fg || g_has_live_fg;
    bool force_fighters_below_fg = (has_custom_overlay && (st_idx == 0 || st_idx == 2));

    /* 5. Decode SAT sprites & ground-locked soft shadows (splitting pri=1 UI when foreground occluder is active!) */
    decode_sprites_and_shadows(&vdp, pal_rgb, fighters, n_fighters, st_idx, has_fg_occluder, force_fighters_below_fg);
    glBindTexture(GL_TEXTURE_2D, g_tex_sprite);
    glTexSubImage2D(GL_TEXTURE_2D, 0, 0, 0, MD_W, ACT_H, GL_RGBA, GL_UNSIGNED_BYTE, g_sprite_dil);
    if (g_has_bg_sprites) {
        glBindTexture(GL_TEXTURE_2D, g_tex_bg_sprite);
        glTexSubImage2D(GL_TEXTURE_2D, 0, 0, 0, MD_W, ACT_H, GL_RGBA, GL_UNSIGNED_BYTE, g_bg_sprite_dil);
    }
    if (g_has_ui_sprites) {
        glBindTexture(GL_TEXTURE_2D, g_tex_ui_sprite);
        glTexSubImage2D(GL_TEXTURE_2D, 0, 0, 0, MD_W, ACT_H, GL_RGBA, GL_UNSIGNED_BYTE, g_ui_sprite_dil);
    }

    /* Pack up to 4 ground-locked shadows in 1280x768 space.
     * Note: shadows are multiplicative darkening, so NEVER multiply by night stage_gain!
     * Only fade out cleanly during full-screen black fadeouts (fade_vis). Also synthesize a
     * grounded fallback contact shadow for active fighters when MD stops flickering 0x1A0 (e.g. KO/勝者)! */
    float sh_vec[16] = { 0 };
    float sh_str[4]  = { 0 };
    int   sh_cnt = 0;
    float fade_vis = fminf(1.0f, fmaxf(stage_gain[0], fmaxf(stage_gain[1], stage_gain[2])) / 0.22f);
    for (int i = 0; i < 4; ++i) {
        if (!fighters[i].active) continue;
        if (g_shadow_slots[i].valid) {
            float sc = fighters[i].airborne ? 0.76f : 1.00f;
            sh_vec[sh_cnt * 4 + 0] = g_shadow_slots[i].cx * 4.0f;
            sh_vec[sh_cnt * 4 + 1] = (g_shadow_slots[i].ground_y - 16.0f) * 4.0f;
            sh_vec[sh_cnt * 4 + 2] = g_shadow_slots[i].rx * 4.0f * sc;
            sh_vec[sh_cnt * 4 + 3] = g_shadow_slots[i].ry * 4.0f * sc;
            sh_str[sh_cnt] = (fighters[i].airborne ? 0.62f : 0.94f) * fade_vis;
            sh_cnt++;
        } else if (g_l4_draws[i].active && !fighters[i].airborne) {
            /* Grounded fallback shadow under feet/body during KO / Victory pose when 0x1A0 pauses */
            float rx = fmaxf(56.0f, fminf(138.0f, g_l4_draws[i].rect[2] * 0.36f));
            float ry = 22.0f;
            sh_vec[sh_cnt * 4 + 0] = g_l4_draws[i].rect[0] + g_l4_draws[i].rect[2] * 0.5f;
            sh_vec[sh_cnt * 4 + 1] = g_l4_draws[i].rect[1] + g_l4_draws[i].rect[3] - 12.0f;
            sh_vec[sh_cnt * 4 + 2] = rx;
            sh_vec[sh_cnt * 4 + 3] = ry;
            sh_str[sh_cnt] = 0.88f * fade_vis;
            sh_cnt++;
        }
    }

    /* Compute exact camera world X once for Pass 1 & Pass 3 Foreground Occluder */
    int y_cam_s04 = 144 - vs_a_s;
    if (y_cam_s04 < 48) y_cam_s04 = 48;
    if (y_cam_s04 > 200) y_cam_s04 = 200;
    float cam_x_eff = -(float)hs_src[y_cam_s04 * 2 + 0];
    if (stage_mod_on && vdp.work_ram) {
        /* Exact universal 68000 camera world-X (wx - sx) works identically across ALL 8 base stages,
         * including Stage 04 (Subspace Dimension) where VDP HScroll[185] is static — zero foot sliding! */
        double sum_cx = 0.0;
        int n_cx = 0;
        for (int si = 0; si < 4; ++si) {
            if (!fighters[si].active) continue;
            uint32_t fb = 0x8400u + (uint32_t)si * 0x400u;
            int wx_i = (int)ram_u16(vdp.work_ram, fb + 0x40u);
            int sx_i = (int)ram_i16(vdp.work_ram, fb + 0x08u) - 128;
            if (wx_i > 16 && wx_i < 4000 && sx_i > -96 && sx_i < 416) {
                sum_cx += (double)(wx_i - sx_i);
                n_cx++;
            }
        }
        if (n_cx > 0) {
            cam_x_eff = (float)(sum_cx / (double)n_cx);
            g_stage_mod.cam_world_x = cam_x_eff;
        }
    }

    /* ---------------- PASS 1: Custom Stage Mod OR Imported HD Pack Stage OR Built-in Procedural HD-2D Stage ---------------- */
    if (use_custom_stage_tex || g_stage_has_mod[st_idx]) {
        glUseProgram(g_prog_stage);
        glActiveTexture(GL_TEXTURE0); glBindTexture(GL_TEXTURE_2D, use_custom_stage_tex ? g_stage_mod.tex_b : g_tex_stage_b[st_idx]);
        glActiveTexture(GL_TEXTURE1); glBindTexture(GL_TEXTURE_2D, use_custom_stage_tex ? g_stage_mod.tex_a : g_tex_stage_a[st_idx]);
        glActiveTexture(GL_TEXTURE2); glBindTexture(GL_TEXTURE_2D, g_tex_prio_b);
        glActiveTexture(GL_TEXTURE3); glBindTexture(GL_TEXTURE_2D, g_tex_prio_a);
        glActiveTexture(GL_TEXTURE4); glBindTexture(GL_TEXTURE_2D, g_tex_hscroll);

        glUniform1i(glGetUniformLocation(g_prog_stage, "uPlaneB"),  0);
        glUniform1i(glGetUniformLocation(g_prog_stage, "uPlaneA"),  1);
        glUniform1i(glGetUniformLocation(g_prog_stage, "uPrioB"),   2);
        glUniform1i(glGetUniformLocation(g_prog_stage, "uPrioA"),   3);
        glUniform1i(glGetUniformLocation(g_prog_stage, "uHScroll"), 4);
        glUniform2f(glGetUniformLocation(g_prog_stage, "uVScroll"), (float)vs_a_s, (float)vs_b_s);
        glUniform3f(glGetUniformLocation(g_prog_stage, "uGain"),    stage_gain[0], stage_gain[1], stage_gain[2]);
        glUniform3f(glGetUniformLocation(g_prog_stage, "uFlash"),   stage_flash[0], stage_flash[1], stage_flash[2]);
        glUniform1i(glGetUniformLocation(g_prog_stage, "uStageIdx"), st_idx);
        glUniform1f(glGetUniformLocation(g_prog_stage, "uTime"),     t_sec_now);
        glUniform1f(glGetUniformLocation(g_prog_stage, "uCamX"),     cam_x_eff);
        glUniform3f(glGetUniformLocation(g_prog_stage, "uPulse0"),   pal_rgb[9][0] / 255.0f,  pal_rgb[9][1] / 255.0f,  pal_rgb[9][2] / 255.0f);
        glUniform3f(glGetUniformLocation(g_prog_stage, "uPulse1"),   pal_rgb[10][0] / 255.0f, pal_rgb[10][1] / 255.0f, pal_rgb[10][2] / 255.0f);
        glUniform3f(glGetUniformLocation(g_prog_stage, "uPulse2"),   pal_rgb[11][0] / 255.0f, pal_rgb[11][1] / 255.0f, pal_rgb[11][2] / 255.0f);
        glUniform1i(glGetUniformLocation(g_prog_stage, "uOrbCount"), use_custom_stage_tex ? 0 : g_stage00_orb_cnt);
        glUniform4fv(glGetUniformLocation(g_prog_stage, "uOrbs"),   2, g_stage00_orbs);
        glUniform4fv(glGetUniformLocation(g_prog_stage, "uOrbCol"), 2, g_stage00_orb_col);
        glUniform1i(glGetUniformLocation(g_prog_stage, "uShadowEnable"), g_shadow_enable ? 1 : 0);
        glUniform1i(glGetUniformLocation(g_prog_stage, "uShadowCount"),  sh_cnt);
        glUniform4fv(glGetUniformLocation(g_prog_stage, "uShadows"), 4, sh_vec);
        glUniform1fv(glGetUniformLocation(g_prog_stage, "uShadowStr"), 4, sh_str);
        /* Custom Stage Mod Shader Uniforms */
        glUniform1i(glGetUniformLocation(g_prog_stage, "uCustomStage"), use_custom_stage_tex ? 1 : 0);
        if (use_custom_stage_tex) {
            glUniform3f(glGetUniformLocation(g_prog_stage, "uCustomScroll"), g_stage_mod.scroll_a_mul, g_stage_mod.scroll_b_mul, g_stage_mod.auto_scroll_b_x);
            glUniform3f(glGetUniformLocation(g_prog_stage, "uTint"),  g_stage_mod.tint[0], g_stage_mod.tint[1], g_stage_mod.tint[2]);
            glUniform3f(glGetUniformLocation(g_prog_stage, "uGrade"), g_stage_mod.brightness, g_stage_mod.contrast, g_stage_mod.saturation);
            glUniform4f(glGetUniformLocation(g_prog_stage, "uFog"),   g_stage_mod.fog_color[0], g_stage_mod.fog_color[1], g_stage_mod.fog_color[2], g_stage_mod.fog_strength);
            glUniform1f(glGetUniformLocation(g_prog_stage, "uVignette"), g_stage_mod.vignette);
            glUniform1i(glGetUniformLocation(g_prog_stage, "uWeatherType"), g_stage_mod.weather_type);
            glUniform4f(glGetUniformLocation(g_prog_stage, "uWeatherParams"), g_stage_mod.weather_intensity, g_stage_mod.weather_speed, g_stage_mod.wind_force, g_stage_mod.strike_flash);
            glUniform3f(glGetUniformLocation(g_prog_stage, "uWeatherColor"), g_stage_mod.weather_color[0], g_stage_mod.weather_color[1], g_stage_mod.weather_color[2]);
        }
        glDrawArrays(GL_TRIANGLES, 0, 3);
    } else {
        /* Built-in 100% Procedural HD-2D Stage (Zero external PNGs: live VDP Plane B+A -> MDAPT + xBRZ-4x!) */
        glActiveTexture(GL_TEXTURE0);
        glBindTexture(GL_TEXTURE_2D, g_tex_live_bg);
        glUseProgram(g_prog_stage_proc);
        glUniform1i(glGetUniformLocation(g_prog_stage_proc, "uLiveBgTex"), 0);
        glUniform1i(glGetUniformLocation(g_prog_stage_proc, "uShadowEnable"), g_shadow_enable ? 1 : 0);
        glUniform1i(glGetUniformLocation(g_prog_stage_proc, "uShadowCount"),  sh_cnt);
        glUniform4fv(glGetUniformLocation(g_prog_stage_proc, "uShadows"), 4, sh_vec);
        glUniform1fv(glGetUniformLocation(g_prog_stage_proc, "uShadowStr"), 4, sh_str);
        glDrawArrays(GL_TRIANGLES, 0, 3);
    }

    /* ---------------- PASS 1B: Hardware-Occluded pri=0 Celestial Sprites (BEHIND HUD & Clouds/Stadium!) ---------------- */
    if (g_has_bg_sprites) {
        glEnable(GL_BLEND);
        glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA);
        glUseProgram(g_prog_sprite);
        glActiveTexture(GL_TEXTURE0);
        glBindTexture(GL_TEXTURE_2D, g_tex_bg_sprite);
        glUniform1i(glGetUniformLocation(g_prog_sprite, "uSpriteTex"), 0);
        glUniform1i(glGetUniformLocation(g_prog_sprite, "uCrispMode"), g_sprite_cel_hd ? 0 : 1);
        glDrawArrays(GL_TRIANGLES, 0, 3);
        glDisable(GL_BLEND);
    }

    /* ---------------- PASS 1C: Custom Stage Mod Ground Terrain Zones (UNDER Fighters!) ---------------- */
    if (stage_mod_on) {
        render_stage_mod_ground_zones(stage_gain, t_sec_now, st_idx, vs_a_s);
    }

    /* Helper macro-free inline block for Top HUD (drawn BEFORE sprites on Stage 00/04, AFTER foreground on occluder stages!) */
    int hp4[4] = { 0, 0, 0, 0 }, sp4[4] = { 0, 0, 0, 0 };
    bool slot4[4] = { false, false, false, false };
    bool has_win_4p = measure_window_hud_4p(&vdp, hp4, sp4, slot4);
    int p1_hp = 0, p1_sp = 0, p2_hp = 0, p2_sp = 0;
    bool has_win_2p = !has_win_4p && measure_window_hud_bars(&vdp, &p1_hp, &p1_sp, &p2_hp, &p2_sp);
    for (int hud_pass = 0; hud_pass < 2; ++hud_pass) {
        bool do_hud_now = (hud_pass == 0 && !has_fg_occluder) || (hud_pass == 1 && has_fg_occluder);
        if (do_hud_now) {
            glBindFramebuffer(GL_FRAMEBUFFER, g_fbo_scene);
            glViewport(0, 0, VIRT_W, VIRT_H);
            if (has_win_4p && g_hud_enable) {
                render_hd_hud_4p(&vdp, fighters, hp4, sp4, slot4, hud_gain);
            } else if (n_fighters == 2 && g_hud_enable && has_win_2p) {
                FighterInfo pair[2];
                int k = 0;
                for (int s = 0; s < 4 && k < 2; ++s)
                    if (fighters[s].active) pair[k++] = fighters[s];
                render_hd_hud_2p(&vdp, pair, p1_hp, p1_sp, p2_hp, p2_sp, hud_gain);
            } else if (has_win_2p || has_win_4p || n_fighters > 2) {
                /* F4=OFF (Classic MD HUD): cleanly composite decoded transparent MD Window Plane! */
                decode_window_plane_rgba(&vdp, pal_rgb);
                glActiveTexture(GL_TEXTURE0);
                glBindTexture(GL_TEXTURE_2D, g_tex_window);
                glTexSubImage2D(GL_TEXTURE_2D, 0, 0, 0, MD_W, 32, GL_RGBA, GL_UNSIGNED_BYTE, g_window_rgba);
                float one[3] = { 1.0f, 1.0f, 1.0f };
                hud_begin(one);
                hud_rect_tex(0.0f, 0.0f, 1280.0f, 128.0f, g_tex_window, 0.0f, 32.0f / 48.0f);
                /* Also draw crisp HD version badges ([V2.4] / [V5.0] / [V6.4]) on AI-controlled slots in MD-HUD mode! */
                if (g_ai.enabled && ram_i16(vdp.work_ram, 0x8408) > 0) {
                    if (!has_win_4p && n_fighters == 2) {
                        int s2[2] = { 0, 3 };
                        int k2 = 0;
                        for (int s = 0; s < 4 && k2 < 2; ++s)
                            if (fighters[s].active) s2[k2++] = s;
                        for (int side = 0; side < 2; ++side) {
                            int fs = s2[side];
                            int pp = !g_ai.replay_mode ? g_ai.live_slot_pad_port[fs] : (g_ai.flexible_roster ? g_ai.slot_pad_port[fs] : side);
                            bool is_ai_s = !g_ai.replay_mode
                                ? (pp >= 0 && pp < 4 && g_ai.live_ai_port[pp])
                                : (g_ai.flexible_roster ? g_ai.ai_port[side] : ((side == 0 && g_ai.ai_p1) || (side == 1 && g_ai.ai_p2)));
                            if (is_ai_s) {
                                const char *bt = !g_ai.replay_mode
                                    ? (g_ai.live_slot_badge[fs][0] ? g_ai.live_slot_badge[fs] : g_ai.ai_badge)
                                    : (g_ai.slot_badge[fs][0] ? g_ai.slot_badge[fs] : g_ai.ai_badge);
                                hud_draw_version_badge((side == 0) ? 284.0f : 860.0f, 68.0f, bt, side == 1);
                            }
                        }
                    } else if (!g_ai.replay_mode || g_ai.flexible_roster) {
                        static const float bxs[4] = { 60.0f, 348.0f, 636.0f, 924.0f };
                        for (int s = 0; s < 4; ++s) {
                            int pp = !g_ai.replay_mode ? g_ai.live_slot_pad_port[s] : g_ai.slot_pad_port[s];
                            bool is_ai_s = (pp >= 0 && pp < 4) && (!g_ai.replay_mode ? g_ai.live_ai_port[pp] : g_ai.ai_port[pp]);
                            if (is_ai_s) {
                                const char *bt = !g_ai.replay_mode
                                    ? (g_ai.live_slot_badge[s][0] ? g_ai.live_slot_badge[s] : g_ai.ai_badge)
                                    : (g_ai.slot_badge[s][0] ? g_ai.slot_badge[s] : g_ai.ai_badge);
                                hud_draw_version_badge_ex(bxs[s], 64.0f, 0.84f, bt, (s >= 2));
                            }
                        }
                    } else {
                        if (g_ai.ai_p1) hud_draw_version_badge(60.0f,  64.0f, g_ai.ai_badge, true);
                        if (g_ai.ai_p2) hud_draw_version_badge(924.0f, 64.0f, g_ai.ai_badge, false);
                    }
                }
            }
        }
        if (hud_pass == 1) break;

        /* ---------------- PASS 3: 2-Pass xBRZ-4x + Anime4K Cel-Ink HD Gameplay Sprites (Fighters / Sparks / Projectiles) ---------------- */
        /* Pass 3A: 21-tap 5x5 Alpha-Aware xBRZ-4x -> g_fbo_sprite_hd (1280x768 RGBA8) */
        glDisable(GL_BLEND);
        glBindFramebuffer(GL_FRAMEBUFFER, g_fbo_sprite_hd);
        glViewport(0, 0, VIRT_W, VIRT_H);
        glUseProgram(g_prog_sprite);
        glActiveTexture(GL_TEXTURE0);
        glBindTexture(GL_TEXTURE_2D, g_tex_sprite);
        glUniform1i(glGetUniformLocation(g_prog_sprite, "uSpriteTex"), 0);
        glUniform1i(glGetUniformLocation(g_prog_sprite, "uCrispMode"), g_sprite_cel_hd ? 0 : 1);
        glDrawArrays(GL_TRIANGLES, 0, 3);

        /* Pass 3A_L4: Optional Modular L4 True-HD Anime Fighters (drawn UNDER hit sparks / projectiles + HDR Bloom!) */
        glBindFramebuffer(GL_FRAMEBUFFER, g_fbo_scene);
        glViewport(0, 0, VIRT_W, VIRT_H);
        l4_render_fighters_pass(stage_gain);

        /* Pass 3B: 90s Cel-Anime Dark-Line Thinning + Crisp Ink + Rim Shading -> Composite onto g_fbo_scene */
        glBindFramebuffer(GL_FRAMEBUFFER, g_fbo_scene);
        glViewport(0, 0, VIRT_W, VIRT_H);
        glEnable(GL_BLEND);
        glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA);
        glUseProgram(g_prog_sprite_cel);
        glActiveTexture(GL_TEXTURE0);
        glBindTexture(GL_TEXTURE_2D, g_tex_sprite_hd);
        glUniform1i(glGetUniformLocation(g_prog_sprite_cel, "uSpriteHD"), 0);
        glUniform3f(glGetUniformLocation(g_prog_sprite_cel, "uStageGain"), stage_gain[0], stage_gain[1], stage_gain[2]);
        glUniform1i(glGetUniformLocation(g_prog_sprite_cel, "uCrispMode"), g_sprite_cel_hd ? 0 : 1);
        glDrawArrays(GL_TRIANGLES, 0, 3);

        /* ---------------- PASS 4: Adaptive HDR Energy Bloom ---------------- */
        if (g_bloom_enable) {
            glDisable(GL_BLEND);
            /* 4a: Extract vivid energy pixels -> bloom_fbo[0] (320x192) */
            glBindFramebuffer(GL_FRAMEBUFFER, g_fbo_bloom[0]);
            glViewport(0, 0, MD_W, ACT_H);
            glUseProgram(g_prog_bloom_ext);
            glActiveTexture(GL_TEXTURE0);
            glBindTexture(GL_TEXTURE_2D, g_tex_sprite);
            glUniform1i(glGetUniformLocation(g_prog_bloom_ext, "uSpriteTex"), 0);
            glDrawArrays(GL_TRIANGLES, 0, 3);

            /* 4b: Separable 2-iteration Gaussian Blur (tight + wide halo) */
            glUseProgram(g_prog_bloom_blur);
            glUniform1i(glGetUniformLocation(g_prog_bloom_blur, "uTex"), 0);
            GLint uDir = glGetUniformLocation(g_prog_bloom_blur, "uDir");
            const float radii[2] = { 1.4f, 2.8f };
            for (int it = 0; it < 2; ++it) {
                glBindFramebuffer(GL_FRAMEBUFFER, g_fbo_bloom[1]);
                glBindTexture(GL_TEXTURE_2D, g_tex_bloom[0]);
                glUniform2f(uDir, radii[it] / (float)MD_W, 0.0f);
                glDrawArrays(GL_TRIANGLES, 0, 3);

                glBindFramebuffer(GL_FRAMEBUFFER, g_fbo_bloom[0]);
                glBindTexture(GL_TEXTURE_2D, g_tex_bloom[1]);
                glUniform2f(uDir, 0.0f, radii[it] / (float)ACT_H);
                glDrawArrays(GL_TRIANGLES, 0, 3);
            }

            /* 4c: Additive Bloom Composite onto scene_fbo */
            glBindFramebuffer(GL_FRAMEBUFFER, g_fbo_scene);
            glViewport(0, 0, VIRT_W, VIRT_H);
            glEnable(GL_BLEND);
            glBlendFunc(GL_ONE, GL_ONE);
            glUseProgram(g_prog_blit);
            glActiveTexture(GL_TEXTURE0);
            glBindTexture(GL_TEXTURE_2D, g_tex_bloom[0]);
            glUniform1i(glGetUniformLocation(g_prog_blit, "uTex"), 0);
            glUniform1f(glGetUniformLocation(g_prog_blit, "uScale"), 0.56f);
            glDrawArrays(GL_TRIANGLES, 0, 3);
        }
        glDisable(GL_BLEND);

        /* ---------------- PASS 4B: TRUE FOREGROUND OCCLUDERS (ON TOP of shadows, fighters, sparks & bloom!) ---------------- */
        if (has_fg_occluder) {
            render_foreground_occluder_pass(st_idx, stage_mod_on, use_custom_stage_tex,
                                            cam_x_eff, vs_a_s, vs_b_s, stage_gain, stage_flash);
        }
    }

    /* ---------------- PASS 5: pri=1 UI Sprites (PAUSE / ROUND / FIGHT! / K.O. / Timer ON TOP of Foreground & HUD!) ---------------- */
    if (g_has_ui_sprites) {
        glDisable(GL_BLEND);
        glBindFramebuffer(GL_FRAMEBUFFER, g_fbo_sprite_hd);
        glViewport(0, 0, VIRT_W, VIRT_H);
        glUseProgram(g_prog_sprite);
        glActiveTexture(GL_TEXTURE0);
        glBindTexture(GL_TEXTURE_2D, g_tex_ui_sprite);
        glUniform1i(glGetUniformLocation(g_prog_sprite, "uSpriteTex"), 0);
        glUniform1i(glGetUniformLocation(g_prog_sprite, "uCrispMode"), g_sprite_cel_hd ? 0 : 1);
        glDrawArrays(GL_TRIANGLES, 0, 3);

        glBindFramebuffer(GL_FRAMEBUFFER, g_fbo_scene);
        glViewport(0, 0, VIRT_W, VIRT_H);
        glEnable(GL_BLEND);
        glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA);
        glUseProgram(g_prog_sprite_cel);
        glActiveTexture(GL_TEXTURE0);
        glBindTexture(GL_TEXTURE_2D, g_tex_sprite_hd);
        glUniform1i(glGetUniformLocation(g_prog_sprite_cel, "uSpriteHD"), 0);
        glUniform3f(glGetUniformLocation(g_prog_sprite_cel, "uStageGain"), stage_gain[0], stage_gain[1], stage_gain[2]);
        glUniform1i(glGetUniformLocation(g_prog_sprite_cel, "uCrispMode"), g_sprite_cel_hd ? 0 : 1);
        glDrawArrays(GL_TRIANGLES, 0, 3);
        glDisable(GL_BLEND);
    }

    if (stage_mod_on) {
        render_stage_mod_banner(stage_gain);
    }
    glDisable(GL_BLEND);
    if (g_debug_hitboxes) {
        render_debug_hitboxes_overlay(&vdp);
    }
    if (g_hd_inspector) {
        render_hd_inspector_overlay(st_idx);
    }
    if (g_net.cfg.enabled) {
        render_netplay_hud_overlay();
    }
    render_vanilla_menu_osd(&vdp, in_battle);
}

/* Dedicated Post-Match Victory Showcase state (non-headless visual hold after match completion) */
static bool  g_net_victory_active = false;
static float g_net_victory_sec    = 0.0f;
static float g_net_victory_total  = 5.5f;

/* Post-Match Abnormal Exit Notice Hold (desync / disconnect / handshake_timeout / peer_left_bye: 2.5s visual notice!) */
static bool     g_net_notice_active        = false;
static int      g_net_notice_kind          = 0; /* 1=desync, 2=disconnect, 3=handshake_timeout, 4=peer_left_bye */
static float    g_net_notice_sec           = 0.0f;
static float    g_net_notice_total         = 2.5f;
static uint64_t g_net_esc_confirm_until_us = 0;
static bool     g_net_peer_left_bye        = false;

static int net_seat_to_slot(int seat) {
    if (g_net.cfg.player_count == 2) return (seat == 0) ? 0 : 3;
    return (seat >= 0 && seat < 4) ? seat : 0;
}

static int net_local_team(void) {
    if (g_net.cfg.local_seat < 0 || g_net.cfg.local_seat >= g_net.cfg.player_count) return 0;
    int sl = net_seat_to_slot(g_net.cfg.local_seat);
    int t = g_net.cfg.teams[sl];
    if (t <= 0 && g_net.cfg.player_count == 2) t = (sl == 0) ? 1 : 4;
    return t;
}

static int net_winner_char_idx(int win_team) {
    for (int s = 0; s < 4; ++s) {
        if (g_net.cfg.slots[s] >= 1 && g_net.cfg.slots[s] <= 11) {
            int t = g_net.cfg.teams[s];
            if (t <= 0 && g_net.cfg.player_count == 2) t = (s == 0) ? 1 : 4;
            if (t == win_team) return g_net.cfg.slots[s];
        }
    }
    return (win_team == 1) ? g_net.cfg.slots[0] : g_net.cfg.slots[3];
}

static void net_hud_draw_centered_cps_grad(const uint32_t *cps, int px_size, float cx, float baseline_y,
                                           float sx, float sy,
                                           float r0, float g0, float b0,
                                           float r1, float g1, float b1,
                                           float alpha, bool shadow) {
    if (!cps || !cps[0]) return;
    float tw = hud_measure_text_cps(cps, px_size) * sx;
    hud_draw_text_grad_cps(cps, px_size, cx - tw * 0.5f, baseline_y, r0, g0, b0, r1, g1, b1, alpha, sx, sy, shadow);
}

static void net_hud_draw_centered_ascii_grad(const char *txt, int px_size, float cx, float baseline_y,
                                             float sx, float sy,
                                             float r0, float g0, float b0,
                                             float r1, float g1, float b1,
                                             float alpha, bool shadow) {
    if (!txt || !txt[0]) return;
    uint32_t cps[128];
    int n = 0;
    for (int i = 0; txt[i] && n < 126; ++i) {
        uint32_t cp = (uint32_t)toupper((unsigned char)txt[i]);
        if (find_glyph(cp, px_size)) cps[n++] = cp;
    }
    cps[n] = 0;
    if (n > 0) {
        net_hud_draw_centered_cps_grad(cps, px_size, cx, baseline_y, sx, sy, r0, g0, b0, r1, g1, b1, alpha, shadow);
    }
}

static int net_append_ascii(uint32_t *dst, int pos, int cap, const char *s) {
    for (int i = 0; s && s[i] && pos < cap - 1; ++i) {
        dst[pos++] = (uint32_t)toupper((unsigned char)s[i]);
    }
    dst[pos] = 0;
    return pos;
}

static int net_append_cps(uint32_t *dst, int pos, int cap, const uint32_t *src) {
    for (int i = 0; src && src[i] != 0 && pos < cap - 1; ++i) {
        dst[pos++] = src[i];
    }
    dst[pos] = 0;
    return pos;
}

/* 1994 Yu Yu Hakusho Arcade Netplay Overlay:
 *   1. Top-right corner ultra-clean signal & latency pill (never clogs the scoreboard)
 *   2. Center 1994 beveled Tournament Score Crest + glowing Spirit-Orb round gems
 *   3. Native 64px metallic-gradient Anime Slash Banners (ROUND / FINAL ROUND / FIGHT! / K.O.!)
 *   4. Celebratory Post-Match Victory / Defeat Showcase with Winner Portrait & Exit Prompt */
static void render_netplay_hud_overlay(void) {
    if (!g_net.cfg.enabled) return;
    float one[3] = { 1.0f, 1.0f, 1.0f };
    hud_begin(one);

    int rtw = g_net.cfg.rounds_to_win;
    if (rtw < 1) rtw = 1;
    int w1 = g_net.rounds_won[1];
    int w2 = g_net.rounds_won[4];
    bool is_rk  = g_net.cfg.ranked;
    bool is_lan = (g_net.cfg.transport == NET_TRANSPORT_P2P);
    bool is_ai  = (g_net.cfg.transport == NET_TRANSPORT_LOCAL_AI);

    /* ---- 1. Top-Right Corner Minimalist Signal & Latency Badge (Bottom-Right in 4P) ---- */
    {
        const float lw = 132.0f, lh = 28.0f;
        const float lx = 1138.0f;
        const float ly = (g_net.cfg.player_count == 2) ? 8.0f : 732.0f;
        double rtt = is_ai ? 0.0 : g_net.rtt_ms;
        bool bad = (!is_ai) && (g_net.desync_detected || (rtt > 130.0));
        bool mid = (!is_ai) && (!bad && rtt > 70.0);
        float sr = bad ? 1.00f : (mid ? 1.00f : (is_ai ? 0.42f : 0.36f));
        float sg = bad ? 0.32f : (mid ? 0.84f : (is_ai ? 0.94f : 0.96f));
        float sb = bad ? 0.38f : (mid ? 0.24f : (is_ai ? 1.00f : 0.58f));
        int lit_bars = is_ai ? 4 : (g_net.desync_detected ? 1 : (rtt <= 55.0 ? 4 : (rtt <= 95.0 ? 3 : (rtt <= 145.0 ? 2 : 1))));

        /* Jet-black ink outline + subtle top signal accent + dark translucent Makai tint */
        hud_rect_solid(lx - 2.0f, ly - 2.0f, lw + 4.0f, lh + 4.0f, 0.03f, 0.03f, 0.06f, 0.84f);
        hud_rect_solid(lx, ly, lw, lh, 0.06f, 0.05f, 0.14f, 0.78f);
        hud_rect_solid(lx, ly, lw, 2.5f, sr, sg, sb, 0.96f);

        /* 4 ascending signal strength bars on the left */
        for (int b = 0; b < 4; ++b) {
            float bh = 5.0f + (float)b * 4.0f;
            float bx = lx + 8.0f + (float)b * 6.0f;
            float by = ly + lh - 5.0f - bh;
            bool on = (b < lit_bars);
            hud_rect_solid(bx, by, 4.0f, bh,
                           on ? sr : 0.24f, on ? sg : 0.26f, on ? sb : 0.36f, on ? 0.98f : 0.65f);
        }

        char ping_txt[32];
        if (is_ai)
            snprintf(ping_txt, sizeof(ping_txt), "AI 0MS");
        else if (g_net.desync_detected)
            snprintf(ping_txt, sizeof(ping_txt), "DESYNC!");
        else if (net_all_peers_p2p_direct() || is_lan)
            snprintf(ping_txt, sizeof(ping_txt), "P2P %.0fMS", rtt);
        else
            snprintf(ping_txt, sizeof(ping_txt), "%.0fMS %dF", rtt, g_net.cfg.input_delay);
        net_hud_draw_centered_ascii_grad(ping_txt, 22, lx + 82.0f, ly + 21.0f, 0.74f, 0.76f,
                                         sr, sg, sb, sr * 0.85f, sg * 0.88f, sb * 0.88f, 0.98f, false);
    }

    /* ---- 2. Center 1994 Yu Yu Hakusho Tournament Score Crest (550..730px gap in 2P) ---- */
    if (g_hud_enable && g_net.cfg.player_count == 2) {
        const float cx = 640.0f;
        bool match_pt = (rtw > 1 && (w1 == rtw - 1 || w2 == rtw - 1));

        /* 2A. Top Mode Ribbon Plaque (matches portrait frame white/gold bevel + Makai indigo!) */
        const float mw = is_ai ? 150.0f : 136.0f, mh = 24.0f, mx = cx - mw * 0.5f, my = 5.0f;
        hud_rect_solid(mx - 2.0f, my - 2.0f, mw + 4.0f, mh + 4.0f, 0.03f, 0.03f, 0.06f, 0.96f);
        if (is_rk)
            hud_rect_grad(mx, my, mw, mh, 1.00f, 0.92f, 0.42f, 0.82f, 0.54f, 0.06f);
        else if (is_lan)
            hud_rect_grad(mx, my, mw, mh, 0.48f, 0.98f, 0.72f, 0.10f, 0.66f, 0.42f);
        else
            hud_rect_grad(mx, my, mw, mh, 0.58f, 0.96f, 1.00f, 0.14f, 0.56f, 0.88f);
        hud_rect_grad(mx + 2.0f, my + 2.0f, mw - 4.0f, mh - 4.0f, 0.18f, 0.09f, 0.38f, 0.08f, 0.05f, 0.18f);

        uint32_t m_cps[32];
        int mp = 0;
        if (is_rk && is_ai) {
            static const uint32_t rk_ai_zh[] = { 0x5929, 0x68AF, 0x00B7, 'A', 'I', ' ', 0 }; /* 天梯·AI  */
            mp = net_append_cps(m_cps, mp, 32, rk_ai_zh);
        } else if (is_rk) {
            static const uint32_t rk_zh[] = { 0x5929, 0x68AF, 0x00B7, 0 }; /* 天梯· */
            mp = net_append_cps(m_cps, mp, 32, rk_zh);
        } else if (is_lan) {
            static const uint32_t ln_zh[] = { 0x76F4, 0x8FDE, 0x00B7, 0 }; /* 直连· */
            mp = net_append_cps(m_cps, mp, 32, ln_zh);
        } else {
            static const uint32_t rm_zh[] = { 0x597D, 0x53CB, 0x00B7, 0 }; /* 好友· */
            mp = net_append_cps(m_cps, mp, 32, rm_zh);
        }
        char ft_buf[12];
        snprintf(ft_buf, sizeof(ft_buf), "FT%d", rtw);
        net_append_ascii(m_cps, mp, 32, ft_buf);
        net_hud_draw_centered_cps_grad(m_cps, 22, cx, my + 19.0f, 0.78f, 0.80f,
                                       is_rk ? 1.00f : 0.78f, is_rk ? 0.96f : 0.98f, is_rk ? 0.68f : 1.00f,
                                       is_rk ? 0.98f : 0.28f, is_rk ? 0.76f : 0.86f, is_rk ? 0.14f : 1.00f,
                                       1.0f, false);

        /* 2B. Beveled Arcade Score Plate (same crisp white/gold bezel + royal purple fill as portraits!) */
        const float sw = 152.0f, sh = 50.0f, sx = cx - sw * 0.5f, sy = 33.0f;
        hud_rect_solid(sx - 2.5f, sy - 2.5f, sw + 5.0f, sh + 5.0f, 0.03f, 0.03f, 0.06f, 0.96f);
        if (match_pt)
            hud_rect_grad(sx, sy, sw, sh, 1.00f, 0.94f, 0.56f, 0.94f, 0.68f, 0.10f);
        else
            hud_rect_grad(sx, sy, sw, sh, 0.96f, 0.97f, 1.00f, 0.74f, 0.78f, 0.90f);
        hud_rect_solid(sx + 3.0f, sy + 3.0f, sw - 6.0f, sh - 6.0f, 0.05f, 0.04f, 0.10f, 1.00f);
        hud_rect_grad(sx + 5.0f, sy + 5.0f, sw - 10.0f, sh - 10.0f, 0.20f, 0.09f, 0.44f, 0.07f, 0.04f, 0.17f);
        /* Subtle top gloss & vertical center divider */
        hud_rect_solid(sx + 5.0f, sy + 5.0f, sw - 10.0f, 3.0f, 1.00f, 0.96f, 0.80f, 0.16f);
        hud_rect_solid(cx - 1.0f, sy + 11.0f, 2.0f, sh - 22.0f, 1.00f, 0.88f, 0.45f, 0.35f);

        char s1[8], s2[8];
        snprintf(s1, sizeof(s1), "%d", w1);
        snprintf(s2, sizeof(s2), "%d", w2);
        net_hud_draw_centered_ascii_grad(s1, 34, cx - 36.0f, sy + 38.0f, 1.04f, 1.04f,
                                         1.00f, 0.99f, 0.72f, 0.98f, 0.72f, 0.06f, 1.0f, false);
        net_hud_draw_centered_ascii_grad(s2, 34, cx + 36.0f, sy + 38.0f, 1.04f, 1.04f,
                                         0.86f, 1.00f, 1.00f, 0.14f, 0.80f, 0.98f, 1.0f, false);

        /* 2C. Glowing Spirit-Orb Round-Win Gems + Round Pill */
        const float oy = 100.0f;
        char rpill[12];
        snprintf(rpill, sizeof(rpill), "R%d", g_net.current_round);
        net_hud_draw_centered_ascii_grad(rpill, 22, cx, oy + 8.0f, 0.78f, 0.78f,
                                         1.00f, 0.96f, 0.76f, 0.92f, 0.72f, 0.24f, 0.98f, false);
        int max_pips = (rtw > 3) ? 3 : rtw;
        for (int i = 0; i < max_pips; ++i) {
            float lcx = cx - 32.0f - (float)i * 22.0f;
            float rcx = cx + 32.0f + (float)i * 22.0f;
            hud_draw_spirit_orb(lcx, oy, 9.5f, (i < w1), true,  1.0f);
            hud_draw_spirit_orb(rcx, oy, 9.5f, (i < w2), false, 1.0f);
        }
    }

    /* ---- 3. Post-Match Celebratory Victory / Defeat Showcase (No Abrupt Exit!) ---- */
    if (g_net_victory_active) {
        float t = g_net_victory_sec;
        float fade_in = (t < 0.28f) ? (t / 0.28f) : 1.0f;
        float ease_in = 1.0f - (1.0f - fade_in) * (1.0f - fade_in) * (1.0f - fade_in);
        int wt = g_net.winner_team;
        int local_team = net_local_team();
        bool is_spec = (local_team <= 0);
        bool local_won = (!is_spec && wt == local_team);
        bool warm_theme = (local_won || is_spec);

        /* Cinematic dark-indigo backdrop dimming the frozen battle frame */
        hud_rect_solid(0.0f, 0.0f, 1280.0f, 768.0f, 0.02f, 0.01f, 0.06f, 0.56f * ease_in);

        /* Grand full-width anime celebration band */
        float cy = 384.0f;
        float bh = 448.0f * (0.20f + 0.80f * ease_in);
        float by = cy - bh * 0.5f;
        if (warm_theme) {
            hud_rect_anime_band(0.0f, by, 1280.0f, bh,
                                0.16f, 0.08f, 0.36f, 0.90f * ease_in,
                                0.05f, 0.03f, 0.14f, 0.94f * ease_in);
            hud_rect_trim_line(0.0f, by - 3.0f, 1280.0f, 7.0f, 1.00f, 0.97f, 0.65f, ease_in, 0.96f, 0.62f, 0.05f);
            hud_rect_trim_line(0.0f, by + bh - 4.0f, 1280.0f, 7.0f, 1.00f, 0.97f, 0.65f, ease_in, 0.96f, 0.62f, 0.05f);
            hud_rect_trim_line(140.0f, by + 10.0f, 1000.0f, 2.0f, 0.55f, 0.96f, 1.00f, 0.70f * ease_in, 0.12f, 0.68f, 0.96f);
            hud_rect_trim_line(140.0f, by + bh - 12.0f, 1000.0f, 2.0f, 0.55f, 0.96f, 1.00f, 0.70f * ease_in, 0.12f, 0.68f, 0.96f);
        } else {
            hud_rect_anime_band(0.0f, by, 1280.0f, bh,
                                0.24f, 0.06f, 0.16f, 0.90f * ease_in,
                                0.06f, 0.03f, 0.11f, 0.94f * ease_in);
            hud_rect_trim_line(0.0f, by - 3.0f, 1280.0f, 7.0f, 1.00f, 0.68f, 0.74f, ease_in, 0.86f, 0.14f, 0.28f);
            hud_rect_trim_line(0.0f, by + bh - 4.0f, 1280.0f, 7.0f, 1.00f, 0.68f, 0.74f, ease_in, 0.86f, 0.14f, 0.28f);
        }

        if (ease_in > 0.45f) {
            float ta = (ease_in - 0.45f) / 0.55f;
            float punch = 1.0f + 0.12f * (1.0f - ease_in);

            /* Top Mode Ribbon */
            uint32_t top_cps[48];
            int tp = 0;
            if (is_rk) {
                static const uint32_t s_rk[] = { 0x5929, 0x68AF, 0x6392, 0x4F4D, 0x8D5B, ' ', 0x00B7, ' ', 0x7EC8, 0x5C40, 0x7ED3, 0x7B97, 0 }; /* 天梯排位赛 · 终局结算 */
                tp = net_append_cps(top_cps, tp, 48, s_rk);
            } else if (is_lan) {
                static const uint32_t s_ln[] = { 0x5C40, 0x57DF, 0x7F51, 0x76F4, 0x8FDE, ' ', 0x00B7, ' ', 0x7EC8, 0x5C40, 0x7ED3, 0x7B97, 0 }; /* 局域网直连 · 终局结算 */
                tp = net_append_cps(top_cps, tp, 48, s_ln);
            } else {
                static const uint32_t s_rm[] = { 0x597D, 0x53CB, 0x8054, 0x673A, ' ', 0x00B7, ' ', 0x7EC8, 0x5C40, 0x7ED3, 0x7B97, 0 }; /* 好友联机 · 终局结算 */
                tp = net_append_cps(top_cps, tp, 48, s_rm);
            }
            net_hud_draw_centered_cps_grad(top_cps, 28, 640.0f, 206.0f, 0.92f, 0.92f,
                                           0.78f, 0.98f, 1.00f, 0.28f, 0.84f, 0.98f, ta, false);

            /* Grand Metallic Headline: 勝利 · VICTORY!  or  敗北 · DEFEAT */
            uint32_t head_cps[48];
            int hp_pos = 0;
            if (is_spec) {
                static const uint32_t k_set[] = { 0x6C7A, 0x7740, ' ', 0x00B7, ' ', 0 }; /* 決着 · */
                hp_pos = net_append_cps(head_cps, hp_pos, 48, k_set);
                hp_pos = net_append_ascii(head_cps, hp_pos, 48, (wt == 1) ? "1P VICTORY!" : "2P VICTORY!");
            } else if (local_won) {
                static const uint32_t k_win[] = { 0x52DD, 0x5229, ' ', 0x00B7, ' ', 0 }; /* 勝利 · */
                hp_pos = net_append_cps(head_cps, hp_pos, 48, k_win);
                hp_pos = net_append_ascii(head_cps, hp_pos, 48, "VICTORY!");
            } else {
                static const uint32_t k_los[] = { 0x6557, 0x5317, ' ', 0x00B7, ' ', 0 }; /* 敗北 · */
                hp_pos = net_append_cps(head_cps, hp_pos, 48, k_los);
                hp_pos = net_append_ascii(head_cps, hp_pos, 48, "DEFEAT");
            }
            if (warm_theme) {
                net_hud_draw_centered_cps_grad(head_cps, 64, 640.0f, 282.0f, 1.06f * punch, 1.06f * punch,
                                               1.00f, 1.00f, 0.86f, 1.00f, 0.66f, 0.04f, ta, true);
            } else {
                net_hud_draw_centered_cps_grad(head_cps, 64, 640.0f, 282.0f, 1.04f * punch, 1.04f * punch,
                                               0.96f, 0.96f, 1.00f, 0.94f, 0.24f, 0.38f, ta, true);
            }

            /* Winner Spotlight Plaque (matching 1994 white-gold portrait bezel!) */
            const float cw = 588.0f, ch = 172.0f, cx0 = 640.0f - cw * 0.5f, cy0 = 304.0f;
            hud_rect_solid(cx0 - 3.0f, cy0 - 3.0f, cw + 6.0f, ch + 6.0f, 0.02f, 0.02f, 0.05f, 0.96f * ta);
            if (warm_theme)
                hud_rect_grad(cx0, cy0, cw, ch, 1.00f, 0.96f, 0.68f, 0.88f, 0.60f, 0.08f);
            else
                hud_rect_grad(cx0, cy0, cw, ch, 0.90f, 0.92f, 0.98f, 0.68f, 0.24f, 0.38f);
            hud_rect_solid(cx0 + 3.0f, cy0 + 3.0f, cw - 6.0f, ch - 6.0f, 0.04f, 0.04f, 0.09f, 0.98f * ta);
            hud_rect_grad(cx0 + 6.0f, cy0 + 6.0f, cw - 12.0f, ch - 12.0f, 0.16f, 0.08f, 0.34f, 0.07f, 0.04f, 0.16f);

            /* Winner 4x HD Anime Portrait on the left */
            int win_cidx = net_winner_char_idx(wt);
            if (win_cidx < 1 || win_cidx > 11) win_cidx = 4;
            const float px = cx0 + 22.0f, py = cy0 + 21.0f, ps = 130.0f;
            hud_rect_solid(px - 2.0f, py - 2.0f, ps + 4.0f, ps + 4.0f, 0.03f, 0.03f, 0.06f, 0.98f * ta);
            hud_rect_grad(px, py, ps, ps, 1.00f, 0.96f, 0.72f, 0.92f, 0.76f, 0.22f);
            hud_rect_solid(px + 4.0f, py + 4.0f, ps - 8.0f, ps - 8.0f, 0.07f, 0.06f, 0.12f, 1.00f * ta);
            if (g_tex_portrait[win_cidx])
                hud_rect_tex(px + 6.0f, py + 6.0f, ps - 12.0f, ps - 12.0f, g_tex_portrait[win_cidx], 0.0f, 1.0f);
            else if (g_tex_portrait_proc[win_cidx])
                hud_rect_proc_portrait(px + 6.0f, py + 6.0f, ps - 12.0f, ps - 12.0f, g_tex_portrait_proc[win_cidx]);

            /* Winner Details on the right */
            const float rx = cx0 + 178.0f;
            const char *wtag = (wt == 1) ? "1P WIN" : "2P WIN";
            float bw = hud_draw_version_badge_ex(rx, cy0 + 24.0f, 1.08f, wtag, (wt == 1));
            const uint32_t *cname = (g_mod_names_cp[win_cidx][0] != 0) ? g_mod_names_cp[win_cidx] : CHAR_NAMES_CP[win_cidx];
            int clen = 0; while (cname[clen] != 0) clen++;
            int cpx = (clen > 3) ? 34 : 44;
            hud_draw_text_grad_cps(cname, cpx, rx + bw + 14.0f, cy0 + 56.0f,
                                   1.00f, 1.00f, 1.00f, 0.88f, 0.92f, 1.00f, ta, 1.0f, 1.0f, true);

            /* Final Round Score (1P Gold vs 2P Reigan Cyan) + Glowing Spirit Orbs */
            char fs1[8], fs2[8];
            snprintf(fs1, sizeof(fs1), "%d", w1);
            snprintf(fs2, sizeof(fs2), "%d", w2);
            float scx = rx + 184.0f;
            net_hud_draw_centered_ascii_grad(fs1, 34, scx - 40.0f, cy0 + 110.0f, 1.20f, 1.20f,
                                             1.00f, 0.99f, 0.72f, 0.98f, 0.70f, 0.06f, ta, true);
            net_hud_draw_centered_ascii_grad("-", 34, scx,         cy0 + 108.0f, 1.10f, 1.10f,
                                             0.96f, 0.98f, 1.00f, 0.74f, 0.82f, 0.94f, ta, false);
            net_hud_draw_centered_ascii_grad(fs2, 34, scx + 40.0f, cy0 + 110.0f, 1.20f, 1.20f,
                                             0.86f, 1.00f, 1.00f, 0.14f, 0.80f, 0.98f, ta, true);
            int max_pips = (rtw > 3) ? 3 : rtw;
            for (int i = 0; i < max_pips; ++i) {
                hud_draw_spirit_orb(scx - 86.0f - (float)i * 26.0f, cy0 + 98.0f, 10.5f, (i < w1), true,  ta);
                hud_draw_spirit_orb(scx + 86.0f + (float)i * 26.0f, cy0 + 98.0f, 10.5f, (i < w2), false, ta);
            }

            /* Sync & Network Integrity Line */
            uint32_t v_cps[64];
            int vp = 0;
            if (!g_net.desync_detected) {
                static const uint32_t ok_zh[] = { 0x53CC, 0x5411, ' ', 'W','R','A','M',' ', 0x6821, 0x9A8C, 0x901A, 0x8FC7, ' ', 0x00B7, ' ', 0 };
                vp = net_append_cps(v_cps, vp, 64, ok_zh);
            } else {
                static const uint32_t bad_zh[] = { 'W','R','A','M',' ', 0x6821, 0x9A8C, 0x5F02, 0x5E38, ' ', 0x00B7, ' ', 0 };
                vp = net_append_cps(v_cps, vp, 64, bad_zh);
            }
            double avg_rtt = (g_net.rtt_samples > 0) ? (g_net.rtt_sum_ms / (double)g_net.rtt_samples) : g_net.rtt_ms;
            char net_info[40];
            snprintf(net_info, sizeof(net_info), "RTT %.0fMS  RB:%d", avg_rtt, g_net.rollback_count);
            net_append_ascii(v_cps, vp, 64, net_info);
            net_hud_draw_centered_cps_grad(v_cps, 22, rx + 186.0f, cy0 + 148.0f, 0.84f, 0.86f,
                                           g_net.desync_detected ? 1.00f : 0.56f,
                                           g_net.desync_detected ? 0.45f : 0.98f,
                                           g_net.desync_detected ? 0.48f : 0.72f,
                                           g_net.desync_detected ? 0.90f : 0.24f,
                                           g_net.desync_detected ? 0.20f : 0.84f,
                                           g_net.desync_detected ? 0.28f : 0.52f, ta, false);

            /* Bottom Pulsing Continue Prompt + Countdown */
            int rem_s = (int)ceilf(fmaxf(0.0f, g_net_victory_total - g_net_victory_sec));
            if (rem_s < 1) rem_s = 1;
            float pulse = 0.88f + 0.12f * sinf(t * 4.5f);
            uint32_t p_cps[64];
            int pp = 0;
            static const uint32_t pr_a[] = { 0x6309, 0x56DE, 0x8F66, '/', 0x7A7A, 0x683C, '/', 'E','S','C',' ', 0x8FD4, 0x56DE, 0x5927, 0x5385, ' ', '(', 0 };
            static const uint32_t pr_b[] = { 0x79D2, 0x540E, 0x81EA, 0x52A8, 0x9000, 0x51FA, ')', 0 };
            pp = net_append_cps(p_cps, pp, 64, pr_a);
            char snum[8]; snprintf(snum, sizeof(snum), "%d", rem_s);
            pp = net_append_ascii(p_cps, pp, 64, snum);
            net_append_cps(p_cps, pp, 64, pr_b);
            net_hud_draw_centered_cps_grad(p_cps, 28, 640.0f, 540.0f, 0.96f, 0.96f,
                                           1.00f, 0.99f, 0.82f, 1.00f, 0.82f, 0.26f, ta * pulse, true);
            net_hud_draw_centered_ascii_grad("PRESS ENTER / SPACE / ESC TO CONTINUE", 22, 640.0f, 574.0f,
                                             0.80f, 0.80f, 0.84f, 0.92f, 1.00f, 0.62f, 0.78f, 0.94f, ta * 0.90f, false);
        }
        return;
    }

    /* ---- 3b. Post-Match Abnormal Exit Notice Hold (2.5s Banner for Desync / Disconnect / Timeout) ---- */
    if (g_net_notice_active) {
        float t = g_net_notice_sec;
        float fade_in = (t < 0.20f) ? (t / 0.20f) : 1.0f;
        float ease_in = 1.0f - (1.0f - fade_in) * (1.0f - fade_in) * (1.0f - fade_in);
        bool is_desync = (g_net_notice_kind == 1);

        hud_rect_solid(0.0f, 0.0f, 1280.0f, 768.0f, 0.02f, 0.01f, 0.05f, 0.66f * ease_in);

        float cy = 384.0f;
        float bh = 310.0f * (0.25f + 0.75f * ease_in);
        float by = cy - bh * 0.5f;
        if (is_desync) {
            hud_rect_anime_band(0.0f, by, 1280.0f, bh,
                                0.30f, 0.06f, 0.14f, 0.94f * ease_in,
                                0.08f, 0.03f, 0.09f, 0.96f * ease_in);
            hud_rect_trim_line(0.0f, by - 3.0f, 1280.0f, 6.0f, 1.00f, 0.56f, 0.62f, ease_in, 0.92f, 0.16f, 0.28f);
            hud_rect_trim_line(0.0f, by + bh - 3.0f, 1280.0f, 6.0f, 1.00f, 0.56f, 0.62f, ease_in, 0.92f, 0.16f, 0.28f);
        } else {
            hud_rect_anime_band(0.0f, by, 1280.0f, bh,
                                0.26f, 0.14f, 0.05f, 0.94f * ease_in,
                                0.08f, 0.05f, 0.04f, 0.96f * ease_in);
            hud_rect_trim_line(0.0f, by - 3.0f, 1280.0f, 6.0f, 1.00f, 0.88f, 0.48f, ease_in, 0.96f, 0.54f, 0.08f);
            hud_rect_trim_line(0.0f, by + bh - 3.0f, 1280.0f, 6.0f, 1.00f, 0.88f, 0.48f, ease_in, 0.96f, 0.54f, 0.08f);
        }

        if (ease_in > 0.45f) {
            bool is_en = (strcmp(g_net.cfg.lang, "en") == 0 || strcmp(g_ai.lang, "en") == 0);
            float ta = (ease_in - 0.45f) / 0.55f;
            uint32_t cps_buf[160];
            char utf_buf[256];

            /* Top Mode Ribbon */
            if (is_en) {
                snprintf(utf_buf, sizeof(utf_buf), "%s · MATCH ABORTED",
                         is_rk ? "RANKED MATCH" : "ONLINE ROOM");
            } else {
                snprintf(utf_buf, sizeof(utf_buf), "%s · 对局中止提示",
                         is_rk ? "天梯排位赛" : "好友联机");
            }
            osd_utf8_to_cps(utf_buf, cps_buf, 160);
            net_hud_draw_centered_cps_grad(cps_buf, 28, 640.0f, 274.0f, 0.90f, 0.90f,
                                           0.84f, 0.96f, 1.00f, 0.42f, 0.82f, 0.98f, ta, false);

            /* Main Reason Headline */
            const char *headline;
            if (is_en) {
                headline = (g_net_notice_kind == 1)
                    ? "SYNC LOST · WRAM MISMATCH"
                    : ((g_net_notice_kind == 2) ? "OPPONENT DISCONNECTED"
                    : ((g_net_notice_kind == 4) ? "OPPONENT LEFT MATCH"
                                                : "HANDSHAKE TIMEOUT"));
            } else {
                headline = (g_net_notice_kind == 1)
                    ? "同步校验异常 · SYNC LOST"
                    : ((g_net_notice_kind == 2) ? "对手连接超时 · DISCONNECTED"
                    : ((g_net_notice_kind == 4) ? "对手已退出对局 · OPPONENT LEFT"
                                                : "联机握手超时 · TIMEOUT"));
            }
            osd_utf8_to_cps(headline, cps_buf, 160);
            if (is_desync) {
                net_hud_draw_centered_cps_grad(cps_buf, 44, 640.0f, 344.0f, 1.04f, 1.04f,
                                               1.00f, 0.94f, 0.96f, 1.00f, 0.34f, 0.44f, ta, true);
            } else {
                net_hud_draw_centered_cps_grad(cps_buf, 44, 640.0f, 344.0f, 1.04f, 1.04f,
                                               1.00f, 0.98f, 0.84f, 1.00f, 0.66f, 0.14f, ta, true);
            }

            /* Clear Bilingual Explanation */
            if (g_net_notice_kind == 1) {
                int df = (g_net.desync_frame >= 0) ? g_net.desync_frame : (g_net.confirmed_frame + 1);
                if (is_en) {
                    snprintf(utf_buf, sizeof(utf_buf),
                             is_rk ? "WRAM checksum diverged at frame %d. Match aborted safely (no ELO lost)."
                                   : "WRAM checksum diverged at frame %d. Match aborted safely.",
                             df);
                } else {
                    snprintf(utf_buf, sizeof(utf_buf),
                             is_rk ? "第 %d 帧 WRAM 校验偏移，本局已安全中止（天梯不扣分）"
                                   : "第 %d 帧 WRAM 校验偏移，本局已安全中止",
                             df);
                }
            } else if (g_net_notice_kind == 2) {
                int to_s = g_net.cfg.disconnect_timeout_ms / 1000;
                if (to_s < 1) to_s = 15;
                if (is_en) {
                    snprintf(utf_buf, sizeof(utf_buf), "No packets received from opponent for %ds. Match ended.", to_s);
                } else {
                    snprintf(utf_buf, sizeof(utf_buf), "超过 %d 秒未收到对手数据包，对局已自动结束", to_s);
                }
            } else if (g_net_notice_kind == 4) {
                if (is_en) {
                    snprintf(utf_buf, sizeof(utf_buf),
                             is_rk ? "Opponent exited the match early. Settling Ranked forfeit..."
                                   : "Opponent left the match. Returning to lobby...");
                } else {
                    snprintf(utf_buf, sizeof(utf_buf),
                             is_rk ? "对手已主动退出对局，正在向天梯结算判胜..."
                                   : "对手已退出对局，即将返回大厅");
                }
            } else {
                if (is_en) {
                    snprintf(utf_buf, sizeof(utf_buf),
                             is_rk ? "Opponent failed to complete initial sync within 30s (no ELO lost)."
                                   : "Opponent failed to complete initial sync within 30s. Match cancelled.");
                } else {
                    snprintf(utf_buf, sizeof(utf_buf),
                             is_rk ? "对手未能在 30 秒内完成初始帧同步，已取消本局（天梯不扣分）"
                                   : "对手未能在 30 秒内完成初始帧同步，已取消本局");
                }
            }
            osd_utf8_to_cps(utf_buf, cps_buf, 160);
            net_hud_draw_centered_cps_grad(cps_buf, 28, 640.0f, 404.0f, 0.92f, 0.92f,
                                           0.98f, 0.98f, 1.00f, 0.82f, 0.88f, 0.96f, ta, false);

            /* Technical Network Metrics Line */
            double avg_rtt = (g_net.rtt_samples > 0) ? (g_net.rtt_sum_ms / (double)g_net.rtt_samples) : g_net.rtt_ms;
            if (g_net_notice_kind == 1) {
                snprintf(utf_buf, sizeof(utf_buf), "FRAME %d   RTT %.0fMS   RB:%d   STATUS: DESYNC",
                         (g_net.desync_frame >= 0) ? g_net.desync_frame : (g_net.confirmed_frame + 1),
                         avg_rtt, g_net.rollback_count);
            } else if (g_net_notice_kind == 2) {
                snprintf(utf_buf, sizeof(utf_buf), "CONFIRMED %dF   RTT %.0fMS   RB:%d   STATUS: DISCONNECT",
                         g_net.confirmed_frame + 1, avg_rtt, g_net.rollback_count);
            } else if (g_net_notice_kind == 4) {
                snprintf(utf_buf, sizeof(utf_buf), "CONFIRMED %dF   RTT %.0fMS   RB:%d   STATUS: OPPONENT LEFT",
                         g_net.confirmed_frame + 1, avg_rtt, g_net.rollback_count);
            } else {
                snprintf(utf_buf, sizeof(utf_buf), "CLOUD RELAY HANDSHAKE TIMEOUT   STATUS: CANCELLED");
            }
            net_hud_draw_centered_ascii_grad(utf_buf, 22, 640.0f, 448.0f, 0.84f, 0.84f,
                                             0.76f, 0.90f, 1.00f, 0.50f, 0.72f, 0.92f, ta * 0.92f, false);

            /* Countdown Prompt */
            float rem_f = fmaxf(0.0f, g_net_notice_total - g_net_notice_sec);
            if (is_en) {
                snprintf(utf_buf, sizeof(utf_buf), "Press ENTER / SPACE / ESC to return to lobby (auto-exit in %.1fs)", rem_f);
            } else {
                snprintf(utf_buf, sizeof(utf_buf), "按回车 / 空格 / ESC 立即返回大厅（%.1f 秒后自动退出）", rem_f);
            }
            osd_utf8_to_cps(utf_buf, cps_buf, 160);
            net_hud_draw_centered_cps_grad(cps_buf, 22, 640.0f, 500.0f, 0.88f, 0.88f,
                                           1.00f, 0.96f, 0.76f, 0.98f, 0.78f, 0.28f, ta, false);
        }
        return;
    }

    /* ---- 4. Center 1994 Anime Battle Banners: K.O.! / ROUND N / FINAL ROUND / FIGHT! ---- */
    if (g_net.ko_pending) {
        int wt = g_net.ko_winner_team;
        int next_w1 = w1 + (wt == 1 ? 1 : 0);
        int next_w2 = w2 + (wt == 4 ? 1 : 0);
        bool match_decided = (wt >= 1 && wt <= 4 && (g_net.rounds_won[wt] + 1) >= rtw);
        int ko_age = (g_net.confirmed_frame >= g_net.ko_confirmed_frame)
                         ? (int)(g_net.confirmed_frame - g_net.ko_confirmed_frame) : 12;
        float t = (ko_age < 10) ? ((float)ko_age / 10.0f) : 1.0f;
        float ease = 1.0f - (1.0f - t) * (1.0f - t) * (1.0f - t);
        float punch = 1.0f + 0.24f * (1.0f - ease);

        float cy = 368.0f;
        float bh = 152.0f * (0.22f + 0.78f * ease);
        float by = cy - bh * 0.5f;
        hud_rect_anime_band(0.0f, by, 1280.0f, bh,
                            0.36f, 0.05f, 0.14f, 0.90f,
                            0.10f, 0.03f, 0.09f, 0.92f);
        hud_rect_trim_line(0.0f, by - 2.0f, 1280.0f, 6.0f, 1.00f, 0.94f, 0.52f, 1.0f, 0.98f, 0.36f, 0.08f);
        hud_rect_trim_line(0.0f, by + bh - 4.0f, 1280.0f, 6.0f, 1.00f, 0.94f, 0.52f, 1.0f, 0.98f, 0.36f, 0.08f);

        if (match_decided) {
            static const uint32_t ko_set[] = { 'K','.','O','.','!',' ', 0x00B7, ' ', 0x6C7A, 0x7740, 0 }; /* K.O.! · 決着 */
            net_hud_draw_centered_cps_grad(ko_set, 64, 640.0f, cy + 12.0f, 1.06f * punch, 1.06f * punch,
                                           1.00f, 1.00f, 0.82f, 1.00f, 0.54f, 0.06f, 1.0f, true);
            uint32_t sub_cps[64];
            int sp = 0;
            static const uint32_t zh_set[] = { 0x52DD, 0x8CA0, 0x6C7A, 0x7740, ' ', 0x00B7, ' ', 0 }; /* 勝負決着 · */
            sp = net_append_cps(sub_cps, sp, 64, zh_set);
            char sb[36];
            snprintf(sb, sizeof(sb), "MATCH SET (%d - %d)", next_w1, next_w2);
            net_append_ascii(sub_cps, sp, 64, sb);
            net_hud_draw_centered_cps_grad(sub_cps, 28, 640.0f, cy + 56.0f, 0.96f, 0.96f,
                                           1.00f, 0.96f, 0.78f, 0.98f, 0.78f, 0.24f, 1.0f, false);
        } else {
            net_hud_draw_centered_ascii_grad("K.O.!", 64, 640.0f, cy + 12.0f, 1.18f * punch, 1.18f * punch,
                                             1.00f, 1.00f, 0.80f, 1.00f, 0.44f, 0.08f, 1.0f, true);
            uint32_t sub_cps[64];
            int sp = 0;
            sp = net_append_ascii(sub_cps, sp, 64, (wt == 1) ? "1P " : "2P ");
            static const uint32_t zh_take[] = { 0x62FF, 0x4E0B, 0x7B2C, ' ', 0 }; /* 拿下第 */
            sp = net_append_cps(sub_cps, sp, 64, zh_take);
            char sb[40];
            snprintf(sb, sizeof(sb), "%d ", g_net.current_round);
            sp = net_append_ascii(sub_cps, sp, 64, sb);
            static const uint32_t zh_ju[] = { 0x5C40, ' ', '(', 0 }; /* 局 ( */
            sp = net_append_cps(sub_cps, sp, 64, zh_ju);
            snprintf(sb, sizeof(sb), "%d - %d)", next_w1, next_w2);
            net_append_ascii(sub_cps, sp, 64, sb);
            net_hud_draw_centered_cps_grad(sub_cps, 28, 640.0f, cy + 56.0f, 0.96f, 0.96f,
                                           0.94f, 0.98f, 1.00f, 0.56f, 0.88f, 1.00f, 1.0f, false);
        }
    } else if (g_net.banner_round_frames > 0) {
        int bf = g_net.banner_round_frames;
        bool show_fight = (bf <= 35);
        float cy = 366.0f;

        if (show_fight) {
            int age = 35 - bf;
            float t_in  = (age < 7) ? ((float)age / 7.0f) : 1.0f;
            float ease  = 1.0f - (1.0f - t_in) * (1.0f - t_in) * (1.0f - t_in);
            float alpha = (bf < 8) ? ((float)bf / 8.0f) : 1.0f;
            float punch = 1.0f + 0.34f * (1.0f - ease);
            float bh    = 132.0f * (0.30f + 0.70f * ease);
            float by    = cy - bh * 0.5f;

            hud_rect_anime_band(0.0f, by, 1280.0f, bh,
                                0.05f, 0.22f, 0.48f, 0.88f * alpha,
                                0.02f, 0.08f, 0.22f, 0.92f * alpha);
            hud_rect_trim_line(0.0f, by - 2.0f, 1280.0f, 6.0f, 0.86f, 1.00f, 1.00f, alpha, 0.08f, 0.78f, 1.00f);
            hud_rect_trim_line(0.0f, by + bh - 4.0f, 1280.0f, 6.0f, 0.86f, 1.00f, 1.00f, alpha, 0.08f, 0.78f, 1.00f);

            net_hud_draw_centered_ascii_grad("FIGHT!", 64, 640.0f, cy + 16.0f, 1.18f * punch, 1.18f * punch,
                                             1.00f, 1.00f, 1.00f, 0.16f, 0.88f, 1.00f, alpha, true);
            static const uint32_t f_sub[] = { 0x6226, 0x95D8, 0x958B, 0x59CB, 0 }; /* 戦闘開始 */
            net_hud_draw_centered_cps_grad(f_sub, 28, 640.0f, cy + 52.0f, 0.92f, 0.92f,
                                           1.00f, 0.98f, 0.74f, 0.96f, 0.76f, 0.18f, alpha, false);
        } else {
            int rem = bf - 35; /* 65..1 */
            int age = 65 - rem;
            if (age < 0) age = 0;
            float t_in  = (age < 10) ? ((float)age / 10.0f) : 1.0f;
            float ease  = 1.0f - (1.0f - t_in) * (1.0f - t_in) * (1.0f - t_in);
            float alpha = (rem < 7) ? ((float)rem / 7.0f) : 1.0f;
            float punch = 1.0f + 0.22f * (1.0f - ease);
            float bh    = 148.0f * (0.20f + 0.80f * ease);
            float by    = cy - bh * 0.5f;
            bool is_final = (rtw > 1 && w1 == rtw - 1 && w2 == rtw - 1);

            if (is_final) {
                hud_rect_anime_band(0.0f, by, 1280.0f, bh,
                                    0.34f, 0.06f, 0.18f, 0.88f * alpha,
                                    0.10f, 0.03f, 0.10f, 0.92f * alpha);
                hud_rect_trim_line(0.0f, by - 2.0f, 1280.0f, 6.0f, 1.00f, 0.94f, 0.56f, alpha, 0.98f, 0.34f, 0.08f);
                hud_rect_trim_line(0.0f, by + bh - 4.0f, 1280.0f, 6.0f, 1.00f, 0.94f, 0.56f, alpha, 0.98f, 0.34f, 0.08f);
                net_hud_draw_centered_ascii_grad("FINAL ROUND", 64, 640.0f, cy + 12.0f, 1.06f * punch, 1.06f * punch,
                                                 1.00f, 0.98f, 0.72f, 1.00f, 0.34f, 0.08f, alpha, true);
                static const uint32_t fin_sub[] = { 0x6700, 0x7D42, 0x6C7A, 0x6226, ' ', 0x00B7, ' ', 0x51B3, 0x80DC, 0x5C40, 0 }; /* 最終決戦 · 决胜局 */
                net_hud_draw_centered_cps_grad(fin_sub, 28, 640.0f, cy + 54.0f, 0.96f, 0.96f,
                                               1.00f, 0.96f, 0.78f, 1.00f, 0.70f, 0.20f, alpha, false);
            } else {
                hud_rect_anime_band(0.0f, by, 1280.0f, bh,
                                    0.16f, 0.07f, 0.38f, 0.88f * alpha,
                                    0.05f, 0.03f, 0.14f, 0.92f * alpha);
                hud_rect_trim_line(0.0f, by - 2.0f, 1280.0f, 6.0f, 1.00f, 0.97f, 0.62f, alpha, 0.94f, 0.62f, 0.04f);
                hud_rect_trim_line(0.0f, by + bh - 4.0f, 1280.0f, 6.0f, 1.00f, 0.97f, 0.62f, alpha, 0.94f, 0.62f, 0.04f);
                char rtxt[32];
                snprintf(rtxt, sizeof(rtxt), "ROUND %d", g_net.current_round);
                net_hud_draw_centered_ascii_grad(rtxt, 64, 640.0f, cy + 12.0f, 1.12f * punch, 1.12f * punch,
                                                 1.00f, 1.00f, 0.84f, 1.00f, 0.68f, 0.05f, alpha, true);

                uint32_t sub_cps[64];
                int sp = 0;
                static const uint32_t zh_di[] = { 0x7B2C, ' ', 0 }; /* 第 */
                sp = net_append_cps(sub_cps, sp, 64, zh_di);
                char nb[16];
                snprintf(nb, sizeof(nb), "%d ", g_net.current_round);
                sp = net_append_ascii(sub_cps, sp, 64, nb);
                static const uint32_t zh_j[] = { 0x5C40, ' ', 0x00B7, ' ', 0 }; /* 局 · */
                sp = net_append_cps(sub_cps, sp, 64, zh_j);
                if (is_rk) {
                    static const uint32_t zh_r[] = { 0x5929, 0x68AF, 0x6392, 0x4F4D, ' ', 0 }; /* 天梯排位 */
                    sp = net_append_cps(sub_cps, sp, 64, zh_r);
                } else if (is_lan) {
                    static const uint32_t zh_l[] = { 0x5C40, 0x57DF, 0x7F51, 0x76F4, 0x8FDE, ' ', 0 }; /* 局域网直连 */
                    sp = net_append_cps(sub_cps, sp, 64, zh_l);
                } else {
                    static const uint32_t zh_f[] = { 0x597D, 0x53CB, 0x623F, 0x95F4, ' ', 0 }; /* 好友房间 */
                    sp = net_append_cps(sub_cps, sp, 64, zh_f);
                }
                snprintf(nb, sizeof(nb), "FT%d", rtw);
                net_append_ascii(sub_cps, sp, 64, nb);
                net_hud_draw_centered_cps_grad(sub_cps, 28, 640.0f, cy + 54.0f, 0.94f, 0.94f,
                                               0.86f, 0.98f, 1.00f, 0.36f, 0.84f, 0.98f, alpha, false);
                hud_draw_spirit_orb(640.0f - 194.0f, cy + 44.0f, 7.5f, true, true,  alpha * 0.92f);
                hud_draw_spirit_orb(640.0f + 194.0f, cy + 44.0f, 7.5f, true, false, alpha * 0.92f);
            }
        }
    }

    /* ---- 5. Bottom-Center Double-Tap ESC Exit Confirmation Pill ---- */
    if (g_net_esc_confirm_until_us > 0) {
        uint64_t now_esc = net_now_us();
        if (now_esc < g_net_esc_confirm_until_us) {
            bool is_en = (strcmp(g_net.cfg.lang, "en") == 0 || strcmp(g_ai.lang, "en") == 0);
            float rem_s = (float)(g_net_esc_confirm_until_us - now_esc) / 1000000.0f;
            float alpha = (rem_s < 0.35f) ? (rem_s / 0.35f) : 1.0f;
            const char *msg = is_en
                ? (is_rk ? "Press ESC again to quit match (Ranked forfeit)" : "Press ESC again to quit match")
                : (is_rk ? "再按一次 ESC 确认退出对局（排位中途退局将判负）" : "再按一次 ESC 确认退出对局");
            uint32_t ecps[128];
            osd_utf8_to_cps(msg, ecps, 128);
            float tw = hud_measure_text_cps(ecps, 22) * 0.96f;
            float pw = fmaxf(380.0f, tw + 56.0f);
            float ph = 42.0f;
            float px = 640.0f - pw * 0.5f;
            float py = 682.0f;
            hud_rect_solid(px - 2.0f, py - 2.0f, pw + 4.0f, ph + 4.0f, 0.03f, 0.02f, 0.05f, 0.92f * alpha);
            hud_rect_solid(px, py, pw, ph, 0.14f, 0.05f, 0.08f, 0.88f * alpha);
            hud_rect_solid(px, py, pw, 3.0f, 1.00f, 0.62f, 0.20f, 0.96f * alpha);
            net_hud_draw_centered_cps_grad(ecps, 22, 640.0f, py + 29.0f, 0.96f, 0.96f,
                                           1.00f, 0.97f, 0.82f, 1.00f, 0.72f, 0.24f, alpha, true);
        } else {
            g_net_esc_confirm_until_us = 0;
        }
    }
}

static void render_netplay_connecting_screen(SDL_Window *win, int init_w, int init_h, int dots) {
    glBindFramebuffer(GL_FRAMEBUFFER, g_fbo_scene);
    glViewport(0, 0, VIRT_W, VIRT_H);
    glClearColor(0.03f, 0.02f, 0.08f, 1.0f);
    glClear(GL_COLOR_BUFFER_BIT);
    float one[3] = { 1.0f, 1.0f, 1.0f };
    hud_begin(one);
    hud_rect_anime_band(0.0f, 250.0f, 1280.0f, 260.0f,
                        0.15f, 0.07f, 0.36f, 0.94f,
                        0.05f, 0.03f, 0.14f, 0.96f);
    hud_rect_trim_line(0.0f, 248.0f, 1280.0f, 6.0f, 0.82f, 1.00f, 1.00f, 1.0f, 0.10f, 0.74f, 1.00f);
    hud_rect_trim_line(0.0f, 506.0f, 1280.0f, 6.0f, 1.00f, 0.96f, 0.62f, 1.0f, 0.94f, 0.62f, 0.06f);

    char hdr[64];
    snprintf(hdr, sizeof(hdr), "CONNECTING%s", (dots == 0) ? "" : (dots == 1 ? "." : (dots == 2 ? ".." : "...")));
    net_hud_draw_centered_ascii_grad(hdr, 64, 640.0f, 344.0f, 0.86f, 0.86f,
                                     0.92f, 1.00f, 1.00f, 0.20f, 0.86f, 1.00f, 1.0f, true);
    uint32_t sub_cps[64];
    int sp = 0;
    static const uint32_t zh_sync[] = { 0x6B63, 0x5728, 0x540C, 0x6B65, ' ', 0x5BF9, 0x624B, ' ', 'W','R','A','M',' ', 0x00B7, ' ', 0 }; /* 正在同步 对手 WRAM · */
    sp = net_append_cps(sub_cps, sp, 64, zh_sync);
    net_append_ascii(sub_cps, sp, 64, (g_net.cfg.transport == NET_TRANSPORT_RELAY) ? "CLOUD RELAY" : "LAN DIRECT P2P");
    net_hud_draw_centered_cps_grad(sub_cps, 28, 640.0f, 412.0f, 0.92f, 0.92f,
                                   1.00f, 0.96f, 0.78f, 0.98f, 0.78f, 0.24f, 1.0f, false);
    net_hud_draw_centered_ascii_grad("PRESS ESC TO CANCEL", 22, 640.0f, 466.0f, 0.86f, 0.86f,
                                     0.72f, 0.80f, 0.94f, 0.56f, 0.64f, 0.80f, 0.90f, false);
    int ww = init_w, wh = init_h;
    get_gl_drawable_size(win, &ww, &wh);
    present_fbo_to_window(ww, wh);
    g_sdl.GL_SwapWindow(win);
}

/* Present scene FBO cleanly aspect-locked (5:3 in battle, 4:3 in menus) to window backbuffer */
static void present_fbo_to_window(int win_w, int win_h) {
    glBindFramebuffer(GL_FRAMEBUFFER, 0);
    glViewport(0, 0, win_w, win_h);
    glClearColor(0.0f, 0.0f, 0.0f, 1.0f);
    glClear(GL_COLOR_BUFFER_BIT);

    float target_aspect = g_in_battle_now ? ((float)VIRT_W / (float)VIRT_H) : (4.0f / 3.0f);
    float win_aspect = (win_h > 0) ? ((float)win_w / (float)win_h) : target_aspect;
    int vx = 0, vy = 0, vw = win_w, vh = win_h;
    if (win_aspect > target_aspect) {
        vw = (int)roundf((float)win_h * target_aspect);
        vx = (win_w - vw) / 2;
    } else {
        vh = (int)roundf((float)win_w / target_aspect);
        vy = (win_h - vh) / 2;
    }
    glViewport(vx, vy, vw, vh);
    glUseProgram(g_prog_blit);
    glActiveTexture(GL_TEXTURE0);
    glBindTexture(GL_TEXTURE_2D, g_tex_scene);
    glUniform1i(glGetUniformLocation(g_prog_blit, "uTex"), 0);
    glUniform1f(glGetUniformLocation(g_prog_blit, "uScale"), 1.0f);
    glDrawArrays(GL_TRIANGLES, 0, 3);
}

/* Save current 1280x768 GPU-rendered FBO directly to PNG (flipped top-down) */
static bool save_scene_png(const char *path_ascii) {
    uint8_t *raw = (uint8_t *)malloc((size_t)(VIRT_W * VIRT_H * 3));
    uint8_t *flp = (uint8_t *)malloc((size_t)(VIRT_W * VIRT_H * 3));
    if (!raw || !flp) { free(raw); free(flp); return false; }
    glBindFramebuffer(GL_FRAMEBUFFER, g_fbo_scene);
    glPixelStorei(GL_PACK_ALIGNMENT, 1);
    glReadPixels(0, 0, VIRT_W, VIRT_H, GL_RGB, GL_UNSIGNED_BYTE, raw);
    for (int y = 0; y < VIRT_H; ++y)
        memcpy(&flp[y * VIRT_W * 3], &raw[(VIRT_H - 1 - y) * VIRT_W * 3], (size_t)(VIRT_W * 3));
    int ok = stbi_write_png(path_ascii, VIRT_W, VIRT_H, 3, flp, VIRT_W * 3);
    free(raw);
    free(flp);
    return ok != 0;
}

/* ============================================================================
 * Input Handling (2 Isolated Keyboards + Up to 4 XInput-Aligned SDL2 GameControllers)
 * ==========================================================================*/
static void scan_controllers(void) {
    for (int i = 0; i < 4; ++i) {
        if (g_controllers[i]) { g_sdl.GameControllerClose(g_controllers[i]); g_controllers[i] = NULL; }
    }
    int n = g_sdl.NumJoysticks();
    SDL_GameController *unassigned[4] = { NULL, NULL, NULL, NULL };
    int ucnt = 0;
    for (int i = 0; i < n; ++i) {
        if (!g_sdl.IsGameController(i)) continue;
        SDL_GameController *gc = g_sdl.GameControllerOpen(i);
        if (!gc) continue;
        int pidx = g_sdl.GameControllerGetPlayerIndex ? g_sdl.GameControllerGetPlayerIndex(gc) : -1;
        if (pidx >= 0 && pidx < 4 && !g_controllers[pidx]) {
            g_controllers[pidx] = gc;
        } else if (ucnt < 4) {
            unassigned[ucnt++] = gc;
        } else {
            g_sdl.GameControllerClose(gc);
        }
    }
    for (int j = 0; j < ucnt; ++j) {
        bool placed = false;
        for (int s = 0; s < 4; ++s) {
            if (!g_controllers[s]) { g_controllers[s] = unassigned[j]; placed = true; break; }
        }
        if (!placed) g_sdl.GameControllerClose(unassigned[j]);
    }
    for (int s = 0; s < 4; ++s) {
        if (g_controllers[s]) {
            const char *nm = g_sdl.GameControllerName ? g_sdl.GameControllerName(g_controllers[s]) : "GameController";
            printf("[YYH-HD] Gamepad #%d connected: %s\n", s + 1, nm ? nm : "Unknown");
        }
    }
}

static bool is_our_window_focused(void) {
#ifdef _WIN32
    HWND fg = GetForegroundWindow();
    if (!fg) return false;
    DWORD pid = 0;
    GetWindowThreadProcessId(fg, &pid);
    return pid == GetCurrentProcessId();
#else
    return true;
#endif
}

static void disable_foreground_window_ime(void) {
#ifdef _WIN32
    HWND hwnd = GetForegroundWindow();
    if (!hwnd) return;
    HMODULE imm = LoadLibraryW(L"imm32.dll");
    if (!imm) return;
    typedef HANDLE (WINAPI *ImmAssocFn)(HWND, HANDLE);
    ImmAssocFn fn = (ImmAssocFn)GetProcAddress(imm, "ImmAssociateContext");
    if (fn) fn(hwnd, NULL);
    FreeLibrary(imm);
#endif
}

#ifdef _WIN32
static void disable_window_ime(HWND hwnd) {
    if (!hwnd) return;
    HMODULE imm = LoadLibraryW(L"imm32.dll");
    if (!imm) return;
    typedef HANDLE (WINAPI *ImmAssocFn)(HWND, HANDLE);
    ImmAssocFn fn = (ImmAssocFn)GetProcAddress(imm, "ImmAssociateContext");
    if (fn) fn(hwnd, NULL);
    FreeLibrary(imm);
}
#endif

static inline bool key_is_down(const uint8_t *k, bool focused, int sc, int vk) {
    if (sc > 0 && sc < 512 && k[sc] != 0) return true;
#ifdef _WIN32
    if (!focused || vk <= 0) return false;
    /* Guard GetAsyncKeyState fallback against Numpad-to-Nav VK aliasing (e.g. Numpad Enter -> VK_RETURN,
     * and Numpad 0..9/. with NumLock OFF -> VK_UP/DOWN/LEFT/RIGHT/INSERT/DELETE/HOME/END/PRIOR/NEXT). */
    if (sc == SDL_SCANCODE_RETURN && vk == VK_RETURN && k[88] != 0) return false;
    if (sc == SDL_SCANCODE_UP     && vk == VK_UP     && k[96] != 0) return false; /* KP_8 */
    if (sc == SDL_SCANCODE_DOWN   && vk == VK_DOWN   && k[90] != 0) return false; /* KP_2 */
    if (sc == SDL_SCANCODE_LEFT   && vk == VK_LEFT   && k[92] != 0) return false; /* KP_4 */
    if (sc == SDL_SCANCODE_RIGHT  && vk == VK_RIGHT  && k[94] != 0) return false; /* KP_6 */
    if (sc == 73                  && vk == VK_INSERT && k[98] != 0) return false; /* KP_0 */
    if (sc == 74                  && vk == VK_HOME   && k[95] != 0) return false; /* KP_7 */
    if (sc == 75                  && vk == VK_PRIOR  && k[97] != 0) return false; /* KP_9 */
    if (sc == 76                  && vk == VK_DELETE && k[99] != 0) return false; /* KP_DECIMAL */
    if (sc == 77                  && vk == VK_END    && k[89] != 0) return false; /* KP_1 */
    if (sc == 78                  && vk == VK_NEXT   && k[91] != 0) return false; /* KP_3 */
    return (GetAsyncKeyState(vk) & 0x8000) != 0;
#else
    (void)focused;
    (void)vk;
    return false;
#endif
}

/* Neutral SOCD cleaner (Up+Down -> neither, Left+Right -> neither).
 * Real Mega Drive hardware cannot assert opposing D-pad lines simultaneously;
 * Yu Yu Hakusho's 1994 68000 controller prober (0x2540/0x2C1E) treats simultaneous
 * Up+Down or Left+Right on Port 1 as a disconnected peripheral (0xFFF701=0x00),
 * causing its multitap compaction loop (0x2C9E) to shift Port 2 (AI/2P) into 1P. */
static inline uint16_t sanitize_md_socd(uint16_t m) {
    const uint16_t ud = (uint16_t)((1u << ACT_UP) | (1u << ACT_DOWN));
    const uint16_t lr = (uint16_t)((1u << ACT_LEFT) | (1u << ACT_RIGHT));
    if ((m & ud) == ud) m = (uint16_t)(m & ~ud);
    if ((m & lr) == lr) m = (uint16_t)(m & ~lr);
    return m;
}

#ifndef _WIN32
#define VK_UP       0
#define VK_DOWN     0
#define VK_LEFT     0
#define VK_RIGHT    0
#define VK_RETURN   0
#define VK_SPACE    0
#define VK_NUMPAD0  0
#define VK_NUMPAD1  0
#define VK_NUMPAD2  0
#define VK_NUMPAD3  0
#define VK_NUMPAD4  0
#define VK_NUMPAD5  0
#define VK_NUMPAD6  0
#define VK_RSHIFT   0
#endif

static uint16_t poll_kb_profile(const uint8_t *k, bool focused, int prof_idx, bool allow_arrow_alias) {
    uint16_t m = 0;
    if (prof_idx == 0) {
        if (g_ai.has_kb_profile[0]) {
            for (int a = 0; a < ACT_COUNT; ++a) {
                if (key_is_down(k, focused, g_ai.kb_scancode[0][a], g_ai.kb_vk[0][a]))
                    m |= (uint16_t)(1u << a);
            }
            if (allow_arrow_alias) {
                const int arr_sc[4]  = { SDL_SCANCODE_UP, SDL_SCANCODE_DOWN, SDL_SCANCODE_LEFT, SDL_SCANCODE_RIGHT };
                const int arr_vk[4]  = { VK_UP, VK_DOWN, VK_LEFT, VK_RIGHT };
                const int arr_act[4] = { ACT_UP, ACT_DOWN, ACT_LEFT, ACT_RIGHT };
                for (int d = 0; d < 4; ++d) {
                    bool claimed = false;
                    for (int a = 0; a < ACT_COUNT; ++a) {
                        if (a != arr_act[d] && (g_ai.kb_scancode[0][a] == arr_sc[d] || (arr_vk[d] != 0 && g_ai.kb_vk[0][a] == arr_vk[d]))) {
                            claimed = true; break;
                        }
                    }
                    if (!claimed && key_is_down(k, focused, arr_sc[d], arr_vk[d]))
                        m |= (uint16_t)(1u << arr_act[d]);
                }
            }
        } else {
            if (key_is_down(k, focused, SDL_SCANCODE_W, 'W') || (allow_arrow_alias && key_is_down(k, focused, SDL_SCANCODE_UP, VK_UP)))       m |= (1u << ACT_UP);
            if (key_is_down(k, focused, SDL_SCANCODE_S, 'S') || (allow_arrow_alias && key_is_down(k, focused, SDL_SCANCODE_DOWN, VK_DOWN)))   m |= (1u << ACT_DOWN);
            if (key_is_down(k, focused, SDL_SCANCODE_A, 'A') || (allow_arrow_alias && key_is_down(k, focused, SDL_SCANCODE_LEFT, VK_LEFT)))   m |= (1u << ACT_LEFT);
            if (key_is_down(k, focused, SDL_SCANCODE_D, 'D') || (allow_arrow_alias && key_is_down(k, focused, SDL_SCANCODE_RIGHT, VK_RIGHT))) m |= (1u << ACT_RIGHT);
            if (key_is_down(k, focused, SDL_SCANCODE_J, 'J') || key_is_down(k, focused, SDL_SCANCODE_Z, 'Z')) m |= (1u << ACT_A);
            if (key_is_down(k, focused, SDL_SCANCODE_K, 'K') || key_is_down(k, focused, SDL_SCANCODE_X, 'X')) m |= (1u << ACT_B);
            if (key_is_down(k, focused, SDL_SCANCODE_L, 'L') || key_is_down(k, focused, SDL_SCANCODE_C, 'C')) m |= (1u << ACT_C);
            if (key_is_down(k, focused, SDL_SCANCODE_U, 'U')) m |= (1u << ACT_X);
            if (key_is_down(k, focused, SDL_SCANCODE_I, 'I')) m |= (1u << ACT_Y);
            if (key_is_down(k, focused, SDL_SCANCODE_O, 'O')) m |= (1u << ACT_Z);
            if (key_is_down(k, focused, SDL_SCANCODE_RETURN, VK_RETURN) || key_is_down(k, focused, SDL_SCANCODE_SPACE, VK_SPACE)) m |= (1u << ACT_START);
            if (key_is_down(k, focused, SDL_SCANCODE_H, 'H')) m |= (1u << ACT_MODE);
        }
    } else {
        /* KB2 (Right-side keyboard: default Arrows + Numpad 1..6 + Numpad0/RShift) */
        if (g_ai.has_kb_profile[1]) {
            for (int a = 0; a < ACT_COUNT; ++a) {
                if (key_is_down(k, focused, g_ai.kb_scancode[1][a], g_ai.kb_vk[1][a]))
                    m |= (uint16_t)(1u << a);
            }
        } else {
            if (key_is_down(k, focused, SDL_SCANCODE_UP, VK_UP))        m |= (1u << ACT_UP);
            if (key_is_down(k, focused, SDL_SCANCODE_DOWN, VK_DOWN))    m |= (1u << ACT_DOWN);
            if (key_is_down(k, focused, SDL_SCANCODE_LEFT, VK_LEFT))    m |= (1u << ACT_LEFT);
            if (key_is_down(k, focused, SDL_SCANCODE_RIGHT, VK_RIGHT))  m |= (1u << ACT_RIGHT);
            if (key_is_down(k, focused, SDL_SCANCODE_KP_1, VK_NUMPAD1)) m |= (1u << ACT_A);
            if (key_is_down(k, focused, SDL_SCANCODE_KP_2, VK_NUMPAD2)) m |= (1u << ACT_B);
            if (key_is_down(k, focused, SDL_SCANCODE_KP_3, VK_NUMPAD3)) m |= (1u << ACT_C);
            if (key_is_down(k, focused, SDL_SCANCODE_KP_4, VK_NUMPAD4)) m |= (1u << ACT_X);
            if (key_is_down(k, focused, SDL_SCANCODE_KP_5, VK_NUMPAD5)) m |= (1u << ACT_Y);
            if (key_is_down(k, focused, SDL_SCANCODE_KP_6, VK_NUMPAD6)) m |= (1u << ACT_Z);
            if (key_is_down(k, focused, 98, VK_NUMPAD0) || key_is_down(k, focused, SDL_SCANCODE_RSHIFT, VK_RSHIFT)) m |= (1u << ACT_START);
            if (key_is_down(k, focused, 88, 0)) m |= (1u << ACT_MODE);
        }
    }
    return sanitize_md_socd(m);
}

static uint16_t poll_gamepad_idx(int pad_idx) {
    if (pad_idx < 0 || pad_idx >= 4) return 0;
    SDL_GameController *gc = g_controllers[pad_idx];
    if (!gc) return 0;
    uint16_t m = 0;
    if (g_ai.has_pad_override[pad_idx]) {
        for (int a = 0; a < ACT_COUNT; ++a) {
            if (eval_pad_tokens(&g_sdl, gc, g_ai.pad_override_tokens[pad_idx][a]))
                m |= (uint16_t)(1u << a);
        }
    } else if (g_ai.has_custom_pad) {
        for (int a = 0; a < ACT_COUNT; ++a) {
            if (eval_pad_tokens(&g_sdl, gc, g_ai.pad_tokens[a]))
                m |= (uint16_t)(1u << a);
        }
    } else {
        int16_t ax = g_sdl.GameControllerGetAxis(gc, SDL_CONTROLLER_AXIS_LEFTX);
        int16_t ay = g_sdl.GameControllerGetAxis(gc, SDL_CONTROLLER_AXIS_LEFTY);
        if (g_sdl.GameControllerGetButton(gc, SDL_CONTROLLER_BUTTON_DPAD_UP)    || ay < -10000) m |= (1u << ACT_UP);
        if (g_sdl.GameControllerGetButton(gc, SDL_CONTROLLER_BUTTON_DPAD_DOWN)  || ay >  10000) m |= (1u << ACT_DOWN);
        if (g_sdl.GameControllerGetButton(gc, SDL_CONTROLLER_BUTTON_DPAD_LEFT)  || ax < -10000) m |= (1u << ACT_LEFT);
        if (g_sdl.GameControllerGetButton(gc, SDL_CONTROLLER_BUTTON_DPAD_RIGHT) || ax >  10000) m |= (1u << ACT_RIGHT);
        if (g_sdl.GameControllerGetButton(gc, SDL_CONTROLLER_BUTTON_X))             m |= (1u << ACT_A);
        if (g_sdl.GameControllerGetButton(gc, SDL_CONTROLLER_BUTTON_A))             m |= (1u << ACT_B);
        if (g_sdl.GameControllerGetButton(gc, SDL_CONTROLLER_BUTTON_Y))             m |= (1u << ACT_C);
        if (g_sdl.GameControllerGetButton(gc, SDL_CONTROLLER_BUTTON_B))             m |= (1u << ACT_X);
        if (g_sdl.GameControllerGetButton(gc, SDL_CONTROLLER_BUTTON_LEFTSHOULDER))  m |= (1u << ACT_Y);
        if (g_sdl.GameControllerGetButton(gc, SDL_CONTROLLER_BUTTON_RIGHTSHOULDER)) m |= (1u << ACT_Z);
        if (g_sdl.GameControllerGetButton(gc, SDL_CONTROLLER_BUTTON_START))         m |= (1u << ACT_START);
        if (g_sdl.GameControllerGetButton(gc, SDL_CONTROLLER_BUTTON_BACK))          m |= (1u << ACT_MODE);
    }
    return sanitize_md_socd(m);
}

static void compute_pad_masks_from_state(const uint8_t *k, bool focused, const uint16_t pad_m[4],
                                         bool in_battle, uint16_t out[4]) {
    out[0] = out[1] = out[2] = out[3] = 0;

    if (g_ai.enabled && g_ai.flexible_roster && g_ai.match_from_builder) {
        /* Check device ownership across human seats so we NEVER leak Arrow keys or Pad #1 across players! */
        bool any_kb2 = false;
        bool port0_has_human = false;
        bool kb1_used_other = false;
        bool pad0_used_other = false;
        bool pad_claimed[4] = { false, false, false, false };
        for (int s = 0; s < 4; ++s) {
            if (g_ai.slot_brain[s] != BRAIN_HUMAN) continue;
            int pp = g_ai.slot_pad_port[s];
            int dev = g_ai.slot_dev[s];
            if (dev == DEV_KB2) any_kb2 = true;
            if (dev >= DEV_PAD0 && dev <= DEV_PAD3) pad_claimed[dev - DEV_PAD0] = true;
            if (dev == DEV_KB1_PAD0) pad_claimed[0] = true;
            if (pp == 0 && !g_ai.ai_port[0]) {
                port0_has_human = true;
            } else if (pp > 0 && pp < 4 && !g_ai.ai_port[pp]) {
                if (dev == DEV_KB1 || dev == DEV_KB1_PAD0) kb1_used_other = true;
                if (dev == DEV_PAD0 || dev == DEV_KB1_PAD0) pad0_used_other = true;
            }
        }
        uint16_t kb1_m = poll_kb_profile(k, focused, 0, !any_kb2);
        uint16_t kb2_m = any_kb2 ? poll_kb_profile(k, focused, 1, false) : 0;

        for (int s = 0; s < 4; ++s) {
            int pp = g_ai.slot_pad_port[s];
            if (pp < 0 || pp >= 4) continue;
            if (g_ai.ai_port[pp]) continue; /* AI drives this port */
            int dev = g_ai.slot_dev[s];
            uint16_t dm = 0;
            if (dev == DEV_KB1)           dm = kb1_m;
            else if (dev == DEV_KB2)      dm = kb2_m;
            else if (dev == DEV_KB1_PAD0) {
                dm = (uint16_t)(kb1_m | pad_m[0]);
                /* Solo plug-and-play fallback: if XInput slot 0 is empty (e.g. virtual pad / receiver),
                 * automatically pick up any unclaimed connected gamepad on slots 1..3! */
                if (!g_controllers[0]) {
                    for (int pi = 1; pi < 4; ++pi) {
                        if (g_controllers[pi] && !pad_claimed[pi]) dm |= pad_m[pi];
                    }
                }
            }
            else if (dev == DEV_PAD0)     dm = pad_m[0];
            else if (dev == DEV_PAD1)     dm = pad_m[1];
            else if (dev == DEV_PAD2)     dm = pad_m[2];
            else if (dev == DEV_PAD3)     dm = pad_m[3];
            out[pp] |= dm;
        }

        /* Outside battle (Post-Match / Title / Mode / Character Select menus):
         * NEVER inject hardcoded WASD/JKL/ZXC/Arrows/Space over the player's configured layout!
         * Every human seat keeps its EXACT configured KB1/KB2/Gamepad mapping identically to battle.
         * When Port 0 has no human owner (e.g. AI vs AI, 1v3 watch, 3P vs AI Boss), route the user's
         * OWN configured KB1 (and unowned Pad #1) to Port 0 so Port-0-only menus remain controllable. */
        if (!in_battle) {
            if (!port0_has_human) {
                out[0] |= kb1_m;
                if (!pad0_used_other) out[0] |= pad_m[0];
            } else if (!kb1_used_other) {
                out[0] |= kb1_m;
            }
        }
    } else if (g_ai.enabled && !g_ai.match_from_builder) {
        /* Vanilla-menu lobby & vanilla-menu battles:
         * All 4 MD Teamplayer ports are directly controllable by local players (KB1/KB2 + Pads #1-#4)
         * on ENTRY / Character Select AND in-battle, while respecting 1-KB + 1-Gamepad split if configured! */
        bool any_kb2 = false;
        bool pad0_split = false;
        for (int s = 0; s < 4; ++s) {
            if (g_ai.slot_brain[s] != BRAIN_HUMAN) continue;
            if (g_ai.slot_dev[s] == DEV_KB2) any_kb2 = true;
            if (g_ai.slot_dev[s] == DEV_PAD0 && g_ai.slot_pad_port[s] > 0) pad0_split = true;
        }
        uint16_t kb1_m = poll_kb_profile(k, focused, 0, !any_kb2);
        uint16_t kb2_m = any_kb2 ? poll_kb_profile(k, focused, 1, false) : 0;
        if (pad0_split) {
            out[0] = kb1_m;
            out[1] = (uint16_t)(kb2_m | pad_m[0]);
            out[2] = pad_m[1];
            out[3] = pad_m[2];
        } else {
            out[0] = (uint16_t)(kb1_m | pad_m[0]);
            out[1] = (uint16_t)(kb2_m | pad_m[1]);
            out[2] = pad_m[2];
            out[3] = pad_m[3];
        }
        if (in_battle) {
            for (int p = 0; p < 4; ++p)
                if (g_ai.live_ai_port[p]) out[p] = 0;
        }
    } else {
        /* Legacy / Standalone path (consistent in battle AND on all post-match / title menus!) */
        out[0] = (uint16_t)(poll_kb_profile(k, focused, 0, true) | pad_m[0]);
        out[1] = (uint16_t)(poll_kb_profile(k, focused, 1, false) | pad_m[1]);
        out[2] = pad_m[2];
        out[3] = pad_m[3];
        if (in_battle && g_ai.enabled) {
            for (int p = 0; p < 4; ++p)
                if (g_ai.live_ai_port[p]) out[p] = 0;
        }
    }
    /* Final per-port SOCD guard after combining devices (e.g. KB1 + Pad #1). */
    for (int p = 0; p < 4; ++p) out[p] = sanitize_md_socd(out[p]);
}

static void poll_inputs(void) {
    if (g_ai.enabled && !g_ai.replay_mode)
        ai_check_live_controls_reload(false);
    const uint8_t *k = g_sdl.GetKeyboardState(NULL);
    bool focused = is_our_window_focused();
    g_sdl.GameControllerUpdate();

    uint16_t pad_m[4] = {
        poll_gamepad_idx(0), poll_gamepad_idx(1),
        poll_gamepad_idx(2), poll_gamepad_idx(3)
    };
    uint16_t out[4] = { 0, 0, 0, 0 };
    compute_pad_masks_from_state(k, focused, pad_m, g_in_battle_now, out);
    for (int i = 0; i < 4; ++i) g_pad_mask[i] = out[i];
}

/* ============================================================================
 * Automated Live-OpenGL Verification Harness (--verify-all <ascii_out_dir>)
 * ==========================================================================*/
static uint8_t *load_file_u8(const char *path, size_t *out_sz);
static void step_frames(int n, uint16_t p1_mask) {
    g_override_input = true;
    g_override_mask[0] = p1_mask;
    g_override_mask[1] = 0;
    for (int i = 0; i < n; ++i) g_core.run();
}

static void tap_button(uint16_t btn_mask, int hold, int wait) {
    step_frames(hold, btn_mask);
    step_frames(wait, 0);
}

static int run_verify_all(const char *out_dir) {
    g_mute_audio = true;
    printf("[VERIFY] Booting ROM into 2P VS battle setup (headless OpenGL 3.3)...\n");

    /* Navigate Sega Logo -> Treasure Logo -> Title -> Main Menu -> VS Mode (2P Battle) -> Character Select! */
    step_frames(180, 0);
    tap_button(1u << RETRO_DEVICE_ID_JOYPAD_START, 6, 45); /* Skip Treasure / intro */
    tap_button(1u << RETRO_DEVICE_ID_JOYPAD_START, 6, 45); /* Title -> Main Menu */
    tap_button(1u << RETRO_DEVICE_ID_JOYPAD_START, 6, 45); /* Press Start / Enter Menu */

    /* Check if we reached Mode Select / Match Setup by probing RAM or pressing Start/C cleanly */
    /* Wait: on Title -> Main Menu, default top option is Battle Mode (対戦モード / 1P VS COM / VS).
     * Let's press B/Start until active battle OR save a snapshot once fighters appear! */
    YYH_VdpState vdp;
    FighterInfo fi[4];
    bool entered_battle = false;
    uint8_t *pre_battle_state = (uint8_t *)malloc(g_savestate_sz);
    bool have_pre_battle = false;

    for (int attempt = 0; attempt < 25; ++attempt) {
        /* Save state right before each menu confirm so we have a clean pre-battle entry state! */
        g_core.get_vdp_state(&vdp);
        int nf = parse_fighters(vdp.work_ram, fi);
        if (nf >= 2 && vdp.ntab == 0xC000 && vdp.ntbb == 0xE000 && vdp.hscb == 0xF000) {
            entered_battle = true;
            break;
        }
        /* Keep updating pre_battle_state whenever we are in character/stage select before battle starts */
        if (attempt >= 3) {
            g_core.serialize(pre_battle_state, g_savestate_sz);
            have_pre_battle = true;
        }
        /* Tap C (confirm) or Start */
        tap_button((attempt % 2 == 0) ? (1u << RETRO_DEVICE_ID_JOYPAD_START) : (1u << RETRO_DEVICE_ID_JOYPAD_A), 6, 32);
    }

    if (!entered_battle) {
        /* Save diagnostic screenshot of wherever the menu is */
        char diag[512];
        snprintf(diag, sizeof(diag), "%s/verify_menu_diag.png", out_dir);
        render_frame_to_fbo();
        save_scene_png(diag);
        printf("[VERIFY] Menu nav stopped before battle; saved %s\n", diag);
        free(pre_battle_state);
        return 1;
    }

    printf("[VERIFY] Reached live battle! Waiting for steady-state Round 1 fight...\n");
    step_frames(270, 0); /* Let fade-in, Round 1 bar fill & 勝負/始め banners complete! */
    memset(g_shadow_slots, 0, sizeof(g_shadow_slots));
    for (int w = 0; w < 6; ++w) { g_core.run(); render_frame_to_fbo(); }

    /* Verify F1 live mode switch (L3 HD-2D vs Sony PVM CRT vs Raw MD) on identical frame! */
    char fn[512];
    const char *mode_names[3] = { "mode0_l3_hd2d", "mode1_crt_pvm", "mode2_raw_md" };
    for (int m = 0; m < 3; ++m) {
        g_render_mode = m;
        render_frame_to_fbo();
        snprintf(fn, sizeof(fn), "%s/gl_%s.png", out_dir, mode_names[m]);
        save_scene_png(fn);
        printf("[VERIFY] Saved %s\n", fn);
    }
    g_render_mode = 0;

    /* Verify [V6.4] Version Badges + Hardware-Synced Low-HP Super-Ready Flash (even/odd frames!) */
    {
        g_ai.enabled = true; g_ai.ai_p1 = true; g_ai.ai_p2 = true;
        strcpy(g_ai.ai_badge, "V6.4");
        g_core.get_vdp_state(&vdp);
        *(uint16_t *)(vdp.work_ram + 0x8478) = 60;
        *(uint16_t *)(vdp.work_ram + 0x847A) = 60;
        *(uint16_t *)(vdp.work_ram + 0x84B8) = 223;
        *(uint16_t *)(vdp.work_ram + 0x84BA) = 223;
        step_frames(36, 0);
        g_core.run(); render_frame_to_fbo();
        snprintf(fn, sizeof(fn), "%s/gl_super_badge_f0.png", out_dir);
        save_scene_png(fn);
        g_core.run(); render_frame_to_fbo();
        snprintf(fn, sizeof(fn), "%s/gl_super_badge_f1.png", out_dir);
        save_scene_png(fn);
        g_ai.enabled = false; g_ai.ai_p1 = false; g_ai.ai_p2 = false;
    }

    /* Benchmark 300 real-time frames (emulation + VDP decode + full OpenGL 3.3 L3 HD-2D pipeline) */
    uint64_t freq = g_sdl.GetPerformanceFrequency();
    uint64_t t0 = g_sdl.GetPerformanceCounter();
    double emu_acc = 0.0, gpu_acc = 0.0;
    for (int f = 0; f < 300; ++f) {
        uint64_t ta = g_sdl.GetPerformanceCounter();
        g_core.run();
        uint64_t tb = g_sdl.GetPerformanceCounter();
        render_frame_to_fbo();
        glFinish();
        uint64_t tc = g_sdl.GetPerformanceCounter();
        emu_acc += (double)(tb - ta) * 1000.0 / (double)freq;
        gpu_acc += (double)(tc - tb) * 1000.0 / (double)freq;
    }
    uint64_t t1 = g_sdl.GetPerformanceCounter();
    double total_ms = (double)(t1 - t0) * 1000.0 / (double)freq;
    printf("[BENCH] 300 frames: total=%.2f ms/frame (%.1f FPS max) | GPGX emu=%.2f ms | OpenGL L3 HD-2D=%.2f ms\n",
           total_ms / 300.0, 300000.0 / total_ms, emu_acc / 300.0, gpu_acc / 300.0);

    /* Now verify ALL 8 STAGES and ALL 11 CHARACTERS live in OpenGL using our saved pre-battle state! */
    if (have_pre_battle) {
        /* 1. All 8 Stages (clean 1v1: Yusuke vs Sensui) */
        for (int st = 0; st <= 14; st += 2) {
            g_core.unserialize(pre_battle_state, g_savestate_sz);
            g_core.get_vdp_state(&vdp);
            ram_write_u8(vdp.work_ram, 0xA061, (uint8_t)st);
            ram_write_u8(vdp.work_ram, 0xA100, 4); /* Yusuke */
            ram_write_u8(vdp.work_ram, 0xA101, 6); /* Sensui */
            ram_write_u8(vdp.work_ram, 0xA102, 0);
            ram_write_u8(vdp.work_ram, 0xA103, 0);
            ram_write_u8(vdp.work_ram, 0xA10C, 1); /* 1P */
            ram_write_u8(vdp.work_ram, 0xA10D, 2); /* CPU */
            ram_write_u8(vdp.work_ram, 0xA10E, 0);
            ram_write_u8(vdp.work_ram, 0xA10F, 0);
            for (int k = 0; k < 6; ++k) {
                g_core.get_vdp_state(&vdp);
                ram_write_u8(vdp.work_ram, 0xA061, (uint8_t)st);
                if (parse_fighters(vdp.work_ram, fi) >= 2 && vdp.ntab == 0xC000) break;
                tap_button(1u << RETRO_DEVICE_ID_JOYPAD_A, 4, 24);
            }
            step_frames(270, 0); /* Past 勝負/始め banners into clean live fight! */
            memset(g_shadow_slots, 0, sizeof(g_shadow_slots));
            for (int w = 0; w < 6; ++w) { g_core.run(); render_frame_to_fbo(); }
            snprintf(fn, sizeof(fn), "%s/gl_stage_%02d.png", out_dir, st);
            save_scene_png(fn);
            g_core.get_vdp_state(&vdp);
            printf("[VERIFY] Stage %02d (live RAM 0xA061=%d, nf=%d) -> %s\n",
                   st, (int)ram_u8(vdp.work_ram, 0xA061), parse_fighters(vdp.work_ram, fi), fn);
            if (st == 0) {
                /* Verify Stage 00 Day/Night Sun/Moon pri=0 hardware occlusion across rising + zenith! */
                ram_write_u8(vdp.work_ram, 0xA10D, 4); /* Keep P2 idle during orbit verification */
                step_frames(360, 0);
                for (int w = 0; w < 4; ++w) { g_core.run(); render_frame_to_fbo(); }
                snprintf(fn, sizeof(fn), "%s/gl_stage_00_dawn.png", out_dir);
                save_scene_png(fn);
                g_render_mode = 2; render_frame_to_fbo();
                snprintf(fn, sizeof(fn), "%s/gl_stage_00_dawn_raw.png", out_dir);
                save_scene_png(fn);
                g_render_mode = 0;

                step_frames(1100, 0);
                for (int w = 0; w < 4; ++w) { g_core.run(); render_frame_to_fbo(); }
                snprintf(fn, sizeof(fn), "%s/gl_stage_00_noon.png", out_dir);
                save_scene_png(fn);
                printf("[VERIFY] Stage 00 orbit dawn/noon verified!\n");
            }
            if (st == 4) {
                /* Capture Stage 04 analytical 3D dynamic CRAM pulse + perspective camera motion vs raw MD! */
                g_render_mode = 2; render_frame_to_fbo();
                snprintf(fn, sizeof(fn), "%s/gl_stage_04_raw.png", out_dir);
                save_scene_png(fn);
                g_render_mode = 0;
                for (int k = 0; k < 3; ++k) {
                    step_frames(12, (uint16_t)(1u << RETRO_DEVICE_ID_JOYPAD_RIGHT));
                    render_frame_to_fbo();
                    snprintf(fn, sizeof(fn), "%s/gl_stage_04_dyn_%d.png", out_dir, k);
                    save_scene_png(fn);
                }
                printf("[VERIFY] Stage 04 dynamic analytical 3D + CRAM pulse verified!\n");
            }
            if (st == 10) {
                /* Verify Stage 10 Dark Forest giant tree trunks stay 100% seamless under high-jump camera lift! */
                g_override_input = true;
                int min_vsa = 999;
                for (int f = 0; f < 160; ++f) {
                    uint16_t m0 = (f < 12) ? (uint16_t)(1u << RETRO_DEVICE_ID_JOYPAD_RIGHT)
                                : (((f % 14) < 8) ? (uint16_t)(1u << RETRO_DEVICE_ID_JOYPAD_UP) : 0);
                    uint16_t m1 = ((f % 16) < 10) ? (uint16_t)(1u << RETRO_DEVICE_ID_JOYPAD_UP) : 0;
                    g_override_mask[0] = m0;
                    g_override_mask[1] = m1;
                    g_core.run();
                    g_core.get_vdp_state(&vdp);
                    uint16_t va = (*(const uint16_t *)(vdp.vsram + 0)) & 0x3FFu;
                    int sva = (va >= 512) ? ((int)va - 1024) : (int)va;
                    if (sva < min_vsa) {
                        min_vsa = sva;
                        render_frame_to_fbo();
                        snprintf(fn, sizeof(fn), "%s/gl_stage_10_highjump.png", out_dir);
                        save_scene_png(fn);
                        g_render_mode = 2; render_frame_to_fbo();
                        snprintf(fn, sizeof(fn), "%s/gl_stage_10_highjump_raw.png", out_dir);
                        save_scene_png(fn);
                        g_render_mode = 0;
                    }
                }
                g_override_mask[0] = g_override_mask[1] = 0;
                printf("[VERIFY] Stage 10 high-jump verified! min_vs_a=%d\n", min_vsa);
            }
        }

        /* 2. All 11 Characters in live HUD (6 pairs on Stage 6 Makai Plateau) */
        const int pairs[6][2] = { {1,2}, {3,4}, {5,6}, {7,8}, {9,10}, {11,4} };
        for (int p = 0; p < 6; ++p) {
            int c1 = pairs[p][0], c2 = pairs[p][1];
            g_core.unserialize(pre_battle_state, g_savestate_sz);
            g_core.get_vdp_state(&vdp);
            ram_write_u8(vdp.work_ram, 0xA061, 6); /* Makai Plateau */
            ram_write_u8(vdp.work_ram, 0xA100, (uint8_t)c1);
            ram_write_u8(vdp.work_ram, 0xA101, (uint8_t)c2);
            ram_write_u8(vdp.work_ram, 0xA102, 0);
            ram_write_u8(vdp.work_ram, 0xA103, 0);
            ram_write_u8(vdp.work_ram, 0xA10C, 1); /* 1P */
            ram_write_u8(vdp.work_ram, 0xA10D, 4); /* 2P */
            ram_write_u8(vdp.work_ram, 0xA10E, 0);
            ram_write_u8(vdp.work_ram, 0xA10F, 0);
            for (int k = 0; k < 6; ++k) {
                g_core.get_vdp_state(&vdp);
                ram_write_u8(vdp.work_ram, 0xA100, (uint8_t)c1);
                ram_write_u8(vdp.work_ram, 0xA101, (uint8_t)c2);
                if (parse_fighters(vdp.work_ram, fi) >= 2 && vdp.ntab == 0xC000) break;
                tap_button(1u << RETRO_DEVICE_ID_JOYPAD_A, 4, 24);
            }
            step_frames(270, 0);
            memset(g_shadow_slots, 0, sizeof(g_shadow_slots));
            for (int w = 0; w < 6; ++w) { g_core.run(); render_frame_to_fbo(); }
            snprintf(fn, sizeof(fn), "%s/gl_chars_%02d_%02d.png", out_dir, c1, c2);
            save_scene_png(fn);
            printf("[VERIFY] Chars (%02d vs %02d, nf=%d) -> %s\n", c1, c2, parse_fighters(vdp.work_ram, fi), fn);
        }
        /* 3. Verify 4P (2v2) Multiplayer Procedural/Mod HUD if build_4p_2h.gpgxstate exists */
        {
            char p4_u8[YYH_PATH_MAX];
            snprintf(p4_u8, sizeof(p4_u8), "%s/states/build_4p_2h.gpgxstate", g_client_dir);
            size_t st4_sz = 0;
            uint8_t *st4 = load_file_u8(p4_u8, &st4_sz);
            if (st4 && st4_sz == g_savestate_sz) {
                g_core.unserialize(st4, st4_sz);
                g_core.get_vdp_state(&vdp);
                ram_write_u8(vdp.work_ram, 0xA061, 0); /* Dark Tournament Arena */
                ram_write_u8(vdp.work_ram, 0xA100, 4); /* Yusuke */
                ram_write_u8(vdp.work_ram, 0xA101, 2); /* Hiei */
                ram_write_u8(vdp.work_ram, 0xA102, 11); /* Younger Toguro */
                ram_write_u8(vdp.work_ram, 0xA103, 6); /* Sensui */
                ram_write_u8(vdp.work_ram, 0xA108, 1); /* Team A */
                ram_write_u8(vdp.work_ram, 0xA109, 1); /* Team A */
                ram_write_u8(vdp.work_ram, 0xA10A, 2); /* Team B */
                ram_write_u8(vdp.work_ram, 0xA10B, 2); /* Team B */
                for (int k = 0; k < 6; ++k) {
                    g_core.get_vdp_state(&vdp);
                    if (parse_fighters(vdp.work_ram, fi) >= 4 && vdp.ntab == 0xC000) break;
                    tap_button(1u << RETRO_DEVICE_ID_JOYPAD_A, 4, 24);
                }
                step_frames(290, 0);
                memset(g_shadow_slots, 0, sizeof(g_shadow_slots));
                for (int w = 0; w < 6; ++w) { g_core.run(); render_frame_to_fbo(); }
                snprintf(fn, sizeof(fn), "%s/gl_4p_2v2.png", out_dir);
                save_scene_png(fn);
                g_core.get_vdp_state(&vdp);
                printf("[VERIFY] 4P 2v2 HUD (nf=%d) -> %s\n", parse_fighters(vdp.work_ram, fi), fn);
            }
            free(st4);
        }
    }

    free(pre_battle_state);
    printf("[VERIFY] ALL LIVE OPENGL VERIFICATIONS COMPLETE!\n");
    return 0;
}

/* ============================================================================
 * Live AI Launcher Integration (1:1 Compatible with scripts/play_vs_ai.py)
 * ==========================================================================*/
static void bs_step4(int n, uint16_t m0, uint16_t m1, uint16_t m2, uint16_t m3) {
    g_override_input = true;
    g_override_mask[0] = m0;
    g_override_mask[1] = m1;
    g_override_mask[2] = m2;
    g_override_mask[3] = m3;
    for (int i = 0; i < n; ++i) g_core.run();
}
static void bs_step2(int n, uint16_t m1, uint16_t m2) { bs_step4(n, m1, m2, 0, 0); }
static void bs_tap_p(int port, int act_bit, int wait) {
    uint16_t m[4] = { 0, 0, 0, 0 };
    if (port >= 0 && port < 4) m[port] = (uint16_t)(1u << act_bit);
    bs_step4(5, m[0], m[1], m[2], m[3]);
    bs_step4(wait + 1, 0, 0, 0, 0);
}
static void bs_tap1(int act_bit, int wait) { bs_tap_p(0, act_bit, wait); }
static void bs_tap2(int act_bit, int wait) { bs_tap_p(1, act_bit, wait); }

static bool save_buf_u8(const char *path, const void *data, size_t sz) {
    FILE *f = yyh_fopen_utf8(path, "wb");
    if (!f) return false;
    bool ok = (fwrite(data, 1, sz, f) == sz);
    fclose(f);
    return ok;
}

static bool bs_confirm_stage_and_save(const char *out_u8, int expect_slots) {
    YYH_VdpState vdp;
    bs_step2(5, (uint16_t)(1u << ACT_START), 0);
    for (int f = 0; f < 90; ++f) {
        bs_step2(1, 0, 0);
        g_core.get_vdp_state(&vdp);
        uint8_t a0 = ram_u8(vdp.work_ram, 0xA100);
        uint8_t a3 = ram_u8(vdp.work_ram, 0xA103);
        uint16_t f0 = ram_u16(vdp.work_ram, 0x8404);
        if (a0 >= 1 && a0 <= 11 && a3 >= 1 && a3 <= 11 && f0 == 0) {
            bool ok_extra = true;
            if (expect_slots == 4) {
                uint8_t a1 = ram_u8(vdp.work_ram, 0xA101);
                uint8_t a2 = ram_u8(vdp.work_ram, 0xA102);
                if (!(a1 >= 1 && a1 <= 11 && a2 >= 1 && a2 <= 11)) ok_extra = false;
            }
            if (ok_extra) {
                bs_step2(3, 0, 0);
                uint8_t *tmp = (uint8_t *)malloc(g_savestate_sz);
                if (!tmp) return false;
                bool ok = g_core.serialize(tmp, g_savestate_sz) && save_buf_u8(out_u8, tmp, g_savestate_sz);
                free(tmp);
                return ok;
            }
        }
    }
    return false;
}

static bool ai_ensure_builder_state(void) {
    if (g_ai.compat_manual || g_savestate_sz == 0) return true;

    char dir_u8[YYH_PATH_MAX];
    if (g_ai.state_dir_utf8[0]) {
        strncpy(dir_u8, g_ai.state_dir_utf8, sizeof(dir_u8) - 1);
        dir_u8[sizeof(dir_u8) - 1] = '\0';
    } else {
        snprintf(dir_u8, sizeof(dir_u8), "%s/states", g_client_dir);
    }
    yyh_mkdir_utf8(dir_u8);

    bool use_tp = g_ai.flexible_roster || (g_ai.rec_ports == 4) || !g_ai.replay_mode;
    bool is_2p_mode = (strcmp(g_ai.mode, "1v1") == 0 || strcmp(g_ai.mode, "ai_vs_ai") == 0);
    const char *target_fn = "build_2p.gpgxstate";
    if (use_tp) {
        target_fn = is_2p_mode ? "build_2p_tp.gpgxstate" : "build_4p_tp.gpgxstate";
    } else {
        if (strcmp(g_ai.mode, "2v2") == 0)      target_fn = "build_4p_2h.gpgxstate";
        else if (strcmp(g_ai.mode, "1v3") == 0) target_fn = "build_4p_1h.gpgxstate";
    }

    char p_2p[YYH_PATH_MAX], p_4p1[YYH_PATH_MAX], p_4p2[YYH_PATH_MAX], p_tgt[YYH_PATH_MAX];
    char p_2p_tp[YYH_PATH_MAX], p_4p_tp[YYH_PATH_MAX];
    snprintf(p_2p,    sizeof(p_2p),    "%s/build_2p.gpgxstate",    dir_u8);
    snprintf(p_4p1,   sizeof(p_4p1),   "%s/build_4p_1h.gpgxstate", dir_u8);
    snprintf(p_4p2,   sizeof(p_4p2),   "%s/build_4p_2h.gpgxstate", dir_u8);
    snprintf(p_2p_tp, sizeof(p_2p_tp), "%s/build_2p_tp.gpgxstate", dir_u8);
    snprintf(p_4p_tp, sizeof(p_4p_tp), "%s/build_4p_tp.gpgxstate", dir_u8);
    snprintf(p_tgt,   sizeof(p_tgt),   "%s/%s", dir_u8, target_fn);

    FILE *chk = yyh_fopen_utf8(p_tgt, "rb");
    if (!chk) {
        printf("[YYH-HD] First-run native GPGX match-builder bootstrap (~0.4s)...\n");
        bool prev_mute = g_mute_audio;
        g_mute_audio = true;

        bs_step4(271, 0, 0, 0, 0);
        bs_tap1(ACT_START, 23); bs_tap1(ACT_DOWN, 23); bs_tap1(ACT_START, 23); bs_tap1(ACT_LEFT, 23);
        bs_tap1(ACT_START, 23); bs_tap1(ACT_DOWN, 23); bs_tap1(ACT_START, 75);
        bs_tap1(ACT_RIGHT, 23); bs_tap1(ACT_RIGHT, 23);

        YYH_VdpState vdp;
        g_core.get_vdp_state(&vdp);
        uint8_t diff = ram_u8(vdp.work_ram, 0xFF13);
        if (diff != 6) {
            fprintf(stderr, "[YYH-HD] Warning: bootstrap diff=%u (expected 6 SUPER); retrying menu...\n", diff);
        }
        bs_tap1(ACT_START, 75); bs_tap1(ACT_START, 75);
        bs_tap1(ACT_DOWN, 23);  bs_tap1(ACT_START, 75);

        uint8_t *br_menu = (uint8_t *)malloc(g_savestate_sz);
        if (!br_menu || !g_core.serialize(br_menu, g_savestate_sz)) {
            free(br_menu); g_override_input = false; g_mute_audio = prev_mute; return false;
        }

        if (use_tp) {
            /* 1) build_2p_tp.gpgxstate (Teamplayer-compatible 2P base) */
            g_core.unserialize(br_menu, g_savestate_sz);
            bs_tap1(ACT_START, 75); bs_tap1(ACT_START, 75);
            bs_tap1(ACT_A, 23);     bs_tap2(ACT_A, 23);
            bs_tap1(ACT_START, 85); bs_tap1(ACT_A, 30);
            bs_tap2(ACT_RIGHT, 18); bs_tap2(ACT_A, 85);
            bool ok2 = bs_confirm_stage_and_save(p_2p_tp, 2);

            /* 2) build_4p_tp.gpgxstate (Full 4-Player Teamplayer universal 4P base for 2v2/1v3/FFA!) */
            g_core.unserialize(br_menu, g_savestate_sz);
            bs_tap1(ACT_START, 75); bs_tap1(ACT_DOWN, 23); bs_tap1(ACT_DOWN, 23); bs_tap1(ACT_START, 75);
            bs_tap_p(0, ACT_A, 23); bs_tap_p(1, ACT_A, 23); bs_tap_p(2, ACT_A, 23); bs_tap_p(3, ACT_A, 23);
            bs_tap1(ACT_START, 85);
            bs_tap_p(0, ACT_A, 30);
            bs_tap_p(1, ACT_RIGHT, 18); bs_tap_p(1, ACT_A, 30);
            bs_tap_p(2, ACT_RIGHT, 18); bs_tap_p(2, ACT_RIGHT, 18); bs_tap_p(2, ACT_A, 30);
            bs_tap_p(3, ACT_LEFT, 18);  bs_tap_p(3, ACT_A, 85);
            bool ok4 = bs_confirm_stage_and_save(p_4p_tp, 4);
            printf("[YYH-HD] Native 4P Teamplayer builder states generated: 2p=%d 4p=%d\n", (int)ok2, (int)ok4);
        } else {
            /* Legacy 2-port builder states for old replay playback */
            g_core.unserialize(br_menu, g_savestate_sz);
            bs_tap1(ACT_START, 75); bs_tap1(ACT_START, 75);
            bs_tap1(ACT_A, 23);     bs_tap2(ACT_A, 23);
            bs_tap1(ACT_START, 85); bs_tap1(ACT_A, 30);
            bs_tap2(ACT_RIGHT, 18); bs_tap2(ACT_A, 85);
            bool ok2 = bs_confirm_stage_and_save(p_2p, 2);

            g_core.unserialize(br_menu, g_savestate_sz);
            bs_tap1(ACT_START, 75); bs_tap1(ACT_DOWN, 23); bs_tap1(ACT_DOWN, 23); bs_tap1(ACT_START, 75);
            bs_tap1(ACT_A, 23);     bs_tap1(ACT_START, 85); bs_tap1(ACT_A, 85);
            bool ok41 = bs_confirm_stage_and_save(p_4p1, 4);

            g_core.unserialize(br_menu, g_savestate_sz);
            bs_tap1(ACT_START, 75); bs_tap1(ACT_DOWN, 23); bs_tap1(ACT_DOWN, 23); bs_tap1(ACT_START, 75);
            bs_tap1(ACT_A, 23);     bs_tap2(ACT_A, 23);
            bs_tap1(ACT_START, 85); bs_tap1(ACT_A, 30);
            bs_tap2(ACT_RIGHT, 18); bs_tap2(ACT_A, 85);
            bool ok42 = bs_confirm_stage_and_save(p_4p2, 4);
            printf("[YYH-HD] Native builder states generated: 2p=%d 4p1h=%d 4p2h=%d\n", (int)ok2, (int)ok41, (int)ok42);
        }

        free(br_menu);
        g_override_input = false;
        g_mute_audio = prev_mute;
    } else {
        fclose(chk);
    }

    FILE *f = yyh_fopen_utf8(p_tgt, "rb");
    if (!f) return false;
    fseek(f, 0, SEEK_END);
    long sz = ftell(f);
    fseek(f, 0, SEEK_SET);
    if (sz <= 0) { fclose(f); return false; }
    free(g_ai.builder_state_buf);
    g_ai.builder_state_buf = (uint8_t *)malloc((size_t)sz);
    g_ai.builder_state_sz  = (size_t)sz;
    bool ok = (g_ai.builder_state_buf && fread(g_ai.builder_state_buf, 1, (size_t)sz, f) == (size_t)sz);
    fclose(f);
    return ok;
}

static int ai_pick_distinct_char(bool used[12]) {
    int pool[11], np = 0;
    for (int i = 1; i <= 11; ++i) if (!used[i]) pool[np++] = i;
    int ch = (np > 0) ? pool[rand() % np] : (1 + (rand() % 11));
    used[ch] = true;
    return ch;
}
static int ai_resolve_char(int spec, bool used[12], bool force_rand) {
    if (!force_rand && spec >= 1 && spec <= 11) { used[spec] = true; return spec; }
    return ai_pick_distinct_char(used);
}
static int ai_resolve_stage(int spec, bool force_rand) {
    if (!force_rand && spec >= 0 && spec <= 14 && (spec & 1) == 0) return spec;
    return (rand() % 8) * 2;
}

static int ai_flush_rec_json(char *dst, int cap) {
    int n = snprintf(dst, (size_t)cap, "[");
    for (int i = 0; i < g_ai.rec_len && n < cap - 16; ++i)
        n += snprintf(dst + n, (size_t)(cap - n), "%s%u", (i > 0) ? "," : "", (unsigned)g_ai.rec_buf[i]);
    n += snprintf(dst + n, (size_t)(cap - n), "]");
    g_ai.rec_len = 0;
    return n;
}

static void ai_read_battle_json(const YYH_VdpState *vdp, char *f_json, int f_cap,
                                char *o_json, int o_cap, int *out_nf, int *out_teams) {
    static const uint32_t SLOT_BASES[4] = { 0x8400, 0x8800, 0x8C00, 0x9000 };
    static const uint32_t OBJ_OFFS[3]   = { 0x100, 0x200, 0x300 };
    int fn = 0, on = 0, nf = 0, alive_team_cnt = 0;
    bool team_seen[16] = { false };
    f_json[0] = '\0'; o_json[0] = '\0';

    for (int i = 0; i < 4; ++i) {
        uint32_t base = SLOT_BASES[i];
        if (ram_u16(vdp->work_ram, base + 0x04) != 0x0100) continue;
        uint8_t team = ram_u8(vdp->work_ram, base + 0x6F);
        uint16_t cid = ram_u16(vdp->work_ram, base + 0x20);
        if (!(team > 0 && cid >= 14 && cid <= 34 && (cid & 1) == 0)) continue;

        int hp = ram_i16(vdp->work_ram, base + 0x78);
        int sp = ram_i16(vdp->work_ram, base + 0xB8);
        if (sp < 0) sp = 0;
        int x  = ram_i16(vdp->work_ram, base + 0x08);
        int y  = ram_i16(vdp->work_ram, base + 0x0C);
        int vx = ram_i16(vdp->work_ram, base + 0x10);
        int vy = ram_i16(vdp->work_ram, base + 0x14);
        int fac = ((ram_u8(vdp->work_ram, base + 0x61) & 1) == 0) ? 1 : -1;
        int pose = ram_u8(vdp->work_ram, base + 0x5D);
        int mot  = ram_u8(vdp->work_ram, base + 0x5F);
        int anim = ram_u8(vdp->work_ram, base + 0x6C);
        int aidx = ram_u8(vdp->work_ram, base + 0x59);
        int adly = ram_u8(vdp->work_ram, base + 0x5A);
        int atck = ram_u8(vdp->work_ram, base + 0x5B);
        int flg  = ram_u8(vdp->work_ram, base + 0x5C);
        int loff = ram_i16(vdp->work_ram, base + 0x26);
        int sc   = ram_i16(vdp->work_ram, base + 0x7E);
        int sm   = ram_i16(vdp->work_ram, base + 0x80);
        if (sm < 1) sm = 1;
        int dzy  = ram_u16(vdp->work_ram, base + 0x84);
        int hptr = ram_u16(vdp->work_ram, base + 0x92);

        if (hp >= 0 && team < 16 && !team_seen[team]) { team_seen[team] = true; alive_team_cnt++; }

        fn += snprintf(f_json + fn, (size_t)(f_cap - fn),
                       "%s[%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d]",
                       (nf > 0) ? "," : "",
                       i, (int)cid, (int)team, hp, sp, x, y, vx, vy, fac,
                       pose, mot, anim, aidx, adly, atck, flg, loff, sc, sm, dzy, hptr);

        on += snprintf(o_json + on, (size_t)(o_cap - on), "%s[", (nf > 0) ? "," : "");
        for (int j = 0; j < 3; ++j) {
            uint32_t ob = base + OBJ_OFFS[j];
            if (ram_u16(vdp->work_ram, ob + 0x04) == 0x0100) {
                uint32_t routine = ram_u32(vdp->work_ram, ob);
                int ox = ram_i16(vdp->work_ram, ob + 0x08);
                int oy = ram_i16(vdp->work_ram, ob + 0x0C);
                int ovx = ram_i16(vdp->work_ram, ob + 0x10);
                int ovy = ram_i16(vdp->work_ram, ob + 0x14);
                int oloff = ram_i16(vdp->work_ram, ob + 0x26);
                on += snprintf(o_json + on, (size_t)(o_cap - on), "%s[%u,%d,%d,%d,%d,%d]",
                               (j > 0) ? "," : "", routine, ox, oy, ovx, ovy, oloff);
            } else {
                on += snprintf(o_json + on, (size_t)(o_cap - on), "%snull", (j > 0) ? "," : "");
            }
        }
        on += snprintf(o_json + on, (size_t)(o_cap - on), "]");
        nf++;
    }
    *out_nf = nf;
    *out_teams = alive_team_cnt;
}

static bool ai_finalize_recording(const char *reason, const char *end_f_json) {
    static char rec_s[24576];
    static char msg[32768];
    static char resp[1024];
    g_ai.rec_active = false;
    g_ai.ko_tail_active = false;
    g_ai.ko_tail_frames = 0;
    strncpy(g_ai.last_hud, g_ai.hud_label, sizeof(g_ai.last_hud) - 1);
    ai_flush_rec_json(rec_s, sizeof(rec_s));
    const char *ef = (end_f_json && end_f_json[0]) ? end_f_json : g_ai.last_valid_fighters_json;
    snprintf(msg, sizeof(msg), "{\"type\":\"reset\",\"reason\":\"%s\",\"rec\":%s,\"fighters\":[%s]}",
             reason ? reason : "round_end", rec_s, ef ? ef : "");
    g_ai.last_valid_fighters_json[0] = '\0';
    bool ok = ai_send_recv(msg, resp, sizeof(resp));
    if (reason && strcmp(reason, "round_end") == 0) {
        const char *exit_re = getenv("YYH_EXIT_ON_ROUND_END");
        if (exit_re && exit_re[0] == '1') return false;
    }
    return ok;
}

static bool ai_direct_build_match(bool force_random_foes) {
    if (!g_ai.builder_state_buf) return false;
    bool prev_mute = g_mute_audio;
    g_mute_audio = true;
    g_core.unserialize(g_ai.builder_state_buf, g_ai.builder_state_sz);

    bool used[12] = { false };
    if (!force_random_foes) {
        if (g_ai.s0 >= 1 && g_ai.s0 <= 11) used[g_ai.s0] = true;
        if (g_ai.s1 >= 1 && g_ai.s1 <= 11) used[g_ai.s1] = true;
        if (g_ai.s2 >= 1 && g_ai.s2 <= 11) used[g_ai.s2] = true;
        if (g_ai.s3 >= 1 && g_ai.s3 <= 11) used[g_ai.s3] = true;
    }

    bool is_2p  = (strcmp(g_ai.mode, "1v1") == 0 || strcmp(g_ai.mode, "ai_vs_ai") == 0);
    bool is_2v2 = (strcmp(g_ai.mode, "2v2") == 0);
    bool rand_p1 = force_random_foes && (strcmp(g_ai.mode, "ai_vs_ai") == 0);

    int i0 = 0, i1 = 0, i2 = 0, i3 = 0;
    int st = ai_resolve_stage(g_ai.stage, force_random_foes);

    YYH_VdpState vdp;
    g_core.get_vdp_state(&vdp);
    int teams[4] = { 1, 2, 2, 2 };

    if (g_ai.flexible_roster) {
        int chars[4] = { 0, 0, 0, 0 };
        int ctrls[4] = { 0, 0, 0, 0 };
        uint8_t pals[4] = { 0, 0, 0, 0 };
        if (is_2p) {
            bool r0 = force_random_foes && (g_ai.slot_brain[0] != BRAIN_HUMAN);
            bool r3 = force_random_foes && (g_ai.slot_brain[3] != BRAIN_HUMAN);
            i0 = ai_resolve_char(g_ai.s0, used, r0);
            i3 = ai_resolve_char(g_ai.s3, used, r3);
            chars[0] = i0; chars[3] = i3;
            teams[0] = (g_ai.slot_team[0] > 0) ? g_ai.slot_team[0] : 1;
            teams[1] = 0; teams[2] = 0;
            teams[3] = (g_ai.slot_team[3] > 0) ? g_ai.slot_team[3] : 4;
            ctrls[0] = (g_ai.slot_pad_port[0] >= 0) ? (g_ai.slot_pad_port[0] + 1) : 0;
            ctrls[3] = (g_ai.slot_pad_port[3] >= 0) ? (g_ai.slot_pad_port[3] + 1) : 0;
        } else {
            int specs[4] = { g_ai.s0, g_ai.s1, g_ai.s2, g_ai.s3 };
            for (int s = 0; s < 4; ++s) {
                bool rs = force_random_foes && (g_ai.slot_brain[s] != BRAIN_HUMAN);
                chars[s] = ai_resolve_char(specs[s], used, rs);
                if (g_ai.slot_team[s] > 0) teams[s] = g_ai.slot_team[s];
                else if (strcmp(g_ai.mode, "ffa") == 0) teams[s] = s + 1;
                else if (is_2v2) teams[s] = (s < 2) ? 1 : 2;
                else teams[s] = (s == 0) ? 1 : 2;
                ctrls[s] = (g_ai.slot_pad_port[s] >= 0) ? (g_ai.slot_pad_port[s] + 1) : 0;
            }
            i0 = chars[0]; i1 = chars[1]; i2 = chars[2]; i3 = chars[3];
        }
        ai_assign_distinct_palettes(chars, pals);
        int hchars[4] = { 0, 0, 0, 0 };
        uint8_t hpals[4] = { 0, 0, 0, 0 };
        for (int s = 0; s < 4; ++s) {
            ram_write_u8(vdp.work_ram, 0xA100u + (uint32_t)s, (uint8_t)chars[s]);
            ram_write_u8(vdp.work_ram, 0xA104u + (uint32_t)s, (uint8_t)ctrls[s]);
            ram_write_u8(vdp.work_ram, 0xA108u + (uint32_t)s, pals[s]);
            ram_write_u8(vdp.work_ram, 0xA10Cu + (uint32_t)s, (uint8_t)teams[s]);
            if (ctrls[s] >= 1 && ctrls[s] <= 4) {
                hchars[ctrls[s] - 1] = chars[s];
                hpals[ctrls[s] - 1]  = pals[s];
            }
        }
        for (int p = 0; p < 4; ++p) {
            ram_write_u8(vdp.work_ram, 0xA110u + (uint32_t)p, (uint8_t)hchars[p]);
            ram_write_u8(vdp.work_ram, 0xA114u + (uint32_t)p, hpals[p]);
        }
        if (is_2p) {
            ram_write_u8(vdp.work_ram, 0xA140, (uint8_t)i0);
            ram_write_u8(vdp.work_ram, 0xA141, (uint8_t)i3);
            ram_write_u8(vdp.work_ram, 0xA142, 0);
            ram_write_u8(vdp.work_ram, 0xA143, 0);
            ram_write_u8(vdp.work_ram, 0xA160, pals[0]);
            ram_write_u8(vdp.work_ram, 0xA161, pals[3]);
            ram_write_u8(vdp.work_ram, 0xA162, 0);
            ram_write_u8(vdp.work_ram, 0xA163, 0);
        } else {
            for (int s = 0; s < 4; ++s) {
                ram_write_u8(vdp.work_ram, 0xA140u + (uint32_t)s, (uint8_t)chars[s]);
                ram_write_u8(vdp.work_ram, 0xA160u + (uint32_t)s, pals[s]);
            }
        }
        ram_write_u8(vdp.work_ram, 0xA061, (uint8_t)st);
        ram_write_u8(vdp.work_ram, 0xFF13, (uint8_t)g_ai.rom_diff);
    } else if (is_2p) {
        i0 = ai_resolve_char(g_ai.s0, used, rand_p1);
        i3 = ai_resolve_char(g_ai.s3, used, force_random_foes);
        int chars[4] = { i0, 0, 0, i3 };
        uint8_t pals[4] = { 0, 0, 0, 0 };
        ai_assign_distinct_palettes(chars, pals);
        ram_write_u8(vdp.work_ram, 0xA100, (uint8_t)i0);
        ram_write_u8(vdp.work_ram, 0xA101, 0);
        ram_write_u8(vdp.work_ram, 0xA102, 0);
        ram_write_u8(vdp.work_ram, 0xA103, (uint8_t)i3);
        ram_write_u8(vdp.work_ram, 0xA108, pals[0]);
        ram_write_u8(vdp.work_ram, 0xA109, 0);
        ram_write_u8(vdp.work_ram, 0xA10A, 0);
        ram_write_u8(vdp.work_ram, 0xA10B, pals[3]);
        ram_write_u8(vdp.work_ram, 0xA10C, 1);
        ram_write_u8(vdp.work_ram, 0xA10D, 0);
        ram_write_u8(vdp.work_ram, 0xA10E, 0);
        ram_write_u8(vdp.work_ram, 0xA10F, 4);
        ram_write_u8(vdp.work_ram, 0xA110, (uint8_t)i0);
        ram_write_u8(vdp.work_ram, 0xA111, (uint8_t)i3);
        ram_write_u8(vdp.work_ram, 0xA112, 0);
        ram_write_u8(vdp.work_ram, 0xA113, 0);
        ram_write_u8(vdp.work_ram, 0xA114, pals[0]);
        ram_write_u8(vdp.work_ram, 0xA115, pals[3]);
        ram_write_u8(vdp.work_ram, 0xA116, 0);
        ram_write_u8(vdp.work_ram, 0xA117, 0);
        ram_write_u8(vdp.work_ram, 0xA140, (uint8_t)i0);
        ram_write_u8(vdp.work_ram, 0xA141, (uint8_t)i3);
        ram_write_u8(vdp.work_ram, 0xA142, 0);
        ram_write_u8(vdp.work_ram, 0xA143, 0);
        ram_write_u8(vdp.work_ram, 0xA160, pals[0]);
        ram_write_u8(vdp.work_ram, 0xA161, pals[3]);
        ram_write_u8(vdp.work_ram, 0xA162, 0);
        ram_write_u8(vdp.work_ram, 0xA163, 0);
        ram_write_u8(vdp.work_ram, 0xA061, (uint8_t)st);
        teams[0] = 1; teams[1] = 0; teams[2] = 0; teams[3] = 4;
    } else if (is_2v2) {
        i0 = ai_resolve_char(g_ai.s0, used, false);
        i3 = ai_resolve_char(g_ai.s3, used, force_random_foes);
        i1 = ai_resolve_char(g_ai.s1, used, force_random_foes);
        i2 = ai_resolve_char(g_ai.s2, used, force_random_foes);
        int chars[4] = { i0, i1, i2, i3 };
        uint8_t pals[4] = { 0, 0, 0, 0 };
        ai_assign_distinct_palettes(chars, pals);
        ram_write_u8(vdp.work_ram, 0xA100, (uint8_t)i0);
        ram_write_u8(vdp.work_ram, 0xA101, (uint8_t)i1);
        ram_write_u8(vdp.work_ram, 0xA102, (uint8_t)i2);
        ram_write_u8(vdp.work_ram, 0xA103, (uint8_t)i3);
        ram_write_u8(vdp.work_ram, 0xA108, pals[0]);
        ram_write_u8(vdp.work_ram, 0xA109, pals[1]);
        ram_write_u8(vdp.work_ram, 0xA10A, pals[2]);
        ram_write_u8(vdp.work_ram, 0xA10B, pals[3]);
        ram_write_u8(vdp.work_ram, 0xA10C, 1);
        ram_write_u8(vdp.work_ram, 0xA10D, 2);
        ram_write_u8(vdp.work_ram, 0xA10E, 2);
        ram_write_u8(vdp.work_ram, 0xA10F, 1);
        ram_write_u8(vdp.work_ram, 0xA110, (uint8_t)i0);
        ram_write_u8(vdp.work_ram, 0xA111, (uint8_t)i3);
        ram_write_u8(vdp.work_ram, 0xA112, 0);
        ram_write_u8(vdp.work_ram, 0xA113, 0);
        ram_write_u8(vdp.work_ram, 0xA114, pals[0]);
        ram_write_u8(vdp.work_ram, 0xA115, pals[3]);
        ram_write_u8(vdp.work_ram, 0xA116, 0);
        ram_write_u8(vdp.work_ram, 0xA117, 0);
        ram_write_u8(vdp.work_ram, 0xA140, (uint8_t)i0);
        ram_write_u8(vdp.work_ram, 0xA141, (uint8_t)i3);
        ram_write_u8(vdp.work_ram, 0xA142, (uint8_t)i1);
        ram_write_u8(vdp.work_ram, 0xA143, (uint8_t)i2);
        ram_write_u8(vdp.work_ram, 0xA160, pals[0]);
        ram_write_u8(vdp.work_ram, 0xA161, pals[3]);
        ram_write_u8(vdp.work_ram, 0xA162, pals[1]);
        ram_write_u8(vdp.work_ram, 0xA163, pals[2]);
        ram_write_u8(vdp.work_ram, 0xA061, (uint8_t)st);
        teams[0] = 1; teams[1] = 2; teams[2] = 2; teams[3] = 1;
    } else {
        i0 = ai_resolve_char(g_ai.s0, used, false);
        i1 = ai_resolve_char(g_ai.s1, used, force_random_foes);
        i2 = ai_resolve_char(g_ai.s2, used, force_random_foes);
        i3 = ai_resolve_char(g_ai.s3, used, force_random_foes);
        int chars[4] = { i0, i1, i2, i3 };
        uint8_t pals[4] = { 0, 0, 0, 0 };
        ai_assign_distinct_palettes(chars, pals);
        ram_write_u8(vdp.work_ram, 0xA100, (uint8_t)i0);
        ram_write_u8(vdp.work_ram, 0xA101, (uint8_t)i1);
        ram_write_u8(vdp.work_ram, 0xA102, (uint8_t)i2);
        ram_write_u8(vdp.work_ram, 0xA103, (uint8_t)i3);
        ram_write_u8(vdp.work_ram, 0xA108, pals[0]);
        ram_write_u8(vdp.work_ram, 0xA109, pals[1]);
        ram_write_u8(vdp.work_ram, 0xA10A, pals[2]);
        ram_write_u8(vdp.work_ram, 0xA10B, pals[3]);
        ram_write_u8(vdp.work_ram, 0xA10C, 1);
        ram_write_u8(vdp.work_ram, 0xA10D, 2);
        ram_write_u8(vdp.work_ram, 0xA10E, 2);
        ram_write_u8(vdp.work_ram, 0xA10F, 2);
        ram_write_u8(vdp.work_ram, 0xA110, (uint8_t)i0);
        ram_write_u8(vdp.work_ram, 0xA111, 0);
        ram_write_u8(vdp.work_ram, 0xA112, 0);
        ram_write_u8(vdp.work_ram, 0xA113, 0);
        ram_write_u8(vdp.work_ram, 0xA114, pals[0]);
        ram_write_u8(vdp.work_ram, 0xA115, 0);
        ram_write_u8(vdp.work_ram, 0xA116, 0);
        ram_write_u8(vdp.work_ram, 0xA117, 0);
        ram_write_u8(vdp.work_ram, 0xA140, (uint8_t)i0);
        ram_write_u8(vdp.work_ram, 0xA141, (uint8_t)i3);
        ram_write_u8(vdp.work_ram, 0xA142, (uint8_t)i1);
        ram_write_u8(vdp.work_ram, 0xA143, (uint8_t)i2);
        ram_write_u8(vdp.work_ram, 0xA160, pals[0]);
        ram_write_u8(vdp.work_ram, 0xA161, pals[3]);
        ram_write_u8(vdp.work_ram, 0xA162, pals[1]);
        ram_write_u8(vdp.work_ram, 0xA163, pals[2]);
        ram_write_u8(vdp.work_ram, 0xA061, (uint8_t)st);
    }

    /* Fast-forward ROM's native stage/VRAM load (~0.1s) */
    g_override_input = true;
    g_override_mask[0] = 0; g_override_mask[1] = 0; g_override_mask[2] = 0; g_override_mask[3] = 0;
    for (int f = 0; f < 320; ++f) {
        g_core.run();
        g_core.get_vdp_state(&vdp);
        if (ram_u16(vdp.work_ram, 0x8404) == 0x0100 &&
            ram_u16(vdp.work_ram, 0x9004) == 0x0100 &&
            ram_i16(vdp.work_ram, 0x8478) == 223)
            break;
    }
    g_override_input = false;
    g_mute_audio = prev_mute;
    winmm_audio_reset();
    memset(g_shadow_slots, 0, sizeof(g_shadow_slots));
    g_core.get_vdp_state(&vdp);
    g_in_battle_now = (vdp.work_ram != NULL && ram_u16(vdp.work_ram, 0x8404) == 0x0100);

    bool was_builder = g_ai.match_from_builder;
    g_ai.match_from_builder = true;
    g_ai.out_of_battle_frames = 0;
    g_ai.vanilla_match_bound = false;
    g_ai.vanilla_is_training = false;
    g_ai.vanilla_is_demo = false;
    g_ai.vanilla_start_valid = false;
    g_ai.vanilla_playable_snapped = false;
    if (!was_builder) {
        memcpy(g_ai.ai_port, g_ai.init_ai_port, sizeof(g_ai.ai_port));
        ai_sync_legacy_flags();
    }
    ai_sync_live_from_builder();

    g_ai.was_in_battle = false;
    g_ai.in_battle_frames = 0;
    g_ai.round_patch_frames = 0;
    g_ai.intro_frames = 0;
    g_ai.init_x0 = 0;
    g_ai.q_idx = 5;
    memset(g_ai.q_pad, 0, sizeof(g_ai.q_pad));
    g_ai.rec_len = 0;
    g_ai.ko_tail_active = false;
    g_ai.ko_tail_frames = 0;
    g_ai.last_valid_fighters_json[0] = '\0';
    g_ai.rec_active = g_ai.record_replay;

    if (g_ai.record_replay) {
        static const char *BNAMES[4] = { "none", "human", "ai", "rom_cpu" };
        char msg[1024], resp[256];
        snprintf(msg, sizeof(msg),
                 "{\"type\":\"match_start\",\"anchor\":\"direct_build\",\"state_file\":\"\",\"mode\":\"%s\","
                 "\"slots\":[%d,%d,%d,%d],\"teams\":[%d,%d,%d,%d],\"stage\":%d,\"ai_p1\":%s,\"ai_p2\":%s,"
                 "\"flexible_roster\":%s,\"rec_ports\":%d,\"rom_diff\":%d,"
                 "\"slot_brains\":[\"%s\",\"%s\",\"%s\",\"%s\"],"
                 "\"slot_badges\":[\"%s\",\"%s\",\"%s\",\"%s\"],"
                 "\"ai_ports\":[%s,%s,%s,%s]}",
                 g_ai.mode, i0, i1, i2, i3, teams[0], teams[1], teams[2], teams[3], st,
                 g_ai.ai_p1 ? "true" : "false", g_ai.ai_p2 ? "true" : "false",
                 g_ai.flexible_roster ? "true" : "false", g_ai.rec_ports, g_ai.rom_diff,
                 BNAMES[g_ai.slot_brain[0] & 3], BNAMES[g_ai.slot_brain[1] & 3],
                 BNAMES[g_ai.slot_brain[2] & 3], BNAMES[g_ai.slot_brain[3] & 3],
                 g_ai.slot_badge[0], g_ai.slot_badge[1], g_ai.slot_badge[2], g_ai.slot_badge[3],
                 g_ai.ai_port[0] ? "true" : "false", g_ai.ai_port[1] ? "true" : "false",
                 g_ai.ai_port[2] ? "true" : "false", g_ai.ai_port[3] ? "true" : "false");
        ai_send_recv(msg, resp, sizeof(resp));
    }
    return true;
}

/* Dynamically bind unused MD pad ports to ROM-native CPU slots in vanilla-menu battles
 * (Battle Royal 2P/3P/4P, Tag Match 2v2, Survival, Tournament), excluding Training Mode & Attract Demo! */
static void ai_apply_vanilla_binding(const YYH_VdpState *vdp, bool show_toast) {
    if (!vdp || !vdp->work_ram) return;
    static const uint32_t SB[4] = { 0x8400, 0x8800, 0x8C00, 0x9000 };

    /* Use master scene ID 0xFFF580 (0x0040=Training, 0x001A=Attract Demo) instead of stale 0xFFA065! */
    g_ai.vanilla_is_training = yyh_is_training_scene(vdp->work_ram);
    g_ai.vanilla_is_demo     = yyh_is_attract_demo(vdp->work_ram);

    int nf = 0;
    bool active_slot[4] = { false, false, false, false };
    for (int s = 0; s < 4; ++s) {
        if (ram_u16(vdp->work_ram, SB[s] + 0x04) == 0x0100 && ram_u8(vdp->work_ram, SB[s] + 0x6F) > 0) {
            active_slot[s] = true;
            nf++;
        }
    }
    g_ai.vanilla_num_fighters = nf;

    bool port_used[4] = { false, false, false, false };
    for (int p = 0; p < 4; ++p) {
        g_ai.live_ai_port[p] = false;
        g_ai.live_port_target_slot[p] = -1;
    }
    for (int s = 0; s < 4; ++s) {
        g_ai.live_slot_pad_port[s] = -1;
        g_ai.live_slot_badge[s][0] = '\0';
    }

    /* Pass 1: Keep all ROM-native Human players on their exact original MD pad ports */
    int human_cnt = 0;
    for (int s = 0; s < 4; ++s) {
        if (!active_slot[s]) continue;
        uint8_t nat = g_ai.vanilla_native_ctrl[s];
        if (nat < 4) {
            g_ai.live_slot_pad_port[s] = (int)nat;
            g_ai.live_ai_port[nat] = false;
            g_ai.live_port_target_slot[nat] = s;
            port_used[nat] = true;
            human_cnt++;
            if (ram_u8(vdp->work_ram, SB[s] + 0x76) != nat)
                ram_write_u8(vdp->work_ram, SB[s] + 0x76, nat);
        }
    }

    /* Pass 2: Bind free MD pad ports to CPU slots when Neural AI takeover is ON (excluding Training & Attract Demo!) */
    bool want_ai = (!g_ai.vanilla_is_training && !g_ai.vanilla_is_demo && g_ai.has_launcher_ai && g_ai.vanilla_ai_takeover);
    const char *use_badge = (nf >= 3)
        ? (g_ai.crowd_ai_badge[0] ? g_ai.crowd_ai_badge : g_ai.duel_ai_badge)
        : (g_ai.duel_ai_badge[0]  ? g_ai.duel_ai_badge  : g_ai.ai_badge);
    if (!use_badge || !use_badge[0]) use_badge = "AI";

    char ai_seats[48];
    ai_seats[0] = '\0';
    int ai_cnt = 0;
    int cpu_cnt = 0;
    int active_order = 0;
    for (int s = 0; s < 4; ++s) {
        if (!active_slot[s]) continue;
        active_order++;
        uint8_t nat = g_ai.vanilla_native_ctrl[s];
        if (nat < 4) continue; /* Human */
        cpu_cnt++;

        int chosen_port = -1;
        if (want_ai) {
            if (nf == 2) {
                if (!port_used[1]) chosen_port = 1;
                else if (!port_used[0]) chosen_port = 0;
            } else {
                if (!port_used[s]) chosen_port = s;
            }
            if (chosen_port < 0) {
                for (int p = 0; p < 4; ++p) {
                    if (!port_used[p]) { chosen_port = p; break; }
                }
            }
        }

        if (chosen_port >= 0) {
            port_used[chosen_port] = true;
            g_ai.live_slot_pad_port[s] = chosen_port;
            g_ai.live_ai_port[chosen_port] = true;
            g_ai.live_port_target_slot[chosen_port] = s;
            strncpy(g_ai.live_slot_badge[s], use_badge, sizeof(g_ai.live_slot_badge[0]) - 1);
            g_ai.live_slot_badge[s][sizeof(g_ai.live_slot_badge[0]) - 1] = '\0';
            ram_write_u8(vdp->work_ram, SB[s] + 0x76, (uint8_t)chosen_port);
            if (ai_cnt > 0) strncat(ai_seats, "/", sizeof(ai_seats) - strlen(ai_seats) - 1);
            char ptag[8];
            snprintf(ptag, sizeof(ptag), "P%d", active_order);
            strncat(ai_seats, ptag, sizeof(ai_seats) - strlen(ai_seats) - 1);
            ai_cnt++;
        } else {
            g_ai.live_slot_pad_port[s] = -1;
            ram_write_u8(vdp->work_ram, SB[s] + 0x76, 0xFFu);
        }
    }

    g_ai.q_idx = 5;
    memset(g_ai.q_pad, 0, sizeof(g_ai.q_pad));

    if (show_toast && !g_ai.vanilla_is_demo) {
        bool is_en = (strcmp(g_ai.lang, "en") == 0);
        char msg[224];
        if (g_ai.vanilla_is_training) {
            osd_set_toast_utf8(is_en ? "TRAINING MODE | DUMMY STAYS VANILLA"
                                     : "训练模式 · 木桩保持原版不接管", false, 180);
        } else if (ai_cnt > 0) {
            if (is_en)
                snprintf(msg, sizeof(msg), "AI ACTIVE: %s [%s] | [F11] ROM CPU | [F5] REMATCH", ai_seats, use_badge);
            else
                snprintf(msg, sizeof(msg), "AI 已接管 %s [%s] · [F11] 切原版CPU · [F5] 速重开", ai_seats, use_badge);
            osd_set_toast_utf8(msg, false, 210);
        } else if (cpu_cnt > 0 && g_ai.has_launcher_ai) {
            osd_set_toast_utf8(is_en ? "1994 ROM CPU ACTIVE | [F11] ENABLE AI"
                                     : "已切换为原版 1994 CPU · [F11] 切回AI", true, 180);
        } else if (cpu_cnt == 0 && human_cnt >= 2 && g_ai.has_launcher_ai) {
            osd_set_toast_utf8(is_en ? "ALL HUMAN MATCH | AI STANDBY"
                                     : "当前局全员真人 · AI 待机", false, 150);
        }
    }
}

static bool ai_tick_before_run(void) {
    YYH_VdpState vdp;
    g_core.get_vdp_state(&vdp);

    static char f_json[4096], o_json[4096], rec_s[24576], payload[36000], resp[4096];
    int nf = 0, alive_teams = 0;
    ai_read_battle_json(&vdp, f_json, sizeof(f_json), o_json, sizeof(o_json), &nf, &alive_teams);

    /* Detect cleanly leaving Match 1 / any battle into the 1994 vanilla game menus */
    if (nf < 2) {
        g_ai.out_of_battle_frames++;
        if (g_ai.out_of_battle_frames == 15) {
            if (vdp.work_ram && (g_ai.match_from_builder || g_ai.vanilla_match_bound)) {
                g_ai.menu_leave_a7c  = ram_u8(vdp.work_ram, 0xA07C);
                g_ai.menu_leave_cnt  = ram_u8(vdp.work_ram, 0xA067);
                g_ai.menu_leave_mode = ram_u8(vdp.work_ram, 0xA063);
                g_ai.menu_entry_seen = (g_ai.menu_leave_a7c == 0);
            }
            g_ai.match_from_builder = false;
            g_ai.vanilla_match_bound = false;
            g_ai.vanilla_is_training = false;
            g_ai.vanilla_is_demo = false;
            g_ai.vanilla_start_valid = false;
            g_ai.vanilla_playable_snapped = false;
            for (int i = 0; i < 4; ++i) {
                g_ai.live_ai_port[i] = false;
                g_ai.live_slot_pad_port[i] = -1;
                g_ai.live_port_target_slot[i] = -1;
                g_ai.live_slot_badge[i][0] = '\0';
            }
        }
        if (!g_ai.match_from_builder && vdp.work_ram && !g_ai.menu_entry_seen) {
            uint8_t ca7c  = ram_u8(vdp.work_ram, 0xA07C);
            uint8_t ccnt  = ram_u8(vdp.work_ram, 0xA067);
            uint8_t cmode = ram_u8(vdp.work_ram, 0xA063);
            if (ca7c == 0 || ca7c != g_ai.menu_leave_a7c || ccnt != g_ai.menu_leave_cnt || cmode != g_ai.menu_leave_mode) {
                g_ai.menu_entry_seen = true;
            }
        }
    } else {
        g_ai.out_of_battle_frames = 0;
    }

    /* Ensure AI/Human/ROM-CPU slot control bytes (+0x76) stay locked to builder OR dynamic vanilla binding */
    if (nf >= 2) {
        if (g_ai.match_from_builder) {
            if (g_ai.flexible_roster) {
                static const uint32_t SB[4] = { 0x8400, 0x8800, 0x8C00, 0x9000 };
                for (int s = 0; s < 4; ++s) {
                    if (ram_u16(vdp.work_ram, SB[s] + 0x04) != 0x0100) continue;
                    int pp = g_ai.live_slot_pad_port[s];
                    uint8_t want_ctrl = (pp >= 0 && pp < 4) ? (uint8_t)pp : 0xFFu;
                    if (ram_u8(vdp.work_ram, SB[s] + 0x76) != want_ctrl)
                        ram_write_u8(vdp.work_ram, SB[s] + 0x76, want_ctrl);
                }
            } else {
                if (g_ai.ai_p2 && ram_u16(vdp.work_ram, 0x9004) == 0x0100 && ram_u8(vdp.work_ram, 0x9076) != 1)
                    ram_write_u8(vdp.work_ram, 0x9076, 1);
                if (g_ai.ai_p1 && ram_u16(vdp.work_ram, 0x8404) == 0x0100 && ram_u8(vdp.work_ram, 0x8476) != 0)
                    ram_write_u8(vdp.work_ram, 0x8476, 0);
            }
        } else {
            static const uint32_t SB[4] = { 0x8400, 0x8800, 0x8C00, 0x9000 };
            if (!g_ai.vanilla_match_bound) {
                bool all_hp_init = true;
                for (int s = 0; s < 4; ++s) {
                    if (ram_u16(vdp.work_ram, SB[s] + 0x04) == 0x0100 && ram_u8(vdp.work_ram, SB[s] + 0x6F) > 0) {
                        if (ram_i16(vdp.work_ram, SB[s] + 0x78) <= 0) all_hp_init = false;
                    }
                }
                if (all_hp_init) {
                    for (int s = 0; s < 4; ++s) {
                        if (ram_u16(vdp.work_ram, SB[s] + 0x04) == 0x0100 && ram_u8(vdp.work_ram, SB[s] + 0x6F) > 0)
                            g_ai.vanilla_native_ctrl[s] = ram_u8(vdp.work_ram, SB[s] + 0x76);
                        else
                            g_ai.vanilla_native_ctrl[s] = 0xFFu;
                    }
                    g_ai.vanilla_match_bound = true;
                    ai_apply_vanilla_binding(&vdp, true);
                }
            } else {
                for (int s = 0; s < 4; ++s) {
                    if (ram_u16(vdp.work_ram, SB[s] + 0x04) != 0x0100) continue;
                    int pp = g_ai.live_slot_pad_port[s];
                    uint8_t want_ctrl = (pp >= 0 && pp < 4) ? (uint8_t)pp : 0xFFu;
                    if (ram_u8(vdp.work_ram, SB[s] + 0x76) != want_ctrl)
                        ram_write_u8(vdp.work_ram, SB[s] + 0x76, want_ctrl);
                }
            }
        }
    }

    /* Lock 4P team assignments cleanly ONLY for launcher direct-build matches (NEVER overwrite vanilla Tag/BR teams!) */
    if (g_ai.match_from_builder && nf == 4 && (g_ai.flexible_roster || strcmp(g_ai.mode, "1v3") == 0 || strcmp(g_ai.mode, "2v2") == 0 || strcmp(g_ai.mode, "ffa") == 0)) {
        if (g_ai.round_patch_frames < 24) {
            if (g_ai.flexible_roster) {
                static const uint32_t SB[4] = { 0x8400, 0x8800, 0x8C00, 0x9000 };
                for (int s = 0; s < 4; ++s) {
                    uint8_t tm = (g_ai.slot_team[s] > 0) ? (uint8_t)g_ai.slot_team[s]
                               : (strcmp(g_ai.mode, "ffa") == 0 ? (uint8_t)(s + 1)
                               : (strcmp(g_ai.mode, "2v2") == 0 ? (uint8_t)(s < 2 ? 1 : 2)
                               : (uint8_t)(s == 0 ? 1 : 2)));
                    ram_write_u8(vdp.work_ram, SB[s] + 0x6F, tm);
                }
            } else if (strcmp(g_ai.mode, "1v3") == 0) {
                ram_write_u8(vdp.work_ram, 0x846F, 1); ram_write_u8(vdp.work_ram, 0x886F, 2);
                ram_write_u8(vdp.work_ram, 0x8C6F, 2); ram_write_u8(vdp.work_ram, 0x906F, 2);
            } else if (strcmp(g_ai.mode, "ffa") == 0) {
                ram_write_u8(vdp.work_ram, 0x846F, 1); ram_write_u8(vdp.work_ram, 0x886F, 2);
                ram_write_u8(vdp.work_ram, 0x8C6F, 3); ram_write_u8(vdp.work_ram, 0x906F, 4);
            } else {
                ram_write_u8(vdp.work_ram, 0x846F, 1); ram_write_u8(vdp.work_ram, 0x906F, 1);
                ram_write_u8(vdp.work_ram, 0x886F, 2); ram_write_u8(vdp.work_ram, 0x8C6F, 2);
            }
            g_ai.round_patch_frames++;
            ai_read_battle_json(&vdp, f_json, sizeof(f_json), o_json, sizeof(o_json), &nf, &alive_teams);
        }
    } else {
        g_ai.round_patch_frames = 0;
    }

    bool in_battle = (nf >= 2) && (alive_teams >= 2);
    if (in_battle) {
        if (g_ai.ko_tail_active) {
            if (!ai_finalize_recording("round_end", g_ai.last_valid_fighters_json)) return false;
        }
        if (!g_ai.was_in_battle) {
            g_ai.was_in_battle = true;
            g_ai.in_battle_frames = 0;
            g_ai.intro_frames = 0;
            g_ai.init_x0 = ram_i16(vdp.work_ram, 0x8408);
        }
        g_ai.in_battle_frames++;
        strncpy(g_ai.last_valid_fighters_json, f_json, sizeof(g_ai.last_valid_fighters_json) - 1);

        int cur_x0  = ram_i16(vdp.work_ram, 0x8408);
        if (g_ai.init_x0 == 0 && cur_x0 > 0) g_ai.init_x0 = cur_x0;
        int cur_hp0 = ram_i16(vdp.work_ram, 0x8478);
        int intro_limit = (nf == 4) ? 288 : 274;
        bool playable = (g_ai.intro_frames >= intro_limit) ||
                        (g_ai.init_x0 > 0 && cur_x0 != g_ai.init_x0) ||
                        (cur_hp0 < 223);

        /* Auto-capture in-RAM start-of-match savestate for vanilla-menu battles so [F5] instant-rematches them! */
        if (!g_ai.match_from_builder && !g_ai.vanilla_is_demo && !yyh_is_attract_demo(vdp.work_ram) && g_savestate_sz > 0) {
            bool want_snap = (!g_ai.vanilla_start_valid && g_ai.in_battle_frames == 2) ||
                             (!g_ai.vanilla_playable_snapped && playable && cur_hp0 == 223);
            if (want_snap) {
                if (!g_ai.vanilla_start_state || g_ai.vanilla_start_sz != g_savestate_sz) {
                    free(g_ai.vanilla_start_state);
                    g_ai.vanilla_start_state = (uint8_t *)malloc(g_savestate_sz);
                    g_ai.vanilla_start_sz = g_ai.vanilla_start_state ? g_savestate_sz : 0;
                }
                if (g_ai.vanilla_start_state && g_core.serialize(g_ai.vanilla_start_state, g_ai.vanilla_start_sz)) {
                    g_ai.vanilla_start_valid = true;
                    if (playable) g_ai.vanilla_playable_snapped = true;
                }
            }
        }

        /* AUTO-MONITOR: Automatically record real matches started in-game (skip Training Mode & Attract Demo!) */
        bool skip_auto_rec = g_ai.vanilla_is_training || g_ai.vanilla_is_demo ||
                             yyh_is_training_scene(vdp.work_ram) || yyh_is_attract_demo(vdp.work_ram);
        if (g_ai.record_replay && !g_ai.rec_active && !skip_auto_rec && (g_ai.in_battle_frames >= 26 || (playable && g_ai.in_battle_frames >= 2))) {
            static const uint32_t SB[4] = { 0x8400, 0x8800, 0x8C00, 0x9000 };
            int slots[4] = { 0, 0, 0, 0 }, teams[4] = { 0, 0, 0, 0 };
            int tcounts[16] = { 0 }, dist_teams = 0, n_act = 0;
            for (int i = 0; i < 4; ++i) {
                if (ram_u16(vdp.work_ram, SB[i] + 0x04) == 0x0100) {
                    uint8_t t = ram_u8(vdp.work_ram, SB[i] + 0x6F);
                    uint16_t cid = ram_u16(vdp.work_ram, SB[i] + 0x20);
                    if (t > 0 && cid >= 14 && cid <= 34 && (cid & 1) == 0) {
                        slots[i] = (int)(cid - 12) / 2;
                        teams[i] = t;
                        n_act++;
                        if (t < 16) {
                            if (tcounts[t] == 0) dist_teams++;
                            tcounts[t]++;
                        }
                    }
                }
            }
            const char *inf_mode = g_ai.mode;
            if (n_act == 2) inf_mode = (g_ai.live_ai_port[0] && g_ai.live_ai_port[1] && !g_ai.flexible_roster) ? "ai_vs_ai" : "1v1";
            else if (n_act == 3) inf_mode = (dist_teams == 2) ? "1v2" : "3p";
            else if (n_act == 4 && dist_teams == 4) inf_mode = "ffa";
            else if (n_act == 4 && dist_teams == 2 && teams[0] > 0 && teams[0] < 16)
                inf_mode = (tcounts[teams[0]] == 1) ? "1v3" : (tcounts[teams[0]] == 2 ? "2v2" : "ffa");
            uint8_t st = ram_u8(vdp.work_ram, 0xA061);

            char tmp_dir_u8[YYH_PATH_MAX], st_path_u8[YYH_PATH_MAX];
            bool saved_st = false;
            if (yyh_get_temp_dir_utf8(tmp_dir_u8, sizeof(tmp_dir_u8))) {
                snprintf(st_path_u8, sizeof(st_path_u8), "%syyh_hd_auto_start.gpgxstate", tmp_dir_u8);
                if (g_savestate_buf && g_core.serialize(g_savestate_buf, g_savestate_sz))
                    saved_st = save_buf_u8(st_path_u8, g_savestate_buf, g_savestate_sz);
            }

            char sf_fwd[YYH_PATH_MAX];
            sf_fwd[0] = '\0';
            if (saved_st) {
                strncpy(sf_fwd, st_path_u8, sizeof(sf_fwd) - 1);
                sf_fwd[sizeof(sf_fwd) - 1] = '\0';
                for (char *q = sf_fwd; *q; ++q) if (*q == '\\') *q = '/';
            }

            g_ai.rec_len = 0;
            g_ai.ko_tail_active = false;
            g_ai.ko_tail_frames = 0;
            g_ai.rec_active = true;
            int rec_brains[4];
            for (int i = 0; i < 4; ++i) {
                if (!g_ai.match_from_builder) {
                    if (slots[i] == 0) rec_brains[i] = BRAIN_NONE;
                    else {
                        int pp = g_ai.live_slot_pad_port[i];
                        if (pp >= 0 && pp < 4) rec_brains[i] = g_ai.live_ai_port[pp] ? BRAIN_AI : BRAIN_HUMAN;
                        else rec_brains[i] = BRAIN_ROM_CPU;
                    }
                } else {
                    rec_brains[i] = g_ai.slot_brain[i] & 3;
                }
            }
            static const char *BNAMES[4] = { "none", "human", "ai", "rom_cpu" };
            snprintf(payload, sizeof(payload),
                     "{\"type\":\"match_start\",\"anchor\":\"%s\",\"state_file\":\"%s\",\"mode\":\"%s\","
                     "\"slots\":[%d,%d,%d,%d],\"teams\":[%d,%d,%d,%d],\"stage\":%u,\"ai_p1\":%s,\"ai_p2\":%s,"
                     "\"flexible_roster\":%s,\"rec_ports\":%d,\"rom_diff\":%d,"
                     "\"slot_brains\":[\"%s\",\"%s\",\"%s\",\"%s\"],"
                     "\"slot_badges\":[\"%s\",\"%s\",\"%s\",\"%s\"],"
                     "\"ai_ports\":[%s,%s,%s,%s]}",
                     saved_st ? "gpgx_savestate" : "direct_build", sf_fwd, inf_mode,
                     slots[0], slots[1], slots[2], slots[3],
                     teams[0], teams[1], teams[2], teams[3], (unsigned)st,
                     g_ai.live_ai_port[0] ? "true" : "false", g_ai.live_ai_port[1] ? "true" : "false",
                     g_ai.flexible_roster ? "true" : "false", g_ai.rec_ports, g_ai.rom_diff,
                     BNAMES[rec_brains[0] & 3], BNAMES[rec_brains[1] & 3],
                     BNAMES[rec_brains[2] & 3], BNAMES[rec_brains[3] & 3],
                     g_ai.live_slot_badge[0], g_ai.live_slot_badge[1], g_ai.live_slot_badge[2], g_ai.live_slot_badge[3],
                     g_ai.live_ai_port[0] ? "true" : "false", g_ai.live_ai_port[1] ? "true" : "false",
                     g_ai.live_ai_port[2] ? "true" : "false", g_ai.live_ai_port[3] ? "true" : "false");
            if (!ai_send_recv(payload, resp, sizeof(resp))) return false;
        }

        if (!playable) {
            for (int p = 0; p < 4; ++p)
                if (g_ai.live_ai_port[p]) g_pad_mask[p] = 0;
            if (cur_x0 > 0) g_ai.intro_frames++;
            if (g_ai.rec_active && g_ai.rec_len >= 64) {
                ai_flush_rec_json(rec_s, sizeof(rec_s));
                snprintf(payload, sizeof(payload), "{\"type\":\"rec_chunk\",\"rec\":%s}", rec_s);
                if (!ai_send_recv(payload, resp, sizeof(resp))) return false;
            }
        } else if (yyh_is_game_paused(vdp.work_ram)) {
            /* In-game PAUSE (0xFFF550 bit 7): freeze neural AI state cleanly without hammering TCP on frozen WRAM! */
            g_ai.q_idx = 5;
            memset(g_ai.q_pad, 0, sizeof(g_ai.q_pad));
            for (int p = 0; p < 4; ++p)
                if (g_ai.live_ai_port[p]) g_pad_mask[p] = 0;
            if (g_ai.rec_active && g_ai.rec_len >= 64) {
                ai_flush_rec_json(rec_s, sizeof(rec_s));
                snprintf(payload, sizeof(payload), "{\"type\":\"rec_chunk\",\"rec\":%s}", rec_s);
                if (!ai_send_recv(payload, resp, sizeof(resp))) return false;
            }
        } else {
            g_ai.battle_frames++;
            if (ai_any_port_ai()) {
                if (g_ai.q_idx >= 4) {
                    ai_flush_rec_json(rec_s, sizeof(rec_s));
                    snprintf(payload, sizeof(payload),
                             "{\"type\":\"step\",\"frame\":%llu,\"ai_p1\":%s,\"ai_p2\":%s,"
                             "\"ai_ports\":[%s,%s,%s,%s],\"port_slots\":[%d,%d,%d,%d],\"vanilla_menu\":%s,"
                             "\"rec\":%s,\"fighters\":[%s],\"objects\":[%s]}",
                             (unsigned long long)g_ai.frame_counter,
                             g_ai.live_ai_port[0] ? "true" : "false",
                             g_ai.live_ai_port[1] ? "true" : "false",
                             g_ai.live_ai_port[0] ? "true" : "false",
                             g_ai.live_ai_port[1] ? "true" : "false",
                             g_ai.live_ai_port[2] ? "true" : "false",
                             g_ai.live_ai_port[3] ? "true" : "false",
                             g_ai.live_port_target_slot[0],
                             g_ai.live_port_target_slot[1],
                             g_ai.live_port_target_slot[2],
                             g_ai.live_port_target_slot[3],
                             g_ai.match_from_builder ? "false" : "true",
                             rec_s, f_json, o_json);
                    if (!ai_send_recv(payload, resp, sizeof(resp))) return false;
                    if (strstr(resp, "\"quit\":true")) return false;
                    static const char *PKEYS[4] = { "p1", "p2", "p3", "p4" };
                    for (int p = 0; p < 4; ++p) {
                        if (!ai_parse_int4(resp, PKEYS[p], g_ai.q_pad[p]))
                            memset(g_ai.q_pad[p], 0, sizeof(g_ai.q_pad[p]));
                    }
                    char hud_tmp[256];
                    if (ai_parse_str(resp, "hud", hud_tmp, sizeof(hud_tmp)))
                        strncpy(g_ai.last_hud, hud_tmp, sizeof(g_ai.last_hud) - 1);
                    g_ai.q_idx = 0;
                }
                for (int p = 0; p < 4; ++p)
                    if (g_ai.live_ai_port[p]) g_pad_mask[p] = g_ai.q_pad[p][g_ai.q_idx];
                g_ai.q_idx++;
            } else if (g_ai.rec_active && g_ai.rec_len >= 32) {
                ai_flush_rec_json(rec_s, sizeof(rec_s));
                snprintf(payload, sizeof(payload), "{\"type\":\"rec_chunk\",\"rec\":%s}", rec_s);
                if (!ai_send_recv(payload, resp, sizeof(resp))) return false;
            }
        }
    } else {
        if (g_ai.was_in_battle) {
            g_ai.was_in_battle = false;
            g_ai.in_battle_frames = 0;
            g_ai.intro_frames = 0;
            g_ai.init_x0 = 0;
            g_ai.q_idx = 5;
            memset(g_ai.q_pad, 0, sizeof(g_ai.q_pad));
            if (nf >= 2) strncpy(g_ai.last_valid_fighters_json, f_json, sizeof(g_ai.last_valid_fighters_json) - 1);
            if (g_ai.rec_active && nf >= 2 && g_ai.test_frames <= 0) {
                g_ai.ko_tail_active = true;
                g_ai.ko_tail_frames = 0;
            } else {
                if (!ai_finalize_recording("round_end", (nf >= 2) ? f_json : g_ai.last_valid_fighters_json)) return false;
            }
        } else if (g_ai.ko_tail_active) {
            if (nf >= 2) {
                strncpy(g_ai.last_valid_fighters_json, f_json, sizeof(g_ai.last_valid_fighters_json) - 1);
                g_ai.ko_tail_frames++;
                if (g_ai.ko_tail_frames >= 120) {
                    if (!ai_finalize_recording("round_end", f_json)) return false;
                } else if (g_ai.rec_len >= 32) {
                    ai_flush_rec_json(rec_s, sizeof(rec_s));
                    snprintf(payload, sizeof(payload), "{\"type\":\"rec_chunk\",\"rec\":%s}", rec_s);
                    if (!ai_send_recv(payload, resp, sizeof(resp))) return false;
                }
            } else {
                if (!ai_finalize_recording("round_end", g_ai.last_valid_fighters_json)) return false;
            }
        }
    }
    return true;
}

static bool ai_tick_after_run(void) {
    g_ai.frame_counter++;
    if (g_ai.osd_toast_frames > 0) g_ai.osd_toast_frames--;
    if (g_ai.rec_active) {
        if (g_ai.rec_ports == 4 && g_ai.rec_len + 4 <= 4096) {
            g_ai.rec_buf[g_ai.rec_len++] = g_pad_mask[0];
            g_ai.rec_buf[g_ai.rec_len++] = g_pad_mask[1];
            g_ai.rec_buf[g_ai.rec_len++] = g_pad_mask[2];
            g_ai.rec_buf[g_ai.rec_len++] = g_pad_mask[3];
        } else if (g_ai.rec_ports != 4 && g_ai.rec_len + 2 <= 4096) {
            g_ai.rec_buf[g_ai.rec_len++] = g_pad_mask[0];
            g_ai.rec_buf[g_ai.rec_len++] = g_pad_mask[1];
        }
    }
    if (g_ai.test_frames > 0 && g_ai.battle_frames >= g_ai.test_frames) {
        if (g_ai.test_shot_out[0]) {
            render_frame_to_fbo();
            save_scene_png(g_ai.test_shot_out);
            if (g_stage_mod.active) {
                printf("[STAGE-MOD-VERIFY] id=%s base=%02d tex_b=%d tex_a=%d weather=%d gimmicks=%d triggers=%u bgm=%d\n",
                       g_stage_mod.id, g_stage_mod.base_stage_id,
                       g_stage_mod.tex_b ? 1 : 0, g_stage_mod.tex_a ? 1 : 0,
                       g_stage_mod.weather_type, g_stage_mod.gimmick_cnt,
                       (unsigned)g_stage_mod.trigger_count, g_stage_mod.bgm_frames > 0 ? 1 : 0);
            }
        }
        YYH_VdpState vdp;
        g_core.get_vdp_state(&vdp);
        static char f_json[4096], o_json[4096], rec_s[24576], payload[36000], resp[512];
        int nf = 0, teams = 0;
        ai_read_battle_json(&vdp, f_json, sizeof(f_json), o_json, sizeof(o_json), &nf, &teams);
        g_ai.rec_active = false;
        ai_flush_rec_json(rec_s, sizeof(rec_s));
        snprintf(payload, sizeof(payload), "{\"type\":\"done\",\"battle_frames\":%d,\"rec\":%s,\"fighters\":[%s]}",
                 g_ai.battle_frames, rec_s, (nf >= 2) ? f_json : g_ai.last_valid_fighters_json);
        ai_send_recv(payload, resp, sizeof(resp));
        g_ai.done_requested = true;
        return false;
    }
    return true;
}

static uint8_t *load_file_u8(const char *path, size_t *out_sz);

static int run_replay_player(SDL_Window *win, int init_w, int init_h, double target_fps, bool headless_run) {
    size_t raw_sz = 0;
    uint8_t *raw = load_file_u8(g_ai.replay_file_utf8, &raw_sz);
    size_t stride = (g_ai.rec_ports == 4) ? 8u : 4u;
    if (!raw || raw_sz < stride) {
        fprintf(stderr, "[YYH-HD] Failed loading replay file: %s\n", g_ai.replay_file_utf8);
        free(raw);
        return 1;
    }
    size_t total_frames = raw_sz / stride;

    uint8_t *start_state = NULL;
    size_t   start_state_sz = 0;
    bool use_start_state = false;
    if (g_ai.replay_start_state_utf8[0]) {
        start_state = load_file_u8(g_ai.replay_start_state_utf8, &start_state_sz);
        if (start_state && start_state_sz > 0) use_start_state = true;
    }
    if (!use_start_state) {
        if (!ai_ensure_builder_state()) {
            fprintf(stderr, "[YYH-HD] Failed preparing builder state for HD replay.\n");
            free(raw);
            return 1;
        }
    }

    bool is_verify = (g_ai.replay_verify_out_utf8[0] != '\0');
    bool paused = false, finished = false, running = true;
    size_t idx = 0;
    int drop_cnt = 0;
    int round_patch_frames = 0;
    int shot_idx = 1;

    /* Helper lambda-style restart */
    #define REPLAY_RESTART() do { \
        if (use_start_state) { \
            g_core.unserialize(start_state, start_state_sz); \
            round_patch_frames = 24; \
        } else { \
            g_ai.record_replay = false; \
            ai_direct_build_match(false); \
            round_patch_frames = 0; \
        } \
        memset(g_shadow_slots, 0, sizeof(g_shadow_slots)); \
        winmm_audio_reset(); \
        idx = 0; finished = false; paused = false; \
    } while (0)

    /* Optional offline 60fps 1280x768 RGB24->ffmpeg + raw PCM stereo capture (zero overhead when unset) */
    char cap_vid_u8[YYH_PATH_MAX] = { 0 };
    char cap_aud_u8[YYH_PATH_MAX] = { 0 };
    bool has_cap_vid = yyh_getenv_utf8("YYH_CAPTURE_VIDEO_OUT", cap_vid_u8, sizeof(cap_vid_u8));
    bool has_cap_aud = yyh_getenv_utf8("YYH_CAPTURE_AUDIO_OUT", cap_aud_u8, sizeof(cap_aud_u8));
    FILE *cap_vid_pipe = NULL;
    uint8_t *cap_rgb = NULL;
    g_cap_active = false;
    g_cap_audio_frames = 0;
    if (has_cap_vid) {
        char cmd_u8[2048];
        snprintf(cmd_u8, sizeof(cmd_u8),
                 "ffmpeg -y -loglevel error -f rawvideo -pix_fmt rgb24 -s %dx%d -r %.6f -i - "
                 "-vf vflip -c:v libx264 -preset fast -crf 17 -pix_fmt yuv420p \"%s\"",
                 VIRT_W, VIRT_H, target_fps, cap_vid_u8);
        cap_vid_pipe = yyh_popen_write_utf8(cmd_u8);
        if (cap_vid_pipe) {
            cap_rgb = (uint8_t *)malloc((size_t)VIRT_W * VIRT_H * 3);
            fprintf(stderr, "[YYH-CAP] Piping %dx%d @ %.6f fps -> %s\n", VIRT_W, VIRT_H, target_fps, cap_vid_u8);
        } else {
            fprintf(stderr, "[YYH-CAP] Failed to open ffmpeg pipe!\n");
        }
    }
    if (has_cap_aud) {
        g_cap_pcm = yyh_fopen_utf8(cap_aud_u8, "wb");
    }

    REPLAY_RESTART();
    if (g_cap_pcm) g_cap_active = true;

    uint64_t freq = g_sdl.GetPerformanceFrequency();
    double frame_sec = 1.0 / target_fps;
    uint64_t next_tick = g_sdl.GetPerformanceCounter();
    uint64_t title_t0 = next_tick;

    while (running) {
        SDL_Event ev;
        while (g_sdl.PollEvent(&ev)) {
            if (ev.type == SDL_QUIT) {
                running = false;
            } else if (ev.type == SDL_KEYDOWN && !ev.key.repeat) {
                int sc = ev.key.keysym.scancode;
                bool alt  = (ev.key.keysym.mod & 0x0300) != 0;
                bool ctrl = (ev.key.keysym.mod & 0x00C0) != 0;
                if (sc == SDL_SCANCODE_ESCAPE) {
                    running = false;
                } else if (sc == SDL_SCANCODE_SPACE && !finished) {
                    paused = !paused;
                    if (paused) winmm_audio_reset();
                    else next_tick = g_sdl.GetPerformanceCounter();
                } else if (sc == SDL_SCANCODE_F5) {
                    REPLAY_RESTART();
                    next_tick = g_sdl.GetPerformanceCounter();
                } else if (sc == SDL_SCANCODE_F1) {
                    g_render_mode = (g_render_mode + 1) % 3;
                } else if (sc == SDL_SCANCODE_F2) {
                    g_bloom_enable = !g_bloom_enable;
                } else if (sc == SDL_SCANCODE_F3) {
                    g_shadow_enable = !g_shadow_enable;
                } else if (sc == SDL_SCANCODE_F4) {
                    g_hud_enable = !g_hud_enable;
                } else if (sc == SDL_SCANCODE_F6) {
                    g_sprite_cel_hd = !g_sprite_cel_hd;
                } else if (sc == SDL_SCANCODE_F7) {
                    if (ctrl) {
                        reload_hd_mod_packs();
                    } else if (g_l4_char_cnt > 0) {
                        g_l4_enable = !g_l4_enable;
                        printf("[YYH-HD] Modular L4 Fighters: %s\n", g_l4_enable ? "ON" : "OFF");
                    }
                } else if (sc == SDL_SCANCODE_F8 && ctrl) {
                    g_hd_inspector = !g_hd_inspector;
                    printf("[YYH-HD] HD Frame Inspector: %s\n", g_hd_inspector ? "ON" : "OFF");
                } else if (sc == SDL_SCANCODE_F10) {
                    g_debug_hitboxes = !g_debug_hitboxes;
                    printf("[YYH-HD] Debug Hitboxes: %s\n", g_debug_hitboxes ? "ON" : "OFF");
                } else if (sc == SDL_SCANCODE_F11 || (alt && sc == SDL_SCANCODE_RETURN)) {
                    g_fullscreen = !g_fullscreen;
                    g_sdl.SetWindowFullscreen(win, g_fullscreen ? SDL_WINDOW_FULLSCREEN_DESKTOP : 0);
                } else if (sc == SDL_SCANCODE_F12) {
                    char sfn[MAX_PATH];
                    snprintf(sfn, sizeof(sfn), "yyh_hd_replay_%03d.png", shot_idx++);
                    if (save_scene_png(sfn)) printf("[YYH-HD] Saved HD replay screenshot: %s\n", sfn);
                }
            }
        }

        if (!paused && !finished) {
            YYH_VdpState vdp;
            g_core.get_vdp_state(&vdp);
            FighterInfo fi[4];
            int nf = parse_fighters(vdp.work_ram, fi);
            if (!use_start_state && nf >= 2) {
                if (g_ai.flexible_roster) {
                    static const uint32_t SB[4] = { 0x8400, 0x8800, 0x8C00, 0x9000 };
                    for (int s = 0; s < 4; ++s) {
                        if (ram_u16(vdp.work_ram, SB[s] + 0x04) != 0x0100) continue;
                        int pp = g_ai.slot_pad_port[s];
                        uint8_t want_ctrl = (pp >= 0 && pp < 4) ? (uint8_t)pp : 0xFFu;
                        if (ram_u8(vdp.work_ram, SB[s] + 0x76) != want_ctrl)
                            ram_write_u8(vdp.work_ram, SB[s] + 0x76, want_ctrl);
                    }
                } else {
                    if (g_ai.ai_p2 && ram_u16(vdp.work_ram, 0x9004) == 0x0100 && ram_u8(vdp.work_ram, 0x9076) != 1)
                        ram_write_u8(vdp.work_ram, 0x9076, 1);
                    if (g_ai.ai_p1 && ram_u16(vdp.work_ram, 0x8404) == 0x0100 && ram_u8(vdp.work_ram, 0x8476) != 0)
                        ram_write_u8(vdp.work_ram, 0x8476, 0);
                }
            }
            if (!use_start_state) {
                if (nf == 4 && (g_ai.flexible_roster || strcmp(g_ai.mode, "1v3") == 0 || strcmp(g_ai.mode, "2v2") == 0 || strcmp(g_ai.mode, "ffa") == 0)) {
                    if (round_patch_frames < 24) {
                        if (g_ai.flexible_roster) {
                            static const uint32_t SB[4] = { 0x8400, 0x8800, 0x8C00, 0x9000 };
                            for (int s = 0; s < 4; ++s) {
                                uint8_t tm = (g_ai.slot_team[s] > 0) ? (uint8_t)g_ai.slot_team[s]
                                           : (strcmp(g_ai.mode, "ffa") == 0 ? (uint8_t)(s + 1)
                                           : (strcmp(g_ai.mode, "2v2") == 0 ? (uint8_t)(s < 2 ? 1 : 2)
                                           : (uint8_t)(s == 0 ? 1 : 2)));
                                ram_write_u8(vdp.work_ram, SB[s] + 0x6F, tm);
                            }
                        } else if (strcmp(g_ai.mode, "1v3") == 0) {
                            ram_write_u8(vdp.work_ram, 0x846F, 1); ram_write_u8(vdp.work_ram, 0x886F, 2);
                            ram_write_u8(vdp.work_ram, 0x8C6F, 2); ram_write_u8(vdp.work_ram, 0x906F, 2);
                        } else if (strcmp(g_ai.mode, "ffa") == 0) {
                            ram_write_u8(vdp.work_ram, 0x846F, 1); ram_write_u8(vdp.work_ram, 0x886F, 2);
                            ram_write_u8(vdp.work_ram, 0x8C6F, 3); ram_write_u8(vdp.work_ram, 0x906F, 4);
                        } else {
                            ram_write_u8(vdp.work_ram, 0x846F, 1); ram_write_u8(vdp.work_ram, 0x906F, 1);
                            ram_write_u8(vdp.work_ram, 0x886F, 2); ram_write_u8(vdp.work_ram, 0x8C6F, 2);
                        }
                        round_patch_frames++;
                    }
                } else {
                    round_patch_frames = 0;
                }
            }

            if (idx < total_frames) {
                size_t off = idx * stride;
                g_override_input = true;
                g_override_mask[0] = (uint16_t)(raw[off]     | ((uint16_t)raw[off + 1] << 8));
                g_override_mask[1] = (uint16_t)(raw[off + 2] | ((uint16_t)raw[off + 3] << 8));
                if (stride == 8u) {
                    g_override_mask[2] = (uint16_t)(raw[off + 4] | ((uint16_t)raw[off + 5] << 8));
                    g_override_mask[3] = (uint16_t)(raw[off + 6] | ((uint16_t)raw[off + 7] << 8));
                } else {
                    g_override_mask[2] = 0;
                    g_override_mask[3] = 0;
                }
                g_core.run();
                if (g_stage_mod.active) {
                    stage_mod_tick_mechanics();
                }
                idx++;
                {
                    const char *dump_dir = getenv("YYH_DUMP_REPLAY_DIR");
                    if (dump_dir && dump_dir[0]) {
                        YYH_VdpState dv;
                        g_core.get_vdp_state(&dv);
                        int dhp4[4], dsp4[4], dp1h = 0, dp1s = 0, dp2h = 0, dp2s = 0;
                        bool dsl4[4];
                        bool hw4 = measure_window_hud_4p(&dv, dhp4, dsp4, dsl4);
                        bool hw2 = !hw4 && measure_window_hud_bars(&dv, &dp1h, &dp1s, &dp2h, &dp2s);
                        bool is_drop = (idx > 280 && !hw2 && !hw4);
                        if (is_drop) drop_cnt++;
                        if ((is_drop && drop_cnt <= 5) || idx == 300 || idx == 315 || idx == 886 || idx == 887 || idx == 888 || idx == 1200 || idx == 1215 || idx == 1230 || idx == 1245 || idx == 1265 || idx == total_frames) {
                            render_frame_to_fbo();
                            char pbuf[512];
                            snprintf(pbuf, sizeof(pbuf), "%s/hd_f%04zu%s.png", dump_dir, idx, is_drop ? "_DROP" : "");
                            save_scene_png(pbuf);
                            snprintf(pbuf, sizeof(pbuf), "%s/native_f%04zu%s.png", dump_dir, idx, is_drop ? "_DROP" : "");
                            stbi_write_png(pbuf, MD_W, MD_H, 3, g_native_rgb, MD_W * 3);
                            fprintf(stderr, "[YYH-DIAG] f=%zu drop=%d hw2=%d hw4=%d p1=(%d,%d) p2=(%d,%d) ntab=0x%04X ntbb=0x%04X ntwb=0x%04X reg17=0x%02X reg18=0x%02X vs_a=%u vs_b=%u\n",
                                    idx, is_drop ? 1 : 0, hw2 ? 1 : 0, hw4 ? 1 : 0, dp1h, dp1s, dp2h, dp2s,
                                    dv.ntab, dv.ntbb, dv.ntwb, dv.reg[17], dv.reg[18],
                                    (*(const uint16_t *)(dv.vsram + 0)) & 0x3FFu, (*(const uint16_t *)(dv.vsram + 2)) & 0x3FFu);
                        }
                    }
                }
                if (cap_vid_pipe && cap_rgb) {
                    render_frame_to_fbo();
                    glBindFramebuffer(GL_FRAMEBUFFER, g_fbo_scene);
                    glPixelStorei(GL_PACK_ALIGNMENT, 1);
                    glReadPixels(0, 0, VIRT_W, VIRT_H, GL_RGB, GL_UNSIGNED_BYTE, cap_rgb);
                    glBindFramebuffer(GL_FRAMEBUFFER, 0);
                    fwrite(cap_rgb, 1, (size_t)VIRT_W * VIRT_H * 3, cap_vid_pipe);
                }
            } else {
                g_cap_active = false;
                g_override_mask[0] = 0; g_override_mask[1] = 0; g_override_mask[2] = 0; g_override_mask[3] = 0;
                finished = true;
                winmm_audio_reset();
                if (is_verify) {
                    if (g_ai.test_shot_out[0]) {
                        render_frame_to_fbo();
                        save_scene_png(g_ai.test_shot_out);
                    }
                    static char f_json[4096], o_json[4096];
                    int nf = 0, teams = 0;
                    g_core.get_vdp_state(&vdp);
                    ai_read_battle_json(&vdp, f_json, sizeof(f_json), o_json, sizeof(o_json), &nf, &teams);
                    FILE *vf = fopen_utf8_or_acp(g_ai.replay_verify_out_utf8, "wb");
                    if (vf) {
                        fprintf(vf,
                                "{\"total_frames\":%zu,\"fighters\":[%s],\"l4_hits\":[%s,%s,%s,%s],\"stage_mod\":%s,"
                                "\"custom_stage\":{\"active\":%s,\"id\":\"%s\",\"base_stage_id\":%d,\"tex_b\":%s,\"tex_a\":%s,"
                                "\"weather\":%d,\"gimmicks\":%d,\"triggers\":%u,\"bgm\":%s}}",
                                total_frames, f_json,
                                g_hd_insp[0].l4_hit ? "true" : "false",
                                g_hd_insp[1].l4_hit ? "true" : "false",
                                g_hd_insp[2].l4_hit ? "true" : "false",
                                g_hd_insp[3].l4_hit ? "true" : "false",
                                ((g_stage_mod.active && g_stage_mod.tex_b && g_stage_mod.tex_a) ||
                                 (g_active_stage_idx >= 0 && g_active_stage_idx < 8 && g_stage_has_mod[g_active_stage_idx])) ? "true" : "false",
                                g_stage_mod.active ? "true" : "false",
                                g_stage_mod.id,
                                g_stage_mod.base_stage_id,
                                g_stage_mod.tex_b ? "true" : "false",
                                g_stage_mod.tex_a ? "true" : "false",
                                g_stage_mod.weather_type,
                                g_stage_mod.gimmick_cnt,
                                (unsigned)g_stage_mod.trigger_count,
                                g_stage_mod.bgm_frames > 0 ? "true" : "false");
                        fclose(vf);
                    }
                    running = false;
                } else if (cap_vid_pipe) {
                    running = false;
                }
            }
        }

        if (!cap_vid_pipe && (!headless_run || (idx % 30 == 0))) {
            render_frame_to_fbo();
            if (!headless_run) {
                int ww = init_w, wh = init_h;
                get_gl_drawable_size(win, &ww, &wh);
                present_fbo_to_window(ww, wh);
                g_sdl.GL_SwapWindow(win);
            }
        }

        if (!headless_run) {
            if (paused || finished) {
                g_sdl.Delay(16);
                next_tick = g_sdl.GetPerformanceCounter();
            } else {
                next_tick += (uint64_t)llround(frame_sec * (double)freq);
                uint64_t now = g_sdl.GetPerformanceCounter();
                if (now < next_tick) {
                    double rem_ms = (double)(next_tick - now) * 1000.0 / (double)freq;
                    if (rem_ms > 2.0) g_sdl.Delay((uint32_t)(rem_ms - 1.5));
                    while (g_sdl.GetPerformanceCounter() < next_tick) {}
                } else if ((double)(now - next_tick) / (double)freq > 0.1) {
                    next_tick = now;
                }
            }
            double dt = (double)(g_sdl.GetPerformanceCounter() - title_t0) / (double)freq;
            if (dt >= 0.25) {
                const char *hd_lbl = (g_l4_char_cnt > 0 && g_l4_enable)
                                     ? ((g_mod_stage_cnt > 0) ? "L4+L3 Mod HD" : "L4 Mod + Proc HD")
                                     : ((g_mod_stage_cnt > 0) ? "L3 Mod HD-2D" : "Procedural HD-2D");
                const char *ml[3] = { hd_lbl, "Sony PVM CRT", "MD Raw" };
                int cur_s = (int)(idx / 60), tot_s = (int)(total_frames / 60);
                char title[256];
                snprintf(title, sizeof(title),
                         "YYH HD-2D REPLAY %02d:%02d/%02d:%02d %s | %s | [Space]Pause [F5]Restart [F1]Mode [Alt+Enter]Full",
                         cur_s / 60, cur_s % 60, tot_s / 60, tot_s % 60,
                         finished ? "[DONE]" : (paused ? "[PAUSED]" : ""),
                         ml[g_render_mode]);
                g_sdl.SetWindowTitle(win, title);
                title_t0 = g_sdl.GetPerformanceCounter();
            }
        }
    }

    #undef REPLAY_RESTART
    g_cap_active = false;
    if (cap_vid_pipe) {
        yyh_pclose(cap_vid_pipe);
        cap_vid_pipe = NULL;
    }
    if (g_cap_pcm) {
        fclose(g_cap_pcm);
        g_cap_pcm = NULL;
        if (has_cap_aud) {
            char hz_u8[YYH_PATH_MAX + 16];
            snprintf(hz_u8, sizeof(hz_u8), "%s.hz", cap_aud_u8);
            FILE *hzf = yyh_fopen_utf8(hz_u8, "wb");
            if (hzf) {
                fprintf(hzf, "%d %.6f %zu %zu %d\n", g_cap_audio_hz, target_fps, idx, g_cap_audio_frames, drop_cnt);
                fclose(hzf);
            }
        }
        fprintf(stderr, "[YYH-CAP] Done: frames=%zu drops=%d audio_samples=%zu hz=%d fps=%.6f\n",
                idx, drop_cnt, g_cap_audio_frames, g_cap_audio_hz, target_fps);
    }
    free(cap_rgb);
    g_override_input = false;
    free(start_state);
    free(raw);
    return 0;
}

/* ============================================================================
 * YYH-NET v1: Real-Time 60fps Deterministic Rollback Netplay Session
 * ==========================================================================*/
static void net_save_stage_snap(NetStageModSnap *out) {
    out->was_battle      = g_stage_mod.was_battle;
    out->round_frame     = g_stage_mod.round_frame;
    out->calibrated      = g_stage_mod.calibrated;
    out->arena_center_wx = g_stage_mod.arena_center_wx;
    out->arena_half_w    = g_stage_mod.arena_half_w;
    out->cam_world_x     = g_stage_mod.cam_world_x;
    out->strike_flash    = g_stage_mod.strike_flash;
    out->trigger_count   = g_stage_mod.trigger_count;
    memcpy(out->hp_acc,    g_stage_mod.hp_acc,    sizeof(out->hp_acc));
    memcpy(out->sp_acc,    g_stage_mod.sp_acc,    sizeof(out->sp_acc));
    memcpy(out->wind_acc,  g_stage_mod.wind_acc,  sizeof(out->wind_acc));
    memcpy(out->pad_cd,    g_stage_mod.pad_cd,    sizeof(out->pad_cd));
    memcpy(out->strike_cd, g_stage_mod.strike_cd, sizeof(out->strike_cd));
    for (int i = 0; i < STAGE_MOD_MAX_GIMMICKS && i < 8; ++i) {
        out->gim_active[i]        = g_stage_mod.gimmicks[i].active_now;
        out->gim_telegraph[i]     = g_stage_mod.gimmicks[i].telegraph_now;
        out->gim_telegraph_pct[i] = g_stage_mod.gimmicks[i].telegraph_pct;
    }
}

static void net_load_stage_snap(const NetStageModSnap *in) {
    g_stage_mod.was_battle      = in->was_battle;
    g_stage_mod.round_frame     = in->round_frame;
    g_stage_mod.calibrated      = in->calibrated;
    g_stage_mod.arena_center_wx = in->arena_center_wx;
    g_stage_mod.arena_half_w    = in->arena_half_w;
    g_stage_mod.cam_world_x     = in->cam_world_x;
    g_stage_mod.strike_flash    = in->strike_flash;
    g_stage_mod.trigger_count   = in->trigger_count;
    memcpy(g_stage_mod.hp_acc,    in->hp_acc,    sizeof(in->hp_acc));
    memcpy(g_stage_mod.sp_acc,    in->sp_acc,    sizeof(in->sp_acc));
    memcpy(g_stage_mod.wind_acc,  in->wind_acc,  sizeof(in->wind_acc));
    memcpy(g_stage_mod.pad_cd,    in->pad_cd,    sizeof(in->pad_cd));
    memcpy(g_stage_mod.strike_cd, in->strike_cd, sizeof(in->strike_cd));
    for (int i = 0; i < STAGE_MOD_MAX_GIMMICKS && i < 8; ++i) {
        g_stage_mod.gimmicks[i].active_now    = in->gim_active[i];
        g_stage_mod.gimmicks[i].telegraph_now = in->gim_telegraph[i];
        g_stage_mod.gimmicks[i].telegraph_pct = in->gim_telegraph_pct[i];
    }
}

static void net_reset_stage_live(void) {
    g_stage_mod.was_battle = false;
    g_stage_mod.round_frame = 0;
    g_stage_mod.calibrated = false;
    g_stage_mod.arena_center_wx = 160.0f;
    g_stage_mod.arena_half_w = 160.0f;
    g_stage_mod.cam_world_x = 0.0f;
    g_stage_mod.strike_flash = 0.0f;
    g_stage_mod.trigger_count = 0;
    memset(g_stage_mod.hp_acc, 0, sizeof(g_stage_mod.hp_acc));
    memset(g_stage_mod.sp_acc, 0, sizeof(g_stage_mod.sp_acc));
    memset(g_stage_mod.wind_acc, 0, sizeof(g_stage_mod.wind_acc));
    memset(g_stage_mod.pad_cd, 0, sizeof(g_stage_mod.pad_cd));
    memset(g_stage_mod.strike_cd, 0, sizeof(g_stage_mod.strike_cd));
}

static bool net_build_round_state(void) {
    /* Configure g_ai deterministically from g_net.cfg — ZERO rand() or local clock dependence! */
    strncpy(g_ai.mode, g_net.cfg.mode, sizeof(g_ai.mode) - 1);
    g_ai.flexible_roster = true;
    g_ai.rec_ports = 4;
    bool has_rom_cpu = (g_net.cfg.rom_cpu_mask != 0);
    g_ai.rom_diff = (has_rom_cpu && g_net.cfg.rom_cpu_diff >= 0) ? g_net.cfg.rom_cpu_diff : 6;
    g_ai.stage = g_net.cfg.stage;
    g_ai.record_replay = false;
    g_ai.s0 = g_net.cfg.slots[0];
    g_ai.s1 = g_net.cfg.slots[1];
    g_ai.s2 = g_net.cfg.slots[2];
    g_ai.s3 = g_net.cfg.slots[3];
    for (int s = 0; s < 4; ++s) {
        g_ai.slot_team[s] = g_net.cfg.teams[s];
        g_ai.slot_brain[s] = BRAIN_NONE;
        g_ai.slot_pad_port[s] = -1;
        g_ai.ai_port[s] = false;
    }
    if (g_net.cfg.player_count == 2) {
        if (net_is_rom_cpu_seat(0)) {
            g_ai.slot_brain[0] = BRAIN_ROM_CPU; g_ai.slot_pad_port[0] = -1;
        } else {
            g_ai.slot_brain[0] = BRAIN_HUMAN;   g_ai.slot_pad_port[0] = 0;
        }
        if (net_is_rom_cpu_seat(1)) {
            g_ai.slot_brain[3] = BRAIN_ROM_CPU; g_ai.slot_pad_port[3] = -1;
        } else {
            g_ai.slot_brain[3] = BRAIN_HUMAN;   g_ai.slot_pad_port[3] = 1;
        }
        if (g_ai.slot_team[0] <= 0) g_ai.slot_team[0] = 1;
        if (g_ai.slot_team[3] <= 0) g_ai.slot_team[3] = 4;
    } else {
        for (int s = 0; s < 4; ++s) {
            if (net_is_rom_cpu_seat(s)) {
                g_ai.slot_brain[s] = BRAIN_ROM_CPU;
                g_ai.slot_pad_port[s] = -1;
            } else {
                g_ai.slot_brain[s] = BRAIN_HUMAN;
                g_ai.slot_pad_port[s] = s;
            }
            if (g_ai.slot_team[s] <= 0) {
                if (strcmp(g_net.cfg.mode, "ffa") == 0) g_ai.slot_team[s] = s + 1;
                else if (strcmp(g_net.cfg.mode, "1v3") == 0) g_ai.slot_team[s] = (s == 0) ? 1 : 2;
                else g_ai.slot_team[s] = (s < 2) ? 1 : 2;
            }
        }
    }
    if (!g_ai.builder_state_buf) {
        if (g_net.cfg.state_dir_utf8[0])
            strncpy(g_ai.state_dir_utf8, g_net.cfg.state_dir_utf8, sizeof(g_ai.state_dir_utf8) - 1);
        if (!ai_ensure_builder_state()) return false;
    }
    g_av_enable_mask = 3;
    if (!ai_direct_build_match(false)) return false;
    g_net.round_frame = 0;
    g_net.was_in_battle = false;
    net_reset_stage_live();
    return true;
}

static bool net_save_slot(int32_t frame) {
    NetStateSlot *sl = &g_net.ring[frame & YYH_NET_RING_MASK];
    if (!sl->core_state) return false;
    if (!g_core.serialize(sl->core_state, g_savestate_sz)) return false;
    if (g_core.save_ext_state) g_core.save_ext_state(&sl->core_ext);
    net_save_stage_snap(&sl->stage_snap);
    sl->frame = frame;
    sl->round_frame = g_net.round_frame;
    sl->was_in_battle = g_net.was_in_battle;
    sl->valid = true;
    return true;
}

static bool net_load_slot(int32_t frame) {
    NetStateSlot *sl = &g_net.ring[frame & YYH_NET_RING_MASK];
    if (!sl->valid || sl->frame != frame || !sl->core_state) {
        fprintf(stderr, "[YYH-NET] Missing rollback state for frame %d (slot has %d)!\n", frame, sl->frame);
        return false;
    }
    if (!g_core.unserialize(sl->core_state, g_savestate_sz)) return false;
    if (g_core.load_ext_state) g_core.load_ext_state(&sl->core_ext);
    net_load_stage_snap(&sl->stage_snap);
    g_net.round_frame = sl->round_frame;
    g_net.was_in_battle = sl->was_in_battle;
    return true;
}

static void net_capture_battle_snap(int32_t frame, NetBattleSnap *out) {
    YYH_VdpState vdp;
    g_core.get_vdp_state(&vdp);
    memset(out, 0, sizeof(*out));
    out->frame = frame;
    if (!vdp.work_ram) return;

    static const uint32_t SB[4] = { 0x8400, 0x8800, 0x8C00, 0x9000 };
    bool team_seen[16] = { false };
    int alive_teams = 0, last_alive_team = 0, nf = 0;
    for (int i = 0; i < 4; ++i) {
        uint32_t base = SB[i];
        if (ram_u16(vdp.work_ram, base + 0x04) != 0x0100) continue;
        uint8_t tm = ram_u8(vdp.work_ram, base + 0x6F);
        uint16_t cid = ram_u16(vdp.work_ram, base + 0x20);
        if (!(tm > 0 && cid >= 14 && cid <= 34 && (cid & 1) == 0)) continue;
        int16_t hp = ram_i16(vdp.work_ram, base + 0x78);
        out->hp[i] = hp;
        out->team[i] = (int)tm;
        nf++;
        if (hp >= 0 && tm < 16 && !team_seen[tm]) {
            team_seen[tm] = true;
            alive_teams++;
            last_alive_team = (int)tm;
        }
    }
    out->nf = nf;
    out->alive_teams = alive_teams;
    out->alive_team_id = (alive_teams == 1) ? last_alive_team : 0;
    out->in_battle = (nf >= 2 && alive_teams >= 2);
    out->wram_hash = net_fnv1a_64(vdp.work_ram, 65536);
}

static void net_step_one_frame(int32_t frame, bool is_rollback_frame, bool headless_run) {
    uint64_t t0 = net_now_us();
    net_ensure_hist_slot(frame);
    NetFrameInput *fi = &g_net.hist[frame & YYH_NET_HIST_MASK];

    uint16_t masks[4] = { 0, 0, 0, 0 };
    for (int p = 0; p < g_net.cfg.player_count; ++p) {
        if (net_is_rom_cpu_seat(p)) {
            masks[p] = 0u;
        } else {
            masks[p] = fi->confirmed[p] ? fi->input[p] : net_predict_input(frame, p);
        }
        fi->sim_input[p] = masks[p];
    }

    /* Deterministic slot control & team lock (first 24 frames in PvP rollback; continuous if ROM CPU active or Local-AI) */
    YYH_VdpState vdp;
    g_core.get_vdp_state(&vdp);
    bool has_rom_cpu = (g_net.cfg.rom_cpu_mask != 0);
    bool enforce_ctrl = (g_net.round_frame < 24) || (g_net.cfg.transport == NET_TRANSPORT_LOCAL_AI) || has_rom_cpu;
    if (vdp.work_ram && enforce_ctrl) {
        static const uint32_t SB[4] = { 0x8400, 0x8800, 0x8C00, 0x9000 };
        for (int s = 0; s < 4; ++s) {
            if (ram_u16(vdp.work_ram, SB[s] + 0x04) != 0x0100) continue;
            int pp = g_ai.slot_pad_port[s];
            uint8_t want_ctrl = (pp >= 0 && pp < 4) ? (uint8_t)pp : 0xFFu;
            if (ram_u8(vdp.work_ram, SB[s] + 0x76) != want_ctrl)
                ram_write_u8(vdp.work_ram, SB[s] + 0x76, want_ctrl);
            if (g_net.round_frame < 24 && g_net.cfg.player_count == 4 && g_ai.slot_team[s] > 0)
                ram_write_u8(vdp.work_ram, SB[s] + 0x6F, (uint8_t)g_ai.slot_team[s]);
        }
        if (has_rom_cpu && g_net.cfg.rom_cpu_diff >= 0) {
            if (ram_u8(vdp.work_ram, 0xFF13) != (uint8_t)g_net.cfg.rom_cpu_diff)
                ram_write_u8(vdp.work_ram, 0xFF13, (uint8_t)g_net.cfg.rom_cpu_diff);
        }
    }

    /* Intentional cheat/tamper fault injection for automated desync verification */
    if (g_net.cfg.sim_tamper_frame > 0 && frame == g_net.cfg.sim_tamper_frame && vdp.work_ram) {
        ram_write_i16(vdp.work_ram, 0x8478, 223);
        ram_write_u8(vdp.work_ram, 0x84B8, 0xFF);
    }

    g_override_input = true;
    g_override_mask[0] = masks[0];
    g_override_mask[1] = masks[1];
    g_override_mask[2] = masks[2];
    g_override_mask[3] = masks[3];

    /* Keep VDP scanline rendering enabled (g_av_enable_mask = 3) so VDP status bits stay 100%
     * bit-exact across rollback (~0.4ms/frame); only mute WinMM audio during rollback catch-up! */
    g_av_enable_mask = 3;
    g_mute_audio = is_rollback_frame || headless_run || !g_net.cfg.sound_on;

    g_core.run();
    if (g_stage_mod.active && !g_net.cfg.ranked) {
        stage_mod_tick_mechanics();
    }
    g_net.round_frame++;

    net_capture_battle_snap(frame, &fi->post_snap);
    if (fi->post_snap.in_battle) g_net.was_in_battle = true;
    fi->simulated = true;
    g_in_battle_now = fi->post_snap.in_battle;
    if (getenv("YYH_NET_TRACE") && (frame < 5 || (frame % 100) == 0)) {
        YYH_VdpState tv;
        g_core.get_vdp_state(&tv);
        printf("[TRACE] seat=%d f=%d in=(%04x,%04x) p1(x=%d,wx=%u,hp=%d,sp=%d,pose=%02x,mot=%02x) p2(x=%d,wx=%u,hp=%d)\n",
               g_net.cfg.local_seat, frame, masks[0], masks[1],
               ram_i16(tv.work_ram, 0x8408), ram_u16(tv.work_ram, 0x8440),
               ram_i16(tv.work_ram, 0x8478), ram_i16(tv.work_ram, 0x84B8),
               ram_u8(tv.work_ram, 0x845D), ram_u8(tv.work_ram, 0x845F),
               ram_i16(tv.work_ram, 0x9008), ram_u16(tv.work_ram, 0x9040),
               ram_i16(tv.work_ram, 0x9078));
    }

    uint64_t t1 = net_now_us();
    g_net.sim_ms_sum += (double)(t1 - t0) / 1000.0;
    g_net.sim_ms_cnt++;
}

static bool net_ai_reconnect(bool force_now) {
    if (!g_net.ai_bridge_wanted || g_net.cfg.ai_port <= 0) return false;
    uint64_t now = net_now_us();
    if (!force_now && g_net.ai_last_reconnect_us != 0 && (now - g_net.ai_last_reconnect_us) < 500000ULL) {
        return false;
    }
    g_net.ai_last_reconnect_us = now;
    ai_socket_drop_conn();
    g_ai.port = g_net.cfg.ai_port;
    if (!ai_socket_connect()) {
        g_net.ai_connected = false;
        return false;
    }
    char hello[128], hresp[256];
    snprintf(hello, sizeof(hello), "{\"type\":\"hello\",\"mode\":\"%s\"}", g_net.cfg.mode);
    if (!ai_send_recv(hello, hresp, sizeof(hresp))) {
        ai_socket_drop_conn();
        g_net.ai_connected = false;
        return false;
    }
    g_net.ai_connected = true;
    g_net.ai_q_idx = 4;
    memset(g_net.ai_q, 0, sizeof(g_net.ai_q));
    g_net.ai_reconnect_count++;
    fprintf(stderr, "[YYH-NET] AI Bridge reconnected on 127.0.0.1:%d (recovery #%d)\n",
            g_net.cfg.ai_port, g_net.ai_reconnect_count);
    return true;
}

static bool net_ai_send_recv_retry(const char *payload, char *resp, int resp_cap) {
    if (!g_net.ai_connected) {
        if (!net_ai_reconnect(false)) return false;
    }
    if (ai_send_recv(payload, resp, resp_cap)) return true;
    int werr = yyh_sock_last_error();
    fprintf(stderr, "[YYH-NET] AI Bridge I/O failed (err=%d) — reconnecting 127.0.0.1:%d...\n",
            werr, g_net.cfg.ai_port);
    g_net.ai_connected = false;
    if (!net_ai_reconnect(true)) return false;
    if (ai_send_recv(payload, resp, resp_cap)) return true;
    fprintf(stderr, "[YYH-NET] AI Bridge retry failed after reconnect (err=%d); will keep retrying.\n",
            yyh_sock_last_error());
    ai_socket_drop_conn();
    g_net.ai_connected = false;
    return false;
}

static uint16_t net_poll_local_human_input(int32_t target_frame) {
    if (!net_is_local_human_seat(g_net.cfg.local_seat)) return 0u;
    if (strcmp(g_net.cfg.auto_script, "none") != 0 && g_net.cfg.auto_script[0] != '\0') {
        return sanitize_md_socd(net_auto_script_input(target_frame, g_net.cfg.local_seat));
    }
    ai_check_live_controls_reload(false);
    const uint8_t *k = g_sdl.GetKeyboardState(NULL);
    bool focused = is_our_window_focused();
    g_sdl.GameControllerUpdate();
    uint16_t pad_any = (uint16_t)(poll_gamepad_idx(0) | poll_gamepad_idx(1) |
                                  poll_gamepad_idx(2) | poll_gamepad_idx(3));
    uint16_t kb1 = poll_kb_profile(k, focused, 0, true);
    return sanitize_md_socd((uint16_t)(kb1 | pad_any));
}

/* Batch-poll ALL Host-driven Neural AI seats in ONE TCP round-trip per 4 frames! */
static void net_poll_all_local_ai_seats(int32_t target_frame, uint16_t out_masks[YYH_NET_MAX_PLAYERS]) {
    memset(out_masks, 0, sizeof(uint16_t) * YYH_NET_MAX_PLAYERS);
    if (!g_net.ai_bridge_wanted || g_net.cfg.local_ai_mask == 0) return;
    YYH_VdpState vdp;
    g_core.get_vdp_state(&vdp);
    /* In-game PAUSE (0xFFF550 bit 7): skip AI TCP polling & freeze neural state */
    if (yyh_is_game_paused(vdp.work_ram)) {
        g_net.ai_q_idx = 4;
        memset(g_net.ai_q, 0, sizeof(g_net.ai_q));
        return;
    }
    if (g_net.ai_q_idx >= 4) {
        char f_json[2048], o_json[2048], payload[5120], resp[1536];
        int nf = 0, alive_teams = 0;
        ai_read_battle_json(&vdp, f_json, sizeof(f_json), o_json, sizeof(o_json), &nf, &alive_teams);
        if (nf >= 2 && alive_teams >= 2) {
            bool ap[4] = {
                net_is_local_ai_seat(0), net_is_local_ai_seat(1),
                net_is_local_ai_seat(2), net_is_local_ai_seat(3)
            };
            int pslots[4] = {
                net_seat_to_slot(0), net_seat_to_slot(1),
                (g_net.cfg.player_count == 4) ? 2 : -1,
                (g_net.cfg.player_count == 4) ? 3 : -1
            };
            snprintf(payload, sizeof(payload),
                     "{\"type\":\"step\",\"frame\":%d,\"ai_p1\":%s,\"ai_p2\":%s,"
                     "\"ai_ports\":[%s,%s,%s,%s],\"port_slots\":[%d,%d,%d,%d],"
                     "\"rec\":[],\"fighters\":[%s],\"objects\":[%s]}",
                     target_frame,
                     ap[0] ? "true" : "false", ap[1] ? "true" : "false",
                     ap[0] ? "true" : "false", ap[1] ? "true" : "false",
                     ap[2] ? "true" : "false", ap[3] ? "true" : "false",
                     pslots[0], pslots[1], pslots[2], pslots[3],
                     f_json, o_json);
            if (net_ai_send_recv_retry(payload, resp, sizeof(resp))) {
                static const char *PKEYS[4] = { "p1", "p2", "p3", "p4" };
                for (int p = 0; p < YYH_NET_MAX_PLAYERS; ++p) {
                    if (ap[p]) {
                        if (!ai_parse_int4(resp, PKEYS[p], g_net.ai_q[p])) {
                            memset(g_net.ai_q[p], 0, sizeof(g_net.ai_q[p]));
                        }
                    } else {
                        memset(g_net.ai_q[p], 0, sizeof(g_net.ai_q[p]));
                    }
                }
                g_net.ai_q_idx = 0;
            } else {
                return;
            }
        } else {
            return;
        }
    }
    int qi = g_net.ai_q_idx++;
    for (int p = 0; p < g_net.cfg.player_count; ++p) {
        if (net_is_local_ai_seat(p)) {
            out_masks[p] = sanitize_md_socd(g_net.ai_q[p][qi]);
        }
    }
}

static void force_show_window_foreground(void);

static int run_netplay_session(SDL_Window *win, int init_w, int init_h, double target_fps, bool headless_run) {
    if (g_savestate_sz == 0) {
        fprintf(stderr, "[YYH-NET] GPGX savestate unavailable.\n");
        return 1;
    }

    /* Allocate rollback ring buffer slots */
    for (int i = 0; i < YYH_NET_RING_SIZE; ++i) {
        g_net.ring[i].core_state = (uint8_t *)malloc(g_savestate_sz);
        g_net.ring[i].valid = false;
        g_net.ring[i].frame = -1;
        if (!g_net.ring[i].core_state) {
            fprintf(stderr, "[YYH-NET] Out of memory allocating rollback ring.\n");
            return 1;
        }
    }
    for (int i = 0; i < YYH_NET_HIST_SIZE; ++i) g_net.hist[i].frame = -1;
    for (int p = 0; p < YYH_NET_MAX_PLAYERS; ++p) {
        g_net.remote_recv_frame[p] = -1;
        g_net.peer_ack_frame[p] = -1;
        g_net.peer_ack_seen[p] = false;
        g_net.peer_bye_us[p] = 0;
        g_net.peer_bye_frame[p] = -1;
        memset(&g_net.p2p_addr[p], 0, sizeof(g_net.p2p_addr[p]));
        g_net.p2p_have_ep[p] = false;
        g_net.p2p_direct_ok[p] = false;
        g_net.p2p_last_recv_us[p] = 0;
    }
    g_net.spectator_count = 0;
    g_net.p2p_last_probe_us = 0;
    g_net.p2p_upgrades = 0;
    g_net.p2p_fallbacks = 0;
    g_net.p2p_direct_pkts_recv = 0;
    g_net.relay_pkts_recv = 0;
    const bool is_local_ai = (g_net.cfg.transport == NET_TRANSPORT_LOCAL_AI);
    g_net.current_frame = 0;
    g_net.confirmed_frame = -1;
    g_net.last_sent_sync_frame = -1;
    g_net.current_round = 1;
    g_net.round_start_cnt = 1;
    g_net.round_start_frames[0] = 0;
    g_net.round_winner_cnt = 0;
    g_net.remote_socd_sanitized = 0;
    g_net.banner_round_frames = 100;
    g_net_victory_active = false;
    g_net_victory_sec = 0.0f;
    g_net_notice_active = false;
    g_net_notice_kind = 0;
    g_net_notice_sec = 0.0f;
    g_net_esc_confirm_until_us = 0;
    g_net_peer_left_bye = false;
    g_net.desync_frame = -1;
    g_net.ai_bridge_wanted = false;
    g_net.ai_connected = false;
    g_net.ai_last_reconnect_us = 0;
    g_net.ai_reconnect_count = 0;
    g_net.ai_q_idx = 4;
    memset(g_net.ai_q, 0, sizeof(g_net.ai_q));
    strcpy(g_net.end_status, "aborted");

    bool want_ai_bridge = (g_net.cfg.local_ai_mask != 0 && g_net.cfg.ai_port > 0);
    g_net.ai_bridge_wanted = want_ai_bridge;
    if (want_ai_bridge) {
        g_ai.port = g_net.cfg.ai_port;
        if (ai_socket_connect()) {
            char hello[128], hresp[256];
            snprintf(hello, sizeof(hello), "{\"type\":\"hello\",\"mode\":\"%s\"}", g_net.cfg.mode);
            if (ai_send_recv(hello, hresp, sizeof(hresp))) {
                g_net.ai_connected = true;
                printf("[YYH-NET] Connected Multi-Seat AI Bridge on 127.0.0.1:%d (ai_mask=0x%X, rom_cpu_mask=0x%X)\n",
                       g_net.cfg.ai_port, (unsigned)g_net.cfg.local_ai_mask, (unsigned)g_net.cfg.rom_cpu_mask);
            } else {
                ai_socket_drop_conn();
            }
        }
    }

    if (!is_local_ai) {
        if (!net_udp_init()) {
            if (g_net.ai_connected) { ai_socket_close(); g_net.ai_connected = false; }
            return 1;
        }
    }
    if (!net_build_round_state()) {
        fprintf(stderr, "[YYH-NET] Failed building deterministic Round 1 state.\n");
        if (!is_local_ai) net_udp_close();
        if (g_net.ai_connected) {
            char dresp[256];
            ai_send_recv("{\"type\":\"done\",\"battle_frames\":0,\"rec\":[],\"fighters\":[]}", dresp, sizeof(dresp));
            ai_socket_close();
            g_net.ai_connected = false;
        }
        return 1;
    }

    /* Compute Frame 0 WRAM checksum, save Frame 0 into ring[0], and canonicalize GPGX
     * internal state via one clean round-trip unserialize so rb=0 and rb>=1 are 100% bit-exact! */
    net_save_slot(0);
    net_load_slot(0);
    NetBattleSnap f0_snap;
    net_capture_battle_snap(0, &f0_snap);
    g_net.frame0_hash = f0_snap.wram_hash;

    /* Pre-confirm neutral inputs for frames 0 .. input_delay - 1 across ALL seats */
    for (int f = 0; f < g_net.cfg.input_delay; ++f) {
        net_ensure_hist_slot(f);
        NetFrameInput *fi = &g_net.hist[f & YYH_NET_HIST_MASK];
        for (int p = 0; p < g_net.cfg.player_count; ++p) {
            fi->input[p] = 0u;
            fi->confirmed[p] = true;
        }
    }
    for (int p = 0; p < g_net.cfg.player_count; ++p) {
        g_net.remote_recv_frame[p] = g_net.cfg.input_delay - 1;
    }

    printf("[YYH-NET] Initialized match=%s mode=%s ranked=%d seat=%d/%d transport=%s ai_mask=0x%X rom_mask=0x%X rom_diff=%d f0=%016llx delay=%d max_rb=%d\n",
           g_net.cfg.match_id, g_net.cfg.mode, (int)g_net.cfg.ranked,
           g_net.cfg.local_seat, g_net.cfg.player_count,
           is_local_ai ? "local_ai" : ((g_net.cfg.transport == NET_TRANSPORT_RELAY) ? "relay" : "p2p"),
           (unsigned)g_net.cfg.local_ai_mask, (unsigned)g_net.cfg.rom_cpu_mask, g_net.cfg.rom_cpu_diff,
           (unsigned long long)g_net.frame0_hash, g_net.cfg.input_delay, g_net.cfg.max_rollback);

    /* Phase 1: Handshake & Frame-0 Hash Verification (skipped instantaneously for Local AI!) */
    uint8_t expect_mask = net_remote_seat_mask();
    uint64_t hs_start = net_now_us();
    uint64_t last_hs_send = 0;
    uint32_t reg_seq = 1;
    bool handshake_ok = is_local_ai;
    bool aborted = false;

    while (!is_local_ai && !aborted && !g_net.desync_detected) {
        SDL_Event ev;
        while (g_sdl.PollEvent(&ev)) {
            if (ev.type == SDL_QUIT || (ev.type == SDL_KEYDOWN && ev.key.keysym.scancode == SDL_SCANCODE_ESCAPE))
                aborted = true;
        }
        uint64_t now = net_now_us();
        net_sim_flush(now);
        net_poll_udp(now);
        net_tick_p2p_punch(now, true);

        bool peers_ready = (expect_mask != 0)
            ? ((g_net.peer_hello_mask & expect_mask) == expect_mask)
            : (g_net.cfg.transport != NET_TRANSPORT_RELAY || g_net.relay_registered);
        if (peers_ready) {
            handshake_ok = true;
            /* Send one final HELLO_ACK so peers & spectators receive our Frame-0 handshake promptly */
            net_send_hello(NET_MSG_HELLO_ACK);
            break;
        }
        if (now - hs_start > 30000000ULL) {
            strcpy(g_net.end_status, "handshake_timeout");
            fprintf(stderr, "[YYH-NET] Handshake timed out (>30s, got mask=0x%02x want=0x%02x).\n",
                    g_net.peer_hello_mask, expect_mask);
            break;
        }
        if (now - last_hs_send >= 80000ULL) {
            if (g_net.cfg.transport == NET_TRANSPORT_RELAY) net_send_relay_reg(reg_seq++);
            net_send_hello(NET_MSG_HELLO);
            last_hs_send = now;
            if (!headless_run) {
                char title[256];
                snprintf(title, sizeof(title), "YYH NETPLAY [%s] — Connecting to peer (%s)...",
                         g_net.cfg.ranked ? "RANKED" : "ROOM",
                         (g_net.cfg.transport == NET_TRANSPORT_RELAY) ? "Relay" : "P2P");
                g_sdl.SetWindowTitle(win, title);
                int dots = (int)(((now - hs_start) / 350000ULL) % 4ULL);
                render_netplay_connecting_screen(win, init_w, init_h, dots);
            }
        }
        net_wait_and_poll_udp(now + 5000ULL, true);
    }

    if (g_net.desync_detected) {
        strcpy(g_net.end_status, "desync");
    }

    if (handshake_ok && !aborted && !g_net.desync_detected) {
        printf("[YYH-NET] Handshake OK! Frame-0 WRAM verified across all peers. Starting 60fps rollback loop.\n");
        if (!headless_run) {
            /* Re-assert foreground focus & disable IME right as Round 1 starts so keyboard inputs never drop */
            force_show_window_foreground();
            g_sdl.StopTextInput();
            disable_foreground_window_ime();
        }
        uint64_t now_init = net_now_us();
        for (int p = 0; p < YYH_NET_MAX_PLAYERS; ++p) g_net.last_recv_us[p] = now_init;
        g_net.last_ping_us = now_init;

        uint64_t freq = g_sdl.GetPerformanceFrequency();
        double frame_sec = 1.0 / target_fps;
        uint64_t next_tick = g_sdl.GetPerformanceCounter();
        uint64_t fps_t0 = next_tick;
        int fps_frames = 0;
        int shot_idx = 1;
        int32_t last_local_sent = g_net.cfg.input_delay - 1;
        uint64_t last_stall_resend = 0;
        uint64_t last_stall_present = 0;
        uint64_t last_relay_keepalive = now_init;
        bool confirmed_was_in_battle = false;
        double adv_diff_ema = 0.0;

        bool running = true;
        while (running) {
            SDL_Event ev;
            while (g_sdl.PollEvent(&ev)) {
                if (ev.type == SDL_QUIT) {
                    strcpy(g_net.end_status, "aborted");
                    running = false;
                } else if (ev.type == SDL_WINDOWEVENT && ev.window.event == SDL_WINDOWEVENT_FOCUS_GAINED) {
                    g_sdl.StopTextInput();
                    disable_foreground_window_ime();
                } else if (ev.type == SDL_CONTROLLERDEVICEADDED || ev.type == SDL_CONTROLLERDEVICEREMOVED) {
                    scan_controllers();
                } else if (ev.type == SDL_KEYDOWN && !ev.key.repeat) {
                    int sc = ev.key.keysym.scancode;
                    bool alt = (ev.key.keysym.mod & 0x0300) != 0;
                    if (sc == SDL_SCANCODE_ESCAPE) {
                        if (!headless_run) {
                            uint64_t esc_now = net_now_us();
                            if (g_net_esc_confirm_until_us == 0 || esc_now > g_net_esc_confirm_until_us) {
                                g_net_esc_confirm_until_us = esc_now + 2500000ULL;
                            } else {
                                g_net_esc_confirm_until_us = 0;
                                strcpy(g_net.end_status, "aborted");
                                running = false;
                            }
                        } else {
                            strcpy(g_net.end_status, "aborted");
                            running = false;
                        }
                    } else if (sc == SDL_SCANCODE_F1) {
                        g_render_mode = (g_render_mode + 1) % 3;
                    } else if (sc == SDL_SCANCODE_F2) {
                        g_bloom_enable = !g_bloom_enable;
                    } else if (sc == SDL_SCANCODE_F3) {
                        g_shadow_enable = !g_shadow_enable;
                    } else if (sc == SDL_SCANCODE_F4) {
                        g_hud_enable = !g_hud_enable;
                    } else if (sc == SDL_SCANCODE_F6) {
                        g_sprite_cel_hd = !g_sprite_cel_hd;
                    } else if (sc == SDL_SCANCODE_F7 && g_l4_char_cnt > 0) {
                        g_l4_enable = !g_l4_enable;
                    } else if (sc == SDL_SCANCODE_F10 && !g_net.cfg.ranked) {
                        g_debug_hitboxes = !g_debug_hitboxes;
                    } else if (alt && sc == SDL_SCANCODE_RETURN) {
                        g_fullscreen = !g_fullscreen;
                        g_sdl.SetWindowFullscreen(win, g_fullscreen ? SDL_WINDOW_FULLSCREEN_DESKTOP : 0);
                    } else if (sc == SDL_SCANCODE_F12) {
                        char sfn[MAX_PATH];
                        snprintf(sfn, sizeof(sfn), "yyh_net_shot_%03d.png", shot_idx++);
                        save_scene_png(sfn);
                    }
                }
            }
            if (!running) break;

            uint64_t now = net_now_us();
            if (!is_local_ai) {
                net_sim_flush(now);
                net_poll_udp(now);

                /* 1. Detect misprediction & execute rollback resimulation if needed */
                int32_t bad_f = -1;
                for (int32_t f = g_net.confirmed_frame + 1; f < g_net.current_frame; ++f) {
                    NetFrameInput *fi = &g_net.hist[f & YYH_NET_HIST_MASK];
                    if (fi->frame != f || !fi->simulated) continue;
                    bool mis = false;
                    for (int p = 0; p < g_net.cfg.player_count; ++p) {
                        if (net_is_rom_cpu_seat(p)) continue;
                        if (fi->confirmed[p] && fi->input[p] != fi->sim_input[p]) {
                            mis = true;
                            break;
                        }
                    }
                    if (mis) { bad_f = f; break; }
                }

                if (bad_f >= 0) {
                    int depth = (int)(g_net.current_frame - bad_f);
                    g_net.rollback_count++;
                    if (depth > g_net.max_rollback_depth) g_net.max_rollback_depth = depth;
                    g_net.total_resim_frames += depth;

                    if (net_load_slot(bad_f)) {
                        for (int32_t f = bad_f; f < g_net.current_frame; ++f) {
                            if (f > bad_f) net_save_slot(f);
                            net_step_one_frame(f, true, headless_run);
                        }
                        net_save_slot(g_net.current_frame);
                    } else {
                        g_net.desync_detected = true;
                        g_net.desync_frame = bad_f;
                        strcpy(g_net.end_status, "desync");
                        break;
                    }
                }
            }

            /* 2. Advance confirmed_frame strictly on guaranteed-ground-truth frames */
            while (g_net.confirmed_frame + 1 < g_net.current_frame &&
                   net_all_confirmed(g_net.confirmed_frame + 1)) {
                int32_t cf = ++g_net.confirmed_frame;
                NetFrameInput *fi = &g_net.hist[cf & YYH_NET_HIST_MASK];

                /* Record clean linear confirmed inputs */
                net_append_confirmed_log(fi->sim_input);

                /* Periodic confirmed WRAM checksum verification */
                if (cf == 0 || (cf % g_net.cfg.sync_interval) == 0) {
                    net_record_local_cp(cf, fi->post_snap.wram_hash);
                }

                /* Confirmed-only KO & multi-round progression */
                if (fi->post_snap.in_battle) {
                    confirmed_was_in_battle = true;
                } else if (confirmed_was_in_battle && !g_net.ko_pending && cf > 30) {
                    g_net.ko_pending = true;
                    g_net.ko_confirmed_frame = cf;
                    g_net.ko_winner_team = fi->post_snap.alive_team_id;
                    confirmed_was_in_battle = false;
                    printf("[YYH-NET] Round %d KO confirmed at frame %d (winner_team=%d, hp=[%d,%d,%d,%d])\n",
                           g_net.current_round, cf, g_net.ko_winner_team,
                           (int)fi->post_snap.hp[0], (int)fi->post_snap.hp[1],
                           (int)fi->post_snap.hp[2], (int)fi->post_snap.hp[3]);
                }

                int ko_hold = 90;
                if (g_net.ko_pending) {
                    int wt_chk = g_net.ko_winner_team;
                    if (wt_chk >= 1 && wt_chk <= 4 && (g_net.rounds_won[wt_chk] + 1) >= g_net.cfg.rounds_to_win)
                        ko_hold = 96;
                }
                if (g_net.ko_pending && cf >= g_net.ko_confirmed_frame + ko_hold) {
                    int wt = g_net.ko_winner_team;
                    if (wt >= 1 && wt <= 4) g_net.rounds_won[wt]++;
                    if (g_net.round_winner_cnt < 16) {
                        int rw_idx = g_net.round_winner_cnt++;
                        g_net.round_winners[rw_idx] = wt;
                        for (int s = 0; s < 4; ++s) g_net.round_end_hp[rw_idx][s] = fi->post_snap.hp[s];
                    }
                    g_net.ko_pending = false;

                    if (wt >= 1 && wt <= 4 && g_net.rounds_won[wt] >= g_net.cfg.rounds_to_win) {
                        g_net.winner_team = wt;
                        g_net.match_finished = true;
                        strcpy(g_net.end_status, "completed");
                        net_record_local_cp(cf, fi->post_snap.wram_hash);
                        break;
                    } else {
                        /* Deterministic Round N+1 rebuild at exact confirmed frame R = cf + 1 */
                        g_net.current_round++;
                        g_net.banner_round_frames = 100;
                        if (g_net.ai_bridge_wanted) {
                            char rresp[256];
                            net_ai_send_recv_retry("{\"type\":\"reset\",\"reason\":\"round_end\",\"rec\":[]}", rresp, sizeof(rresp));
                            g_net.ai_q_idx = 4;
                            memset(g_net.ai_q, 0, sizeof(g_net.ai_q));
                        }
                        int32_t R = cf + 1;
                        if (g_net.round_start_cnt < 16)
                            g_net.round_start_frames[g_net.round_start_cnt++] = R;
                        if (net_build_round_state()) {
                            net_save_slot(R);
                            for (int32_t rf = R; rf < g_net.current_frame; ++rf) {
                                if (rf > R) net_save_slot(rf);
                                net_step_one_frame(rf, true, headless_run);
                            }
                            if (g_net.current_frame > R) net_save_slot(g_net.current_frame);
                        }
                    }
                }

                if (g_net.desync_detected) {
                    strcpy(g_net.end_status, "desync");
                    break;
                }
                if (g_net.cfg.max_frames > 0 && cf + 1 >= g_net.cfg.max_frames) {
                    g_net.match_finished = true;
                    strcpy(g_net.end_status, "max_frames");
                    net_record_local_cp(cf, fi->post_snap.wram_hash);
                    break;
                }
            }

            if (g_net.desync_detected) {
                strcpy(g_net.end_status, "desync");
                break;
            }
            if (g_net.match_finished) break;

            /* 3. Disconnect & Keepalive Checks (networked modes only) */
            if (!is_local_ai) {
                if (now - g_net.last_ping_us >= 500000ULL) {
                    net_send_ping();
                    g_net.last_ping_us = now;
                }
                if (g_net.cfg.transport == NET_TRANSPORT_RELAY) {
                    /* Keep 1.0s RELAY_REG heartbeat alive even when Direct P2P is active so
                     * Ranked disconnect liveness adjudication & spectator discovery stay accurate! */
                    if (now - last_relay_keepalive >= 1000000ULL) {
                        net_send_relay_reg(reg_seq++);
                        last_relay_keepalive = now;
                    }
                    net_tick_p2p_punch(now, false);
                }
                bool peer_timed_out = false;
                bool peer_left_bye = false;
                for (int p = 0; p < g_net.cfg.player_count; ++p) {
                    if (!net_is_remote_seat(p)) continue;
                    if ((g_net.peer_bye_mask & (1u << p)) != 0) {
                        /* Peer explicitly sent NET_MSG_BYE (aborted/closed or finished early).
                         * Keep a brief grace window (~1.2..1.5s) for lingering final frames so normal
                         * completion finishes cleanly; if still unfinished, exit as "disconnect" instead
                         * of stalling forever! */
                        uint64_t bye_age = (g_net.peer_bye_us[p] > 0 && now >= g_net.peer_bye_us[p])
                                               ? (now - g_net.peer_bye_us[p]) : 0ULL;
                        uint64_t silent_age = (now >= g_net.last_recv_us[p]) ? (now - g_net.last_recv_us[p]) : 0ULL;
                        bool past_bye_frame = (g_net.peer_bye_frame[p] >= 0 && g_net.confirmed_frame >= g_net.peer_bye_frame[p]);
                        if ((bye_age >= 1500000ULL && silent_age >= 1000000ULL) ||
                            (past_bye_frame && bye_age >= 1200000ULL && silent_age >= 800000ULL) ||
                            bye_age >= 3500000ULL) {
                            peer_left_bye = true;
                            peer_timed_out = true;
                            break;
                        }
                        continue;
                    }
                    if (now - g_net.last_recv_us[p] > (uint64_t)g_net.cfg.disconnect_timeout_ms * 1000ULL) {
                        peer_timed_out = true;
                        break;
                    }
                }
                if (peer_timed_out) {
                    g_net_peer_left_bye = peer_left_bye;
                    strcpy(g_net.end_status, "disconnect");
                    if (peer_left_bye) {
                        fprintf(stderr, "[YYH-NET] Peer exited match (NET_MSG_BYE received; confirmed=%d).\n",
                                g_net.confirmed_frame + 1);
                    } else {
                        fprintf(stderr, "[YYH-NET] Peer timed out (>%d ms without packets).\n", g_net.cfg.disconnect_timeout_ms);
                    }
                    break;
                }
            }

            /* 4. Check Rollback Ceiling / Spectator Readiness / Smooth Signed GGPO Clock Pacing */
            bool can_advance = true;
            double pace_stretch_ms = 0.0;
            bool is_pure_spectator = (net_local_owned_mask() == 0);
            if (!is_local_ai) {
                if (is_pure_spectator) {
                    /* Spectator: smooth zero-rollback confirmed playback */
                    if (!net_all_confirmed(g_net.current_frame)) can_advance = false;
                } else if (expect_mask != 0) {
                    if ((g_net.current_frame - g_net.confirmed_frame - 1) >= g_net.cfg.max_rollback) {
                        can_advance = false;
                    } else if (g_net.current_frame > 10) {
                        int local_adv = net_compute_signed_local_adv();
                        double raw_diff = (double)(local_adv - g_net.remote_advantage);
                        adv_diff_ema = adv_diff_ema * 0.80 + raw_diff * 0.20;
                        if (adv_diff_ema > 1.3) {
                            pace_stretch_ms = (adv_diff_ema - 1.0) * 1.1;
                            if (pace_stretch_ms > 4.5) pace_stretch_ms = 4.5;
                        }
                    }
                }
            }

            if (can_advance) {
                int32_t tf = is_local_ai ? g_net.current_frame : (g_net.current_frame + g_net.cfg.input_delay);
                net_ensure_hist_slot(tf);
                NetFrameInput *tfi = &g_net.hist[tf & YYH_NET_HIST_MASK];

                /* Confirm neutral inputs for deterministic M68K ROM CPU seats */
                for (int p = 0; p < g_net.cfg.player_count; ++p) {
                    if (net_is_rom_cpu_seat(p)) {
                        tfi->input[p] = 0u;
                        tfi->confirmed[p] = true;
                    }
                }
                /* Poll local human seat (if owned by this client) */
                if (net_is_local_human_seat(g_net.cfg.local_seat) && !tfi->confirmed[g_net.cfg.local_seat]) {
                    tfi->input[g_net.cfg.local_seat] = net_poll_local_human_input(tf);
                    tfi->confirmed[g_net.cfg.local_seat] = true;
                }
                /* Batch-poll ALL Host-driven Neural AI seats in ONE TCP call! */
                if (g_net.cfg.local_ai_mask != 0) {
                    bool need_ai = false;
                    for (int p = 0; p < g_net.cfg.player_count; ++p) {
                        if (net_is_local_ai_seat(p) && !tfi->confirmed[p]) { need_ai = true; break; }
                    }
                    if (need_ai) {
                        uint16_t ai_masks[YYH_NET_MAX_PLAYERS];
                        net_poll_all_local_ai_seats(tf, ai_masks);
                        for (int p = 0; p < g_net.cfg.player_count; ++p) {
                            if (net_is_local_ai_seat(p) && !tfi->confirmed[p]) {
                                tfi->input[p] = ai_masks[p];
                                tfi->confirmed[p] = true;
                            }
                        }
                    }
                }
                if (!is_local_ai && net_local_owned_mask() != 0) {
                    last_local_sent = tf;
                    net_send_inputs(tf);
                }

                net_save_slot(g_net.current_frame);
                net_step_one_frame(g_net.current_frame, false, headless_run);
                g_net.current_frame++;

                if (!headless_run) {
                    if (g_net.banner_round_frames > 0) g_net.banner_round_frames--;
                    render_frame_to_fbo();
                    int ww = init_w, wh = init_h;
                    get_gl_drawable_size(win, &ww, &wh);
                    present_fbo_to_window(ww, wh);
                    g_sdl.GL_SwapWindow(win);
                }
                fps_frames++;
            } else {
                g_net.stall_frames++;
                /* Keep retransmitting latest + ACK-driven recovery slices every 15ms so burst loss recovers in 1 RTT! */
                if (net_local_owned_mask() != 0 && last_local_sent >= 0 && now - last_stall_resend >= 15000ULL) {
                    net_send_inputs(last_local_sent);
                    last_stall_resend = now;
                }
                /* Keep window responsive & refresh RTT badge during brief stalls */
                if (!headless_run && now - last_stall_present >= 40000ULL) {
                    render_frame_to_fbo();
                    int ww = init_w, wh = init_h;
                    get_gl_drawable_size(win, &ww, &wh);
                    present_fbo_to_window(ww, wh);
                    g_sdl.GL_SwapWindow(win);
                    last_stall_present = now;
                }
            }

            /* High-precision 59.92Hz pacing with event-driven select() UDP polling!
             * Wakes up in <0.3ms on incoming packets so PING/PONG & INPUT never wait up to 16.67ms! */
            bool need_pace = (!headless_run) || (g_net.cfg.pace_60hz != 0) || (!is_local_ai && g_net.ai_connected) || (g_net.cfg.sim_rtt_ms > 0) || (!can_advance);
            if (need_pace) {
                if (!can_advance) {
                    if (!is_local_ai && yyh_sock_is_valid(g_net.sock)) {
                        net_wait_and_poll_udp(net_now_us() + (headless_run ? 1500ULL : 2500ULL), true);
                    } else {
                        g_sdl.Delay(headless_run ? 1 : 2);
                    }
                    next_tick = g_sdl.GetPerformanceCounter();
                } else {
                    double target_frame_sec = frame_sec + (pace_stretch_ms / 1000.0);
                    next_tick += (uint64_t)llround(target_frame_sec * (double)freq);
                    uint64_t t_now = g_sdl.GetPerformanceCounter();
                    if (t_now < next_tick) {
                        double rem_ms = (double)(next_tick - t_now) * 1000.0 / (double)freq;
                        if (rem_ms > 1.8) {
                            if (!is_local_ai && yyh_sock_is_valid(g_net.sock)) {
                                uint64_t wait_us = (uint64_t)((rem_ms - 1.2) * 1000.0);
                                net_wait_and_poll_udp(net_now_us() + wait_us, false);
                            } else {
                                g_sdl.Delay((uint32_t)(rem_ms - 1.5));
                            }
                        }
                        while (g_sdl.GetPerformanceCounter() < next_tick) {
                            if (!is_local_ai && (g_net.cfg.sim_rtt_ms > 0 || g_net.cfg.sim_jitter_ms > 0)) {
                                net_sim_flush(net_now_us());
                            }
                        }
                    } else if ((double)(t_now - next_tick) / (double)freq > 0.1) {
                        next_tick = t_now;
                    }
                }
            }

            double dt = (double)(g_sdl.GetPerformanceCounter() - fps_t0) / (double)freq;
            if (!headless_run && dt >= 0.5) {
                char title[384];
                int t2_score = (g_net.cfg.player_count == 2) ? g_net.rounds_won[4] : g_net.rounds_won[2];
                if (is_local_ai) {
                    snprintf(title, sizeof(title),
                             "YYH %s [%s] | %s vs %s | R%d (%d-%d) | 0ms Local | %.0f FPS",
                             g_net.cfg.ranked ? "RANKED AI" : "ROOM AI",
                             g_net.cfg.mode,
                             g_net.cfg.player_names[0], g_net.cfg.player_names[1],
                             g_net.current_round, g_net.rounds_won[1], t2_score,
                             (double)fps_frames / dt);
                } else {
                    const char *route_tag = (g_net.cfg.transport == NET_TRANSPORT_P2P) ? "P2P"
                                            : (net_all_peers_p2p_direct() ? "P2P-Direct" : "Relay");
                    snprintf(title, sizeof(title),
                             "YYH NETPLAY [%s/%s/%s] %s vs %s | R%d (%d-%d) | RTT:%.0fms Delay:%df RB:%d(max %df) | %s | %.0f FPS",
                             g_net.cfg.ranked ? "RANKED" : "ROOM",
                             g_net.cfg.mode,
                             route_tag,
                             g_net.cfg.player_names[0], g_net.cfg.player_names[1],
                             g_net.current_round, g_net.rounds_won[1], t2_score,
                             g_net.rtt_ms, g_net.cfg.input_delay,
                             g_net.rollback_count, g_net.max_rollback_depth,
                             g_net.desync_detected ? "DESYNC!" : "SYNC OK",
                             (double)fps_frames / dt);
                }
                g_sdl.SetWindowTitle(win, title);
                fps_frames = 0;
                fps_t0 = g_sdl.GetPerformanceCounter();
            }
        }

        /* Graceful linger (~180ms) resending final inputs + checkpoint + BYE so peer finishes cleanly */
        if (!is_local_ai) {
            uint64_t linger_t0 = net_now_us();
            uint64_t linger_send = 0;
            while (net_now_us() - linger_t0 < 220000ULL) {
                uint64_t ln = net_now_us();
                net_sim_flush(ln);
                net_poll_udp(ln);
                if (ln - linger_send >= 20000ULL) {
                    if (net_local_owned_mask() != 0 && last_local_sent >= 0) net_send_inputs(last_local_sent);
                    net_send_bye();
                    linger_send = ln;
                }
                if ((g_net.peer_bye_mask & expect_mask) == expect_mask && ln - linger_t0 > 60000ULL) break;
                g_sdl.Delay(5);
            }
        }
    }

    g_av_enable_mask = 3;
    g_override_input = false;
    net_write_result_json();
    printf("[YYH-NET] Finished status=%s confirmed=%d rb=%d(max %df) rtt=%.1fms sim=%.3fms/f route=%s(p2p=%d,rly=%d) desync=%d\n",
           g_net.end_status, g_net.confirmed_frame + 1, g_net.rollback_count, g_net.max_rollback_depth,
           (g_net.rtt_samples > 0) ? (g_net.rtt_sum_ms / (double)g_net.rtt_samples) : g_net.rtt_ms,
           (g_net.sim_ms_cnt > 0) ? (g_net.sim_ms_sum / (double)g_net.sim_ms_cnt) : 0.0,
           is_local_ai ? "local_ai" : ((g_net.cfg.transport == NET_TRANSPORT_P2P) ? "p2p" : (net_any_peer_p2p_direct() ? "p2p_direct" : "relay")),
           g_net.p2p_direct_pkts_recv, g_net.relay_pkts_recv,
           (int)g_net.desync_detected);

    if (!is_local_ai) net_udp_close();
    if (g_net.ai_connected) {
        char dresp[256];
        ai_send_recv("{\"type\":\"done\",\"battle_frames\":0,\"rec\":[],\"fighters\":[]}", dresp, sizeof(dresp));
        g_net.ai_connected = false;
    }
    if (yyh_sock_is_valid(g_ai.sock) || g_ai.wsa_init) {
        ai_socket_close();
    }

    /* Celebratory Post-Match Victory / Defeat Screen Hold (non-headless completed matches only!)
     * Prevents abrupt exit right after the final KO; lets the player admire the victory banner
     * and exit cleanly via Enter / Space / ESC / Gamepad A or automatically after 5.5 seconds. */
    if (!headless_run && g_net.match_finished && strcmp(g_net.end_status, "completed") == 0) {
        g_net.ko_pending = false;
        g_net.banner_round_frames = 0;
        g_net_victory_active = true;
        g_net_victory_sec = 0.0f;
        g_net_victory_total = 5.5f;

        int lt = net_local_team();
        int t2_fin = (g_net.cfg.player_count == 2) ? g_net.rounds_won[4] : g_net.rounds_won[2];
        char vtitle[256];
        snprintf(vtitle, sizeof(vtitle), "YYH NETPLAY [%s] — %s (%d - %d) | Press Enter / Space / ESC",
                 g_net.cfg.ranked ? "RANKED" : "ROOM",
                 (lt <= 0) ? "MATCH COMPLETE" : ((g_net.winner_team == lt) ? "VICTORY!" : "DEFEAT"),
                 g_net.rounds_won[1], t2_fin);
        g_sdl.SetWindowTitle(win, vtitle);

        uint64_t vt0 = net_now_us();
        bool holding = true;
        while (holding) {
            g_net_victory_sec = (float)((double)(net_now_us() - vt0) / 1000000.0);
            if (g_net_victory_sec >= g_net_victory_total) break;

            SDL_Event vev;
            while (g_sdl.PollEvent(&vev)) {
                if (vev.type == SDL_QUIT) {
                    holding = false;
                } else if (vev.type == SDL_KEYDOWN && !vev.key.repeat) {
                    int sc = vev.key.keysym.scancode;
                    if (sc == SDL_SCANCODE_ESCAPE) {
                        holding = false;
                    } else if (g_net_victory_sec >= 0.45f &&
                               (sc == SDL_SCANCODE_RETURN || sc == 88 || sc == SDL_SCANCODE_SPACE)) {
                        holding = false;
                    }
                }
            }
            if (g_net_victory_sec >= 0.45f) {
                g_sdl.GameControllerUpdate();
                for (int gi = 0; gi < 4; ++gi) {
                    if (!g_controllers[gi]) continue;
                    if (g_sdl.GameControllerGetButton(g_controllers[gi], SDL_CONTROLLER_BUTTON_START) ||
                        g_sdl.GameControllerGetButton(g_controllers[gi], SDL_CONTROLLER_BUTTON_A) ||
                        g_sdl.GameControllerGetButton(g_controllers[gi], SDL_CONTROLLER_BUTTON_B)) {
                        holding = false;
                        break;
                    }
                }
            }
            if (!holding) break;

            render_frame_to_fbo();
            int ww = init_w, wh = init_h;
            get_gl_drawable_size(win, &ww, &wh);
            present_fbo_to_window(ww, wh);
            g_sdl.GL_SwapWindow(win);
            g_sdl.Delay(16);
        }
        g_net_victory_active = false;
    } else if (!headless_run && (strcmp(g_net.end_status, "desync") == 0 ||
                                 strcmp(g_net.end_status, "disconnect") == 0 ||
                                 strcmp(g_net.end_status, "handshake_timeout") == 0)) {
        /* 2.5s visual notice hold so players clearly see WHY a match ended instead of an abrupt silent close */
        g_net.ko_pending = false;
        g_net.banner_round_frames = 0;
        g_net_esc_confirm_until_us = 0;
        g_net_notice_kind = (strcmp(g_net.end_status, "desync") == 0) ? 1
                          : ((strcmp(g_net.end_status, "disconnect") == 0) ? (g_net_peer_left_bye ? 4 : 2) : 3);
        g_net_notice_active = true;
        g_net_notice_sec = 0.0f;
        g_net_notice_total = 2.5f;

        const char *ntitle = (g_net_notice_kind == 1)
            ? "YYH NETPLAY — SYNC LOST (DESYNC) | Returning to Lobby..."
            : ((g_net_notice_kind == 4) ? "YYH NETPLAY — OPPONENT LEFT MATCH | Returning to Lobby..."
            : ((g_net_notice_kind == 2) ? "YYH NETPLAY — PEER DISCONNECTED | Returning to Lobby..."
                                        : "YYH NETPLAY — HANDSHAKE TIMEOUT | Returning to Lobby..."));
        g_sdl.SetWindowTitle(win, ntitle);

        uint64_t nt0 = net_now_us();
        bool holding = true;
        while (holding) {
            g_net_notice_sec = (float)((double)(net_now_us() - nt0) / 1000000.0);
            if (g_net_notice_sec >= g_net_notice_total) break;

            SDL_Event nev;
            while (g_sdl.PollEvent(&nev)) {
                if (nev.type == SDL_QUIT) {
                    holding = false;
                } else if (nev.type == SDL_KEYDOWN && !nev.key.repeat) {
                    int sc = nev.key.keysym.scancode;
                    if (sc == SDL_SCANCODE_ESCAPE) {
                        holding = false;
                    } else if (g_net_notice_sec >= 0.35f &&
                               (sc == SDL_SCANCODE_RETURN || sc == 88 || sc == SDL_SCANCODE_SPACE)) {
                        holding = false;
                    }
                }
            }
            if (g_net_notice_sec >= 0.35f) {
                g_sdl.GameControllerUpdate();
                for (int gi = 0; gi < 4; ++gi) {
                    if (!g_controllers[gi]) continue;
                    if (g_sdl.GameControllerGetButton(g_controllers[gi], SDL_CONTROLLER_BUTTON_START) ||
                        g_sdl.GameControllerGetButton(g_controllers[gi], SDL_CONTROLLER_BUTTON_A) ||
                        g_sdl.GameControllerGetButton(g_controllers[gi], SDL_CONTROLLER_BUTTON_B)) {
                        holding = false;
                        break;
                    }
                }
            }
            if (!holding) break;

            render_frame_to_fbo();
            int ww = init_w, wh = init_h;
            get_gl_drawable_size(win, &ww, &wh);
            present_fbo_to_window(ww, wh);
            g_sdl.GL_SwapWindow(win);
            g_sdl.Delay(16);
        }
        g_net_notice_active = false;
        g_net_notice_kind = 0;
    }

    for (int i = 0; i < YYH_NET_RING_SIZE; ++i) {
        free(g_net.ring[i].core_state);
        g_net.ring[i].core_state = NULL;
    }
    free(g_net.input_log);
    g_net.input_log = NULL;
    return g_net.desync_detected ? 2 : 0;
}

/* ============================================================================
 * Path Discovery & Core Loading
 * ==========================================================================*/
#ifdef _WIN32
static HMODULE get_self_module(void) {
    HMODULE hm = NULL;
    GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT,
                       (LPCWSTR)&get_self_module, &hm);
    return hm ? hm : GetModuleHandleW(NULL);
}
#endif

static void resolve_dirs(void) {
    yyh_get_self_dir_utf8(g_bin_dir, sizeof(g_bin_dir), (const void *)&resolve_dirs);
    yyh_path_parent(g_bin_dir, g_client_dir, sizeof(g_client_dir));
    yyh_path_parent(g_client_dir, g_root_dir, sizeof(g_root_dir));
    strncpy(g_sys_dir_utf8, g_bin_dir, sizeof(g_sys_dir_utf8) - 1);
    g_sys_dir_utf8[sizeof(g_sys_dir_utf8) - 1] = '\0';
}

static bool load_gpgx_core(void) {
    char lib_path[YYH_PATH_MAX];
    snprintf(lib_path, sizeof(lib_path), "%s/%s", g_bin_dir, YYH_CORE_LIB_NAME);
    g_core.dll = yyh_dlopen_utf8(lib_path);
    if (!g_core.dll) {
        char ebuf[256];
        fprintf(stderr, "[YYH-HD] Failed to load %s (%s)\n", lib_path, yyh_dlerror_str(ebuf, sizeof(ebuf)));
        return false;
    }
#define CORE_SYM(field, sym) do { *(void**)(&g_core.field) = yyh_dlsym(g_core.dll, sym); if (!g_core.field) { fprintf(stderr, "[YYH-HD] Missing symbol %s\n", sym); return false; } } while (0)
    CORE_SYM(init, "retro_init");
    CORE_SYM(deinit, "retro_deinit");
    CORE_SYM(set_environment, "retro_set_environment");
    CORE_SYM(set_video_refresh, "retro_set_video_refresh");
    CORE_SYM(set_audio_sample, "retro_set_audio_sample");
    CORE_SYM(set_audio_sample_batch, "retro_set_audio_sample_batch");
    CORE_SYM(set_input_poll, "retro_set_input_poll");
    CORE_SYM(set_input_state, "retro_set_input_state");
    CORE_SYM(set_controller_port_device, "retro_set_controller_port_device");
    CORE_SYM(load_game, "retro_load_game");
    CORE_SYM(unload_game, "retro_unload_game");
    CORE_SYM(run, "retro_run");
    CORE_SYM(get_system_av_info, "retro_get_system_av_info");
    CORE_SYM(serialize_size, "retro_serialize_size");
    CORE_SYM(serialize, "retro_serialize");
    CORE_SYM(unserialize, "retro_unserialize");
    CORE_SYM(get_vdp_state, "yyh_gpgx_get_vdp_state");
    g_core.save_ext_state = (void (*)(YYH_CoreExtState *))yyh_dlsym(g_core.dll, "yyh_gpgx_save_ext_state");
    g_core.load_ext_state = (void (*)(const YYH_CoreExtState *))yyh_dlsym(g_core.dll, "yyh_gpgx_load_ext_state");
#undef CORE_SYM
    return true;
}

static uint8_t *load_file_u8(const char *path, size_t *out_sz) {
    FILE *f = yyh_fopen_utf8(path, "rb");
    if (!f) return NULL;
    fseek(f, 0, SEEK_END);
    long sz = ftell(f);
    fseek(f, 0, SEEK_SET);
    if (sz <= 0) { fclose(f); return NULL; }
    uint8_t *buf = (uint8_t *)malloc((size_t)sz);
    if (!buf || fread(buf, 1, (size_t)sz, f) != (size_t)sz) {
        free(buf); fclose(f); return NULL;
    }
    fclose(f);
    *out_sz = (size_t)sz;
    return buf;
}

static uint32_t yyh_crc32_buf(const uint8_t *data, size_t len) {
    uint32_t crc = 0xFFFFFFFFu;
    for (size_t i = 0; i < len; ++i) {
        crc ^= (uint32_t)data[i];
        for (int b = 0; b < 8; ++b) {
            crc = (crc >> 1) ^ (0xEDB88320u & (uint32_t)(-(int32_t)(crc & 1u)));
        }
    }
    return crc ^ 0xFFFFFFFFu;
}

/* Strictly apply a compliant .yyhpatch binary delta IN VOLATILE RAM — ZERO modified ROM file on disk!
 * Supports dynamic volatile expansion up to 4 MB (0x00400000) for 2..4 simultaneous Character Mods,
 * and returns a bitmask of 1-based patched fighter slots (`1u << c`, c in 1..11) via `patched_slot_mask_out`. */
static bool apply_yyhpatch_in_ram(
    uint8_t **rom_buf_io,
    size_t *rom_sz_io,
    const char *patch_path,
    uint32_t *patched_slot_mask_out
) {
    if (patched_slot_mask_out) *patched_slot_mask_out = 0;
    if (!rom_buf_io || !*rom_buf_io || !rom_sz_io) return false;
    uint8_t *rom_buf = *rom_buf_io;
    size_t rom_sz = *rom_sz_io;

    size_t psz = 0;
    uint8_t *pbuf = load_file_u8(patch_path, &psz);
    if (!pbuf) {
        fprintf(stderr, "[YYH-HD] Could not open Mod patch: %s\n", patch_path);
        return false;
    }
    if (psz < 16 || memcmp(pbuf, "YYHP", 4) != 0) {
        fprintf(stderr, "[YYH-HD] Invalid .yyhpatch header.\n");
        free(pbuf);
        return false;
    }
    uint32_t ver = 0, exp_crc = 0, n_chunks = 0;
    memcpy(&ver, pbuf + 4, 4);
    memcpy(&exp_crc, pbuf + 8, 4);
    memcpy(&n_chunks, pbuf + 12, 4);
    if (ver != 1) {
        fprintf(stderr, "[YYH-HD] Unsupported .yyhpatch version: %u\n", ver);
        free(pbuf);
        return false;
    }
    uint32_t act_crc = yyh_crc32_buf(rom_buf, rom_sz);
    if (exp_crc != 0 && exp_crc != act_crc) {
        fprintf(stderr, "[YYH-HD] Official ROM CRC32 mismatch for Mod patch: got %08X, expected %08X\n", act_crc, exp_crc);
        free(pbuf);
        return false;
    }

    /* Pass 1: validate chunk table and compute required volatile ROM size (up to native MD 4 MB limit). */
    const size_t MAX_MD_ROM_SZ = 0x00400000u;
    size_t scan_pos = 16;
    size_t max_end = rom_sz;
    for (uint32_t i = 0; i < n_chunks; ++i) {
        if (scan_pos + 8 > psz) { free(pbuf); return false; }
        uint32_t off = 0, clen = 0;
        memcpy(&off, pbuf + scan_pos, 4);
        memcpy(&clen, pbuf + scan_pos + 4, 4);
        scan_pos += 8;
        if (scan_pos + clen > psz || (size_t)off + (size_t)clen > MAX_MD_ROM_SZ) {
            fprintf(stderr, "[YYH-HD] Out-of-bounds .yyhpatch chunk #%u (off=0x%X len=%u)\n", i, off, clen);
            free(pbuf);
            return false;
        }
        size_t end_off = (size_t)off + (size_t)clen;
        if (end_off > max_end) max_end = end_off;
        scan_pos += clen;
    }

    if (max_end > rom_sz) {
        size_t new_sz = MAX_MD_ROM_SZ;
        uint8_t *grown = (uint8_t *)realloc(rom_buf, new_sz);
        if (!grown) {
            fprintf(stderr, "[YYH-HD] Failed expanding volatile ROM buffer to %zu bytes.\n", new_sz);
            free(pbuf);
            return false;
        }
        memset(grown + rom_sz, 0xFF, new_sz - rom_sz);
        rom_buf = grown;
        rom_sz = new_sz;
        *rom_buf_io = rom_buf;
        *rom_sz_io = rom_sz;
    }

    /* Pass 2: apply all delta chunks in RAM and detect which fighter slots (1..11) were patched. */
    size_t pos = 16;
    uint32_t applied = 0;
    uint32_t slot_mask = 0;
    for (uint32_t i = 0; i < n_chunks; ++i) {
        uint32_t off = 0, clen = 0;
        memcpy(&off, pbuf + pos, 4);
        memcpy(&clen, pbuf + pos + 4, 4);
        pos += 8;
        memcpy(rom_buf + off, pbuf + pos, clen);
        pos += clen;
        applied++;

        uint64_t a0 = (uint64_t)off;
        uint64_t a1 = (uint64_t)off + (uint64_t)clen;
        for (int s = 0; s < 11; ++s) {
            uint64_t bank0 = 0x000E0000ull + (uint64_t)s * 0x00020000ull;
            uint64_t bank1 = bank0 + 0x00020000ull;
            uint64_t port0 = 0x00260000ull + (uint64_t)s * 0x00000200ull;
            uint64_t port1 = port0 + 0x00000200ull;
            if ((a0 < bank1 && a1 > bank0) || (a0 < port1 && a1 > port0)) {
                slot_mask |= (1u << (s + 1));
            }
        }
    }
    if (patched_slot_mask_out) *patched_slot_mask_out = slot_mask;
    fprintf(stderr, "[YYH-HD] Applied in-RAM Character Mod patch (%u chunks, %zu B, rom_sz=0x%zX, slot_mask=0x%X) on verified official ROM (CRC32=%08X).\n",
            applied, psz, rom_sz, slot_mask, act_crc);
    free(pbuf);
    return true;
}

static void update_window_title(SDL_Window *win, double fps) {
    const char *hd_lbl = (g_l4_char_cnt > 0 && g_l4_enable)
                         ? ((g_mod_stage_cnt > 0) ? "L4+L3 Mod HD" : "L4 Mod + Proc HD")
                         : ((g_mod_stage_cnt > 0) ? "L3 Mod HD-2D" : "Procedural HD-2D");
    const char *mode_lbl[3] = { hd_lbl, "Sony PVM CRT", "MD Raw" };
    const char *st_name = (is_stage_mod_active_for_stage(g_active_stage_idx) && g_stage_mod.name[0])
                          ? g_stage_mod.name
                          : ((g_active_stage_idx >= 0 && g_active_stage_idx < 8)
                             ? STAGE_TITLES[g_active_stage_idx] : "Menu");
    char title[384];
    if (g_ai.enabled) {
        const char *hud_tag = g_ai.last_hud[0] ? g_ai.last_hud : g_ai.mode;
        char van_tag[96];
        if (!g_ai.replay_mode && !g_ai.match_from_builder) {
            if (g_in_battle_now && g_ai.vanilla_is_training)
                snprintf(van_tag, sizeof(van_tag), "Vanilla Training");
            else if (g_ai.has_launcher_ai)
                snprintf(van_tag, sizeof(van_tag), "Vanilla %s", g_ai.vanilla_ai_takeover ? "AI:ON" : "ROM-CPU");
            else
                snprintf(van_tag, sizeof(van_tag), "Vanilla Menu");
            hud_tag = van_tag;
        }
        snprintf(title, sizeof(title),
                 "YYH HD-2D | %s | %s | %s | %.0f FPS | [F1]Mode [F5]Rematch [F6]Spr:%s%s [F9]Rand%s [F11]AI [Alt+Enter]Full",
                 mode_lbl[g_render_mode], hud_tag, st_name, fps,
                 g_sprite_cel_hd ? "Cel" : "Px",
                 (g_l4_char_cnt > 0) ? (g_l4_enable ? " [F7]L4:ON" : " [F7]L4:OFF") : "",
                 g_debug_hitboxes ? " [F10]HB:ON" : "");
    } else {
        snprintf(title, sizeof(title),
                 "Yu Yu Hakusho HD-2D | %s | Stage: %s | %.1f FPS | [F1]Mode [F2]Bloom:%s [F3]Shadow:%s [F4]HUD:%s [F6]Spr:%s%s%s [F11]Full",
                 mode_lbl[g_render_mode], st_name, fps,
                 g_bloom_enable ? "ON" : "OFF",
                 g_shadow_enable ? "ON" : "OFF",
                 g_hud_enable ? "HD" : "MD",
                 g_sprite_cel_hd ? "Cel" : "Px",
                 (g_l4_char_cnt > 0) ? (g_l4_enable ? " [F7]L4:ON" : " [F7]L4:OFF") : "",
                 g_debug_hitboxes ? " [F10]HB:ON" : "");
    }
    g_sdl.SetWindowTitle(win, title);
}

/* Apply embedded Win32 application icon (resource 101) AND detach Windows Chinese IME from our SDL2 window */
#ifdef _WIN32
static BOOL CALLBACK apply_win_icon_cb(HWND hwnd, LPARAM lparam) {
    HICON *icons = (HICON *)lparam;
    if (icons[0]) SendMessageW(hwnd, WM_SETICON, ICON_BIG,   (LPARAM)icons[0]);
    if (icons[1]) SendMessageW(hwnd, WM_SETICON, ICON_SMALL, (LPARAM)icons[1]);
    disable_window_ime(hwnd);
    return TRUE;
}

static BOOL CALLBACK force_show_win_cb(HWND hwnd, LPARAM lparam) {
    (void)lparam;
    LONG style = GetWindowLongW(hwnd, GWL_STYLE);
    if ((style & WS_CAPTION) != 0) {
        ShowWindow(hwnd, SW_SHOWNORMAL);
        SetWindowPos(hwnd, HWND_TOPMOST, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_SHOWWINDOW);
        SetWindowPos(hwnd, HWND_NOTOPMOST, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_SHOWWINDOW);
        BringWindowToTop(hwnd);
        SetForegroundWindow(hwnd);
        UpdateWindow(hwnd);
    }
    return TRUE;
}

static void force_show_window_foreground(void) {
    /* Defeat any inherited SW_HIDE STARTUPINFO from pythonw / background studio servers! */
    EnumThreadWindows(GetCurrentThreadId(), force_show_win_cb, 0);
}

static void apply_embedded_window_icon(void) {
    HINSTANCE hinst = (HINSTANCE)get_self_module();
    HICON icons[2];
    icons[0] = (HICON)LoadImageW(hinst, MAKEINTRESOURCEW(101), IMAGE_ICON,
                                 GetSystemMetrics(SM_CXICON), GetSystemMetrics(SM_CYICON), LR_DEFAULTCOLOR);
    icons[1] = (HICON)LoadImageW(hinst, MAKEINTRESOURCEW(101), IMAGE_ICON,
                                 GetSystemMetrics(SM_CXSMICON), GetSystemMetrics(SM_CYSMICON), LR_DEFAULTCOLOR);
    if (icons[0] || icons[1]) {
        EnumThreadWindows(GetCurrentThreadId(), apply_win_icon_cb, (LPARAM)icons);
    }
}

static void set_app_user_model_id(const wchar_t *app_id) {
    HMODULE sh = LoadLibraryW(L"shell32.dll");
    if (!sh) return;
    typedef HRESULT (WINAPI *SetAumidFn)(PCWSTR);
    SetAumidFn fn = (SetAumidFn)GetProcAddress(sh, "SetCurrentProcessExplicitAppUserModelID");
    if (fn) fn(app_id);
    FreeLibrary(sh);
}
#else
static void force_show_window_foreground(void) {
    if (g_sdl.RaiseWindow && g_main_win) g_sdl.RaiseWindow(g_main_win);
}
static void apply_embedded_window_icon(void) {}
#endif

/* ============================================================================
 * Entry Point (Shared by Pure DLL Export & Optional Standalone Build)
 * ==========================================================================*/
/* Headless OpenGL 3.3 visual verification harness for Netplay Scoreboard, Corner Ping & Anime Banners */
static int run_preview_net_ui(const char *out_dir) {
    g_mute_audio = true;
    memset(&g_net, 0, sizeof(g_net));
    g_net.cfg.enabled = true;
    g_net.cfg.ranked = true;
    g_net.cfg.player_count = 2;
    g_net.cfg.local_seat = 0;
    g_net.cfg.slots[0] = 4; /* Yusuke */
    g_net.cfg.slots[3] = 6; /* Sensui */
    g_net.cfg.teams[0] = 1;
    g_net.cfg.teams[3] = 4;
    g_net.cfg.stage = 6;
    g_net.cfg.rounds_to_win = 2;
    g_net.cfg.input_delay = 2;
    g_net.cfg.transport = NET_TRANSPORT_RELAY;
    strcpy(g_net.cfg.mode, "1v1");
    g_net.rtt_ms = 48.0;
    g_net.rtt_sum_ms = 48.0;
    g_net.rtt_samples = 1;
    g_net.rollback_count = 3;

    if (!net_build_round_state()) {
        fprintf(stderr, "[PREVIEW-NET-UI] net_build_round_state failed.\n");
        return 1;
    }
    g_override_input = true;
    g_override_mask[0] = g_override_mask[1] = g_override_mask[2] = g_override_mask[3] = 0;
    for (int f = 0; f < 275; ++f) g_core.run();

    char fn[512];
    /* 1. Round 1 banner + Center Scoreboard (0-0) + Top-Right Ping */
    g_net.current_round = 1;
    g_net.rounds_won[1] = 0; g_net.rounds_won[4] = 0;
    g_net.banner_round_frames = 75;
    g_net.ko_pending = false;
    g_net_victory_active = false;
    render_frame_to_fbo();
    snprintf(fn, sizeof(fn), "%s/net_ui_round1.png", out_dir);
    save_scene_png(fn);

    /* 2. FIGHT! banner + Scoreboard (1-0, 1P orb lit) */
    g_net.current_round = 2;
    g_net.rounds_won[1] = 1; g_net.rounds_won[4] = 0;
    g_net.banner_round_frames = 22;
    render_frame_to_fbo();
    snprintf(fn, sizeof(fn), "%s/net_ui_fight.png", out_dir);
    save_scene_png(fn);

    /* 3. FINAL ROUND banner (1-1 tiebreaker, both orbs lit!) */
    g_net.current_round = 3;
    g_net.rounds_won[1] = 1; g_net.rounds_won[4] = 1;
    g_net.banner_round_frames = 75;
    render_frame_to_fbo();
    snprintf(fn, sizeof(fn), "%s/net_ui_final_round.png", out_dir);
    save_scene_png(fn);

    /* 4. Mid-match K.O.! banner */
    g_net.current_round = 1;
    g_net.rounds_won[1] = 0; g_net.rounds_won[4] = 0;
    g_net.banner_round_frames = 0;
    g_net.ko_pending = true;
    g_net.ko_winner_team = 1;
    g_net.confirmed_frame = 200;
    g_net.ko_confirmed_frame = 180;
    render_frame_to_fbo();
    snprintf(fn, sizeof(fn), "%s/net_ui_ko.png", out_dir);
    save_scene_png(fn);

    /* 5. Post-Match Celebratory VICTORY Showcase (2-0) */
    g_net.current_round = 2;
    g_net.rounds_won[1] = 2; g_net.rounds_won[4] = 0;
    g_net.ko_pending = false;
    g_net.winner_team = 1;
    g_net.match_finished = true;
    g_net.cfg.local_seat = 0;
    g_net_victory_active = true;
    g_net_victory_sec = 0.85f;
    g_net_victory_total = 5.5f;
    render_frame_to_fbo();
    snprintf(fn, sizeof(fn), "%s/net_ui_victory.png", out_dir);
    save_scene_png(fn);

    /* 6. Post-Match DEFEAT Showcase (0-2 perspective) */
    g_net.cfg.local_seat = 1;
    render_frame_to_fbo();
    snprintf(fn, sizeof(fn), "%s/net_ui_defeat.png", out_dir);
    save_scene_png(fn);

    g_net_victory_active = false;
    g_net.cfg.enabled = false;
    g_override_input = false;
    printf("[PREVIEW-NET-UI] Saved 6 netplay UI screenshots to %s\n", out_dir);
    return 0;
}

/* Headless OpenGL 3.3 E2E visual & WRAM verification harness for Vanilla-Menu OSD + Dynamic AI Binding */
static int run_preview_vanilla_osd(const char *out_dir) {
    g_mute_audio = true;
    memset(&g_ai, 0, sizeof(g_ai));
    g_ai.enabled = true;
    g_ai.has_launcher_ai = true;
    g_ai.vanilla_ai_takeover = true;
    g_ai.match_from_builder = false;
    g_ai.menu_entry_seen = true;
    strcpy(g_ai.lang, "zh");
    strcpy(g_ai.duel_ai_badge, "V3.0A");
    strcpy(g_ai.crowd_ai_badge, "V1.5");
    strcpy(g_ai.ai_badge, "V3.0A");
    for (int i = 0; i < 4; ++i) {
        g_ai.slot_pad_port[i] = -1;
        g_ai.live_slot_pad_port[i] = -1;
        g_ai.live_port_target_slot[i] = -1;
        g_ai.vanilla_native_ctrl[i] = 0xFFu;
    }

    char fn[512];
    /* 1. Boot cleanly to Practice Menu (same exact button sequence as verify_live_gl_match2.py) */
    bs_step4(271, 0, 0, 0, 0);
    bs_tap_p(0, ACT_START, 45); bs_tap_p(0, ACT_START, 45);
    bs_tap_p(0, ACT_START, 45); bs_tap_p(0, ACT_START, 65);
    bs_tap_p(0, ACT_START, 75); /* Mode Select */
    bs_tap_p(0, ACT_DOWN,  25); bs_tap_p(0, ACT_START, 75); /* Practice Menu */

    render_frame_to_fbo();
    snprintf(fn, sizeof(fn), "%s/osd_1_practice_hub.png", out_dir);
    save_scene_png(fn);

    uint8_t *prac_snap = (uint8_t *)malloc(g_savestate_sz);
    if (prac_snap) g_core.serialize(prac_snap, g_savestate_sz);

    /* 2. Tag Match 2v2 ENTRY: 0 human -> P1 joins -> P2 joins -> F11 toggle OFF */
    bs_tap_p(0, ACT_DOWN, 25); bs_tap_p(0, ACT_START, 65);
    bs_tap_p(0, ACT_A, 30); /* P1 joins -> P2/P3/P4 AI takeover */
    render_frame_to_fbo();
    snprintf(fn, sizeof(fn), "%s/osd_2_entry_tag_p1.png", out_dir);
    save_scene_png(fn);

    uint8_t *entry_p1_snap = (uint8_t *)malloc(g_savestate_sz);
    if (entry_p1_snap) g_core.serialize(entry_p1_snap, g_savestate_sz);

    bs_tap_p(1, ACT_A, 30); /* P2 also joins -> P3/P4 AI takeover */
    render_frame_to_fbo();
    snprintf(fn, sizeof(fn), "%s/osd_3_entry_tag_p1p2.png", out_dir);
    save_scene_png(fn);

    g_ai.vanilla_ai_takeover = false; /* Simulate [F11] pause */
    render_frame_to_fbo();
    snprintf(fn, sizeof(fn), "%s/osd_4_entry_f11_off.png", out_dir);
    save_scene_png(fn);

    /* 3. Re-enable AI takeover, start Tag Match 2v2 (1P + 3 CPU) and verify live WRAM binding + L4 + Toast! */
    g_ai.vanilla_ai_takeover = true;
    if (entry_p1_snap) g_core.unserialize(entry_p1_snap, g_savestate_sz);
    bs_tap_p(0, ACT_START, 80);
    YYH_VdpState vdp;
    memset(&vdp, 0, sizeof(vdp));
    bool entered_tag = false;
    for (int att = 0; att < 25; ++att) {
        g_core.get_vdp_state(&vdp);
        if (ram_u16(vdp.work_ram, 0x8404) == 0x0100 && vdp.ntab == 0xC000 && ram_i16(vdp.work_ram, 0x8478) > 0) {
            entered_tag = true;
            break;
        }
        bs_tap_p(0, (att % 2 == 0) ? ACT_A : ACT_START, 40);
    }
    if (entered_tag) {
        static const uint32_t SB[4] = { 0x8400, 0x8800, 0x8C00, 0x9000 };
        g_core.get_vdp_state(&vdp);
        for (int s = 0; s < 4; ++s) g_ai.vanilla_native_ctrl[s] = ram_u8(vdp.work_ram, SB[s] + 0x76);
        g_ai.vanilla_match_bound = true;
        ai_apply_vanilla_binding(&vdp, true);
        bs_step4(120, 0, 0, 0, 0); /* Advance into visible gameplay/intro with toast still active */
        g_core.get_vdp_state(&vdp);
        printf("[PREVIEW-VANILLA] TAG2V2 native_ctrl=[%u,%u,%u,%u] live_ctrl=[%u,%u,%u,%u] teams=[%u,%u,%u,%u] ai_ports=[%d,%d,%d,%d] port_slots=[%d,%d,%d,%d]\n",
               g_ai.vanilla_native_ctrl[0], g_ai.vanilla_native_ctrl[1], g_ai.vanilla_native_ctrl[2], g_ai.vanilla_native_ctrl[3],
               ram_u8(vdp.work_ram, 0x8476), ram_u8(vdp.work_ram, 0x8876), ram_u8(vdp.work_ram, 0x8C76), ram_u8(vdp.work_ram, 0x9076),
               ram_u8(vdp.work_ram, 0x846F), ram_u8(vdp.work_ram, 0x886F), ram_u8(vdp.work_ram, 0x8C6F), ram_u8(vdp.work_ram, 0x906F),
               (int)g_ai.live_ai_port[0], (int)g_ai.live_ai_port[1], (int)g_ai.live_ai_port[2], (int)g_ai.live_ai_port[3],
               g_ai.live_port_target_slot[0], g_ai.live_port_target_slot[1], g_ai.live_port_target_slot[2], g_ai.live_port_target_slot[3]);
        render_frame_to_fbo();
        snprintf(fn, sizeof(fn), "%s/osd_5_tag2v2_battle.png", out_dir);
        save_scene_png(fn);
        printf("[PREVIEW-VANILLA] TAG2V2 L4 hits=[%d,%d,%d,%d]\n",
               (int)g_l4_draws[0].active, (int)g_l4_draws[1].active, (int)g_l4_draws[2].active, (int)g_l4_draws[3].active);
    }

    /* 4. Training Mode: verify dummy stays 0xFF (NEVER hijacked!) + toast! */
    if (prac_snap) {
        g_core.unserialize(prac_snap, g_savestate_sz);
        bs_tap_p(0, ACT_DOWN, 25); bs_tap_p(0, ACT_DOWN, 25); bs_tap_p(0, ACT_START, 65);
        bool entered_tr = false;
        for (int att = 0; att < 25; ++att) {
            g_core.get_vdp_state(&vdp);
            if (ram_u16(vdp.work_ram, 0x8404) == 0x0100 && vdp.ntab == 0xC000 && ram_i16(vdp.work_ram, 0x8478) > 0) {
                entered_tr = true;
                break;
            }
            bs_tap_p(0, (att % 2 == 0) ? ACT_A : ACT_START, 40);
        }
        if (entered_tr) {
            static const uint32_t SB[4] = { 0x8400, 0x8800, 0x8C00, 0x9000 };
            g_core.get_vdp_state(&vdp);
            for (int s = 0; s < 4; ++s) g_ai.vanilla_native_ctrl[s] = ram_u8(vdp.work_ram, SB[s] + 0x76);
            g_ai.vanilla_match_bound = true;
            ai_apply_vanilla_binding(&vdp, true);
            bs_step4(40, 0, 0, 0, 0);
            g_core.get_vdp_state(&vdp);
            printf("[PREVIEW-VANILLA] TRAINING is_training=%d A063=%u A065=%u live_ctrl=[%u,%u,%u,%u] ai_ports=[%d,%d,%d,%d]\n",
                   (int)g_ai.vanilla_is_training, ram_u8(vdp.work_ram, 0xA063), ram_u8(vdp.work_ram, 0xA065),
                   ram_u8(vdp.work_ram, 0x8476), ram_u8(vdp.work_ram, 0x8876), ram_u8(vdp.work_ram, 0x8C76), ram_u8(vdp.work_ram, 0x9076),
                   (int)g_ai.live_ai_port[0], (int)g_ai.live_ai_port[1], (int)g_ai.live_ai_port[2], (int)g_ai.live_ai_port[3]);
            render_frame_to_fbo();
            snprintf(fn, sizeof(fn), "%s/osd_6_training.png", out_dir);
            save_scene_png(fn);
        }
    }

    free(prac_snap);
    free(entry_p1_snap);
    g_override_input = false;
    g_ai.enabled = false;
    printf("[PREVIEW-VANILLA] Done.\n");
    return 0;
}

static int yyh_hd_run_main(int argc, char **argv) {
    setvbuf(stdout, NULL, _IONBF, 0);
    setvbuf(stderr, NULL, _IONBF, 0);
#ifdef _WIN32
    set_app_user_model_id(L"YYH.MakyouToitsusen.HD2D.1");
    timeBeginPeriod(1);
#endif
    resolve_dirs();

    char rom_path[YYH_PATH_MAX];
    snprintf(rom_path, sizeof(rom_path), "%s/roms/YuYuHakusho_MakyouToitsusen_Japan.md", g_root_dir);
    char mod_patch_path[YYH_PATH_MAX];
    mod_patch_path[0] = '\0';
    const char *verify_dir = NULL;
    const char *preview_net_ui_dir = NULL;
    const char *preview_vanilla_dir = NULL;
    const char *ai_cfg_path = NULL;
    const char *net_cfg_path = NULL;
    int max_frames = 0;
    int cli_render_mode = -1;
    g_render_mode = 0;
    bool quick_battle = false;
    int qb_p1 = 4, qb_p2 = 11, qb_stage = -1;

    for (int i = 1; i < argc; ++i) {
        if (strcmp(argv[i], "--verify-all") == 0 && i + 1 < argc) {
            verify_dir = argv[++i];
        } else if (strcmp(argv[i], "--preview-net-ui") == 0 && i + 1 < argc) {
            preview_net_ui_dir = argv[++i];
        } else if (strcmp(argv[i], "--preview-vanilla-osd") == 0 && i + 1 < argc) {
            preview_vanilla_dir = argv[++i];
        } else if (strcmp(argv[i], "--ai-cfg") == 0 && i + 1 < argc) {
            ai_cfg_path = argv[++i];
        } else if (strcmp(argv[i], "--net-cfg") == 0 && i + 1 < argc) {
            net_cfg_path = argv[++i];
        } else if (strcmp(argv[i], "--rom") == 0 && i + 1 < argc) {
            strncpy(rom_path, argv[++i], sizeof(rom_path) - 1);
            rom_path[sizeof(rom_path) - 1] = '\0';
        } else if (strcmp(argv[i], "--mod-patch") == 0 && i + 1 < argc) {
            strncpy(mod_patch_path, argv[++i], sizeof(mod_patch_path) - 1);
            mod_patch_path[sizeof(mod_patch_path) - 1] = '\0';
        } else if (strcmp(argv[i], "--smoke-frames") == 0 && i + 1 < argc) {
            max_frames = atoi(argv[++i]);
        } else if (strcmp(argv[i], "--render-mode") == 0 && i + 1 < argc) {
            cli_render_mode = yyh_parse_render_mode_str(argv[++i]);
        } else if (strcmp(argv[i], "--debug-hitboxes") == 0) {
            g_debug_hitboxes = true;
        } else if (strcmp(argv[i], "--hd-inspector") == 0) {
            g_hd_inspector = true;
        } else if (strcmp(argv[i], "--hd-packs") == 0 && i + 1 < argc) {
            strncpy(g_cli_hd_packs_u8, argv[++i], sizeof(g_cli_hd_packs_u8) - 1);
            g_cli_hd_packs_u8[sizeof(g_cli_hd_packs_u8) - 1] = '\0';
        } else if (strcmp(argv[i], "--stage-mod") == 0 && i + 1 < argc) {
            strncpy(g_cli_stage_mod_u8, argv[++i], sizeof(g_cli_stage_mod_u8) - 1);
            g_cli_stage_mod_u8[sizeof(g_cli_stage_mod_u8) - 1] = '\0';
        } else if (strcmp(argv[i], "--quick-battle") == 0 && i + 1 < argc) {
            quick_battle = true;
            sscanf(argv[++i], "%d,%d,%d", &qb_p1, &qb_p2, &qb_stage);
        } else if (strcmp(argv[i], "--mod-id") == 0 && i + 1 < argc) {
            const char *spec = argv[++i];
            const char *eq = strchr(spec, '=');
            if (eq) {
                int ms = atoi(spec);
                if (ms >= 1 && ms <= 11) {
                    strncpy(g_ai.mod_id_utf8[ms], eq + 1, sizeof(g_ai.mod_id_utf8[0]) - 1);
                }
            }
        }
    }

    if (net_cfg_path) {
        if (!net_load_cfg_file(net_cfg_path)) return 1;
        if (g_net.cfg.rom_utf8[0]) {
            strncpy(rom_path, g_net.cfg.rom_utf8, sizeof(rom_path) - 1);
            rom_path[sizeof(rom_path) - 1] = '\0';
        }
        if (g_net.cfg.mod_patch_utf8[0] && !g_net.cfg.ranked && mod_patch_path[0] == '\0') {
            strncpy(mod_patch_path, g_net.cfg.mod_patch_utf8, sizeof(mod_patch_path) - 1);
            mod_patch_path[sizeof(mod_patch_path) - 1] = '\0';
        }
        if (g_net.cfg.hd_packs_utf8[0] && g_cli_hd_packs_u8[0] == '\0') {
            strncpy(g_cli_hd_packs_u8, g_net.cfg.hd_packs_utf8, sizeof(g_cli_hd_packs_u8) - 1);
            g_cli_hd_packs_u8[sizeof(g_cli_hd_packs_u8) - 1] = '\0';
        }
        if (g_net.cfg.stage_mod_dir_utf8[0] && !g_net.cfg.ranked && g_cli_stage_mod_u8[0] == '\0') {
            strncpy(g_cli_stage_mod_u8, g_net.cfg.stage_mod_dir_utf8, sizeof(g_cli_stage_mod_u8) - 1);
            g_cli_stage_mod_u8[sizeof(g_cli_stage_mod_u8) - 1] = '\0';
        }
        if (g_net.cfg.initial_render_mode >= 0 && g_net.cfg.initial_render_mode <= 2)
            g_render_mode = g_net.cfg.initial_render_mode;
    } else if (ai_cfg_path) {
        if (!ai_load_cfg_file(ai_cfg_path)) return 1;
        if (g_ai.rom_utf8[0]) {
            strncpy(rom_path, g_ai.rom_utf8, sizeof(rom_path) - 1);
            rom_path[sizeof(rom_path) - 1] = '\0';
        }
        if (g_ai.mod_patch_utf8[0] && mod_patch_path[0] == '\0') {
            strncpy(mod_patch_path, g_ai.mod_patch_utf8, sizeof(mod_patch_path) - 1);
            mod_patch_path[sizeof(mod_patch_path) - 1] = '\0';
        }
        if (g_ai.debug_hitboxes)
            g_debug_hitboxes = true;
        if (g_ai.initial_render_mode >= 0 && g_ai.initial_render_mode <= 2)
            g_render_mode = g_ai.initial_render_mode;
    }
    if (cli_render_mode >= 0 && cli_render_mode <= 2) {
        g_render_mode = cli_render_mode;
    }
    {
        const char *env_hb = getenv("YYH_DEBUG_HITBOXES");
        if (env_hb && env_hb[0] == '1' && !g_net.cfg.ranked) g_debug_hitboxes = true;
    }

    const char *env_hl = getenv("YYH_HEADLESS");
    bool env_headless = (env_hl && env_hl[0] == '1');
    bool headless_run = env_headless || (verify_dir != NULL) || (preview_net_ui_dir != NULL) || (preview_vanilla_dir != NULL) ||
                        (g_net.cfg.enabled && g_net.cfg.chromeless) ||
                        (g_ai.enabled && (g_ai.chromeless || g_ai.test_frames > 0 || g_ai.replay_verify_out_utf8[0] != '\0'));
    int init_w = g_net.cfg.enabled ? (MD_W * g_net.cfg.zoom) : (g_ai.enabled ? (MD_W * g_ai.zoom) : VIRT_W);
    int init_h = g_net.cfg.enabled ? (ACT_H * g_net.cfg.zoom) : (g_ai.enabled ? (ACT_H * g_ai.zoom) : VIRT_H);

    /* 1. Dynamically load SDL2 from bin dir (SDL2.dll on Windows, libSDL2.dylib on macOS) */
    char sdl_path[YYH_PATH_MAX];
    snprintf(sdl_path, sizeof(sdl_path), "%s/%s", g_bin_dir, YYH_SDL2_LIB_NAME);
#ifdef _WIN32
    {
        wchar_t wbin[MAX_PATH];
        if (MultiByteToWideChar(CP_UTF8, 0, g_bin_dir, -1, wbin, MAX_PATH) > 0)
            SetDllDirectoryW(wbin);
    }
#endif
    if (!sdl2_load(&g_sdl, sdl_path)) {
        fprintf(stderr, "[YYH-HD] Failed to load %s from bin directory.\n", YYH_SDL2_LIB_NAME);
        return 1;
    }

#ifdef _WIN32
    /* Windows audio uses native WinMM waveOut (works even with BizHawk's audio-stripped SDL2.dll!) */
    uint32_t sdl_flags = SDL_INIT_VIDEO | SDL_INIT_GAMECONTROLLER;
#else
    /* macOS / POSIX uses SDL2 CoreAudio/QueueAudio directly via standard libSDL2 */
    uint32_t sdl_flags = SDL_INIT_VIDEO | SDL_INIT_AUDIO | SDL_INIT_GAMECONTROLLER;
#endif
    if (g_sdl.Init(sdl_flags) != 0) {
        fprintf(stderr, "[YYH-HD] SDL_Init failed: %s\n", g_sdl.GetError());
        return 1;
    }

    /* 2. Create OpenGL 3.3 Core window */
    g_sdl.GL_SetAttribute(SDL_GL_RED_SIZE, 8);
    g_sdl.GL_SetAttribute(SDL_GL_GREEN_SIZE, 8);
    g_sdl.GL_SetAttribute(SDL_GL_BLUE_SIZE, 8);
    g_sdl.GL_SetAttribute(SDL_GL_DOUBLEBUFFER, 1);
    g_sdl.GL_SetAttribute(SDL_GL_CONTEXT_MAJOR_VERSION, 3);
    g_sdl.GL_SetAttribute(SDL_GL_CONTEXT_MINOR_VERSION, 3);
    g_sdl.GL_SetAttribute(SDL_GL_CONTEXT_PROFILE_MASK, SDL_GL_CONTEXT_PROFILE_CORE);
#ifdef __APPLE__
    /* macOS strictly requires Forward-Compatible Core Profile to unlock GLSL #version 330 core! */
    g_sdl.GL_SetAttribute(SDL_GL_CONTEXT_FLAGS, SDL_GL_CONTEXT_FORWARD_COMPATIBLE_FLAG);
#endif

    uint32_t win_flags = SDL_WINDOW_OPENGL | SDL_WINDOW_RESIZABLE |
                         (headless_run ? SDL_WINDOW_HIDDEN : SDL_WINDOW_SHOWN);
#ifdef __APPLE__
    win_flags |= SDL_WINDOW_ALLOW_HIGHDPI;
#endif
    const char *init_title = (g_render_mode == 2)
        ? "Yu Yu Hakusho: Makyou Toitsusen — 1994 Classic"
        : ((g_render_mode == 1)
            ? "Yu Yu Hakusho: Makyou Toitsusen — Sony PVM CRT"
            : "Yu Yu Hakusho: Makyou Toitsusen — HD-2D Remaster");
    SDL_Window *win = g_sdl.CreateWindow(init_title,
                                         SDL_WINDOWPOS_CENTERED, SDL_WINDOWPOS_CENTERED,
                                         init_w, init_h, win_flags);
    if (!win) {
        fprintf(stderr, "[YYH-HD] SDL_CreateWindow failed: %s\n", g_sdl.GetError());
        return 1;
    }
    g_main_win = win;
    if (!headless_run) {
        g_sdl.StopTextInput();
        apply_embedded_window_icon();
        force_show_window_foreground();
    }
    SDL_GLContext glctx = g_sdl.GL_CreateContext(win);
    if (!glctx) {
        fprintf(stderr, "[YYH-HD] SDL_GL_CreateContext failed: %s (OpenGL 3.3 Core required — please install/update your GPU driver)\n", g_sdl.GetError());
        return 1;
    }
#ifdef __APPLE__
    /* macOS Quartz WindowServer always composites tear-free, while SDL2's Cocoa
     * swapInterval=1 waits on CVDisplayLink and deadlocks when a Mac's display sleeps
     * or runs headless/clamshell; our 59.92Hz pacer locks NTSC timing accurately. */
    g_sdl.GL_SetSwapInterval(0);
#else
    /* Netplay uses its own sub-ms QPC 59.92Hz pacer + DWM desktop composition; disabling OpenGL
     * SwapInterval(1) removes 1-3 frames (17-50ms) of GPU swap-chain latency & 60Hz/59.92Hz beat hitches! */
    const char *env_net_vsync = getenv("YYH_NET_VSYNC");
    bool want_vsync = (!headless_run) && (!g_net.cfg.enabled || (env_net_vsync && env_net_vsync[0] == '1'));
    g_sdl.GL_SetSwapInterval(want_vsync ? 1 : 0);
#endif

    if (!gl33_load(&g_sdl) || !init_gl_resources()) {
        fprintf(stderr, "[YYH-HD] Failed initializing OpenGL 3.3 Core resources.\n");
        return 1;
    }

    /* 3. Load hooked Genesis Plus GX core & ROM */
    if (!load_gpgx_core()) return 1;
    size_t rom_sz = 0;
    uint8_t *rom_buf = load_file_u8(rom_path, &rom_sz);
    if (!rom_buf) {
        fprintf(stderr, "[YYH-HD] Could not open ROM: %s\n", rom_path);
        return 1;
    }
    g_patched_slot_mask = 0;
    if (mod_patch_path[0] != '\0') {
        if (!apply_yyhpatch_in_ram(&rom_buf, &rom_sz, mod_patch_path, &g_patched_slot_mask)) {
            free(rom_buf);
            return 1;
        }
    }
    apply_custom_fighter_hd_packs(g_patched_slot_mask);
    uint32_t patched_slot_mask = g_patched_slot_mask;

    g_core.set_environment(cb_environment);
    g_core.set_video_refresh(cb_video_refresh);
    g_core.set_audio_sample(cb_audio_sample);
    g_core.set_audio_sample_batch(cb_audio_sample_batch);
    g_core.set_input_poll(cb_input_poll);
    g_core.set_input_state(cb_input_state);
    g_core.init();

    memset(&g_game_info_ext, 0, sizeof(g_game_info_ext));
    g_game_info_ext.dir             = g_sys_dir_utf8;
    g_game_info_ext.name            = "YuYuHakusho_MakyouToitsusen_Japan";
    g_game_info_ext.ext             = "md";
    g_game_info_ext.data            = rom_buf;
    g_game_info_ext.size            = rom_sz;
    g_game_info_ext.file_in_archive = true;
    g_game_info_ext.persistent_data = false;

    retro_game_info rgi;
    memset(&rgi, 0, sizeof(rgi));
    rgi.path = "YuYuHakusho_MakyouToitsusen_Japan.md";
    rgi.data = rom_buf;
    rgi.size = rom_sz;
    if (!g_core.load_game(&rgi)) {
        fprintf(stderr, "[YYH-HD] retro_load_game failed.\n");
        return 1;
    }
    /* Synthesize zero-asset Procedural 32x32 HUD portraits & cache fighter CRAM palettes from loaded ROM! */
    build_procedural_rom_portraits(rom_buf, rom_sz);
    load_rom_fighter_palettes(rom_buf, rom_sz, patched_slot_mask);
    g_game_info_ext.data = NULL;
    /* Keep patched ROM mirror in RAM for real-time 68000 hitbox debug overlay (F10) */
    free(g_rom_copy);
    g_rom_copy    = rom_buf;
    g_rom_copy_sz = rom_sz;

    /* Enable 6-button Mega Drive controller on Port 1 + SEGA Team Player 4P Multitap on Port 2!
     * (Preserves legacy 2-port mode only when playing back old pre-multitap replays.) */
    g_core.set_controller_port_device(0, RETRO_DEVICE_MDPAD_6B);
    if (g_ai.replay_mode && !g_ai.flexible_roster && g_ai.rec_ports != 4)
        g_core.set_controller_port_device(1, RETRO_DEVICE_MDPAD_6B);
    else
        g_core.set_controller_port_device(1, RETRO_DEVICE_MDPAD_6B_TEAMPLAYER);

    retro_system_av_info av;
    memset(&av, 0, sizeof(av));
    g_core.get_system_av_info(&av);
    double target_fps = (av.timing.fps > 40.0 && av.timing.fps < 70.0) ? av.timing.fps : 59.922743;
    int audio_hz = (av.timing.sample_rate > 20000.0) ? (int)round(av.timing.sample_rate) : 44100;
    g_cap_audio_hz = audio_hz;

    g_savestate_sz = g_core.serialize_size();
    if (g_savestate_sz > 0) g_savestate_buf = (uint8_t *)malloc(g_savestate_sz);

    /* Headless automated verification path */
    if (verify_dir || preview_net_ui_dir || preview_vanilla_dir) {
        int rc = verify_dir ? run_verify_all(verify_dir)
               : (preview_net_ui_dir ? run_preview_net_ui(preview_net_ui_dir)
                                     : run_preview_vanilla_osd(preview_vanilla_dir));
        free(g_rom_copy); g_rom_copy = NULL; g_rom_copy_sz = 0;
        free(g_ai.builder_state_buf);
        free(g_savestate_buf);
        g_core.unload_game();
        g_core.deinit();
        g_sdl.GL_DeleteContext(glctx);
        g_sdl.DestroyWindow(win);
        g_main_win = NULL;
        g_sdl.Quit();
#ifdef _WIN32
        timeEndPeriod(1);
#endif
        return rc;
    }

    /* 4. Open 44.1kHz Stereo Audio, Connect AI Launcher Bridge & Scan Controllers */
    if (!headless_run && ((!g_ai.enabled && !g_net.cfg.enabled) || (g_ai.enabled && g_ai.sound_on) || (g_net.cfg.enabled && g_net.cfg.sound_on)))
        winmm_audio_init(audio_hz);
    else
        g_mute_audio = true;
    scan_controllers();
#ifdef _WIN32
    SetConsoleOutputCP(65001);
#endif

    /* Standalone 60fps Deterministic Rollback Netplay Mode */
    if (g_net.cfg.enabled) {
        int rc = run_netplay_session(win, init_w, init_h, target_fps, headless_run);
        stage_mod_free_resources();
        winmm_audio_close();
        for (int i = 0; i < 4; ++i)
            if (g_controllers[i]) g_sdl.GameControllerClose(g_controllers[i]);
        free(g_rom_copy); g_rom_copy = NULL; g_rom_copy_sz = 0;
        free(g_ai.builder_state_buf);
        free(g_savestate_buf);
        g_core.unload_game();
        g_core.deinit();
        g_sdl.GL_DeleteContext(glctx);
        g_sdl.DestroyWindow(win);
        g_main_win = NULL;
        g_sdl.Quit();
#ifdef _WIN32
        timeEndPeriod(1);
#endif
        return rc;
    }

    /* Standalone 60fps HD-2D Replay Player Mode */
    if (g_ai.enabled && g_ai.replay_mode) {
        int rc = run_replay_player(win, init_w, init_h, target_fps, headless_run);
        winmm_audio_close();
        free(g_rom_copy); g_rom_copy = NULL; g_rom_copy_sz = 0;
        free(g_ai.builder_state_buf);
        free(g_savestate_buf);
        g_core.unload_game();
        g_core.deinit();
        g_sdl.GL_DeleteContext(glctx);
        g_sdl.DestroyWindow(win);
        g_main_win = NULL;
        g_sdl.Quit();
#ifdef _WIN32
        timeEndPeriod(1);
#endif
        return rc;
    }

    if (g_ai.enabled) {
        if (!ai_socket_connect()) {
            fprintf(stderr, "[YYH-HD] Could not connect to AI launcher server on port %d.\n", g_ai.port);
            return 1;
        }
        char hello[128], resp[256];
        snprintf(hello, sizeof(hello), "{\"type\":\"hello\",\"mode\":\"%s\"}", g_ai.mode);
        if (!ai_send_recv(hello, resp, sizeof(resp))) {
            fprintf(stderr, "[YYH-HD] AI launcher handshake failed.\n");
            return 1;
        }
        if (!g_ai.compat_manual) {
            if (ai_ensure_builder_state()) {
                ai_direct_build_match(false);
            } else {
                fprintf(stderr, "[YYH-HD] Builder state init failed; continuing in manual entry.\n");
            }
        }
    } else {
        if (quick_battle) {
            /* Instant Playtest Mode: jump straight into 1P Human vs 2P CPU combat ON the active stage (<0.5s)! */
            strcpy(g_ai.mode, "1v1");
            g_ai.flexible_roster = true;
            g_ai.s0 = (qb_p1 >= 1 && qb_p1 <= 11) ? qb_p1 : 4;
            g_ai.s3 = (qb_p2 >= 1 && qb_p2 <= 11) ? qb_p2 : 11;
            g_ai.stage = (qb_stage >= 0 && qb_stage <= 14 && (qb_stage & 1) == 0)
                         ? qb_stage
                         : (g_stage_mod.active ? g_stage_mod.base_stage_id : 6);
            g_ai.slot_brain[0] = BRAIN_HUMAN;
            g_ai.slot_brain[1] = BRAIN_NONE;
            g_ai.slot_brain[2] = BRAIN_NONE;
            g_ai.slot_brain[3] = BRAIN_ROM_CPU;
            g_ai.slot_team[0] = 1;
            g_ai.slot_team[3] = 4;
            g_ai.slot_dev[0] = DEV_KB1_PAD0;
            g_ai.slot_pad_port[0] = 0;
            g_ai.slot_pad_port[1] = -1;
            g_ai.slot_pad_port[2] = -1;
            g_ai.slot_pad_port[3] = -1;
            g_ai.rom_diff = 4; /* Hard CPU sparring partner */
            g_ai.record_replay = false;
            g_ai.seed = (unsigned)yyh_tick_ms();
            srand(g_ai.seed);
            if (ai_ensure_builder_state()) {
                ai_direct_build_match(false);
            }
            if (!headless_run) force_show_window_foreground();
        }
        printf("===================================================================\n");
        printf("  Yu Yu Hakusho: Makyou Toitsusen — Procedural HD-2D + Modular HD Packs\n");
        printf("  1P Controls : WASD/Arrows=D-Pad | J=A K=B L=C | U=X I=Y O=Z | Enter=Start\n");
        printf("  Gamepad     : Plug-and-Play 6-Button Controller (Port 1 & Port 2)\n");
        printf("  Hotkeys     : [F1] Mode (HD-2D/CRT/Raw)  [F2] Bloom  [F3] Shadows\n");
        printf("                [F4] HD/MD HUD  [F5] QuickRematch/Save  [F6] Cel/Pixel  [Ctrl+F7] Hot-Reload\n");
        printf("                [Ctrl+F8] Inspector  [F11/Alt+Enter] Fullscreen  [F12] Screenshot  [Esc] Quit\n");
        printf("===================================================================\n");
    }

    int frame_total = 0;

    /* 5. Main Real-Time 60fps Game Loop */
    bool running = true;
    uint64_t freq = g_sdl.GetPerformanceFrequency();
    double frame_sec = 1.0 / target_fps;
    uint64_t next_tick = g_sdl.GetPerformanceCounter();
    uint64_t fps_t0 = next_tick;
    int fps_frames = 0;
    int shot_idx = 1;

    while (running) {
        SDL_Event ev;
        while (g_sdl.PollEvent(&ev)) {
            if (ev.type == SDL_QUIT) {
                running = false;
            } else if (ev.type == SDL_WINDOWEVENT && ev.window.event == SDL_WINDOWEVENT_FOCUS_GAINED) {
                g_sdl.StopTextInput();
                disable_foreground_window_ime();
            } else if (ev.type == SDL_CONTROLLERDEVICEADDED || ev.type == SDL_CONTROLLERDEVICEREMOVED) {
                scan_controllers();
            } else if (ev.type == SDL_KEYDOWN && !ev.key.repeat) {
                int sc = ev.key.keysym.scancode;
                bool alt  = (ev.key.keysym.mod & 0x0300) != 0;
                bool ctrl = (ev.key.keysym.mod & 0x00C0) != 0;
                if (sc == SDL_SCANCODE_ESCAPE) {
                    running = false;
                } else if (sc == SDL_SCANCODE_F1) {
                    g_render_mode = (g_render_mode + 1) % 3;
                } else if (sc == SDL_SCANCODE_F2) {
                    g_bloom_enable = !g_bloom_enable;
                } else if (sc == SDL_SCANCODE_F3) {
                    g_shadow_enable = !g_shadow_enable;
                } else if (sc == SDL_SCANCODE_F4) {
                    g_hud_enable = !g_hud_enable;
                } else if (sc == SDL_SCANCODE_F6) {
                    g_sprite_cel_hd = !g_sprite_cel_hd;
                } else if (sc == SDL_SCANCODE_F7) {
                    if (ctrl) {
                        reload_hd_mod_packs();
                    } else if (g_l4_char_cnt > 0) {
                        g_l4_enable = !g_l4_enable;
                        printf("[YYH-HD] Modular L4 Fighters: %s\n", g_l4_enable ? "ON" : "OFF");
                    }
                } else if (sc == SDL_SCANCODE_F8 && ctrl) {
                    g_hd_inspector = !g_hd_inspector;
                    printf("[YYH-HD] HD Frame Inspector: %s\n", g_hd_inspector ? "ON" : "OFF");
                } else if (sc == SDL_SCANCODE_F5) {
                    if (g_ai.enabled && !g_ai.match_from_builder && g_ai.vanilla_start_valid && g_ai.vanilla_start_state) {
                        ai_check_live_controls_reload(true);
                        if (g_ai.was_in_battle || g_ai.rec_active || g_ai.ko_tail_active || g_ai.rec_len > 0)
                            ai_finalize_recording("rematch", g_ai.last_valid_fighters_json);
                        if (g_core.unserialize(g_ai.vanilla_start_state, g_ai.vanilla_start_sz)) {
                            memset(g_shadow_slots, 0, sizeof(g_shadow_slots));
                            winmm_audio_reset();
                            g_ai.was_in_battle = false;
                            g_ai.in_battle_frames = 0;
                            g_ai.round_patch_frames = 0;
                            g_ai.intro_frames = g_ai.vanilla_playable_snapped ? 300 : 0;
                            g_ai.init_x0 = 0;
                            g_ai.q_idx = 5;
                            memset(g_ai.q_pad, 0, sizeof(g_ai.q_pad));
                            g_ai.rec_len = 0;
                            g_ai.ko_tail_active = false;
                            g_ai.ko_tail_frames = 0;
                            g_ai.last_valid_fighters_json[0] = '\0';
                            YYH_VdpState vdp_f5;
                            memset(&vdp_f5, 0, sizeof(vdp_f5));
                            g_core.get_vdp_state(&vdp_f5);
                            if (vdp_f5.work_ram) {
                                static const uint32_t SB[4] = { 0x8400, 0x8800, 0x8C00, 0x9000 };
                                for (int s = 0; s < 4; ++s) {
                                    if (ram_u16(vdp_f5.work_ram, SB[s] + 0x04) == 0x0100)
                                        ram_write_u8(vdp_f5.work_ram, SB[s] + 0x76, g_ai.vanilla_native_ctrl[s]);
                                }
                                g_ai.vanilla_match_bound = true;
                                ai_apply_vanilla_binding(&vdp_f5, false);
                            }
                            bool is_en = (strcmp(g_ai.lang, "en") == 0);
                            osd_set_toast_utf8(is_en ? "INSTANT REMATCH (CURRENT MATCH)" : "已速重开当前局", false, 150);
                            next_tick = g_sdl.GetPerformanceCounter();
                        }
                    } else if (g_ai.enabled && !g_ai.compat_manual && g_ai.builder_state_buf) {
                        ai_check_live_controls_reload(true);
                        if (g_ai.was_in_battle || g_ai.rec_active || g_ai.ko_tail_active || g_ai.rec_len > 0)
                            ai_finalize_recording("rematch", g_ai.last_valid_fighters_json);
                        ai_direct_build_match(false);
                        next_tick = g_sdl.GetPerformanceCounter();
                    } else if (quick_battle && g_ai.builder_state_buf) {
                        ai_direct_build_match(false);
                        next_tick = g_sdl.GetPerformanceCounter();
                    } else if (!g_ai.enabled && g_savestate_buf) {
                        if (g_core.serialize(g_savestate_buf, g_savestate_sz)) {
                            g_savestate_valid = true;
                            printf("[YYH-HD] Quick State Saved (%zu bytes).\n", g_savestate_sz);
                        }
                    }
                } else if (sc == SDL_SCANCODE_F8 && !g_ai.enabled && g_savestate_buf && g_savestate_valid) {
                    if (g_core.unserialize(g_savestate_buf, g_savestate_sz)) {
                        memset(g_shadow_slots, 0, sizeof(g_shadow_slots));
                        winmm_audio_reset();
                        printf("[YYH-HD] Quick State Loaded.\n");
                    }
                } else if (sc == SDL_SCANCODE_F9 && g_ai.enabled && !g_ai.compat_manual && g_ai.builder_state_buf) {
                    ai_check_live_controls_reload(true);
                    if (g_ai.was_in_battle || g_ai.rec_active || g_ai.ko_tail_active || g_ai.rec_len > 0)
                        ai_finalize_recording("rematch", g_ai.last_valid_fighters_json);
                    ai_direct_build_match(true);
                    next_tick = g_sdl.GetPerformanceCounter();
                } else if (sc == SDL_SCANCODE_F10) {
                    g_debug_hitboxes = !g_debug_hitboxes;
                    printf("[YYH-HD] Debug Hitboxes: %s\n", g_debug_hitboxes ? "ON" : "OFF");
                } else if (sc == SDL_SCANCODE_F11) {
                    if (g_ai.enabled) {
                        if (!g_ai.match_from_builder) {
                            if (g_ai.has_launcher_ai) {
                                if (g_in_battle_now && g_ai.vanilla_is_training) {
                                    bool is_en = (strcmp(g_ai.lang, "en") == 0);
                                    osd_set_toast_utf8(is_en ? "TRAINING MODE | DUMMY STAYS VANILLA"
                                                             : "训练模式 · 木桩保持原版不接管", false, 150);
                                } else {
                                    g_ai.vanilla_ai_takeover = !g_ai.vanilla_ai_takeover;
                                    if (g_in_battle_now && g_ai.vanilla_match_bound) {
                                        YYH_VdpState vdp_f11;
                                        memset(&vdp_f11, 0, sizeof(vdp_f11));
                                        g_core.get_vdp_state(&vdp_f11);
                                        ai_apply_vanilla_binding(&vdp_f11, true);
                                    }
                                    printf("[YYH-HD] Vanilla-menu AI takeover: %s\n", g_ai.vanilla_ai_takeover ? "ON" : "OFF");
                                }
                            }
                        } else {
                            bool is_en = (strcmp(g_ai.lang, "en") == 0);
                            if (g_ai.flexible_roster && !g_ai.has_launcher_ai) {
                                osd_set_toast_utf8(is_en ? "NO NEURAL AI SEAT IN THIS MATCH"
                                                         : "当前局无神经网络 AI 席位", false, 150);
                            } else {
                                int tp = g_ai.toggle_port - 1;
                                if (tp < 0 || tp >= 4) tp = 1;
                                g_ai.ai_port[tp] = !g_ai.ai_port[tp];
                                ai_sync_legacy_flags();
                                ai_sync_live_from_builder();
                                g_ai.q_idx = 5;
                                memset(g_ai.q_pad, 0, sizeof(g_ai.q_pad));
                                bool to_rom = false;
                                if (g_ai.flexible_roster) {
                                    for (int s = 0; s < 4; ++s) {
                                        if (g_ai.slot_pad_port[s] == tp && g_ai.slot_brain[s] == BRAIN_AI && g_ai.slot_dev[s] == DEV_NONE) {
                                            to_rom = true;
                                            break;
                                        }
                                    }
                                }
                                char msg[160];
                                if (g_ai.ai_port[tp]) {
                                    if (is_en) snprintf(msg, sizeof(msg), "P%d NEURAL AI ACTIVE | [F11] %s", tp + 1, to_rom ? "ROM CPU" : "HUMAN");
                                    else       snprintf(msg, sizeof(msg), "P%d 神经网络 AI 已开启 · [F11] %s", tp + 1, to_rom ? "切原版CPU" : "切人类");
                                    osd_set_toast_utf8(msg, false, 160);
                                } else {
                                    if (is_en) snprintf(msg, sizeof(msg), "P%d SWITCHED TO %s | [F11] ENABLE AI", tp + 1, to_rom ? "1994 ROM CPU" : "HUMAN");
                                    else       snprintf(msg, sizeof(msg), "P%d 已切换为%s · [F11] 切回AI", tp + 1, to_rom ? "原版 1994 CPU" : "人类控制");
                                    osd_set_toast_utf8(msg, true, 160);
                                }
                            }
                        }
                    } else {
                        g_fullscreen = !g_fullscreen;
                        g_sdl.SetWindowFullscreen(win, g_fullscreen ? SDL_WINDOW_FULLSCREEN_DESKTOP : 0);
                    }
                } else if (alt && sc == SDL_SCANCODE_RETURN) {
                    g_fullscreen = !g_fullscreen;
                    g_sdl.SetWindowFullscreen(win, g_fullscreen ? SDL_WINDOW_FULLSCREEN_DESKTOP : 0);
                } else if (sc == SDL_SCANCODE_F12) {
                    char sfn[MAX_PATH];
                    snprintf(sfn, sizeof(sfn), "yyh_hd_shot_%03d.png", shot_idx++);
                    if (save_scene_png(sfn))
                        printf("[YYH-HD] Saved HD screenshot: %s\n", sfn);
                }
            }
        }

        poll_inputs();
        if (g_ai.enabled) {
            if (!ai_tick_before_run()) { running = false; break; }
        }
        g_core.run();
        if (g_stage_mod.active) {
            stage_mod_tick_mechanics();
        }
        if (g_ai.enabled) {
            if (!ai_tick_after_run()) { running = false; break; }
        }

        if (!headless_run || (g_ai.battle_frames % 10 == 0)) {
            render_frame_to_fbo();
            if (!headless_run) {
                int ww = init_w, wh = init_h;
                get_gl_drawable_size(win, &ww, &wh);
                present_fbo_to_window(ww, wh);
                g_sdl.GL_SwapWindow(win);
            }
        }

        /* High-precision 59.92Hz frame pacing (unlocked when running headless test_frames!) */
        if (!headless_run) {
            next_tick += (uint64_t)llround(frame_sec * (double)freq);
            uint64_t now = g_sdl.GetPerformanceCounter();
            if (now < next_tick) {
                double rem_ms = (double)(next_tick - now) * 1000.0 / (double)freq;
                if (rem_ms > 2.0) g_sdl.Delay((uint32_t)(rem_ms - 1.5));
                while (g_sdl.GetPerformanceCounter() < next_tick) { /* spin final ~1ms */ }
            } else if ((double)(now - next_tick) / (double)freq > 0.1) {
                next_tick = now; /* Resync after pause/drag */
            }
        }

        fps_frames++;
        frame_total++;
        if (max_frames > 0 && frame_total >= max_frames) running = false;
        double dt = (double)(g_sdl.GetPerformanceCounter() - fps_t0) / (double)freq;
        if (!headless_run && dt >= 0.5) {
            update_window_title(win, (double)fps_frames / dt);
            fps_frames = 0;
            fps_t0 = g_sdl.GetPerformanceCounter();
        }
    }

    /* Clean Shutdown */
    stage_mod_free_resources();
    if (g_ai.enabled) ai_socket_close();
    winmm_audio_close();
    for (int i = 0; i < 4; ++i)
        if (g_controllers[i]) g_sdl.GameControllerClose(g_controllers[i]);
    free(g_rom_copy); g_rom_copy = NULL; g_rom_copy_sz = 0;
    free(g_savestate_buf);
    g_core.unload_game();
    g_core.deinit();
    g_sdl.GL_DeleteContext(glctx);
    g_sdl.DestroyWindow(win);
    g_main_win = NULL;
    g_sdl.Quit();
#ifdef _WIN32
    timeEndPeriod(1);
#endif
    return 0;
}

#ifdef YYH_BUILD_DLL
YYH_EXPORT int YYH_CDECL yyh_hd_run_ai_cfg(const char *cfg_path_utf8) {
    if (!cfg_path_utf8 || !cfg_path_utf8[0]) return 1;
    char *argv[3] = { "yyh_hd", "--ai-cfg", (char *)cfg_path_utf8 };
    return yyh_hd_run_main(3, argv);
}

YYH_EXPORT int YYH_CDECL yyh_hd_run_net_cfg(const char *cfg_path_utf8) {
    if (!cfg_path_utf8 || !cfg_path_utf8[0]) return 1;
    char *argv[3] = { "yyh_hd", "--net-cfg", (char *)cfg_path_utf8 };
    return yyh_hd_run_main(3, argv);
}

YYH_EXPORT int YYH_CDECL yyh_hd_run_cli(int argc, char **argv) {
    return yyh_hd_run_main(argc, argv);
}

/* Pure deterministic unit-test hook for automated input-mapping & live-reload verification. */
YYH_EXPORT int YYH_CDECL yyh_hd_test_map_inputs(
    const char *cfg_path_utf8,
    const uint8_t *sdl_keys_512,
    const uint16_t *pad_masks_4,
    int in_battle,
    int force_live_reload,
    uint16_t *out_masks_4
) {
    if (!sdl_keys_512 || !pad_masks_4 || !out_masks_4) return 0;
    if (cfg_path_utf8 && cfg_path_utf8[0]) {
        if (!ai_load_cfg_file(cfg_path_utf8)) return 0;
    }
    if (force_live_reload) ai_check_live_controls_reload(true);
    compute_pad_masks_from_state(sdl_keys_512, false, pad_masks_4, in_battle != 0, out_masks_4);
    return 1;
}

typedef struct {
    uint32_t btn_mask;
    int16_t  axes[6];
} YYH_MockPad;

static uint8_t mock_gc_get_button(SDL_GameController *gc, int btn) {
    const YYH_MockPad *mp = (const YYH_MockPad *)gc;
    if (!mp || btn < 0 || btn >= 32) return 0;
    return (mp->btn_mask & (1u << btn)) ? 1u : 0u;
}
static int16_t mock_gc_get_axis(SDL_GameController *gc, int axis) {
    const YYH_MockPad *mp = (const YYH_MockPad *)gc;
    if (!mp || axis < 0 || axis >= 6) return 0;
    return mp->axes[axis];
}

/* Pure deterministic unit-test hook for gamepad token parsing (AI cfg + Netplay cfg + live reload + fallback). */
YYH_EXPORT int YYH_CDECL yyh_hd_test_pad_mapping(
    const char *cfg_path_utf8,
    int is_net_cfg,
    int pad_idx,
    int force_live_reload,
    uint32_t sdl_btn_mask,
    const int16_t *sdl_axes_6,
    uint16_t *out_mask
) {
    if (!out_mask || pad_idx < 0 || pad_idx >= 4) return 0;
    if (cfg_path_utf8 && cfg_path_utf8[0]) {
        bool ok = is_net_cfg ? net_load_cfg_file(cfg_path_utf8) : ai_load_cfg_file(cfg_path_utf8);
        if (!ok) return 0;
    }
    if (force_live_reload) ai_check_live_controls_reload(true);
    YYH_MockPad mp;
    memset(&mp, 0, sizeof(mp));
    mp.btn_mask = sdl_btn_mask;
    if (sdl_axes_6) memcpy(mp.axes, sdl_axes_6, sizeof(mp.axes));
    SDL2API saved_sdl = g_sdl;
    SDL_GameController *saved_gc = g_controllers[pad_idx];
    g_sdl.GameControllerGetButton = mock_gc_get_button;
    g_sdl.GameControllerGetAxis   = mock_gc_get_axis;
    g_controllers[pad_idx] = (SDL_GameController *)&mp;
    *out_mask = poll_gamepad_idx(pad_idx);
    g_controllers[pad_idx] = saved_gc;
    g_sdl = saved_sdl;
    return 1;
}
#else
int main(int argc, char **argv) {
    return yyh_hd_run_main(argc, argv);
}
#endif
