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

/* Extended rollback determinism context: captures Genesis-Plus-GX runtime fields that
 * stock state_save()/state_load() omit or reset (notably v_counter, which vdp_reset()
 * sets to bitmap.viewport.h causing the first post-unserialize frame to skip VINT!). */
typedef struct {
    uint16_t v_counter;
    uint8_t  odd_frame;
    uint8_t  interlaced;
    uint8_t  im2_flag;
    uint8_t  pad0[3];
    uint32_t mcycles_vdp;
    uint32_t dma_endCycles;
    uint32_t hvc_latch;
    int32_t  viewport_changed;
    int32_t  m68k_refresh_cycles;
    uint32_t m68k_poll_pc;
    uint32_t m68k_poll_cycle;
    uint32_t m68k_poll_detected;
    uint32_t m68k_pref_addr;
    uint32_t m68k_pref_data;
} YYH_CoreExtState;

YYH_EXPORT void yyh_gpgx_save_ext_state(YYH_CoreExtState *out) {
    if (!out) return;
    out->v_counter           = v_counter;
    out->odd_frame           = odd_frame;
    out->interlaced          = interlaced;
    out->im2_flag            = im2_flag;
    out->pad0[0] = out->pad0[1] = out->pad0[2] = 0;
    out->mcycles_vdp         = mcycles_vdp;
    out->dma_endCycles       = dma_endCycles;
    out->hvc_latch           = hvc_latch;
    out->viewport_changed    = bitmap.viewport.changed;
    out->m68k_refresh_cycles = m68k.refresh_cycles;
    out->m68k_poll_pc        = m68k.poll.pc;
    out->m68k_poll_cycle     = m68k.poll.cycle;
    out->m68k_poll_detected  = m68k.poll.detected;
    out->m68k_pref_addr      = m68k.pref_addr;
    out->m68k_pref_data      = m68k.pref_data;
}

YYH_EXPORT void yyh_gpgx_load_ext_state(const YYH_CoreExtState *in) {
    if (!in) return;
    /* Restore ONLY exact VDP/68k timing counters omitted by stock state_load().
     * Do NOT overwrite bitmap.viewport.changed, m68k.poll, or m68k.pref_addr (which
     * m68k_set_reg(PC) intentionally invalidates to force clean opcode prefetch)! */
    v_counter           = in->v_counter;
    odd_frame           = in->odd_frame;
    interlaced          = in->interlaced;
    im2_flag            = in->im2_flag;
    dma_endCycles       = in->dma_endCycles;
    hvc_latch           = in->hvc_latch;
    m68k.refresh_cycles = in->m68k_refresh_cycles;
}

/* ============================================================================
 * Bit-Exact Rollback Savestate Trailer ("YYHX" v1 at STATE_SIZE - 512)
 * Linked via /Dstate_save=yyh_wrap_state_save /Dstate_load=yyh_wrap_state_load
 * on libretro.c (ZERO edits to upstream Genesis-Plus-GX!).
 * Captures runtime hardware state omitted by stock state_save()/state_load() and
 * wiped by system_reset() -> io_reset() -> input_reset():
 *   - 6-button gamepad TH-toggle state machine (gamepad[], flipflop[], latch)
 *   - Port 2 SEGA Team Player 4P multitap state machine (teamplayer[])
 *   - Active input.pad[] snapshot
 *   - YM2612 busy-flag cycle expiry (fm_cycles_busy)
 *   - VDP / 68k timing counters (v_counter, odd_frame, interlaced, im2_flag,
 *     dma_endCycles, hvc_latch, m68k.refresh_cycles)
 * 100% backward compatible with legacy .gpgxstate files (which have zeros at tail).
 * ==========================================================================*/
extern size_t yyh_gamepad_state_size(void);
extern void   yyh_gamepad_save_raw(void *out, size_t cap);
extern void   yyh_gamepad_load_raw(const void *in, size_t len);
extern size_t yyh_teamplayer_state_size(void);
extern void   yyh_teamplayer_save_raw(void *out, size_t cap);
extern void   yyh_teamplayer_load_raw(const void *in, size_t len);
extern int    yyh_sound_get_fm_cycles_busy(void);
extern void   yyh_sound_set_fm_cycles_busy(int val);

#define YYH_ROLLBACK_TRAILER_OFF (STATE_SIZE - 512)

