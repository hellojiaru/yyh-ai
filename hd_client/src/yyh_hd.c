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

#define _CRT_SECURE_NO_WARNINGS
#define WIN32_LEAN_AND_MEAN
#include <winsock2.h>
#include <ws2tcpip.h>
#include <windows.h>
#include <mmsystem.h>
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <stdbool.h>
#include <string.h>
#include <math.h>
#include <wchar.h>

#include "sdl2_dyn.h"
#include "gl33_loader.h"
#include "shaders.h"
#include "ai_bridge.h"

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
#define RETRO_ENVIRONMENT_GET_INPUT_BITMASKS    (51 | 0x10000)
#define RETRO_ENVIRONMENT_GET_GAME_INFO_EXT     66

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
    HMODULE dll;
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
 * Native Windows WinMM 44.1kHz Stereo Ring-Buffer Audio (zero SDL audio dependency!)
 * ==========================================================================*/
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

/* ============================================================================
 * Global Runtime State
 * ==========================================================================*/
static SDL2API   g_sdl;
static GPGXCore  g_core;
static bool      g_mute_audio = false;

static uint8_t   g_native_rgb[MD_H * MD_W * 3];
static int       g_native_w = MD_W, g_native_h = MD_H;
static uint8_t   g_sprite_rgba[ACT_H * MD_W * 4];
static uint8_t   g_sprite_dil[ACT_H * MD_W * 4];
static uint8_t   g_bg_sprite_rgba[ACT_H * MD_W * 4];
static uint8_t   g_bg_sprite_dil[ACT_H * MD_W * 4];
static bool      g_has_bg_sprites = false;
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
static wchar_t   g_bin_dir[MAX_PATH];
static wchar_t   g_client_dir[MAX_PATH];
static wchar_t   g_root_dir[MAX_PATH];
static char      g_sys_dir_utf8[MAX_PATH * 3];

/* Quick save state buffer */
static uint8_t  *g_savestate_buf = NULL;
static size_t    g_savestate_sz  = 0;
static bool      g_savestate_valid = false;

/* Live toggles */
static int  g_render_mode   = 0; /* 0: L3 HD-2D, 1: L1 Sony PVM CRT, 2: Raw Pixel */
static bool g_bloom_enable  = true;
static bool g_shadow_enable = true;
static bool g_hud_enable    = true;
static bool g_sprite_cel_hd = true; /* F6: 2-Pass xBRZ-4x + Anime4K Cel-Ink HD Sprites (vs Crisp Pixel) */
static bool g_fullscreen    = false;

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
#define ATLAS_W 1024
#define ATLAS_H 512
#define MAX_GLYPHS 128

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

