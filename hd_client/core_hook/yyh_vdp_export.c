/* Copyright (c) 2026 hellojiaru (暴走的回车 | Runaway Enter Key)
 * Licensed under the Genesis Plus GX Non-Commercial Open-Source License (see THIRD_PARTY_LICENSES.md).
 *
 * Minimal read-only VDP & M68K RAM live export hook for Genesis Plus GX HD rendering.
 * Snapshots VDP buffers atomically at active scanline 192 (after the top HUD window and well
 * before Treasure's bottom-letterbox H-INT disables display & begins mutating SAT/VRAM for the
 * next frame), keeping HD sprites, parallax H/V-scroll, and CRAM 100% phase-locked and flicker-free! */
#include <stdint.h>
#include <string.h>
#include "shared.h"

#ifdef _WIN32
#define YYH_EXPORT __declspec(dllexport)
#else
#define YYH_EXPORT __attribute__((visibility("default")))
#endif

typedef struct {
    const uint8_t *vram;     /* 65536 bytes (host 16-bit LE words on x86_64) */
    const uint8_t *cram;     /* 128 bytes   (64 x uint16 MD colors) */
    const uint8_t *vsram;    /* 128 bytes   (64 x uint16 vscroll words) */
    const uint8_t *sat;      /* 1024 bytes  (cached sprite attribute table) */
    const uint8_t *reg;      /* 32 bytes    (VDP registers 0..31) */
    const uint8_t *work_ram; /* 65536 bytes (M68K 0xFF0000..0xFFFFFF) */
    uint16_t ntab;
    uint16_t ntbb;
    uint16_t ntwb;
    uint16_t satb;
    uint16_t hscb;
    uint8_t  playfield_shift;
    uint8_t  playfield_col_mask;
    uint16_t playfield_row_mask;
    uint8_t  hscroll_mask;
    uint8_t  reserved;
} YYH_VdpState;

static uint8_t  g_snap_vram[0x10000];
static uint8_t  g_snap_cram[0x80];
static uint8_t  g_snap_vsram[0x80];
static uint8_t  g_snap_sat[0x400];
static uint8_t  g_snap_reg[0x20];
static uint16_t g_snap_ntab, g_snap_ntbb, g_snap_ntwb, g_snap_satb, g_snap_hscb;
static uint8_t  g_snap_pf_shift, g_snap_pf_col_mask, g_snap_hscroll_mask;
static uint16_t g_snap_pf_row_mask;
static int      g_snap_valid = 0;

/* Linked via /Drender_line=yyh_wrap_render_line on system.c (zero edits to upstream Genesis-Plus-GX!) */
void yyh_wrap_render_line(int line) {
    render_line(line);
    if (line == 192) {
        memcpy(g_snap_vram,  vram,  sizeof(g_snap_vram));
        memcpy(g_snap_cram,  cram,  sizeof(g_snap_cram));
        memcpy(g_snap_vsram, vsram, sizeof(g_snap_vsram));
        memcpy(g_snap_sat,   sat,   sizeof(g_snap_sat));
        memcpy(g_snap_reg,   reg,   sizeof(g_snap_reg));
        g_snap_ntab         = ntab;
        g_snap_ntbb         = ntbb;
        g_snap_ntwb         = ntwb;
        g_snap_satb         = satb;
        g_snap_hscb         = hscb;
        g_snap_pf_shift     = playfield_shift;
        g_snap_pf_col_mask  = playfield_col_mask;
        g_snap_pf_row_mask  = playfield_row_mask;
        g_snap_hscroll_mask = hscroll_mask;
        g_snap_valid        = 1;
    }
}

YYH_EXPORT void yyh_gpgx_get_vdp_state(YYH_VdpState *out) {
    if (!out) return;
    out->work_ram = work_ram; /* Always live M68K Work RAM for AI & savestate setup */
    if (g_snap_valid) {
        out->vram               = g_snap_vram;
        out->cram               = g_snap_cram;
        out->vsram              = g_snap_vsram;
        out->sat                = g_snap_sat;
        out->reg                = g_snap_reg;
        out->ntab               = g_snap_ntab;
        out->ntbb               = g_snap_ntbb;
        out->ntwb               = g_snap_ntwb;
        out->satb               = g_snap_satb;
        out->hscb               = g_snap_hscb;
        out->playfield_shift    = g_snap_pf_shift;
        out->playfield_col_mask = g_snap_pf_col_mask;
        out->playfield_row_mask = g_snap_pf_row_mask;
        out->hscroll_mask       = g_snap_hscroll_mask;
    } else {
        out->vram               = vram;
        out->cram               = cram;
        out->vsram              = vsram;
        out->sat                = sat;
        out->reg                = reg;
        out->ntab               = ntab;
        out->ntbb               = ntbb;
        out->ntwb               = ntwb;
        out->satb               = satb;
        out->hscb               = hscb;
        out->playfield_shift    = playfield_shift;
        out->playfield_col_mask = playfield_col_mask;
        out->playfield_row_mask = playfield_row_mask;
        out->hscroll_mask       = hscroll_mask;
    }
    out->reserved = 0;
}