typedef struct {
    char     magic[4];            /* "YYHX" */
    uint32_t version;             /* 1 */
    uint16_t v_counter;
    uint8_t  odd_frame;
    uint8_t  interlaced;
    uint8_t  im2_flag;
    uint8_t  pad0[3];
    uint32_t dma_endCycles;
    uint32_t hvc_latch;
    int32_t  m68k_refresh_cycles;
    int32_t  fm_cycles_busy;
    uint32_t pad_bytes;
    uint32_t gamepad_bytes;
    uint32_t teamplayer_bytes;
    uint8_t  pad_raw[32];
    uint8_t  gamepad_raw[192];
    uint8_t  teamplayer_raw[64];
} YYH_RollbackTrailer;

int yyh_wrap_state_save(unsigned char *state) {
    int n = state_save(state);
    if (n > 0 && n <= YYH_ROLLBACK_TRAILER_OFF && sizeof(YYH_RollbackTrailer) <= 512) {
        YYH_RollbackTrailer tr;
        memset(&tr, 0, sizeof(tr));
        tr.magic[0] = 'Y'; tr.magic[1] = 'Y'; tr.magic[2] = 'H'; tr.magic[3] = 'X';
        tr.version             = 1u;
        tr.v_counter           = v_counter;
        tr.odd_frame           = odd_frame;
        tr.interlaced          = interlaced;
        tr.im2_flag            = im2_flag;
        tr.dma_endCycles       = dma_endCycles;
        tr.hvc_latch           = hvc_latch;
        tr.m68k_refresh_cycles = m68k.refresh_cycles;
        tr.fm_cycles_busy      = yyh_sound_get_fm_cycles_busy();

        size_t psz = sizeof(input.pad);
        if (psz <= sizeof(tr.pad_raw)) {
            tr.pad_bytes = (uint32_t)psz;
            memcpy(tr.pad_raw, input.pad, psz);
        }
        size_t gsz = yyh_gamepad_state_size();
        if (gsz <= sizeof(tr.gamepad_raw)) {
            tr.gamepad_bytes = (uint32_t)gsz;
            yyh_gamepad_save_raw(tr.gamepad_raw, gsz);
        }
        size_t tsz = yyh_teamplayer_state_size();
        if (tsz <= sizeof(tr.teamplayer_raw)) {
            tr.teamplayer_bytes = (uint32_t)tsz;
            yyh_teamplayer_save_raw(tr.teamplayer_raw, tsz);
        }
        memcpy(state + YYH_ROLLBACK_TRAILER_OFF, &tr, sizeof(tr));
    }
    return n;
}

int yyh_wrap_state_load(unsigned char *state) {
    int n = state_load(state);
    if (!n) return 0;
    if (n <= YYH_ROLLBACK_TRAILER_OFF && sizeof(YYH_RollbackTrailer) <= 512) {
        YYH_RollbackTrailer tr;
        memcpy(&tr, state + YYH_ROLLBACK_TRAILER_OFF, sizeof(tr));
        if (tr.magic[0] == 'Y' && tr.magic[1] == 'Y' && tr.magic[2] == 'H' && tr.magic[3] == 'X' &&
            tr.version == 1u) {
            v_counter           = tr.v_counter;
            odd_frame           = tr.odd_frame;
            interlaced          = tr.interlaced;
            im2_flag            = tr.im2_flag;
            dma_endCycles       = tr.dma_endCycles;
            hvc_latch           = tr.hvc_latch;
            m68k.refresh_cycles = tr.m68k_refresh_cycles;
            yyh_sound_set_fm_cycles_busy(tr.fm_cycles_busy);

            if (tr.pad_bytes == sizeof(input.pad) && tr.pad_bytes <= sizeof(tr.pad_raw)) {
                memcpy(input.pad, tr.pad_raw, tr.pad_bytes);
            }
            if (tr.gamepad_bytes > 0 && tr.gamepad_bytes <= sizeof(tr.gamepad_raw)) {
                yyh_gamepad_load_raw(tr.gamepad_raw, tr.gamepad_bytes);
            }
            if (tr.teamplayer_bytes > 0 && tr.teamplayer_bytes <= sizeof(tr.teamplayer_raw)) {
                yyh_teamplayer_load_raw(tr.teamplayer_raw, tr.teamplayer_bytes);
            }
        }
    }
    return n;
}