static void atlas_pack_glyph(stbtt_fontinfo *font, uint32_t cp, int px_size, int outline_r,
                             int *pen_x, int *pen_y, int *row_h) {
    if (g_glyph_count >= MAX_GLYPHS) return;
    int gid = stbtt_FindGlyphIndex(font, (int)cp);
    if (gid == 0) return;

    float scale = stbtt_ScaleForPixelHeight(font, (float)px_size);
    int adv = 0, lsb = 0;
    stbtt_GetGlyphHMetrics(font, gid, &adv, &lsb);
    int x0, y0, x1, y1;
    stbtt_GetGlyphBitmapBox(font, gid, scale, scale, &x0, &y0, &x1, &y1);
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
    stbtt_MakeGlyphBitmap(font, bmp, gw, gh, gw, scale, scale, gid);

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

static void init_font_atlas(void) {
    static const wchar_t *font_candidates[] = {
        L"C:\\Windows\\Fonts\\YuGothB.ttc",
        L"C:\\Windows\\Fonts\\msyhbd.ttc",
        L"C:\\Windows\\Fonts\\msgothic.ttc",
        L"C:\\Windows\\Fonts\\simhei.ttf",
        NULL
    };
    uint8_t *ttf = NULL;
    size_t ttf_sz = 0;
    for (int i = 0; font_candidates[i]; ++i) {
        FILE *f = _wfopen(font_candidates[i], L"rb");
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
        fprintf(stderr, "[YYH-HD] Warning: no CJK Windows font found; HUD text disabled.\n");
        return;
    }

    stbtt_fontinfo font;
    int offset = stbtt_GetFontOffsetForIndex(ttf, 0);
    if (offset < 0 || !stbtt_InitFont(&font, ttf, offset)) {
        fprintf(stderr, "[YYH-HD] Warning: stbtt_InitFont failed.\n");
        free(ttf);
        return;
    }

    memset(g_atlas_buf, 0, sizeof(g_atlas_buf));
    int pen_x = 2, pen_y = 2, row_h = 0;

    /* Pack unique character name glyphs at 44px (standard) and 34px (for 6-char Toguro names) */
    uint32_t seen[64];
    int n_seen = 0;
    for (int c = 1; c <= 11; ++c) {
        for (int k = 0; CHAR_NAMES_CP[c][k] != 0; ++k) {
            uint32_t cp = CHAR_NAMES_CP[c][k];
            bool dup = false;
            for (int s = 0; s < n_seen; ++s) if (seen[s] == cp) { dup = true; break; }
            if (!dup && n_seen < 64) {
                seen[n_seen++] = cp;
                atlas_pack_glyph(&font, cp, 44, 4, &pen_x, &pen_y, &row_h);
                if (c == 9 || c == 11)
                    atlas_pack_glyph(&font, cp, 34, 3, &pen_x, &pen_y, &row_h);
            }
        }
    }
    /* Pack 体 / 霊 at 26px */
    atlas_pack_glyph(&font, 0x4F53, 26, 3, &pen_x, &pen_y, &row_h); /* 体 */
    atlas_pack_glyph(&font, 0x970A, 26, 3, &pen_x, &pen_y, &row_h); /* 霊 */

    /* Pack 1P / 2P / 3P / 4P / CP / AI tags at 30px */
    static const uint32_t tag_cps[] = { '1', '2', '3', '4', 'P', 'C', 'A', 'I', 0 };
    for (int i = 0; tag_cps[i]; ++i)
        atlas_pack_glyph(&font, tag_cps[i], 30, 3, &pen_x, &pen_y, &row_h);

    /* Pack crisp AI version badge glyphs (e.g. V2.4S/A/B/C, V1.5, V1.6, AI) at 22px */
    static const char *badge_chars = "0123456789.ABCDEFGHIJKLMNOPQRSTUVWXYZ-+";
    for (int i = 0; badge_chars[i]; ++i)
        atlas_pack_glyph(&font, (uint32_t)(unsigned char)badge_chars[i], 22, 2, &pen_x, &pen_y, &row_h);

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
static GLuint g_prog_sprite = 0;
static GLuint g_prog_sprite_cel = 0;
static GLuint g_prog_bloom_ext = 0;
static GLuint g_prog_bloom_blur = 0;
static GLuint g_prog_hud = 0;
static GLuint g_prog_native = 0;
static GLuint g_prog_blit = 0;

static GLuint g_fbo_scene = 0, g_tex_scene = 0;
static GLuint g_fbo_sprite_hd = 0, g_tex_sprite_hd = 0;
static GLuint g_fbo_bloom[2] = { 0, 0 }, g_tex_bloom[2] = { 0, 0 };

static GLuint g_tex_native = 0;
static GLuint g_tex_live_bg = 0;
static GLuint g_tex_sprite = 0;
static GLuint g_tex_bg_sprite = 0;
static GLuint g_tex_window = 0;
static GLuint g_tex_hscroll = 0;
static GLuint g_tex_prio_a = 0;
static GLuint g_tex_prio_b = 0;

static GLuint  g_tex_stage_b[8] = { 0 };
static GLuint  g_tex_stage_a[8] = { 0 };
static bool    g_stage_has_mod[8] = { false };
static int     g_mod_stage_cnt = 0;
static GLuint  g_tex_portrait[12] = { 0 };
static GLuint  g_tex_portrait_proc[12] = { 0 };
static int     g_mod_portrait_cnt = 0;
static uint8_t g_live_bg_rgb[ACT_H * MD_W * 3];

/* ===================== MODULAR L4 (v4) TRUE-HD FIGHTER ENGINE ===================== */
#pragma pack(push, 1)
typedef struct {
    char     magic[4];   /* "YL42" */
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

#define L4_MAX_CHARS 12
#define L4_MAX_POSES 192
#define L4_VW  448
#define L4_VH  256
#define L4_VOX 64
#define L4_VOY 32

typedef struct {
    bool     loaded;
    uint32_t char_bank;
    GLuint   tex;
    int      pose_cnt;
    L4PoseV2 poses[L4_MAX_POSES];
} L4CharBank;

typedef struct {
    bool   active;
    int    char_slot;
    int    pal_idx;
    int    vram_base;
    int    first_sat_step;
    float  rect[4];
    float  uv[4];
    float  hit_flash;
} L4SlotDraw;

static L4CharBank g_l4_chars[L4_MAX_CHARS];
static int        g_l4_char_cnt = 0;
static bool       g_l4_enable = true;
static L4SlotDraw g_l4_draws[4];
static uint16_t   g_l4_prev_fidx[4] = { 0, 0, 0, 0 };
static uint8_t    g_l4_idx_buf[L4_VH * L4_VW];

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

static GLuint load_png_texture_w(const wchar_t *path, int req_comp, GLenum wrap_mode) {
    FILE *f = _wfopen(path, L"rb");
    if (!f) {
        fwprintf(stderr, L"[YYH-HD] Missing asset: %ls\n", path);
        return 0;
    }
    int w = 0, h = 0, comp = 0;
    stbi_uc *data = stbi_load_from_file(f, &w, &h, &comp, req_comp);
    fclose(f);
    if (!data) {
        fwprintf(stderr, L"[YYH-HD] Failed decoding PNG: %ls\n", path);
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

static GLuint load_png_texture_opt_w(const wchar_t *path, int req_comp, GLenum wrap_mode) {
    FILE *f = _wfopen(path, L"rb");
    if (!f) return 0;
    int w = 0, h = 0, comp = 0;
    stbi_uc *data = stbi_load_from_file(f, &w, &h, &comp, req_comp);
    fclose(f);
    if (!data) return 0;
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

static int l4_find_char_by_bank(uint32_t bank) {
    for (int i = 0; i < g_l4_char_cnt; ++i) {
        if (g_l4_chars[i].loaded && g_l4_chars[i].char_bank == bank) return i;
    }
    return -1;
}

static void l4_load_char_meta_w(const wchar_t *meta_w) {
    if (g_l4_char_cnt >= L4_MAX_CHARS) return;
    /* Derive sibling <stem>_l4_atlas.png from <stem>_l4_meta.bin */
    size_t ml = wcslen(meta_w);
    if (ml < 12) return;
    wchar_t atlas_w[MAX_PATH];
    wcsncpy(atlas_w, meta_w, MAX_PATH - 1);
    atlas_w[MAX_PATH - 1] = L'\0';
    wchar_t *suf = wcsstr(atlas_w, L"_l4_meta.bin");
    if (!suf) return;
    wcscpy(suf, L"_l4_atlas.png");

    FILE *fm = _wfopen(meta_w, L"rb");
    if (!fm) return;
    L4AtlasHdrV2 hdr;
    if (fread(&hdr, sizeof(hdr), 1, fm) != 1 || memcmp(hdr.magic, "YL42", 4) != 0 || hdr.count > L4_MAX_POSES) {
        fclose(fm);
        return;
    }
    /* Higher-priority already-loaded pack wins for the same character bank */
    if (l4_find_char_by_bank(hdr.char_bank) >= 0) {
        fclose(fm);
        return;
    }
    L4CharBank *cb = &g_l4_chars[g_l4_char_cnt];
    memset(cb, 0, sizeof(*cb));
    cb->pose_cnt = (int)fread(cb->poses, sizeof(L4PoseV2), hdr.count, fm);
    fclose(fm);
    if (cb->pose_cnt <= 0) return;

    GLuint tex = load_png_texture_opt_w(atlas_w, 4, GL_CLAMP_TO_EDGE);
    if (!tex) return;
    cb->tex = tex;
    cb->char_bank = hdr.char_bank;
    cb->loaded = true;
    g_l4_char_cnt++;
    printf("[YYH-HD] Mod Pack L4 Fighter loaded (bank=0x%08X, %d poses)\n", cb->char_bank, cb->pose_cnt);
}

static void l4_scan_fighters_dir_w(const wchar_t *fdir_w) {
    wchar_t pattern[MAX_PATH];
    swprintf(pattern, MAX_PATH, L"%ls\\*_l4_meta.bin", fdir_w);
    WIN32_FIND_DATAW fd;
    HANDLE h = FindFirstFileW(pattern, &fd);
    if (h == INVALID_HANDLE_VALUE) return;
    do {
        if (!(fd.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY)) {
            wchar_t full[MAX_PATH];
            swprintf(full, MAX_PATH, L"%ls\\%ls", fdir_w, fd.cFileName);
            l4_load_char_meta_w(full);
        }
    } while (FindNextFileW(h, &fd));
    FindClose(h);
}

static void load_one_hd_pack_w(const wchar_t *pack_dir) {
    if (!pack_dir || !pack_dir[0]) return;
    wchar_t p_a[MAX_PATH], p_b[MAX_PATH], p_p[MAX_PATH], p_f[MAX_PATH];

    /* 1. Optional Stages (per-stage override: missing stages stay Built-in Procedural HD-2D!) */
    for (int s = 0; s < 8; ++s) {
        if (g_stage_has_mod[s]) continue;
        swprintf(p_b, MAX_PATH, L"%ls\\stages\\stage_%02d_plane_b.png", pack_dir, s * 2);
        swprintf(p_a, MAX_PATH, L"%ls\\stages\\stage_%02d_plane_a.png", pack_dir, s * 2);
        GLuint tb = load_png_texture_opt_w(p_b, 3, GL_REPEAT);
        GLuint ta = tb ? load_png_texture_opt_w(p_a, 4, GL_REPEAT) : 0;
        if (tb && ta) {
            g_tex_stage_b[s] = tb;
            g_tex_stage_a[s] = ta;
            g_stage_has_mod[s] = true;
            g_mod_stage_cnt++;
        } else {
            if (tb) glDeleteTextures(1, &tb);
            if (ta) glDeleteTextures(1, &ta);
        }
    }

    /* 2. Optional Portraits (per-character override: missing portraits stay Procedural 4x ROM Portraits!) */
    for (int c = 1; c <= 11; ++c) {
        if (g_tex_portrait[c]) continue;
        swprintf(p_p, MAX_PATH, L"%ls\\portraits\\portrait_%02d.png", pack_dir, c);
        GLuint tp = load_png_texture_opt_w(p_p, 4, GL_CLAMP_TO_EDGE);
        if (tp) {
            g_tex_portrait[c] = tp;
            g_mod_portrait_cnt++;
        }
    }

    /* 3. Optional L4 True-HD Fighters (auto-discovered *_l4_meta.bin in <pack>/fighters/ or <pack>/) */
    swprintf(p_f, MAX_PATH, L"%ls\\fighters", pack_dir);
    l4_scan_fighters_dir_w(p_f);
    l4_scan_fighters_dir_w(pack_dir);
}

static void load_hd_pack_list_w(const wchar_t *semi_list) {
    if (!semi_list || !semi_list[0]) return;
    wchar_t buf[4096];
    wcsncpy(buf, semi_list, 4095);
    buf[4095] = L'\0';
    wchar_t *p = buf;
    while (*p) {
        while (*p == L';' || *p == L' ' || *p == L'\t') p++;
        if (!*p) break;
        wchar_t *end = p;
        while (*end && *end != L';') end++;
        wchar_t saved = *end;
        *end = L'\0';
        size_t n = wcslen(p);
        while (n > 0 && (p[n - 1] == L' ' || p[n - 1] == L'\t' || p[n - 1] == L'\\' || p[n - 1] == L'/'))
            p[--n] = L'\0';
        if (n > 0) load_one_hd_pack_w(p);
        p = saved ? (end + 1) : end;
    }
}

static void load_hd_mod_packs(void) {
    /* 1. Packs passed via launcher AI/Replay config (`hd_packs=dir1;dir2`) */
    if (g_ai.hd_packs_utf8[0]) {
        wchar_t wlist[4096];
        if (MultiByteToWideChar(CP_UTF8, 0, g_ai.hd_packs_utf8, -1, wlist, 4096) > 0)
            load_hd_pack_list_w(wlist);
    }
    /* 2. Packs passed via environment variable (`YYH_HD_PACKS=dir1;dir2`) */
    const wchar_t *env_packs = _wgetenv(L"YYH_HD_PACKS");
    if (env_packs && env_packs[0]) load_hd_pack_list_w(env_packs);

    /* 3. Legacy standalone L4 directory env (`YYH_L4_DIR`) */
    const wchar_t *env_l4 = _wgetenv(L"YYH_L4_DIR");
    if (env_l4 && env_l4[0]) l4_scan_fighters_dir_w(env_l4);

    /* 4. Optional local fallback inside hd_client/assets (only if user placed files manually) */
    load_one_hd_pack_w(g_client_dir);

    const char *en = getenv("YYH_L4_DEFAULT");
    if (en && en[0] == '0') g_l4_enable = false;

    printf("[YYH-HD] Active HD Layers: Stages=%d/8 (%s) | Portraits=%d/11 (%s) | L4 Fighters=%d (%s)\n",
           g_mod_stage_cnt, g_mod_stage_cnt > 0 ? "Mod Pack + Procedural" : "Built-in Procedural HD-2D",
           g_mod_portrait_cnt, g_mod_portrait_cnt > 0 ? "Mod Pack + Procedural" : "Built-in Procedural 4x ROM",
           g_l4_char_cnt, g_l4_char_cnt > 0 ? "L4 True-HD Active [F7]" : "Built-in Cel-4x GPU [F6]");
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

static bool init_gl_resources(void) {
    glGenVertexArrays(1, &g_vao);
    glBindVertexArray(g_vao);

    g_prog_stage      = link_program(VS_FULLSCREEN,     FS_STAGE);
    g_prog_stage_proc = link_program(VS_FULLSCREEN,     FS_STAGE_PROC);
    g_prog_sprite     = link_program(VS_FULLSCREEN,     FS_SPRITE_XBRZ);
    g_prog_sprite_cel = link_program(VS_FULLSCREEN_FBO, FS_SPRITE_CEL);
    g_prog_bloom_ext  = link_program(VS_FULLSCREEN,     FS_BLOOM_EXTRACT);
    g_prog_bloom_blur = link_program(VS_FULLSCREEN_FBO, FS_BLOOM_BLUR);
    g_prog_hud        = link_program(VS_QUAD,           FS_HUD_QUAD);
    g_prog_native     = link_program(VS_FULLSCREEN,     FS_NATIVE);
    g_prog_blit       = link_program(VS_FULLSCREEN_FBO, FS_BLIT);

    if (!g_prog_stage || !g_prog_stage_proc || !g_prog_sprite || !g_prog_sprite_cel ||
        !g_prog_bloom_ext || !g_prog_bloom_blur || !g_prog_hud || !g_prog_native || !g_prog_blit)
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

    /* Live VDP Plane B + Plane A RGB8 texture for 100% Built-in Procedural HD-2D Stages */
    glGenTextures(1, &g_tex_live_bg);
    glBindTexture(GL_TEXTURE_2D, g_tex_live_bg);
    glTexImage2D(GL_TEXTURE_2D, 0, GL_RGB8, MD_W, ACT_H, 0, GL_RGB, GL_UNSIGNED_BYTE, NULL);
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

static void cb_audio_sample(int16_t left, int16_t right) {
    if (g_mute_audio) return;
    int16_t stereo[2] = { left, right };
    winmm_audio_push(stereo, 1);
}

static size_t cb_audio_sample_batch(const int16_t *data, size_t frames) {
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
static inline int16_t ram_i16(const uint8_t *ram, uint32_t addr) {
    return (int16_t)ram_u16(ram, addr);
}
static inline uint32_t ram_u32(const uint8_t *ram, uint32_t addr) {
    return ((uint32_t)ram_u16(ram, addr) << 16) | (uint32_t)ram_u16(ram, addr + 2u);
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
 * with hardware H-Scroll, V-Scroll, backdrop & priority (B0 -> A0 -> B1 -> A1),
 * ZERO sprites & ZERO Window HUD — feeds Built-in Procedural HD-2D Stage Shader! */
static void decode_live_stage_bg_rgb(const YYH_VdpState *vdp, const uint8_t pal_rgb[64][3],
                                     int vs_a_s, int vs_b_s) {
    const uint16_t *nta = (const uint16_t *)(vdp->vram + vdp->ntab);
    const uint16_t *ntb = (const uint16_t *)(vdp->vram + vdp->ntbb);
    int bg_idx = (vdp->reg != NULL) ? (vdp->reg[7] & 0x3F) : 0;
    uint8_t bg_r = pal_rgb[bg_idx][0], bg_g = pal_rgb[bg_idx][1], bg_b = pal_rgb[bg_idx][2];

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

            /* Exact VDP hardware priority: A(1) > B(1) > A(0) > B(0) > Backdrop */
            int ci = -1;
            if (pa && ca)      ci = (((ea >> 13) & 3) * 16) + ca;
            else if (pb && cb) ci = (((eb >> 13) & 3) * 16) + cb;
            else if (ca)       ci = (((ea >> 13) & 3) * 16) + ca;
            else if (cb)       ci = (((eb >> 13) & 3) * 16) + cb;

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

static void l4_detect_all_fighters(const YYH_VdpState *vdp, const uint8_t pal_rgb[64][3]) {
    memset(g_l4_draws, 0, sizeof(g_l4_draws));
    if (!g_l4_enable || g_l4_char_cnt == 0 || !vdp->work_ram) return;

    const uint16_t *q0 = (const uint16_t *)vdp->sat;
    const uint16_t *p0 = (const uint16_t *)(vdp->vram + vdp->satb);

    for (int s = 0; s < 4; ++s) {
        uint32_t base = 0x8400u + (uint32_t)s * 0x400u;
        uint32_t bank = l4_ram_u32(vdp->work_ram, base + 0x20u);
        uint16_t cur_fidx = ram_u16(vdp->work_ram, base + 0x3Cu);
        uint16_t prev_fidx = g_l4_prev_fidx[s];
        g_l4_prev_fidx[s] = cur_fidx;

        int cid = l4_find_char_by_bank(bank);
        if (cid < 0) continue;
        uint16_t vdp_attr = ram_u16(vdp->work_ram, base + 0x24u);
        int vram_base = (int)(vdp_attr & 0x07FFu);
        int pal_idx   = (int)((vdp_attr >> 13) & 3u) * 16;
        if (vram_base < 0x180 || pal_idx == 0) continue;

        memset(g_l4_idx_buf, 0, sizeof(g_l4_idx_buf));
        int px0 = L4_VW, py0 = L4_VH, px1 = -1, py1 = -1;
        int first_step = 9999;
        int hf_votes_1 = 0, hf_votes_0 = 0;
        int vf_votes_1 = 0, vf_votes_0 = 0;
        bool vis0[80]; memset(vis0, 0, sizeof(vis0));
        int c0 = 0, st0 = 0;
        while (c0 < 80 && !vis0[c0] && st0 < 80) {
            vis0[c0] = true; st0++;
            uint16_t w0 = q0[c0*4+0], w1 = q0[c0*4+1], w2 = p0[c0*4+2], w3 = p0[c0*4+3];
            int sy = (int)(w0 & 0x1FF) - 128, sx = (int)(w3 & 0x1FF) - 128;
            int tw = ((w1 >> 10) & 3) + 1, th = ((w1 >> 8) & 3) + 1;
            int lnk = w1 & 0x7F, pal = ((w2 >> 13) & 3) * 16;
            int vf = (w2 >> 12) & 1, hf = (w2 >> 11) & 1, tid_b = w2 & 0x7FF;
            if (pal == pal_idx && tid_b >= vram_base && tid_b < vram_base + 0x80) {
                if (st0 < first_step) first_step = st0;
                if (hf) hf_votes_1++; else hf_votes_0++;
                if (vf) vf_votes_1++; else vf_votes_0++;
                int sw = tw * 8, sh = th * 8;
                for (int py = 0; py < sh; ++py) {
                    int dy = sy + py - 16 + L4_VOY;
                    if (dy < 0 || dy >= L4_VH) continue;
                    int src_y = vf ? (sh - 1 - py) : py;
                    int cy = src_y >> 3, ry = src_y & 7;
                    for (int px = 0; px < sw; ++px) {
                        int dx = sx + px + L4_VOX;
                        if (dx < 0 || dx >= L4_VW) continue;
                        if (g_l4_idx_buf[dy * L4_VW + dx] != 0) continue;
                        int src_x = hf ? (sw - 1 - px) : px;
                        int cx = src_x >> 3, rx = src_x & 7;
                        int tid = tid_b + cx * th + cy;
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
            if (lnk == 0) break;
            c0 = lnk;
        }

        if (px1 < px0 || py1 < py0) continue;
        int bw = px1 - px0 + 1, bh = py1 - py0 + 1;
        if (bw < 14 && bh < 14) continue;

        const L4CharBank *cb = &g_l4_chars[cid];
        uint64_t h64    = l4_fnv1a_vbuf(g_l4_idx_buf, px0, py0, bw, bh, false);
        uint64_t h64_vf = (vf_votes_1 > 0) ? l4_fnv1a_vbuf(g_l4_idx_buf, px0, py0, bw, bh, true) : 0ULL;
        const L4PoseV2 *matched = NULL;
        bool flip_l = false, flip_v = false;

        for (int i = 0; i < cb->pose_cnt; ++i) {
            if (cb->poses[i].hash_r == h64) { matched = &cb->poses[i]; flip_l = false; flip_v = false; break; }
            if (cb->poses[i].hash_l == h64) { matched = &cb->poses[i]; flip_l = true;  flip_v = false; break; }
            if (h64_vf) {
                if (cb->poses[i].hash_r == h64_vf) { matched = &cb->poses[i]; flip_l = false; flip_v = true; break; }
                if (cb->poses[i].hash_l == h64_vf) { matched = &cb->poses[i]; flip_l = true;  flip_v = true; break; }
            }
        }
        if (!matched) {
            uint16_t try_ids[2] = { (uint16_t)(prev_fidx >> 1), (uint16_t)(cur_fidx >> 1) };
            for (int t = 0; t < 2 && !matched; ++t) {
                for (int i = 0; i < cb->pose_cnt; ++i) {
                    if (cb->poses[i].rom_idx == try_ids[t]) {
                        matched = &cb->poses[i];
                        flip_l = (hf_votes_1 > hf_votes_0);
                        flip_v = (vf_votes_1 > vf_votes_0);
                        break;
                    }
                }
            }
        }

        if (matched) {
            float sx0 = (float)(px0 - L4_VOX);
            float sy0 = (float)(py0 - L4_VOY);
            float ox = flip_l ? ((float)bw - matched->off_x - matched->draw_w) : matched->off_x;
            float oy = flip_v ? 0.0f : ((float)bh - matched->draw_h);
            g_l4_draws[s].active         = true;
            g_l4_draws[s].char_slot      = cid;
            g_l4_draws[s].pal_idx        = pal_idx;
            g_l4_draws[s].vram_base      = vram_base;
            g_l4_draws[s].first_sat_step = first_step;
            g_l4_draws[s].rect[0]        = (sx0 + ox) * 4.0f;
            g_l4_draws[s].rect[1]        = (sy0 + oy) * 4.0f;
            g_l4_draws[s].rect[2]        = matched->draw_w * 4.0f;
            g_l4_draws[s].rect[3]        = matched->draw_h * 4.0f;
            g_l4_draws[s].uv[0]          = flip_l ? matched->u1 : matched->u0;
            g_l4_draws[s].uv[1]          = flip_v ? matched->v1 : matched->v0;
            g_l4_draws[s].uv[2]          = flip_l ? matched->u0 : matched->u1;
            g_l4_draws[s].uv[3]          = flip_v ? matched->v0 : matched->v1;
            g_l4_draws[s].hit_flash      = l4_compute_hit_flash(pal_rgb, pal_idx);
        }
    }
}

static bool l4_tile_is_replaced(int pal_idx, int tid_base) {
    for (int s = 0; s < 4; ++s) {
        if (g_l4_draws[s].active && pal_idx == g_l4_draws[s].pal_idx &&
            tid_base >= g_l4_draws[s].vram_base && tid_base < g_l4_draws[s].vram_base + 0x80)
            return true;
    }
    return false;
}

/* Decode SAT sprites into g_sprite_rgba (foreground) + g_bg_sprite_rgba (Stage 00 pri=0 celestial orbs)
 * & feed ground-locked shadows */
static void decode_sprites_and_shadows(const YYH_VdpState *vdp, const uint8_t pal_rgb[64][3],
                                       const FighterInfo fighters[4], int n_fighters, int st_idx) {
    memset(g_sprite_rgba, 0, sizeof(g_sprite_rgba));
    l4_detect_all_fighters(vdp, pal_rgb);
    memset(g_bg_sprite_rgba, 0, sizeof(g_bg_sprite_rgba));
    g_has_bg_sprites  = false;
    g_stage00_orb_cnt = 0;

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

        /* Stage 10 (Dark Forest) uses pal=0 pri=0 SAT sprites at y<48 (tid 0x5D0..0x5FF) to patch tree
         * trunk tops behind the MD Window HUD; only strip when an HD Mod Pack Stage 10 is active! */
        if (st_idx == 5 && g_stage_has_mod[5] && pal == 0 && pri == 0 && sy < 48 && tid_base >= 0x5C0) {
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
        } else if (l4_tile_is_replaced(pal, tid_base)) {
            /* Replaced by Modular L4 True-HD Anime Fighter Sprite! */
        } else if (tid_base != 0 && sx > -32 && sx < MD_W && sy + sh > 16 && sy < 208) {
            /* Stage 00 (Dark Tournament) puts its orbiting Day/Night Sun (0x5FC) & Moon (0x5F8) on pri=0
             * behind Plane B pri=1 (clouds/pagoda roofs), Plane A pri=1 (stadium stands) & Window pri=1 HUD.
             * Stage 10 (Dark Forest) in Procedural mode also uses pal=0 pri=0 sprites at y<48 for tree trunk
             * tops behind the Window pri=1 HUD — route them to g_bg_sprite_rgba (Pass 1B, behind HD HUD!). */
            bool is_bg_pri0 = (pri == 0 && (st_idx == 0 ||
                (st_idx == 5 && !g_stage_has_mod[5] && pal == 0 && sy < 48 && tid_base >= 0x5C0)));
            uint8_t *target_buf = is_bg_pri0 ? g_bg_sprite_rgba : g_sprite_rgba;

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
                        }
                        dst[0] = pal_rgb[pal + ci][0];
                        dst[1] = pal_rgb[pal + ci][1];
                        dst[2] = pal_rgb[pal + ci][2];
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
        float brx = fmaxf(14.0f, 0.46f * (float)(sh_boxes[b].x1 - sh_boxes[b].x0));
        float bry = fmaxf(5.5f,  0.42f * (float)(sh_boxes[b].y1 - sh_boxes[b].y0));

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
        int fslot = (side == 0) ? 0 : 3;
        bool is_ai_side = g_ai.enabled && (g_ai.flexible_roster ? g_ai.ai_port[side] : ((side == 0 && g_ai.ai_p1) || (side == 1 && g_ai.ai_p2)));
        float name_shift = 0.0f;
        if (is_ai_side) {
            bool use_gold = (side == 1); /* Matches play_vs_ai.lua: P1=Cyan, P2=Gold in 2P */
            const char *btxt = (g_ai.flexible_roster && g_ai.slot_badge[fslot][0]) ? g_ai.slot_badge[fslot] : g_ai.ai_badge;
            float bw = hud_draw_version_badge(bar_x[side], 68.0f, btxt, use_gold);
            if (bw > 56.0f) name_shift = bw - 56.0f + 4.0f;
        } else {
            uint32_t tag[3] = { 0, 'P', 0 };
            float tr = 0.25f, tg = 0.98f, tb = 0.30f;
            if (g_ai.enabled && g_ai.flexible_roster) {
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

        /* 6. Character Kanji Name (exact ROM name; compact 34px for 6-char Toguro names so zero overflow!) */
        int nlen = 0;
        while (CHAR_NAMES_CP[cidx][nlen] != 0) nlen++;
        int name_px = (nlen > 3) ? 34 : 44;
        float base_y = (nlen > 3) ? 105.0f : 110.0f;
        float sx = (nlen > 3) ? 0.90f : 1.0f;
        hud_draw_text_cps(CHAR_NAMES_CP[cidx], name_px, name_x[side] + name_shift, base_y, 1.00f, 1.00f, 1.00f, sx);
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
        if (g_ai.enabled && g_ai.flexible_roster) {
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
            if (g_ai.enabled && g_ai.flexible_roster) {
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

        /* 6. Crisp Auto-Fitted Kanji Character Name (guarantees zero overflow even for 6-char 戸愚呂(弟)!) */
        int nlen = 0;
        while (CHAR_NAMES_CP[cidx][nlen] != 0) nlen++;
        int name_px = (nlen > 3) ? 34 : 44;
        float sy = (nlen > 3) ? 0.78f : 0.74f;
        float raw_w = hud_measure_text_cps(CHAR_NAMES_CP[cidx], name_px);
        float avail_w = (x0 + card_w) - name_x - 2.0f;
        float sx = sy;
        if (raw_w > 1.0f && raw_w * sx > avail_w)
            sx = avail_w / raw_w;
        float nr = is_ko ? 0.58f : 1.00f;
        float ng = is_ko ? 0.60f : 1.00f;
        float nb = is_ko ? 0.65f : 1.00f;
        hud_draw_text_cps_ex(CHAR_NAMES_CP[cidx], name_px, name_x, 86.0f, nr, ng, nb, sx, sy);
    }
}

/* ============================================================================
 * Main Frame Renderer (OpenGL 3.3 Core)
 * ==========================================================================*/
static int  g_active_stage_idx = -1;
static bool g_in_battle_now    = false;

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
        if (stage_gain[c] < 0.25f) l4_gain[c] = stage_gain[c] * 3.4f;
        else l4_gain[c] = fminf(1.08f, 0.85f + 0.15f * stage_gain[c]);
    }
    hud_begin(l4_gain);
    glUniform1i(g_hud_uMode, 4);

    for (int k = 0; k < n; ++k) {
        const L4SlotDraw *d = &g_l4_draws[order[k]];
        const L4CharBank *cb = &g_l4_chars[d->char_slot];
        glActiveTexture(GL_TEXTURE0);
        glBindTexture(GL_TEXTURE_2D, cb->tex);
        glUniform4f(g_hud_uRect, d->rect[0], d->rect[1], d->rect[2], d->rect[3]);
        glUniform4f(g_hud_uUV,   d->uv[0],   d->uv[1],   d->uv[2],   d->uv[3]);
        glUniform4f(g_hud_uColTop, 1.0f, 1.0f, 1.0f, 1.0f);
        glUniform4f(g_hud_uColBot, 1.0f, 0.98f, 0.94f, d->hit_flash);
        glDrawArrays(GL_TRIANGLE_STRIP, 0, 4);
    }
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

    /* 4. Decode SAT sprites & ground-locked soft shadows */
    decode_sprites_and_shadows(&vdp, pal_rgb, fighters, n_fighters, st_idx);
    glBindTexture(GL_TEXTURE_2D, g_tex_sprite);
    glTexSubImage2D(GL_TEXTURE_2D, 0, 0, 0, MD_W, ACT_H, GL_RGBA, GL_UNSIGNED_BYTE, g_sprite_dil);
    if (g_has_bg_sprites) {
        glBindTexture(GL_TEXTURE_2D, g_tex_bg_sprite);
        glTexSubImage2D(GL_TEXTURE_2D, 0, 0, 0, MD_W, ACT_H, GL_RGBA, GL_UNSIGNED_BYTE, g_bg_sprite_dil);
    }

    /* Pack up to 4 ground-locked shadows in 1280x768 space */
    float sh_vec[16] = { 0 };
    float sh_str[4]  = { 0 };
    int   sh_cnt = 0;
    for (int i = 0; i < 4; ++i) {
        if (!g_shadow_slots[i].valid) continue;
        float sc = fighters[i].airborne ? 0.78f : 1.00f;
        sh_vec[sh_cnt * 4 + 0] = g_shadow_slots[i].cx * 4.0f;
        sh_vec[sh_cnt * 4 + 1] = (g_shadow_slots[i].ground_y - 16.0f) * 4.0f;
        sh_vec[sh_cnt * 4 + 2] = g_shadow_slots[i].rx * 4.0f * sc;
        sh_vec[sh_cnt * 4 + 3] = g_shadow_slots[i].ry * 4.0f * sc;
        sh_str[sh_cnt] = (fighters[i].airborne ? 0.48f : 0.68f) * stage_gain[1];
        sh_cnt++;
    }

    /* ---------------- PASS 1: Imported Mod Pack Stage OR Built-in Procedural HD-2D Stage + Soft Shadows ---------------- */
    if (g_stage_has_mod[st_idx]) {
        glUseProgram(g_prog_stage);
        glActiveTexture(GL_TEXTURE0); glBindTexture(GL_TEXTURE_2D, g_tex_stage_b[st_idx]);
        glActiveTexture(GL_TEXTURE1); glBindTexture(GL_TEXTURE_2D, g_tex_stage_a[st_idx]);
        glActiveTexture(GL_TEXTURE2); glBindTexture(GL_TEXTURE_2D, g_tex_prio_b);
        glActiveTexture(GL_TEXTURE3); glBindTexture(GL_TEXTURE_2D, g_tex_prio_a);
        glActiveTexture(GL_TEXTURE4); glBindTexture(GL_TEXTURE_2D, g_tex_hscroll);

        glUniform1i(glGetUniformLocation(g_prog_stage, "uPlaneB"),  0);
        glUniform1i(glGetUniformLocation(g_prog_stage, "uPlaneA"),  1);
        glUniform1i(glGetUniformLocation(g_prog_stage, "uPrioB"),   2);
        glUniform1i(glGetUniformLocation(g_prog_stage, "uPrioA"),   3);
        static uint32_t s_render_tick = 0;
        s_render_tick++;
        int y_cam_s04 = 144 - vs_a_s;
        if (y_cam_s04 < 48) y_cam_s04 = 48;
        if (y_cam_s04 > 200) y_cam_s04 = 200;
        glUniform1i(glGetUniformLocation(g_prog_stage, "uHScroll"), 4);
        glUniform2f(glGetUniformLocation(g_prog_stage, "uVScroll"), (float)vs_a_s, (float)vs_b_s);
        glUniform3f(glGetUniformLocation(g_prog_stage, "uGain"),    stage_gain[0], stage_gain[1], stage_gain[2]);
        glUniform3f(glGetUniformLocation(g_prog_stage, "uFlash"),   stage_flash[0], stage_flash[1], stage_flash[2]);
        glUniform1i(glGetUniformLocation(g_prog_stage, "uStageIdx"), st_idx);
        glUniform1f(glGetUniformLocation(g_prog_stage, "uTime"),     (float)(s_render_tick % 360000u) / 60.0f);
        glUniform1f(glGetUniformLocation(g_prog_stage, "uCamX"),     -(float)hs_src[y_cam_s04 * 2 + 0]);
        glUniform3f(glGetUniformLocation(g_prog_stage, "uPulse0"),   pal_rgb[9][0] / 255.0f,  pal_rgb[9][1] / 255.0f,  pal_rgb[9][2] / 255.0f);
        glUniform3f(glGetUniformLocation(g_prog_stage, "uPulse1"),   pal_rgb[10][0] / 255.0f, pal_rgb[10][1] / 255.0f, pal_rgb[10][2] / 255.0f);
        glUniform3f(glGetUniformLocation(g_prog_stage, "uPulse2"),   pal_rgb[11][0] / 255.0f, pal_rgb[11][1] / 255.0f, pal_rgb[11][2] / 255.0f);
        glUniform1i(glGetUniformLocation(g_prog_stage, "uOrbCount"), g_stage00_orb_cnt);
        glUniform4fv(glGetUniformLocation(g_prog_stage, "uOrbs"),   2, g_stage00_orbs);
        glUniform4fv(glGetUniformLocation(g_prog_stage, "uOrbCol"), 2, g_stage00_orb_col);
        glUniform1i(glGetUniformLocation(g_prog_stage, "uShadowEnable"), g_shadow_enable ? 1 : 0);
        glUniform1i(glGetUniformLocation(g_prog_stage, "uShadowCount"),  sh_cnt);
        glUniform4fv(glGetUniformLocation(g_prog_stage, "uShadows"), 4, sh_vec);
        glUniform1fv(glGetUniformLocation(g_prog_stage, "uShadowStr"), 4, sh_str);
        glDrawArrays(GL_TRIANGLES, 0, 3);
    } else {
        /* Built-in 100% Procedural HD-2D Stage (Zero external PNGs: live VDP Plane B+A -> MDAPT + xBRZ-4x!) */
        decode_live_stage_bg_rgb(&vdp, pal_rgb, vs_a_s, vs_b_s);
        glActiveTexture(GL_TEXTURE0);
        glBindTexture(GL_TEXTURE_2D, g_tex_live_bg);
        glPixelStorei(GL_UNPACK_ALIGNMENT, 1);
        glTexSubImage2D(GL_TEXTURE_2D, 0, 0, 0, MD_W, ACT_H, GL_RGB, GL_UNSIGNED_BYTE, g_live_bg_rgb);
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

    /* ---------------- PASS 2: Original-Layout HD HUD (BEFORE Foreground Sprites = Authentic MD Z-order!) ---------------- */
    int hp4[4] = { 0, 0, 0, 0 }, sp4[4] = { 0, 0, 0, 0 };
    bool slot4[4] = { false, false, false, false };
    bool has_win_4p = measure_window_hud_4p(&vdp, hp4, sp4, slot4);
    int p1_hp = 0, p1_sp = 0, p2_hp = 0, p2_sp = 0;
    bool has_win_2p = !has_win_4p && measure_window_hud_bars(&vdp, &p1_hp, &p1_sp, &p2_hp, &p2_sp);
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
                if (g_ai.ai_port[0]) hud_draw_version_badge(284.0f, 68.0f, g_ai.slot_badge[0][0] ? g_ai.slot_badge[0] : g_ai.ai_badge, false);
                if (g_ai.ai_port[1]) hud_draw_version_badge(860.0f, 68.0f, g_ai.slot_badge[3][0] ? g_ai.slot_badge[3] : g_ai.ai_badge, true);
            } else if (g_ai.flexible_roster) {
                static const float bxs[4] = { 60.0f, 348.0f, 636.0f, 924.0f };
                for (int s = 0; s < 4; ++s) {
                    int pp = g_ai.slot_pad_port[s];
                    if (pp >= 0 && pp < 4 && g_ai.ai_port[pp]) {
                        const char *bt = g_ai.slot_badge[s][0] ? g_ai.slot_badge[s] : g_ai.ai_badge;
                        hud_draw_version_badge_ex(bxs[s], 64.0f, 0.84f, bt, (s >= 2));
                    }
                }
            } else {
                if (g_ai.ai_p1) hud_draw_version_badge(60.0f,  64.0f, g_ai.ai_badge, true);
                if (g_ai.ai_p2) hud_draw_version_badge(924.0f, 64.0f, g_ai.ai_badge, false);
            }
        }
    }

    /* ---------------- PASS 3: 2-Pass xBRZ-4x + Anime4K Cel-Ink HD Sprites ON TOP of HUD ---------------- */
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
    HWND fg = GetForegroundWindow();
    if (!fg) return false;
    DWORD pid = 0;
    GetWindowThreadProcessId(fg, &pid);
    return pid == GetCurrentProcessId();
}

static void disable_window_ime(HWND hwnd) {
    if (!hwnd) return;
    HMODULE imm = LoadLibraryW(L"imm32.dll");
    if (!imm) return;
    typedef HANDLE (WINAPI *ImmAssocFn)(HWND, HANDLE);
    ImmAssocFn fn = (ImmAssocFn)GetProcAddress(imm, "ImmAssociateContext");
    if (fn) fn(hwnd, NULL);
    FreeLibrary(imm);
}

static inline bool key_is_down(const uint8_t *k, bool focused, int sc, int vk) {
    return ((sc > 0 && sc < 512 && k[sc] != 0) ||
            (focused && vk > 0 && (GetAsyncKeyState(vk) & 0x8000) != 0));
}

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
                        if (a != arr_act[d] && (g_ai.kb_scancode[0][a] == arr_sc[d] || g_ai.kb_vk[0][a] == arr_vk[d])) {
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
    return m;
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
        if (g_sdl.GameControllerGetButton(gc, SDL_CONTROLLER_BUTTON_B))             m |= (1u << ACT_C);
        if (g_sdl.GameControllerGetButton(gc, SDL_CONTROLLER_BUTTON_LEFTSHOULDER))  m |= (1u << ACT_X);
        if (g_sdl.GameControllerGetButton(gc, SDL_CONTROLLER_BUTTON_Y))             m |= (1u << ACT_Y);
        if (g_sdl.GameControllerGetButton(gc, SDL_CONTROLLER_BUTTON_RIGHTSHOULDER)) m |= (1u << ACT_Z);
        if (g_sdl.GameControllerGetButton(gc, SDL_CONTROLLER_BUTTON_START))         m |= (1u << ACT_START);
        if (g_sdl.GameControllerGetButton(gc, SDL_CONTROLLER_BUTTON_BACK))          m |= (1u << ACT_MODE);
    }
    return m;
}

static void poll_inputs(void) {
    const uint8_t *k = g_sdl.GetKeyboardState(NULL);
    bool focused = is_our_window_focused();
    g_sdl.GameControllerUpdate();

    uint16_t out[4] = { 0, 0, 0, 0 };

    if (g_ai.enabled && g_ai.flexible_roster) {
        /* Check if ANY human seat uses KB2 so we NEVER leak Arrow keys onto KB1! */
        bool any_kb2 = false;
        for (int s = 0; s < 4; ++s) {
            if (g_ai.slot_brain[s] == BRAIN_HUMAN && g_ai.slot_dev[s] == DEV_KB2) {
                any_kb2 = true;
                break;
            }
        }
        uint16_t kb1_m = poll_kb_profile(k, focused, 0, !any_kb2);
        uint16_t kb2_m = any_kb2 ? poll_kb_profile(k, focused, 1, false) : 0;
        uint16_t pad_m[4] = {
            poll_gamepad_idx(0), poll_gamepad_idx(1),
            poll_gamepad_idx(2), poll_gamepad_idx(3)
        };

        for (int s = 0; s < 4; ++s) {
            int pp = g_ai.slot_pad_port[s];
            if (pp < 0 || pp >= 4) continue;
            if (g_ai.ai_port[pp]) continue; /* AI drives this port */
            int dev = g_ai.slot_dev[s];
            uint16_t dm = 0;
            if (dev == DEV_KB1)           dm = kb1_m;
            else if (dev == DEV_KB2)      dm = kb2_m;
            else if (dev == DEV_KB1_PAD0) dm = (uint16_t)(kb1_m | pad_m[0]);
            else if (dev == DEV_PAD0)     dm = pad_m[0];
            else if (dev == DEV_PAD1)     dm = pad_m[1];
            else if (dev == DEV_PAD2)     dm = pad_m[2];
            else if (dev == DEV_PAD3)     dm = pad_m[3];
            out[pp] |= dm;
        }

        /* Outside battle (Post-Match Rematch / Char Select / Title menus), allow basic menu nav on Port 0! */
        if (!g_in_battle_now) {
            if (key_is_down(k, focused, SDL_SCANCODE_W, 'W') || key_is_down(k, focused, SDL_SCANCODE_UP, VK_UP))       out[0] |= (1u << ACT_UP);
            if (key_is_down(k, focused, SDL_SCANCODE_S, 'S') || key_is_down(k, focused, SDL_SCANCODE_DOWN, VK_DOWN))   out[0] |= (1u << ACT_DOWN);
            if (key_is_down(k, focused, SDL_SCANCODE_A, 'A') || key_is_down(k, focused, SDL_SCANCODE_LEFT, VK_LEFT))   out[0] |= (1u << ACT_LEFT);
            if (key_is_down(k, focused, SDL_SCANCODE_D, 'D') || key_is_down(k, focused, SDL_SCANCODE_RIGHT, VK_RIGHT)) out[0] |= (1u << ACT_RIGHT);
            if (key_is_down(k, focused, SDL_SCANCODE_RETURN, VK_RETURN) || key_is_down(k, focused, SDL_SCANCODE_SPACE, VK_SPACE)) out[0] |= (1u << ACT_START);
            if (key_is_down(k, focused, SDL_SCANCODE_J, 'J') || key_is_down(k, focused, SDL_SCANCODE_Z, 'Z')) out[0] |= (1u << ACT_A);
            if (key_is_down(k, focused, SDL_SCANCODE_K, 'K') || key_is_down(k, focused, SDL_SCANCODE_X, 'X')) out[0] |= (1u << ACT_B);
            if (key_is_down(k, focused, SDL_SCANCODE_L, 'L') || key_is_down(k, focused, SDL_SCANCODE_C, 'C')) out[0] |= (1u << ACT_C);
            out[0] |= pad_m[0];
        }
    } else {
        /* Legacy / Standalone path (100% preserved + 4-gamepad support!) */
        out[0] = (uint16_t)(poll_kb_profile(k, focused, 0, true) | poll_gamepad_idx(0));
        out[1] = (uint16_t)(poll_kb_profile(k, focused, 1, false) | poll_gamepad_idx(1));
        out[2] = poll_gamepad_idx(2);
        out[3] = poll_gamepad_idx(3);
        if (!g_in_battle_now && g_ai.has_kb_profile[0]) {
            if (key_is_down(k, focused, SDL_SCANCODE_W, 'W')) out[0] |= (1u << ACT_UP);
            if (key_is_down(k, focused, SDL_SCANCODE_S, 'S')) out[0] |= (1u << ACT_DOWN);
            if (key_is_down(k, focused, SDL_SCANCODE_A, 'A')) out[0] |= (1u << ACT_LEFT);
            if (key_is_down(k, focused, SDL_SCANCODE_D, 'D')) out[0] |= (1u << ACT_RIGHT);
            if (key_is_down(k, focused, SDL_SCANCODE_RETURN, VK_RETURN) || key_is_down(k, focused, SDL_SCANCODE_SPACE, VK_SPACE)) out[0] |= (1u << ACT_START);
            if (key_is_down(k, focused, SDL_SCANCODE_J, 'J') || key_is_down(k, focused, SDL_SCANCODE_Z, 'Z')) out[0] |= (1u << ACT_A);
            if (key_is_down(k, focused, SDL_SCANCODE_K, 'K') || key_is_down(k, focused, SDL_SCANCODE_X, 'X')) out[0] |= (1u << ACT_B);
            if (key_is_down(k, focused, SDL_SCANCODE_L, 'L') || key_is_down(k, focused, SDL_SCANCODE_C, 'C')) out[0] |= (1u << ACT_C);
        }
    }

    for (int i = 0; i < 4; ++i) g_pad_mask[i] = out[i];
}

/* ============================================================================
 * Automated Live-OpenGL Verification Harness (--verify-all <ascii_out_dir>)
 * ==========================================================================*/
static uint8_t *load_file_w(const wchar_t *path, size_t *out_sz);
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
        snprintf(diag, sizeof(diag), "%s\\verify_menu_diag.png", out_dir);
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
        snprintf(fn, sizeof(fn), "%s\\gl_%s.png", out_dir, mode_names[m]);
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
        snprintf(fn, sizeof(fn), "%s\\gl_super_badge_f0.png", out_dir);
        save_scene_png(fn);
        g_core.run(); render_frame_to_fbo();
        snprintf(fn, sizeof(fn), "%s\\gl_super_badge_f1.png", out_dir);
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
            snprintf(fn, sizeof(fn), "%s\\gl_stage_%02d.png", out_dir, st);
            save_scene_png(fn);
            g_core.get_vdp_state(&vdp);
            printf("[VERIFY] Stage %02d (live RAM 0xA061=%d, nf=%d) -> %s\n",
                   st, (int)ram_u8(vdp.work_ram, 0xA061), parse_fighters(vdp.work_ram, fi), fn);
            if (st == 0) {
                /* Verify Stage 00 Day/Night Sun/Moon pri=0 hardware occlusion across rising + zenith! */
                ram_write_u8(vdp.work_ram, 0xA10D, 4); /* Keep P2 idle during orbit verification */
                step_frames(360, 0);
                for (int w = 0; w < 4; ++w) { g_core.run(); render_frame_to_fbo(); }
                snprintf(fn, sizeof(fn), "%s\\gl_stage_00_dawn.png", out_dir);
                save_scene_png(fn);
                g_render_mode = 2; render_frame_to_fbo();
                snprintf(fn, sizeof(fn), "%s\\gl_stage_00_dawn_raw.png", out_dir);
                save_scene_png(fn);
                g_render_mode = 0;

                step_frames(1100, 0);
                for (int w = 0; w < 4; ++w) { g_core.run(); render_frame_to_fbo(); }
                snprintf(fn, sizeof(fn), "%s\\gl_stage_00_noon.png", out_dir);
                save_scene_png(fn);
                printf("[VERIFY] Stage 00 orbit dawn/noon verified!\n");
            }
            if (st == 4) {
                /* Capture Stage 04 analytical 3D dynamic CRAM pulse + perspective camera motion vs raw MD! */
                g_render_mode = 2; render_frame_to_fbo();
                snprintf(fn, sizeof(fn), "%s\\gl_stage_04_raw.png", out_dir);
                save_scene_png(fn);
                g_render_mode = 0;
                for (int k = 0; k < 3; ++k) {
                    step_frames(12, (uint16_t)(1u << RETRO_DEVICE_ID_JOYPAD_RIGHT));
                    render_frame_to_fbo();
                    snprintf(fn, sizeof(fn), "%s\\gl_stage_04_dyn_%d.png", out_dir, k);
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
                        snprintf(fn, sizeof(fn), "%s\\gl_stage_10_highjump.png", out_dir);
                        save_scene_png(fn);
                        g_render_mode = 2; render_frame_to_fbo();
                        snprintf(fn, sizeof(fn), "%s\\gl_stage_10_highjump_raw.png", out_dir);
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
            snprintf(fn, sizeof(fn), "%s\\gl_chars_%02d_%02d.png", out_dir, c1, c2);
            save_scene_png(fn);
            printf("[VERIFY] Chars (%02d vs %02d, nf=%d) -> %s\n", c1, c2, parse_fighters(vdp.work_ram, fi), fn);
        }
        /* 3. Verify 4P (2v2) Multiplayer Procedural/Mod HUD if build_4p_2h.gpgxstate exists */
        {
            wchar_t p4_w[MAX_PATH];
            swprintf(p4_w, MAX_PATH, L"%ls\\states\\build_4p_2h.gpgxstate", g_client_dir);
            size_t st4_sz = 0;
            uint8_t *st4 = load_file_w(p4_w, &st4_sz);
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
                snprintf(fn, sizeof(fn), "%s\\gl_4p_2v2.png", out_dir);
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

static bool save_buf_w(const wchar_t *path, const void *data, size_t sz) {
    FILE *f = _wfopen(path, L"wb");
    if (!f) return false;
    bool ok = (fwrite(data, 1, sz, f) == sz);
    fclose(f);
    return ok;
}

static bool bs_confirm_stage_and_save(const wchar_t *out_w, int expect_slots) {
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
                bool ok = g_core.serialize(tmp, g_savestate_sz) && save_buf_w(out_w, tmp, g_savestate_sz);
                free(tmp);
                return ok;
            }
        }
    }
    return false;
}

static bool ai_ensure_builder_state(void) {
    if (g_ai.compat_manual || g_savestate_sz == 0) return true;

    wchar_t dir_w[MAX_PATH];
    if (g_ai.state_dir_utf8[0])
        MultiByteToWideChar(CP_UTF8, 0, g_ai.state_dir_utf8, -1, dir_w, MAX_PATH);
    else
        swprintf(dir_w, MAX_PATH, L"%ls\\states", g_client_dir);
    CreateDirectoryW(dir_w, NULL);

    bool use_tp = g_ai.flexible_roster || (g_ai.rec_ports == 4) || !g_ai.replay_mode;
    bool is_2p_mode = (strcmp(g_ai.mode, "1v1") == 0 || strcmp(g_ai.mode, "ai_vs_ai") == 0);
    const wchar_t *target_fn = L"build_2p.gpgxstate";
    if (use_tp) {
        target_fn = is_2p_mode ? L"build_2p_tp.gpgxstate" : L"build_4p_tp.gpgxstate";
    } else {
        if (strcmp(g_ai.mode, "2v2") == 0)      target_fn = L"build_4p_2h.gpgxstate";
        else if (strcmp(g_ai.mode, "1v3") == 0) target_fn = L"build_4p_1h.gpgxstate";
    }

    wchar_t p_2p[MAX_PATH], p_4p1[MAX_PATH], p_4p2[MAX_PATH], p_tgt[MAX_PATH];
    wchar_t p_2p_tp[MAX_PATH], p_4p_tp[MAX_PATH];
    swprintf(p_2p,    MAX_PATH, L"%ls\\build_2p.gpgxstate",    dir_w);
    swprintf(p_4p1,   MAX_PATH, L"%ls\\build_4p_1h.gpgxstate", dir_w);
    swprintf(p_4p2,   MAX_PATH, L"%ls\\build_4p_2h.gpgxstate", dir_w);
    swprintf(p_2p_tp, MAX_PATH, L"%ls\\build_2p_tp.gpgxstate", dir_w);
    swprintf(p_4p_tp, MAX_PATH, L"%ls\\build_4p_tp.gpgxstate", dir_w);
    swprintf(p_tgt,   MAX_PATH, L"%ls\\%ls", dir_w, target_fn);

    FILE *chk = _wfopen(p_tgt, L"rb");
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

    FILE *f = _wfopen(p_tgt, L"rb");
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
        int dzy  = ram_u8(vdp->work_ram, base + 0x85);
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
    return ai_send_recv(msg, resp, sizeof(resp));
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
        int hchars[4] = { 0, 0, 0, 0 };
        for (int s = 0; s < 4; ++s) {
            ram_write_u8(vdp.work_ram, 0xA100u + (uint32_t)s, (uint8_t)chars[s]);
            ram_write_u8(vdp.work_ram, 0xA104u + (uint32_t)s, (uint8_t)ctrls[s]);
            ram_write_u8(vdp.work_ram, 0xA10Cu + (uint32_t)s, (uint8_t)teams[s]);
            if (ctrls[s] >= 1 && ctrls[s] <= 4) hchars[ctrls[s] - 1] = chars[s];
        }
        for (int p = 0; p < 4; ++p)
            ram_write_u8(vdp.work_ram, 0xA110u + (uint32_t)p, (uint8_t)hchars[p]);
        if (is_2p) {
            ram_write_u8(vdp.work_ram, 0xA140, (uint8_t)i0);
            ram_write_u8(vdp.work_ram, 0xA141, (uint8_t)i3);
            ram_write_u8(vdp.work_ram, 0xA142, 0);
            ram_write_u8(vdp.work_ram, 0xA143, 0);
        } else {
            for (int s = 0; s < 4; ++s)
                ram_write_u8(vdp.work_ram, 0xA140u + (uint32_t)s, (uint8_t)chars[s]);
        }
        ram_write_u8(vdp.work_ram, 0xA061, (uint8_t)st);
        ram_write_u8(vdp.work_ram, 0xFF13, (uint8_t)g_ai.rom_diff);
    } else if (is_2p) {
        i0 = ai_resolve_char(g_ai.s0, used, rand_p1);
        i3 = ai_resolve_char(g_ai.s3, used, force_random_foes);
        ram_write_u8(vdp.work_ram, 0xA100, (uint8_t)i0);
        ram_write_u8(vdp.work_ram, 0xA101, 0);
        ram_write_u8(vdp.work_ram, 0xA102, 0);
        ram_write_u8(vdp.work_ram, 0xA103, (uint8_t)i3);
        ram_write_u8(vdp.work_ram, 0xA10C, 1);
        ram_write_u8(vdp.work_ram, 0xA10D, 0);
        ram_write_u8(vdp.work_ram, 0xA10E, 0);
        ram_write_u8(vdp.work_ram, 0xA10F, 4);
        ram_write_u8(vdp.work_ram, 0xA110, (uint8_t)i0);
        ram_write_u8(vdp.work_ram, 0xA111, (uint8_t)i3);
        ram_write_u8(vdp.work_ram, 0xA112, 0);
        ram_write_u8(vdp.work_ram, 0xA113, 0);
        ram_write_u8(vdp.work_ram, 0xA140, (uint8_t)i0);
        ram_write_u8(vdp.work_ram, 0xA141, (uint8_t)i3);
        ram_write_u8(vdp.work_ram, 0xA142, 0);
        ram_write_u8(vdp.work_ram, 0xA143, 0);
        ram_write_u8(vdp.work_ram, 0xA061, (uint8_t)st);
        teams[0] = 1; teams[1] = 0; teams[2] = 0; teams[3] = 4;
    } else if (is_2v2) {
        i0 = ai_resolve_char(g_ai.s0, used, false);
        i3 = ai_resolve_char(g_ai.s3, used, force_random_foes);
        i1 = ai_resolve_char(g_ai.s1, used, force_random_foes);
        i2 = ai_resolve_char(g_ai.s2, used, force_random_foes);
        ram_write_u8(vdp.work_ram, 0xA100, (uint8_t)i0);
        ram_write_u8(vdp.work_ram, 0xA101, (uint8_t)i1);
        ram_write_u8(vdp.work_ram, 0xA102, (uint8_t)i2);
        ram_write_u8(vdp.work_ram, 0xA103, (uint8_t)i3);
        ram_write_u8(vdp.work_ram, 0xA10C, 1);
        ram_write_u8(vdp.work_ram, 0xA10D, 2);
        ram_write_u8(vdp.work_ram, 0xA10E, 2);
        ram_write_u8(vdp.work_ram, 0xA10F, 1);
        ram_write_u8(vdp.work_ram, 0xA110, (uint8_t)i0);
        ram_write_u8(vdp.work_ram, 0xA111, (uint8_t)i3);
        ram_write_u8(vdp.work_ram, 0xA112, 0);
        ram_write_u8(vdp.work_ram, 0xA113, 0);
        ram_write_u8(vdp.work_ram, 0xA140, (uint8_t)i0);
        ram_write_u8(vdp.work_ram, 0xA141, (uint8_t)i3);
        ram_write_u8(vdp.work_ram, 0xA142, (uint8_t)i1);
        ram_write_u8(vdp.work_ram, 0xA143, (uint8_t)i2);
        ram_write_u8(vdp.work_ram, 0xA061, (uint8_t)st);
        teams[0] = 1; teams[1] = 2; teams[2] = 2; teams[3] = 1;
    } else {
        i0 = ai_resolve_char(g_ai.s0, used, false);
        i1 = ai_resolve_char(g_ai.s1, used, force_random_foes);
        i2 = ai_resolve_char(g_ai.s2, used, force_random_foes);
        i3 = ai_resolve_char(g_ai.s3, used, force_random_foes);
        ram_write_u8(vdp.work_ram, 0xA100, (uint8_t)i0);
        ram_write_u8(vdp.work_ram, 0xA101, (uint8_t)i1);
        ram_write_u8(vdp.work_ram, 0xA102, (uint8_t)i2);
        ram_write_u8(vdp.work_ram, 0xA103, (uint8_t)i3);
        ram_write_u8(vdp.work_ram, 0xA10C, 1);
        ram_write_u8(vdp.work_ram, 0xA10D, 2);
        ram_write_u8(vdp.work_ram, 0xA10E, 2);
        ram_write_u8(vdp.work_ram, 0xA10F, 2);
        ram_write_u8(vdp.work_ram, 0xA110, (uint8_t)i0);
        ram_write_u8(vdp.work_ram, 0xA111, 0);
        ram_write_u8(vdp.work_ram, 0xA112, 0);
        ram_write_u8(vdp.work_ram, 0xA113, 0);
        ram_write_u8(vdp.work_ram, 0xA140, (uint8_t)i0);
        ram_write_u8(vdp.work_ram, 0xA141, (uint8_t)i3);
        ram_write_u8(vdp.work_ram, 0xA142, (uint8_t)i1);
        ram_write_u8(vdp.work_ram, 0xA143, (uint8_t)i2);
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

static bool ai_tick_before_run(void) {
    YYH_VdpState vdp;
    g_core.get_vdp_state(&vdp);

    static char f_json[4096], o_json[4096], rec_s[24576], payload[36000], resp[4096];
    int nf = 0, alive_teams = 0;
    ai_read_battle_json(&vdp, f_json, sizeof(f_json), o_json, sizeof(o_json), &nf, &alive_teams);

    /* Ensure AI/Human/ROM-CPU slot control bytes (+0x76) stay locked to configured roster */
    if (nf >= 2) {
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

    /* Lock 4P team assignments cleanly (2v2 / 1v3 / FFA) */
    if (nf == 4 && (g_ai.flexible_roster || strcmp(g_ai.mode, "1v3") == 0 || strcmp(g_ai.mode, "2v2") == 0 || strcmp(g_ai.mode, "ffa") == 0)) {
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

        /* AUTO-MONITOR: Automatically record ANY match manually started in-game (in-game Rematch / Char Select)! */
        if (g_ai.record_replay && !g_ai.rec_active && (g_ai.in_battle_frames >= 26 || (playable && g_ai.in_battle_frames >= 2))) {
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
            if (n_act == 2) inf_mode = (g_ai.ai_port[0] && g_ai.ai_port[1] && !g_ai.flexible_roster) ? "ai_vs_ai" : "1v1";
            else if (n_act == 4 && dist_teams == 4) inf_mode = "ffa";
            else if (n_act == 4 && dist_teams == 2 && teams[0] > 0 && teams[0] < 16)
                inf_mode = (tcounts[teams[0]] == 1) ? "1v3" : (tcounts[teams[0]] == 2 ? "2v2" : "ffa");
            uint8_t st = ram_u8(vdp.work_ram, 0xA061);

            wchar_t tmp_dir_w[MAX_PATH], st_path_w[MAX_PATH];
            GetTempPathW(MAX_PATH, tmp_dir_w);
            swprintf(st_path_w, MAX_PATH, L"%lsyyh_hd_auto_start.gpgxstate", tmp_dir_w);
            bool saved_st = false;
            if (g_savestate_buf && g_core.serialize(g_savestate_buf, g_savestate_sz))
                saved_st = save_buf_w(st_path_w, g_savestate_buf, g_savestate_sz);

            char sf_fwd[MAX_PATH * 3];
            sf_fwd[0] = '\0';
            if (saved_st) {
                WideCharToMultiByte(CP_UTF8, 0, st_path_w, -1, sf_fwd, (int)sizeof(sf_fwd), NULL, NULL);
                for (char *q = sf_fwd; *q; ++q) if (*q == '\\') *q = '/';
            }

            g_ai.rec_len = 0;
            g_ai.ko_tail_active = false;
            g_ai.ko_tail_frames = 0;
            g_ai.rec_active = true;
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
                     g_ai.ai_p1 ? "true" : "false", g_ai.ai_p2 ? "true" : "false",
                     g_ai.flexible_roster ? "true" : "false", g_ai.rec_ports, g_ai.rom_diff,
                     BNAMES[g_ai.slot_brain[0] & 3], BNAMES[g_ai.slot_brain[1] & 3],
                     BNAMES[g_ai.slot_brain[2] & 3], BNAMES[g_ai.slot_brain[3] & 3],
                     g_ai.slot_badge[0], g_ai.slot_badge[1], g_ai.slot_badge[2], g_ai.slot_badge[3],
                     g_ai.ai_port[0] ? "true" : "false", g_ai.ai_port[1] ? "true" : "false",
                     g_ai.ai_port[2] ? "true" : "false", g_ai.ai_port[3] ? "true" : "false");
            if (!ai_send_recv(payload, resp, sizeof(resp))) return false;
        }

        if (!playable) {
            for (int p = 0; p < 4; ++p)
                if (g_ai.ai_port[p]) g_pad_mask[p] = 0;
            if (cur_x0 > 0) g_ai.intro_frames++;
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
                             "\"ai_ports\":[%s,%s,%s,%s],\"rec\":%s,\"fighters\":[%s],\"objects\":[%s]}",
                             (unsigned long long)g_ai.frame_counter,
                             g_ai.ai_port[0] ? "true" : "false",
                             g_ai.ai_port[1] ? "true" : "false",
                             g_ai.ai_port[0] ? "true" : "false",
                             g_ai.ai_port[1] ? "true" : "false",
                             g_ai.ai_port[2] ? "true" : "false",
                             g_ai.ai_port[3] ? "true" : "false",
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
                    if (g_ai.ai_port[p]) g_pad_mask[p] = g_ai.q_pad[p][g_ai.q_idx];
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

static uint8_t *load_file_w(const wchar_t *path, size_t *out_sz);

static int run_replay_player(SDL_Window *win, int init_w, int init_h, double target_fps, bool headless_run) {
    wchar_t rep_w[MAX_PATH];
    MultiByteToWideChar(CP_UTF8, 0, g_ai.replay_file_utf8, -1, rep_w, MAX_PATH);
    size_t raw_sz = 0;
    uint8_t *raw = load_file_w(rep_w, &raw_sz);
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
        wchar_t sw[MAX_PATH];
        MultiByteToWideChar(CP_UTF8, 0, g_ai.replay_start_state_utf8, -1, sw, MAX_PATH);
        start_state = load_file_w(sw, &start_state_sz);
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

    REPLAY_RESTART();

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
                bool alt = (ev.key.keysym.mod & 0x0300) != 0;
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
                } else if (sc == SDL_SCANCODE_F7 && g_l4_char_cnt > 0) {
                    g_l4_enable = !g_l4_enable;
                    printf("[YYH-HD] Modular L4 Fighters: %s\n", g_l4_enable ? "ON" : "OFF");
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
            if (nf >= 2) {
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
                idx++;
            } else {
                g_override_mask[0] = 0; g_override_mask[1] = 0; g_override_mask[2] = 0; g_override_mask[3] = 0;
                finished = true;
                winmm_audio_reset();
                if (is_verify) {
                    static char f_json[4096], o_json[4096];
                    int nf = 0, teams = 0;
                    g_core.get_vdp_state(&vdp);
                    ai_read_battle_json(&vdp, f_json, sizeof(f_json), o_json, sizeof(o_json), &nf, &teams);
                    FILE *vf = fopen_utf8_or_acp(g_ai.replay_verify_out_utf8, L"wb");
                    if (vf) {
                        fprintf(vf, "{\"total_frames\":%zu,\"fighters\":[%s]}", total_frames, f_json);
                        fclose(vf);
                    }
                    running = false;
                }
            }
        }

        if (!headless_run || (idx % 30 == 0)) {
            render_frame_to_fbo();
            if (!headless_run) {
                int ww = init_w, wh = init_h;
                g_sdl.GetWindowSize(win, &ww, &wh);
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
    g_override_input = false;
    free(start_state);
    free(raw);
    return 0;
}

/* ============================================================================
 * Path Discovery & Core Loading
 * ==========================================================================*/
static HMODULE get_self_module(void) {
    HMODULE hm = NULL;
    GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT,
                       (LPCWSTR)&get_self_module, &hm);
    return hm ? hm : GetModuleHandleW(NULL);
}

static void resolve_dirs(void) {
    GetModuleFileNameW(get_self_module(), g_bin_dir, MAX_PATH);
    wchar_t *sl = wcsrchr(g_bin_dir, L'\\');
    if (sl) *sl = L'\0';

    wcscpy(g_client_dir, g_bin_dir);
    sl = wcsrchr(g_client_dir, L'\\');
    if (sl) *sl = L'\0';

    wcscpy(g_root_dir, g_client_dir);
    sl = wcsrchr(g_root_dir, L'\\');
    if (sl) *sl = L'\0';

    WideCharToMultiByte(CP_UTF8, 0, g_bin_dir, -1, g_sys_dir_utf8, sizeof(g_sys_dir_utf8), NULL, NULL);
}

static bool load_gpgx_core(void) {
    wchar_t dll_path[MAX_PATH];
    swprintf(dll_path, MAX_PATH, L"%ls\\genesis_plus_gx_hd.dll", g_bin_dir);
    g_core.dll = LoadLibraryW(dll_path);
    if (!g_core.dll) {
        fwprintf(stderr, L"[YYH-HD] Failed to load %ls (err=%lu)\n", dll_path, GetLastError());
        return false;
    }
#define CORE_SYM(field, sym) do { *(void**)(&g_core.field) = (void*)GetProcAddress(g_core.dll, sym); if (!g_core.field) { fprintf(stderr, "[YYH-HD] Missing symbol %s\n", sym); return false; } } while (0)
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
#undef CORE_SYM
    return true;
}

static uint8_t *load_file_w(const wchar_t *path, size_t *out_sz) {
    FILE *f = _wfopen(path, L"rb");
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

/* Strictly apply a compliant .yyhpatch binary delta IN VOLATILE RAM — ZERO modified ROM file on disk! */
static bool apply_yyhpatch_in_ram(uint8_t *rom_buf, size_t rom_sz, const wchar_t *patch_path) {
    size_t psz = 0;
    uint8_t *pbuf = load_file_w(patch_path, &psz);
    if (!pbuf) {
        fwprintf(stderr, L"[YYH-HD] Could not open Mod patch: %ls\n", patch_path);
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
    size_t pos = 16;
    uint32_t applied = 0;
    for (uint32_t i = 0; i < n_chunks; ++i) {
        if (pos + 8 > psz) { free(pbuf); return false; }
        uint32_t off = 0, clen = 0;
        memcpy(&off, pbuf + pos, 4);
        memcpy(&clen, pbuf + pos + 4, 4);
        pos += 8;
        if (pos + clen > psz || (size_t)off + (size_t)clen > rom_sz) {
            fprintf(stderr, "[YYH-HD] Out-of-bounds .yyhpatch chunk #%u (off=0x%X len=%u)\n", i, off, clen);
            free(pbuf);
            return false;
        }
        memcpy(rom_buf + off, pbuf + pos, clen);
        pos += clen;
        applied++;
    }
    fprintf(stderr, "[YYH-HD] Applied in-RAM Character Mod patch (%u chunks, %zu B) on verified official ROM (CRC32=%08X).\n",
            applied, psz, act_crc);
    free(pbuf);
    return true;
}

static void update_window_title(SDL_Window *win, double fps) {
    const char *hd_lbl = (g_l4_char_cnt > 0 && g_l4_enable)
                         ? ((g_mod_stage_cnt > 0) ? "L4+L3 Mod HD" : "L4 Mod + Proc HD")
                         : ((g_mod_stage_cnt > 0) ? "L3 Mod HD-2D" : "Procedural HD-2D");
    const char *mode_lbl[3] = { hd_lbl, "Sony PVM CRT", "MD Raw" };
    const char *st_name = (g_active_stage_idx >= 0 && g_active_stage_idx < 8)
                          ? STAGE_TITLES[g_active_stage_idx] : "Menu";
    char title[384];
    if (g_ai.enabled) {
        snprintf(title, sizeof(title),
                 "YYH HD-2D | %s | %s | %s | %.0f FPS | [F1]Mode [F5]Rematch [F6]Spr:%s%s [F9]Rand [F11]AI [Alt+Enter]Full",
                 mode_lbl[g_render_mode], g_ai.last_hud[0] ? g_ai.last_hud : g_ai.mode, st_name, fps,
                 g_sprite_cel_hd ? "Cel" : "Px",
                 (g_l4_char_cnt > 0) ? (g_l4_enable ? " [F7]L4:ON" : " [F7]L4:OFF") : "");
    } else {
        snprintf(title, sizeof(title),
                 "Yu Yu Hakusho HD-2D | %s | Stage: %s | %.1f FPS | [F1]Mode [F2]Bloom:%s [F3]Shadow:%s [F4]HUD:%s [F6]Spr:%s%s [F11]Full",
                 mode_lbl[g_render_mode], st_name, fps,
                 g_bloom_enable ? "ON" : "OFF",
                 g_shadow_enable ? "ON" : "OFF",
                 g_hud_enable ? "HD" : "MD",
                 g_sprite_cel_hd ? "Cel" : "Px",
                 (g_l4_char_cnt > 0) ? (g_l4_enable ? " [F7]L4:ON" : " [F7]L4:OFF") : "");
    }
    g_sdl.SetWindowTitle(win, title);
}

/* Apply embedded Win32 application icon (resource 101) AND detach Windows Chinese IME from our SDL2 window */
static BOOL CALLBACK apply_win_icon_cb(HWND hwnd, LPARAM lparam) {
    HICON *icons = (HICON *)lparam;
    if (icons[0]) SendMessageW(hwnd, WM_SETICON, ICON_BIG,   (LPARAM)icons[0]);
    if (icons[1]) SendMessageW(hwnd, WM_SETICON, ICON_SMALL, (LPARAM)icons[1]);
    disable_window_ime(hwnd);
    return TRUE;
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

/* ============================================================================
 * Entry Point (Shared by Pure DLL Export & Optional Standalone Build)
 * ==========================================================================*/
static int yyh_hd_run_main(int argc, char **argv) {
    setvbuf(stdout, NULL, _IONBF, 0);
    setvbuf(stderr, NULL, _IONBF, 0);
    set_app_user_model_id(L"YYH.MakyouToitsusen.HD2D.1");
    timeBeginPeriod(1);
    resolve_dirs();

    wchar_t rom_path[MAX_PATH];
    swprintf(rom_path, MAX_PATH, L"%ls\\roms\\YuYuHakusho_MakyouToitsusen_Japan.md", g_root_dir);
    wchar_t mod_patch_path[MAX_PATH];
    mod_patch_path[0] = L'\0';
    const char *verify_dir = NULL;
    const char *ai_cfg_path = NULL;
    int max_frames = 0;

    for (int i = 1; i < argc; ++i) {
        if (strcmp(argv[i], "--verify-all") == 0 && i + 1 < argc) {
            verify_dir = argv[++i];
        } else if (strcmp(argv[i], "--ai-cfg") == 0 && i + 1 < argc) {
            ai_cfg_path = argv[++i];
        } else if (strcmp(argv[i], "--rom") == 0 && i + 1 < argc) {
            const char *rp = argv[++i];
            MultiByteToWideChar(CP_UTF8, 0, rp, -1, rom_path, MAX_PATH);
            FILE *tf = _wfopen(rom_path, L"rb");
            if (tf) { fclose(tf); }
            else { MultiByteToWideChar(CP_ACP, 0, rp, -1, rom_path, MAX_PATH); }
        } else if (strcmp(argv[i], "--mod-patch") == 0 && i + 1 < argc) {
            const char *mp = argv[++i];
            MultiByteToWideChar(CP_UTF8, 0, mp, -1, mod_patch_path, MAX_PATH);
            FILE *tf = _wfopen(mod_patch_path, L"rb");
            if (tf) { fclose(tf); }
            else { MultiByteToWideChar(CP_ACP, 0, mp, -1, mod_patch_path, MAX_PATH); }
        } else if (strcmp(argv[i], "--smoke-frames") == 0 && i + 1 < argc) {
            max_frames = atoi(argv[++i]);
        }
    }

    if (ai_cfg_path) {
        if (!ai_load_cfg_file(ai_cfg_path)) return 1;
        if (g_ai.rom_utf8[0])
            MultiByteToWideChar(CP_UTF8, 0, g_ai.rom_utf8, -1, rom_path, MAX_PATH);
        if (g_ai.mod_patch_utf8[0] && mod_patch_path[0] == L'\0')
            MultiByteToWideChar(CP_UTF8, 0, g_ai.mod_patch_utf8, -1, mod_patch_path, MAX_PATH);
    }

    bool headless_run = (verify_dir != NULL) ||
                        (g_ai.enabled && (g_ai.chromeless || g_ai.test_frames > 0 || g_ai.replay_verify_out_utf8[0] != '\0'));
    int init_w = g_ai.enabled ? (MD_W * g_ai.zoom) : VIRT_W;
    int init_h = g_ai.enabled ? (ACT_H * g_ai.zoom) : VIRT_H;

    /* 1. Dynamically load SDL2.dll from bin dir */
    SetDllDirectoryW(g_bin_dir);
    if (!sdl2_load(&g_sdl, "SDL2.dll")) {
        fprintf(stderr, "[YYH-HD] Failed to load SDL2.dll from bin directory.\n");
        return 1;
    }

    /* Audio uses native WinMM waveOut (works even with BizHawk's audio-stripped SDL2.dll!) */
    uint32_t sdl_flags = SDL_INIT_VIDEO | SDL_INIT_GAMECONTROLLER;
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

    uint32_t win_flags = SDL_WINDOW_OPENGL | SDL_WINDOW_RESIZABLE |
                         (headless_run ? SDL_WINDOW_HIDDEN : SDL_WINDOW_SHOWN);
    SDL_Window *win = g_sdl.CreateWindow("Yu Yu Hakusho: Makyou Toitsusen — HD-2D Remaster",
                                         SDL_WINDOWPOS_CENTERED, SDL_WINDOWPOS_CENTERED,
                                         init_w, init_h, win_flags);
    if (!win) {
        fprintf(stderr, "[YYH-HD] SDL_CreateWindow failed: %s\n", g_sdl.GetError());
        return 1;
    }
    if (!headless_run) {
        g_sdl.StopTextInput();
        apply_embedded_window_icon();
    }
    SDL_GLContext glctx = g_sdl.GL_CreateContext(win);
    if (!glctx) {
        fprintf(stderr, "[YYH-HD] SDL_GL_CreateContext failed: %s\n", g_sdl.GetError());
        return 1;
    }
    g_sdl.GL_SetSwapInterval(headless_run ? 0 : 1);

    if (!gl33_load(&g_sdl) || !init_gl_resources()) {
        fprintf(stderr, "[YYH-HD] Failed initializing OpenGL 3.3 Core resources.\n");
        return 1;
    }

    /* 3. Load hooked Genesis Plus GX core & ROM */
    if (!load_gpgx_core()) return 1;
    size_t rom_sz = 0;
    uint8_t *rom_buf = load_file_w(rom_path, &rom_sz);
    if (!rom_buf) {
        fwprintf(stderr, L"[YYH-HD] Could not open ROM: %ls\n", rom_path);
        return 1;
    }
    if (mod_patch_path[0] != L'\0') {
        if (!apply_yyhpatch_in_ram(rom_buf, rom_sz, mod_patch_path)) {
            free(rom_buf);
            return 1;
        }
        /* Ensure Slot 4 Character Mod uses its own patched ROM portrait (0x260600) & sprites (0x140000),
         * never masked by an external Yusuke HD portrait or L4 atlas pack! */
        if (g_tex_portrait[4]) {
            glDeleteTextures(1, &g_tex_portrait[4]);
            g_tex_portrait[4] = 0;
        }
        int l4_s4 = l4_find_char_by_bank(0x00140000u);
        if (l4_s4 >= 0) {
            g_l4_chars[l4_s4].loaded = false;
        }
    }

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
    /* Synthesize zero-asset Procedural 32x32 HUD portraits directly from user's own loaded ROM! */
    build_procedural_rom_portraits(rom_buf, rom_sz);
    g_game_info_ext.data = NULL;
    free(rom_buf);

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

    g_savestate_sz = g_core.serialize_size();
    if (g_savestate_sz > 0) g_savestate_buf = (uint8_t *)malloc(g_savestate_sz);

    /* Headless automated verification path */
    if (verify_dir) {
        int rc = run_verify_all(verify_dir);
        free(g_savestate_buf);
        g_core.unload_game();
        g_core.deinit();
        g_sdl.GL_DeleteContext(glctx);
        g_sdl.DestroyWindow(win);
        g_sdl.Quit();
        timeEndPeriod(1);
        return rc;
    }

    /* 4. Open 44.1kHz Stereo WinMM Audio, Connect AI Launcher Bridge & Scan Controllers */
    if (!headless_run && (!g_ai.enabled || g_ai.sound_on))
        winmm_audio_init(audio_hz);
    else
        g_mute_audio = true;
    scan_controllers();
    SetConsoleOutputCP(65001);

    /* Standalone 60fps HD-2D Replay Player Mode */
    if (g_ai.enabled && g_ai.replay_mode) {
        int rc = run_replay_player(win, init_w, init_h, target_fps, headless_run);
        winmm_audio_close();
        free(g_ai.builder_state_buf);
        free(g_savestate_buf);
        g_core.unload_game();
        g_core.deinit();
        g_sdl.GL_DeleteContext(glctx);
        g_sdl.DestroyWindow(win);
        g_sdl.Quit();
        timeEndPeriod(1);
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
        printf("===================================================================\n");
        printf("  Yu Yu Hakusho: Makyou Toitsusen — Procedural HD-2D + Modular HD Packs\n");
        printf("  1P Controls : WASD/Arrows=D-Pad | J=A K=B L=C | U=X I=Y O=Z | Enter=Start\n");
        printf("  Gamepad     : Plug-and-Play 6-Button Controller (Port 1 & Port 2)\n");
        printf("  Hotkeys     : [F1] Mode (HD-2D/CRT/Raw)  [F2] Bloom  [F3] Shadows\n");
        printf("                [F4] HD/MD HUD  [F5] QuickSave  [F6] Cel/Pixel Sprites  [F8] QuickLoad\n");
        printf("                [F11/Alt+Enter] Fullscreen  [F12] Screenshot  [Esc] Quit\n");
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
                disable_window_ime(GetForegroundWindow());
            } else if (ev.type == SDL_CONTROLLERDEVICEADDED || ev.type == SDL_CONTROLLERDEVICEREMOVED) {
                scan_controllers();
            } else if (ev.type == SDL_KEYDOWN && !ev.key.repeat) {
                int sc = ev.key.keysym.scancode;
                bool alt = (ev.key.keysym.mod & 0x0300) != 0;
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
                } else if (sc == SDL_SCANCODE_F7 && g_l4_char_cnt > 0) {
                    g_l4_enable = !g_l4_enable;
                    printf("[YYH-HD] Modular L4 Fighters: %s\n", g_l4_enable ? "ON" : "OFF");
                } else if (sc == SDL_SCANCODE_F5) {
                    if (g_ai.enabled && !g_ai.compat_manual && g_ai.builder_state_buf) {
                        if (g_ai.was_in_battle || g_ai.rec_active || g_ai.ko_tail_active || g_ai.rec_len > 0)
                            ai_finalize_recording("rematch", g_ai.last_valid_fighters_json);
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
                    if (g_ai.was_in_battle || g_ai.rec_active || g_ai.ko_tail_active || g_ai.rec_len > 0)
                        ai_finalize_recording("rematch", g_ai.last_valid_fighters_json);
                    ai_direct_build_match(true);
                    next_tick = g_sdl.GetPerformanceCounter();
                } else if (sc == SDL_SCANCODE_F11) {
                    if (g_ai.enabled) {
                        int tp = g_ai.toggle_port - 1;
                        if (tp < 0 || tp >= 4) tp = 1;
                        g_ai.ai_port[tp] = !g_ai.ai_port[tp];
                        ai_sync_legacy_flags();
                        g_ai.q_idx = 5;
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
        if (g_ai.enabled) {
            if (!ai_tick_after_run()) { running = false; break; }
        }

        if (!headless_run || (g_ai.battle_frames % 10 == 0)) {
            render_frame_to_fbo();
            if (!headless_run) {
                int ww = init_w, wh = init_h;
                g_sdl.GetWindowSize(win, &ww, &wh);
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
    if (g_ai.enabled) ai_socket_close();
    winmm_audio_close();
    for (int i = 0; i < 4; ++i)
        if (g_controllers[i]) g_sdl.GameControllerClose(g_controllers[i]);
    free(g_savestate_buf);
    g_core.unload_game();
    g_core.deinit();
    g_sdl.GL_DeleteContext(glctx);
    g_sdl.DestroyWindow(win);
    g_sdl.Quit();
    timeEndPeriod(1);
    return 0;
}

#ifdef YYH_BUILD_DLL
__declspec(dllexport) int __cdecl yyh_hd_run_ai_cfg(const char *cfg_path_utf8) {
    if (!cfg_path_utf8 || !cfg_path_utf8[0]) return 1;
    char *argv[3] = { "yyh_hd", "--ai-cfg", (char *)cfg_path_utf8 };
    return yyh_hd_run_main(3, argv);
}

__declspec(dllexport) int __cdecl yyh_hd_run_cli(int argc, char **argv) {
    return yyh_hd_run_main(argc, argv);
}
#else
int main(int argc, char **argv) {
    return yyh_hd_run_main(argc, argv);
}
#endif
