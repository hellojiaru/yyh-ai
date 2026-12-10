/* Copyright (c) 2026 hellojiaru (暴走的回车 | Runaway Enter Key)
 * Licensed under the YYH-AI Non-Commercial Source-Available License v1.0
 * See LICENSE in the repository root — Free for personal non-commercial use; commercial use,
 * third-party platform/lobby integration, and rebranded redistribution are prohibited. */
/*
 * YYH-NET v1 — Zero-ROM Deterministic Rollback Netcode Engine (C11 / WinSock2 UDP)
 *
 * Features:
 *   - GGPO-style input prediction + multi-frame rollback ring buffer (up to 12 frames)
 *   - Supports 1v1 (2P) and 2v2 / 4P FFA (4P) + Live Low-Bandwidth Spectators
 *   - Dual transport: Direct P2P UDP and Session-Tagged UDP Relay (NAT-safe fallback)
 *   - Frame-0 WRAM FNV-1a 64-bit handshake verification (catches ROM/Mod mismatch immediately)
 *   - Periodic confirmed-frame WRAM checksum verification (instant cheat/desync detection)
 *   - GGPO frame-advantage pacing to prevent peer clock drift
 *   - Built-in outbound RTT / Jitter / Packet-Loss simulator for rigorous local WAN testing
 *   - Ranked guardrails (blocks AI bridge, stage mods, debug/savestate hotkeys)
 *   - Structured JSON match report + compact confirmed input log for zero-ROM Elo settlement
 */
#ifndef YYH_NETPLAY_H
#define YYH_NETPLAY_H

#include <winsock2.h>
#include <ws2tcpip.h>
#include <windows.h>
#include <stdint.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>

#define YYH_NET_MAGIC_0      'Y'
#define YYH_NET_MAGIC_1      'Y'
#define YYH_NET_MAGIC_2      'H'
#define YYH_NET_MAGIC_3      'N'
#define YYH_NET_PROTO_VER    1

#define YYH_NET_HDR_SIZE     24
#define YYH_NET_MAX_PLAYERS  4
#define YYH_NET_RING_SIZE    16
#define YYH_NET_RING_MASK    (YYH_NET_RING_SIZE - 1)
#define YYH_NET_HIST_SIZE    512
#define YYH_NET_HIST_MASK    (YYH_NET_HIST_SIZE - 1)
#define YYH_NET_REDUNDANT    16
#define YYH_NET_MAX_ROLLBACK 12
#define YYH_NET_MAX_SIM_Q    128
#define YYH_NET_MAX_CP       256

enum {
    NET_MSG_HELLO     = 1,
    NET_MSG_HELLO_ACK = 2,
    NET_MSG_INPUT     = 3,
    NET_MSG_PING      = 4,
    NET_MSG_PONG      = 5,
    NET_MSG_BYE           = 6,
    NET_MSG_RELAY_REG     = 7,
    NET_MSG_RELAY_ACK     = 8,
    NET_MSG_P2P_PROBE     = 9,
    NET_MSG_P2P_PROBE_ACK = 10
};

enum {
    NET_TRANSPORT_P2P      = 0,
    NET_TRANSPORT_RELAY    = 1,
    NET_TRANSPORT_LOCAL_AI = 2
};

typedef struct {
    bool     enabled;
    bool     ranked;
    bool     chromeless;
    bool     sound_on;
    int      zoom;

    char     rom_utf8[1024];
    char     state_dir_utf8[1024];
    char     hd_packs_utf8[4096];
    char     mod_patch_utf8[1024];
    char     stage_mod_dir_utf8[1024];
    char     result_out_utf8[1024];

    char     match_id[96];
    uint8_t  session_token[16];
    char     mode[32];           /* "1v1", "2v2", "ffa" */
    int      player_count;       /* 2 or 4 */
    int      local_seat;         /* 0..player_count-1, or -1 for spectator */
    int      slots[4];           /* M68K fighter slot char IDs 0 or 1..11 */
    int      teams[4];           /* M68K slot teams */
    int      stage;              /* even 0..14 */
    int      rounds_to_win;      /* 1..5, default 2 */
    int      input_delay;        /* 0..6 frames */
    int      max_rollback;       /* 1..12 frames */
    int      sync_interval;      /* confirmed frames between WRAM checksums (default 30) */
    int      max_frames;         /* optional hard frame cap for automated tests (0=unlimited) */
    int      disconnect_timeout_ms; /* default 12000 ms */
    char     player_names[4][48];

    /* Transport */
    int      transport;          /* NET_TRANSPORT_P2P or NET_TRANSPORT_RELAY */
    int      p2p_hole_punch;     /* 1 (default): attempt Relay-assisted Direct P2P upgrade; 0: force Relay */
    int      bind_port;
    char     peer_ip[64];
    int      peer_port;
    char     relay_ip[64];
    int      relay_port;

    /* Automated test / fault injection / non-ranked AI sparring / Ranked-PvE Local AI */
    char     auto_script[32];    /* "none", "fighter_a", "fighter_b", "bot_4f", "idle" */
    int      ai_port;            /* >0 in non-ranked rooms/LAN OR local_ai Ranked-PvE (seat 1 ONLY!) */
    int      rom_cpu_diff;       /* -1=off, 0/2/4/6=native 68000 ROM CPU on seat 1 in local_ai mode */
    int      pace_60hz;          /* 1: force 59.92Hz pacing even in headless mode (for human-vs-bot sparring) */
    int      sim_rtt_ms;         /* artificial RTT (outbound delayed by sim_rtt_ms/2) */
    int      sim_jitter_ms;      /* +/- jitter in ms */
    int      sim_loss_pct;       /* 0..80% outbound packet loss */
    int      sim_tamper_frame;   /* >0: intentionally perturb WRAM to verify desync detection */
    uint32_t sim_rng;
} NetConfig;

typedef struct {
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
    bool     gim_active[8];
    bool     gim_telegraph[8];
    float    gim_telegraph_pct[8];
} NetStageModSnap;

typedef struct {
    int32_t  frame;
    bool     in_battle;
    int      nf;
    int      alive_teams;
    int      alive_team_id;
    int16_t  hp[4];
    int      team[4];
    uint64_t wram_hash;
} NetBattleSnap;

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

typedef struct {
    int32_t          frame;          /* pre-frame state for this frame */
    bool             valid;
    uint8_t         *core_state;     /* g_savestate_sz bytes */
    YYH_CoreExtState core_ext;       /* v_counter / m68k.refresh_cycles / etc. */
    NetStageModSnap  stage_snap;
    int32_t          round_frame;    /* deterministic per-round counter */
    bool             was_in_battle;
} NetStateSlot;

typedef struct {
    int32_t       frame;
    uint16_t      input[YYH_NET_MAX_PLAYERS];     /* actual or predicted input */
    bool          confirmed[YYH_NET_MAX_PLAYERS]; /* true when real input received */
    uint16_t      sim_input[YYH_NET_MAX_PLAYERS]; /* input actually used during last sim */
    bool          simulated;
    NetBattleSnap post_snap;                      /* snap immediately after simulating frame */
} NetFrameInput;

typedef struct {
    bool               used;
    uint64_t           send_at_us;
    struct sockaddr_in dst;
    uint8_t            data[128];
    int                len;
} NetSimPacket;

typedef struct {
    int32_t  frame;
    uint64_t hash;
} NetCheckpoint;

typedef struct {
    NetConfig cfg;
    SOCKET    sock;
    bool      wsa_init;
    struct sockaddr_in remote_addr; /* peer_addr (P2P) or relay_addr (Relay) */
    uint64_t  qpc_freq;

    /* Connection & Handshake */
    uint64_t  frame0_hash;
    uint32_t  match_crc;
    bool      relay_registered;
    int       spectator_count;
    uint8_t   peer_hello_mask;
    uint8_t   peer_bye_mask;
    uint64_t  last_recv_us[YYH_NET_MAX_PLAYERS];
    uint64_t  last_ping_us;
    double    rtt_ms;
    double    rtt_sum_ms;
    int       rtt_samples;

    /* Relay-assisted Automatic P2P UDP Hole Punching (per remote seat) */
    struct sockaddr_in p2p_addr[YYH_NET_MAX_PLAYERS];
    bool      p2p_have_ep[YYH_NET_MAX_PLAYERS];
    bool      p2p_direct_ok[YYH_NET_MAX_PLAYERS];
    uint64_t  p2p_last_recv_us[YYH_NET_MAX_PLAYERS];
    uint64_t  p2p_last_probe_us;
    int       p2p_upgrades;
    int       p2p_fallbacks;
    int       p2p_direct_pkts_recv;
    int       relay_pkts_recv;

    /* Rollback & Frame State */
    NetStateSlot  ring[YYH_NET_RING_SIZE];
    NetFrameInput hist[YYH_NET_HIST_SIZE];
    int32_t       current_frame;    /* next frame to simulate */
    int32_t       confirmed_frame;  /* highest contiguous frame confirmed across all seats */
    int32_t       remote_recv_frame[YYH_NET_MAX_PLAYERS]; /* highest contiguous confirmed from seat */
    int32_t       peer_ack_frame[YYH_NET_MAX_PLAYERS];    /* peer's confirmed_frame (for ACK-driven gap recovery!) */
    bool          peer_ack_seen[YYH_NET_MAX_PLAYERS];
    int           remote_advantage; /* last reported advantage from peer */

    /* Deterministic Round State (rolled back together with emulator state) */
    int32_t       round_frame;
    bool          was_in_battle;

    /* Confirmed-only Match Progression (never rolled back!) */
    int           rounds_won[5];    /* indexed by team id 1..4 */
    int           current_round;
    int           banner_round_frames; /* pure-visual countdown for ROUND X / FIGHT! banner */
    bool          ko_pending;
    int32_t       ko_confirmed_frame;
    int           ko_winner_team;
    int           winner_team;
    bool          match_finished;
    char          end_status[32];   /* "completed", "desync", "disconnect", "aborted", "max_frames" */

    /* Desync & Checkpoints (confirmed frames only) */
    bool          desync_detected;
    int32_t       desync_frame;
    uint64_t      desync_local_hash;
    uint64_t      desync_remote_hash;
    NetCheckpoint local_cp[YYH_NET_MAX_CP];
    int           local_cp_cnt;
    NetCheckpoint remote_cp[YYH_NET_MAX_CP];
    int           remote_cp_cnt;
    int32_t       last_sent_sync_frame;
    uint64_t      last_sent_sync_hash;

    /* Confirmed Input Log (dynamically grown, 4 * uint16_t per frame) */
    uint16_t     *input_log;
    int32_t       input_log_len;    /* number of frames recorded */
    int32_t       input_log_cap;
    int32_t       round_start_frames[16];
    int           round_start_cnt;
    int           round_winners[16];
    int16_t       round_end_hp[16][4];
    int           round_winner_cnt;
    int           remote_socd_sanitized;

    /* Non-ranked AI sparring & Ranked-PvE local AI bridge queue (hard-disabled in Ranked PvP!) */
    bool          ai_bridge_wanted;
    bool          ai_connected;
    uint64_t      ai_last_reconnect_us;
    int           ai_reconnect_count;
    uint16_t      ai_q[4];
    int           ai_q_idx;

    /* Telemetry */
    int           rollback_count;
    int           max_rollback_depth;
    int           total_resim_frames;
    int           stall_frames;
    int           packets_sent;
    int           packets_recv;
    int           packets_dropped_sim;
    double        sim_ms_sum;
    int           sim_ms_cnt;

    /* Outbound Fault Simulator Queue */
    NetSimPacket  sim_q[YYH_NET_MAX_SIM_Q];
} NetRuntime;

static NetRuntime g_net;

/* ---- Little-Endian Wire Helpers ---- */
static inline void net_put_u16(uint8_t *p, uint16_t v) {
    p[0] = (uint8_t)(v & 0xFFu);
    p[1] = (uint8_t)((v >> 8) & 0xFFu);
}
static inline void net_put_u32(uint8_t *p, uint32_t v) {
    p[0] = (uint8_t)(v & 0xFFu);
    p[1] = (uint8_t)((v >> 8) & 0xFFu);
    p[2] = (uint8_t)((v >> 16) & 0xFFu);
    p[3] = (uint8_t)((v >> 24) & 0xFFu);
}
static inline void net_put_u64(uint8_t *p, uint64_t v) {
    net_put_u32(p, (uint32_t)(v & 0xFFFFFFFFu));
    net_put_u32(p + 4, (uint32_t)(v >> 32));
}
static inline uint16_t net_get_u16(const uint8_t *p) {
    return (uint16_t)((uint16_t)p[0] | ((uint16_t)p[1] << 8));
}
static inline uint32_t net_get_u32(const uint8_t *p) {
    return (uint32_t)p[0] | ((uint32_t)p[1] << 8) | ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
}
static inline uint64_t net_get_u64(const uint8_t *p) {
    return (uint64_t)net_get_u32(p) | ((uint64_t)net_get_u32(p + 4) << 32);
}

/* Fast deterministic FNV-1a 64-bit hash over M68K 64KB work_ram */
static inline uint64_t net_fnv1a_64(const uint8_t *data, size_t len) {
    uint64_t h = 14695981039346656037ULL;
    for (size_t i = 0; i < len; ++i) {
        h ^= (uint64_t)data[i];
        h *= 1099511628211ULL;
    }
    return h;
}

static inline uint64_t net_now_us(void) {
    LARGE_INTEGER li;
    QueryPerformanceCounter(&li);
    if (g_net.qpc_freq == 0) {
        LARGE_INTEGER fq;
        QueryPerformanceFrequency(&fq);
        g_net.qpc_freq = (uint64_t)fq.QuadPart;
    }
    return (uint64_t)((double)li.QuadPart * 1000000.0 / (double)g_net.qpc_freq);
}

static inline uint32_t net_xorshift32(uint32_t *st) {
    uint32_t x = *st;
    if (x == 0) x = 0x9E3779B9u;
    x ^= x << 13;
    x ^= x >> 17;
    x ^= x << 5;
    *st = x;
    return x;
}

static void net_parse_hex16(const char *hex, uint8_t out[16]) {
    memset(out, 0, 16);
    if (!hex) return;
    for (int i = 0; i < 16; ++i) {
        char c0 = hex[i * 2];
        char c1 = c0 ? hex[i * 2 + 1] : 0;
        if (!c0 || !c1) break;
        int v0 = (c0 >= '0' && c0 <= '9') ? (c0 - '0') : ((c0 >= 'a' && c0 <= 'f') ? (c0 - 'a' + 10) : ((c0 >= 'A' && c0 <= 'F') ? (c0 - 'A' + 10) : 0));
        int v1 = (c1 >= '0' && c1 <= '9') ? (c1 - '0') : ((c1 >= 'a' && c1 <= 'f') ? (c1 - 'a' + 10) : ((c1 >= 'A' && c1 <= 'F') ? (c1 - 'A' + 10) : 0));
        out[i] = (uint8_t)((v0 << 4) | v1);
    }
}

static void net_init_defaults(NetConfig *c) {
    memset(c, 0, sizeof(*c));
    c->enabled = false;
    c->ranked = false;
    c->chromeless = false;
    c->sound_on = true;
    c->zoom = 4;
    strcpy(c->mode, "1v1");
    c->player_count = 2;
    c->local_seat = 0;
    c->slots[0] = 4; c->slots[1] = 0; c->slots[2] = 0; c->slots[3] = 11;
    c->teams[0] = 1; c->teams[1] = 0; c->teams[2] = 0; c->teams[3] = 4;
    c->stage = 6;
    c->rounds_to_win = 2;
    c->input_delay = 2;
    c->max_rollback = 10;
    c->sync_interval = 30;
    c->max_frames = 0;
    c->disconnect_timeout_ms = 15000;
    c->transport = NET_TRANSPORT_P2P;
    c->p2p_hole_punch = 1;
    strcpy(c->peer_ip, "127.0.0.1");
    strcpy(c->relay_ip, "127.0.0.1");
    c->relay_port = 19991;
    strcpy(c->auto_script, "none");
    c->rom_cpu_diff = -1;
    strcpy(c->player_names[0], "P1");
    strcpy(c->player_names[1], "P2");
    strcpy(c->player_names[2], "P3");
    strcpy(c->player_names[3], "P4");
    c->sim_rng = 0x13579BDFu;
}

static bool net_load_cfg_file(const char *path_utf8) {
    net_init_defaults(&g_net.cfg);
    /* Reset shared live input profile & socket fields so netplay always starts from a clean slate */
    g_ai.sock = INVALID_SOCKET;
    g_ai.wsa_init = false;
    g_ai.has_custom_kb = false;
    memset(g_ai.has_kb_profile, 0, sizeof(g_ai.has_kb_profile));
    memset(g_ai.kb_scancode, 0, sizeof(g_ai.kb_scancode));
    memset(g_ai.kb_vk, 0, sizeof(g_ai.kb_vk));
    g_ai.has_custom_pad = false;
    memset(g_ai.pad_tokens, 0, sizeof(g_ai.pad_tokens));
    memset(g_ai.has_pad_override, 0, sizeof(g_ai.has_pad_override));
    memset(g_ai.pad_override_tokens, 0, sizeof(g_ai.pad_override_tokens));
    g_ai.live_keys_path_utf8[0] = '\0';
    g_ai.has_live_keys_mtime = false;
    g_ai.live_keys_poll_div = 0;
    wchar_t wpath[MAX_PATH];
    if (MultiByteToWideChar(CP_UTF8, 0, path_utf8, -1, wpath, MAX_PATH) <= 0)
        MultiByteToWideChar(CP_ACP, 0, path_utf8, -1, wpath, MAX_PATH);
    FILE *f = _wfopen(wpath, L"rb");
    if (!f) {
        fprintf(stderr, "[YYH-NET] Could not open net cfg: %s\n", path_utf8);
        return false;
    }
    char line[4096];
    while (fgets(line, sizeof(line), f)) {
        size_t len = strlen(line);
        while (len > 0 && (line[len - 1] == '\r' || line[len - 1] == '\n')) line[--len] = '\0';
        if (len == 0 || line[0] == '#') continue;
        char *eq = strchr(line, '=');
        if (!eq) continue;
        *eq = '\0';
        const char *k = line;
        const char *v = eq + 1;
        NetConfig *c = &g_net.cfg;

        if (strcmp(k, "rom") == 0)                 strncpy(c->rom_utf8, v, sizeof(c->rom_utf8) - 1);
        else if (strcmp(k, "state_dir") == 0)      strncpy(c->state_dir_utf8, v, sizeof(c->state_dir_utf8) - 1);
        else if (strcmp(k, "hd_packs") == 0)       strncpy(c->hd_packs_utf8, v, sizeof(c->hd_packs_utf8) - 1);
        else if (strcmp(k, "mod_patch") == 0)      strncpy(c->mod_patch_utf8, v, sizeof(c->mod_patch_utf8) - 1);
        else if (strcmp(k, "stage_mod_dir") == 0)  strncpy(c->stage_mod_dir_utf8, v, sizeof(c->stage_mod_dir_utf8) - 1);
        else if (strcmp(k, "result_out") == 0)     strncpy(c->result_out_utf8, v, sizeof(c->result_out_utf8) - 1);
        else if (strcmp(k, "match_id") == 0)       strncpy(c->match_id, v, sizeof(c->match_id) - 1);
        else if (strcmp(k, "session_token") == 0)  net_parse_hex16(v, c->session_token);
        else if (strcmp(k, "mode") == 0)           strncpy(c->mode, v, sizeof(c->mode) - 1);
        else if (strcmp(k, "ranked") == 0)         c->ranked = (atoi(v) != 0);
        else if (strcmp(k, "chromeless") == 0)     c->chromeless = (atoi(v) != 0);
        else if (strcmp(k, "sound") == 0)          c->sound_on = (atoi(v) != 0);
        else if (strcmp(k, "zoom") == 0)           { int z = atoi(v); if (z >= 1 && z <= 6) c->zoom = z; }
        else if (strcmp(k, "player_count") == 0)   c->player_count = atoi(v);
        else if (strcmp(k, "local_seat") == 0)     c->local_seat = atoi(v);
        else if (strcmp(k, "slots") == 0)          sscanf(v, "%d,%d,%d,%d", &c->slots[0], &c->slots[1], &c->slots[2], &c->slots[3]);
        else if (strcmp(k, "teams") == 0)          sscanf(v, "%d,%d,%d,%d", &c->teams[0], &c->teams[1], &c->teams[2], &c->teams[3]);
        else if (strcmp(k, "stage") == 0)          c->stage = atoi(v);
        else if (strcmp(k, "rounds_to_win") == 0)  { int r = atoi(v); if (r >= 1 && r <= 5) c->rounds_to_win = r; }
        else if (strcmp(k, "input_delay") == 0)    { int d = atoi(v); if (d >= 0 && d <= 6) c->input_delay = d; }
        else if (strcmp(k, "max_rollback") == 0)   { int m = atoi(v); if (m >= 1 && m <= YYH_NET_MAX_ROLLBACK) c->max_rollback = m; }
        else if (strcmp(k, "sync_interval") == 0)  { int s = atoi(v); if (s >= 5 && s <= 300) c->sync_interval = s; }
        else if (strcmp(k, "max_frames") == 0)     c->max_frames = atoi(v);
        else if (strcmp(k, "disconnect_timeout_ms") == 0) { int t = atoi(v); if (t >= 1000 && t <= 60000) c->disconnect_timeout_ms = t; }
        else if (strcmp(k, "transport") == 0) {
            if (_stricmp(v, "relay") == 0) c->transport = NET_TRANSPORT_RELAY;
            else if (_stricmp(v, "local_ai") == 0) c->transport = NET_TRANSPORT_LOCAL_AI;
            else c->transport = NET_TRANSPORT_P2P;
        }
        else if (strcmp(k, "bind_port") == 0)      c->bind_port = atoi(v);
        else if (strcmp(k, "p2p_hole_punch") == 0) c->p2p_hole_punch = (atoi(v) != 0) ? 1 : 0;
        else if (strcmp(k, "peer_ip") == 0)        strncpy(c->peer_ip, v, sizeof(c->peer_ip) - 1);
        else if (strcmp(k, "peer_port") == 0)      c->peer_port = atoi(v);
        else if (strcmp(k, "relay_ip") == 0)       strncpy(c->relay_ip, v, sizeof(c->relay_ip) - 1);
        else if (strcmp(k, "relay_port") == 0)     c->relay_port = atoi(v);
        else if (strcmp(k, "auto_script") == 0)    strncpy(c->auto_script, v, sizeof(c->auto_script) - 1);
        else if (strcmp(k, "ai_port") == 0)        c->ai_port = atoi(v);
        else if (strcmp(k, "rom_cpu_diff") == 0)   { int d = atoi(v); c->rom_cpu_diff = (d >= 0 && d <= 6) ? d : -1; }
        else if (strcmp(k, "pace_60hz") == 0)      c->pace_60hz = atoi(v);
        else if (strcmp(k, "sim_rtt_ms") == 0)     c->sim_rtt_ms = atoi(v);
        else if (strcmp(k, "sim_jitter_ms") == 0)  c->sim_jitter_ms = atoi(v);
        else if (strcmp(k, "sim_loss_pct") == 0)   c->sim_loss_pct = atoi(v);
        else if (strcmp(k, "sim_tamper_frame") == 0) c->sim_tamper_frame = atoi(v);
        else if (strcmp(k, "sim_seed") == 0)       c->sim_rng = (uint32_t)strtoul(v, NULL, 10);
        else if (strcmp(k, "p0_name") == 0)        strncpy(c->player_names[0], v, sizeof(c->player_names[0]) - 1);
        else if (strcmp(k, "p1_name") == 0)        strncpy(c->player_names[1], v, sizeof(c->player_names[1]) - 1);
        else if (strcmp(k, "p2_name") == 0)        strncpy(c->player_names[2], v, sizeof(c->player_names[2]) - 1);
        else if (strcmp(k, "p3_name") == 0)        strncpy(c->player_names[3], v, sizeof(c->player_names[3]) - 1);
        else if (strcmp(k, "live_keys_file") == 0) {
            strncpy(g_ai.live_keys_path_utf8, v, sizeof(g_ai.live_keys_path_utf8) - 1);
            g_ai.live_keys_path_utf8[sizeof(g_ai.live_keys_path_utf8) - 1] = '\0';
        }
        else if (strncmp(k, "kb1_", 4) == 0 || strncmp(k, "kb_", 3) == 0) {
            /* Forward user's custom keyboard profile into g_ai so poll_kb_profile works identically! */
            int act = parse_act_name(k + (k[2] == '_' ? 3 : 4));
            if (act >= 0) {
                int sc = bizhawk_key_to_scancode(v);
                int vk = bizhawk_key_to_vk(v);
                g_ai.kb_scancode[0][act] = sc;
                g_ai.kb_vk[0][act] = vk;
                g_ai.has_kb_profile[0] = true;
                g_ai.has_custom_kb = true;
            }
        } else if (strncmp(k, "pad", 3) == 0 && k[3] >= '0' && k[3] <= '3' && k[4] == '_') {
            int pi = k[3] - '0';
            int act = parse_act_name(k + 5);
            if (act >= 0) {
                strncpy(g_ai.pad_override_tokens[pi][act], v, sizeof(g_ai.pad_override_tokens[0][0]) - 1);
                g_ai.pad_override_tokens[pi][act][sizeof(g_ai.pad_override_tokens[0][0]) - 1] = '\0';
                g_ai.has_pad_override[pi] = true;
            }
        } else if (strncmp(k, "pad_", 4) == 0) {
            int act = parse_act_name(k + 4);
            if (act >= 0) {
                strncpy(g_ai.pad_tokens[act], v, sizeof(g_ai.pad_tokens[0]) - 1);
                g_ai.pad_tokens[act][sizeof(g_ai.pad_tokens[0]) - 1] = '\0';
                g_ai.has_custom_pad = true;
            }
        }
    }
    fclose(f);
    if (g_ai.live_keys_path_utf8[0]) {
        FILETIME ft;
        if (get_file_mtime_utf8_or_acp(g_ai.live_keys_path_utf8, &ft)) {
            g_ai.live_keys_mtime = ft;
            g_ai.has_live_keys_mtime = true;
        }
    }

    /* Enforce ranked guardrails: zero character mods & zero stage mods in Official Ranked!
     * In PvP Ranked (relay/p2p): hard-block AI bridge & ROM CPU completely.
     * In Ranked-PvE (local_ai): lock seat 0 to 100% human (delay=0), seat 1 to server-assigned AI or ROM CPU. */
    if (g_net.cfg.ranked) {
        g_net.cfg.mod_patch_utf8[0] = '\0';
        g_net.cfg.stage_mod_dir_utf8[0] = '\0';
        strcpy(g_net.cfg.mode, "1v1");
        g_net.cfg.player_count = 2;
        if (g_net.cfg.transport == NET_TRANSPORT_LOCAL_AI) {
            g_net.cfg.local_seat = 0;
            g_net.cfg.input_delay = 0;
            g_net.cfg.max_rollback = 1;
            if (g_net.cfg.rom_cpu_diff >= 0) {
                g_net.cfg.ai_port = 0;
            }
        } else {
            g_net.cfg.ai_port = 0;
            g_net.cfg.rom_cpu_diff = -1;
        }
    } else if (g_net.cfg.transport == NET_TRANSPORT_LOCAL_AI) {
        g_net.cfg.local_seat = 0;
        g_net.cfg.input_delay = 0;
        g_net.cfg.max_rollback = 1;
    }

    if (g_net.cfg.player_count != 2 && g_net.cfg.player_count != 4)
        g_net.cfg.player_count = (strcmp(g_net.cfg.mode, "1v1") == 0) ? 2 : 4;
    if (g_net.cfg.stage < 0 || g_net.cfg.stage > 14 || (g_net.cfg.stage & 1) != 0)
        g_net.cfg.stage = 6;

    /* Compute deterministic match config CRC */
    uint32_t mc = 2166136261u;
    const uint8_t *mbytes = (const uint8_t *)g_net.cfg.mode;
    for (int i = 0; mbytes[i]; ++i) { mc ^= mbytes[i]; mc *= 16777619u; }
    for (int i = 0; i < 4; ++i) {
        mc ^= (uint32_t)(g_net.cfg.slots[i] & 0xFF); mc *= 16777619u;
        mc ^= (uint32_t)(g_net.cfg.teams[i] & 0xFF); mc *= 16777619u;
    }
    mc ^= (uint32_t)(g_net.cfg.stage & 0xFF); mc *= 16777619u;
    mc ^= (uint32_t)(g_net.cfg.rounds_to_win & 0xFF); mc *= 16777619u;
    mc ^= (uint32_t)(g_net.cfg.ranked ? 1u : 0u); mc *= 16777619u;
    g_net.match_crc = mc;

    g_net.cfg.enabled = true;
    return true;
}

static bool net_resolve_ipv4(const char *host, int port, struct sockaddr_in *out) {
    memset(out, 0, sizeof(*out));
    out->sin_family = AF_INET;
    out->sin_port = htons((uint16_t)port);
    if (host && inet_pton(AF_INET, host, &out->sin_addr) == 1) {
        return true;
    }
    if (!host || !host[0]) return false;
    struct addrinfo hints, *res = NULL;
    memset(&hints, 0, sizeof(hints));
    hints.ai_family = AF_INET;
    hints.ai_socktype = SOCK_DGRAM;
    char pbuf[16];
    snprintf(pbuf, sizeof(pbuf), "%d", port);
    if (getaddrinfo(host, pbuf, &hints, &res) == 0 && res) {
        memcpy(out, res->ai_addr, sizeof(struct sockaddr_in));
        freeaddrinfo(res);
        return true;
    }
    return false;
}

static bool net_udp_init(void) {
    WSADATA wsa;
    if (WSAStartup(MAKEWORD(2, 2), &wsa) != 0) {
        fprintf(stderr, "[YYH-NET] WSAStartup failed.\n");
        return false;
    }
    g_net.wsa_init = true;
    g_net.sock = socket(AF_INET, SOCK_DGRAM, IPPROTO_UDP);
    if (g_net.sock == INVALID_SOCKET) {
        fprintf(stderr, "[YYH-NET] UDP socket creation failed.\n");
        return false;
    }

    /* Non-blocking UDP socket + generous receive buffer */
    u_long nb = 1;
    ioctlsocket(g_net.sock, FIONBIO, &nb);
    int rcv_buf = 262144;
    setsockopt(g_net.sock, SOL_SOCKET, SO_RCVBUF, (const char *)&rcv_buf, sizeof(rcv_buf));
    /* Suppress Windows SIO_UDP_CONNRESET (ICMP port unreachable turning into WSAECONNRESET) */
    BOOL b_new = FALSE;
    DWORD dw_ret = 0;
    WSAIoctl(g_net.sock, _WSAIOW(IOC_VENDOR, 12), &b_new, sizeof(b_new), NULL, 0, &dw_ret, NULL, NULL);

    struct sockaddr_in loc;
    memset(&loc, 0, sizeof(loc));
    loc.sin_family = AF_INET;
    loc.sin_addr.s_addr = htonl(INADDR_ANY);
    loc.sin_port = htons((uint16_t)g_net.cfg.bind_port);
    if (bind(g_net.sock, (struct sockaddr *)&loc, sizeof(loc)) == SOCKET_ERROR) {
        fprintf(stderr, "[YYH-NET] UDP bind port %d failed (err=%d).\n", g_net.cfg.bind_port, WSAGetLastError());
        closesocket(g_net.sock);
        g_net.sock = INVALID_SOCKET;
        return false;
    }

    const char *dst_host = (g_net.cfg.transport == NET_TRANSPORT_RELAY)
                               ? g_net.cfg.relay_ip
                               : g_net.cfg.peer_ip;
    int dst_port = (g_net.cfg.transport == NET_TRANSPORT_RELAY)
                       ? g_net.cfg.relay_port
                       : g_net.cfg.peer_port;
    if (!net_resolve_ipv4(dst_host, dst_port, &g_net.remote_addr)) {
        fprintf(stderr, "[YYH-NET] Failed to resolve remote host '%s:%d'.\n",
                dst_host ? dst_host : "", dst_port);
        closesocket(g_net.sock);
        g_net.sock = INVALID_SOCKET;
        return false;
    }
    return true;
}

static void net_udp_close(void) {
    if (g_net.sock != INVALID_SOCKET && g_net.sock != 0) {
        closesocket(g_net.sock);
        g_net.sock = INVALID_SOCKET;
    }
    if (g_net.wsa_init) {
        WSACleanup();
        g_net.wsa_init = false;
    }
}

static void net_sim_flush(uint64_t now_us) {
    for (int i = 0; i < YYH_NET_MAX_SIM_Q; ++i) {
        if (g_net.sim_q[i].used && now_us >= g_net.sim_q[i].send_at_us) {
            sendto(g_net.sock, (const char *)g_net.sim_q[i].data, g_net.sim_q[i].len, 0,
                   (const struct sockaddr *)&g_net.sim_q[i].dst, sizeof(g_net.sim_q[i].dst));
            g_net.sim_q[i].used = false;
        }
    }
}

static void net_send_raw_to(const uint8_t *buf, int len, bool allow_loss, const struct sockaddr_in *dst) {
    if (g_net.sock == INVALID_SOCKET || !dst || len <= 0 || len > 128) return;
    g_net.packets_sent++;

    if (allow_loss && g_net.cfg.sim_loss_pct > 0) {
        uint32_t r = net_xorshift32(&g_net.cfg.sim_rng) % 100u;
        if ((int)r < g_net.cfg.sim_loss_pct) {
            g_net.packets_dropped_sim++;
            return;
        }
    }

    if (g_net.cfg.sim_rtt_ms > 0 || g_net.cfg.sim_jitter_ms > 0) {
        int half_ms = g_net.cfg.sim_rtt_ms / 2;
        int jit = 0;
        if (g_net.cfg.sim_jitter_ms > 0) {
            int span = g_net.cfg.sim_jitter_ms * 2 + 1;
            jit = (int)(net_xorshift32(&g_net.cfg.sim_rng) % (uint32_t)span) - g_net.cfg.sim_jitter_ms;
        }
        int d_ms = half_ms + jit;
        if (d_ms < 0) d_ms = 0;
        uint64_t due = net_now_us() + (uint64_t)d_ms * 1000ULL;
        for (int i = 0; i < YYH_NET_MAX_SIM_Q; ++i) {
            if (!g_net.sim_q[i].used) {
                g_net.sim_q[i].used = true;
                g_net.sim_q[i].send_at_us = due;
                g_net.sim_q[i].dst = *dst;
                memcpy(g_net.sim_q[i].data, buf, (size_t)len);
                g_net.sim_q[i].len = len;
                return;
            }
        }
    }

    sendto(g_net.sock, (const char *)buf, len, 0,
           (const struct sockaddr *)dst, sizeof(*dst));
}

static void net_send_raw(const uint8_t *buf, int len, bool allow_loss) {
    net_send_raw_to(buf, len, allow_loss, &g_net.remote_addr);
}

static bool net_all_peers_p2p_direct(void) {
    if (g_net.cfg.transport != NET_TRANSPORT_RELAY || !g_net.cfg.p2p_hole_punch) return false;
    int remote_cnt = 0;
    for (int p = 0; p < g_net.cfg.player_count; ++p) {
        if (p == g_net.cfg.local_seat) continue;
        remote_cnt++;
        if (!g_net.p2p_direct_ok[p]) return false;
    }
    return remote_cnt > 0;
}

static bool net_any_peer_p2p_direct(void) {
    if (g_net.cfg.transport != NET_TRANSPORT_RELAY || !g_net.cfg.p2p_hole_punch) return false;
    for (int p = 0; p < g_net.cfg.player_count; ++p) {
        if (p == g_net.cfg.local_seat) continue;
        if (g_net.p2p_direct_ok[p]) return true;
    }
    return false;
}

/* Route peer-to-peer gameplay packets: direct P2P to every punched peer, plus Relay when any
 * remote seat is not yet punched, or when force_relay is set (HELLO/BYE/live spectators). */
static void net_send_to_peers(const uint8_t *buf, int len, bool allow_loss, bool force_relay) {
    if (g_net.cfg.transport != NET_TRANSPORT_RELAY || !g_net.cfg.p2p_hole_punch) {
        net_send_raw_to(buf, len, allow_loss, &g_net.remote_addr);
        return;
    }
    bool need_relay = force_relay;
    for (int p = 0; p < g_net.cfg.player_count; ++p) {
        if (p == g_net.cfg.local_seat) continue;
        if (g_net.p2p_direct_ok[p]) {
            net_send_raw_to(buf, len, allow_loss, &g_net.p2p_addr[p]);
        } else {
            need_relay = true;
        }
    }
    if (need_relay) {
        net_send_raw_to(buf, len, allow_loss, &g_net.remote_addr);
    }
}

static void net_write_hdr(uint8_t *buf, uint8_t msg_type, uint8_t flags) {
    buf[0] = YYH_NET_MAGIC_0;
    buf[1] = YYH_NET_MAGIC_1;
    buf[2] = YYH_NET_MAGIC_2;
    buf[3] = YYH_NET_MAGIC_3;
    buf[4] = YYH_NET_PROTO_VER;
    buf[5] = msg_type;
    buf[6] = (g_net.cfg.local_seat >= 0) ? (uint8_t)g_net.cfg.local_seat : 0xFFu;
    buf[7] = flags;
    memcpy(buf + 8, g_net.cfg.session_token, 16);
}

static void net_send_relay_reg(uint32_t seq) {
    uint8_t pkt[32];
    net_write_hdr(pkt, NET_MSG_RELAY_REG, 0);
    pkt[24] = (uint8_t)g_net.cfg.player_count;
    pkt[25] = 0;
    net_put_u16(pkt + 26, 0);
    net_put_u32(pkt + 28, seq);
    net_send_raw(pkt, 32, false);
}

static void net_send_p2p_probe(int target_seat) {
    if (g_net.cfg.transport != NET_TRANSPORT_RELAY || !g_net.cfg.p2p_hole_punch) return;
    if (target_seat < 0 || target_seat >= g_net.cfg.player_count || target_seat == g_net.cfg.local_seat) return;
    if (!g_net.p2p_have_ep[target_seat]) return;
    uint8_t pkt[32];
    net_write_hdr(pkt, NET_MSG_P2P_PROBE, 0);
    net_put_u64(pkt + 24, net_now_us());
    /* Always send direct P2P probes bypassing sim_loss (but respecting sim_rtt if any) */
    net_send_raw_to(pkt, 32, false, &g_net.p2p_addr[target_seat]);
}

static void net_send_p2p_probe_ack(const struct sockaddr_in *dst, uint64_t ts_us) {
    uint8_t pkt[32];
    net_write_hdr(pkt, NET_MSG_P2P_PROBE_ACK, 0);
    net_put_u64(pkt + 24, ts_us);
    net_send_raw_to(pkt, 32, false, dst);
}

static void net_tick_p2p_punch(uint64_t now_us, bool in_handshake) {
    if (g_net.cfg.transport != NET_TRANSPORT_RELAY || !g_net.cfg.p2p_hole_punch) return;
    if (g_net.cfg.local_seat < 0) return;

    /* Detect silent direct-P2P path drop (>2.5s without direct packet) -> instant Relay fallback! */
    for (int p = 0; p < g_net.cfg.player_count; ++p) {
        if (p == g_net.cfg.local_seat) continue;
        if (g_net.p2p_direct_ok[p] && g_net.p2p_last_recv_us[p] > 0 &&
            (now_us - g_net.p2p_last_recv_us[p]) > 2500000ULL) {
            g_net.p2p_direct_ok[p] = false;
            g_net.p2p_fallbacks++;
            fprintf(stderr, "[YYH-NET] Direct P2P seat %d silent >2.5s -> falling back cleanly to Relay.\n", p);
        }
    }

    /* Probe cadence: fast (100ms) during handshake or while punching un-confirmed peers (first 12s),
     * then lightweight 1.2s keepalive on active direct P2P links (keeps NAT pinhole alive). */
    bool any_unpunched = false;
    for (int p = 0; p < g_net.cfg.player_count; ++p) {
        if (p == g_net.cfg.local_seat) continue;
        if (g_net.p2p_have_ep[p] && !g_net.p2p_direct_ok[p]) any_unpunched = true;
    }
    uint64_t interval_us = in_handshake ? 80000ULL : (any_unpunched ? 250000ULL : 1200000ULL);
    if (!in_handshake && any_unpunched && g_net.current_frame > 720) {
        /* After 12s (720 frames), retry symmetric-NAT peers gently every 4s instead of 250ms */
        interval_us = 4000000ULL;
    }
    if (now_us - g_net.p2p_last_probe_us >= interval_us) {
        g_net.p2p_last_probe_us = now_us;
        for (int p = 0; p < g_net.cfg.player_count; ++p) {
            if (p == g_net.cfg.local_seat) continue;
            if (g_net.p2p_have_ep[p]) net_send_p2p_probe(p);
        }
    }
}

static void net_send_hello(uint8_t msg_type) {
    uint8_t pkt[40];
    net_write_hdr(pkt, msg_type, 0);
    net_put_u64(pkt + 24, g_net.frame0_hash);
    net_put_u32(pkt + 32, g_net.match_crc);
    pkt[36] = (uint8_t)g_net.cfg.player_count;
    pkt[37] = (uint8_t)g_net.cfg.input_delay;
    net_put_u16(pkt + 38, 0);
    net_send_to_peers(pkt, 40, false, true);
}

static void net_send_ping(void) {
    uint8_t pkt[32];
    net_write_hdr(pkt, NET_MSG_PING, 0);
    net_put_u64(pkt + 24, net_now_us());
    net_send_to_peers(pkt, 32, false, false);
}

static void net_send_pong_to(uint64_t ts_us, const struct sockaddr_in *direct_reply_addr) {
    uint8_t pkt[32];
    net_write_hdr(pkt, NET_MSG_PONG, 0);
    net_put_u64(pkt + 24, ts_us);
    if (direct_reply_addr) {
        net_send_raw_to(pkt, 32, false, direct_reply_addr);
    } else {
        net_send_to_peers(pkt, 32, false, false);
    }
}

static void net_send_bye(void) {
    uint8_t pkt[28];
    net_write_hdr(pkt, NET_MSG_BYE, 0);
    net_put_u32(pkt + 24, (uint32_t)(g_net.confirmed_frame >= 0 ? g_net.confirmed_frame : 0));
    net_send_to_peers(pkt, 28, false, true);
}

static void net_send_input_slice(int32_t start, int count, int16_t adv) {
    if (g_net.cfg.local_seat < 0 || count <= 0) return;
    if (count > YYH_NET_REDUNDANT) count = YYH_NET_REDUNDANT;
    int seat = g_net.cfg.local_seat;
    uint8_t flags = (g_net.last_sent_sync_frame >= 0) ? 1u : 0u;
    uint8_t pkt[24 + 24 + YYH_NET_REDUNDANT * 2];
    net_write_hdr(pkt, NET_MSG_INPUT, flags);
    net_put_u32(pkt + 24, (uint32_t)start);
    net_put_u32(pkt + 28, (uint32_t)g_net.confirmed_frame);
    net_put_u16(pkt + 32, (uint16_t)adv);
    pkt[34] = (uint8_t)count;
    pkt[35] = 0;
    net_put_u32(pkt + 36, (uint32_t)g_net.last_sent_sync_frame);
    net_put_u64(pkt + 40, g_net.last_sent_sync_hash);
    for (int i = 0; i < count; ++i) {
        int32_t f = start + i;
        NetFrameInput *fi = &g_net.hist[f & YYH_NET_HIST_MASK];
        uint16_t mask = (fi->frame == f && fi->confirmed[seat]) ? fi->input[seat] : 0u;
        net_put_u16(pkt + 48 + i * 2, mask);
    }
    net_send_to_peers(pkt, 48 + count * 2, true, (g_net.spectator_count > 0));
}

static int net_compute_signed_local_adv(void) {
    int seat = g_net.cfg.local_seat;
    int32_t min_rem = INT32_MAX;
    for (int p = 0; p < g_net.cfg.player_count; ++p) {
        if (p == seat) continue;
        if (g_net.remote_recv_frame[p] < min_rem) min_rem = g_net.remote_recv_frame[p];
    }
    if (min_rem == INT32_MAX) return 0;
    int32_t diff = g_net.current_frame - min_rem;
    if (diff < -32) diff = -32;
    if (diff > 32) diff = 32;
    return (int)diff;
}

static void net_send_inputs(int32_t latest_local_frame) {
    if (g_net.cfg.local_seat < 0) return; /* Spectators never send inputs */
    int seat = g_net.cfg.local_seat;
    int32_t start = latest_local_frame - (YYH_NET_REDUNDANT - 1);
    if (start < 0) start = 0;
    int count = (int)(latest_local_frame - start + 1);
    if (count <= 0) return;
    if (count > YYH_NET_REDUNDANT) count = YYH_NET_REDUNDANT;

    /* Compute UNCLAMPED signed local frame advantage against slowest remote seat:
     * local_adv = current_frame - min_remote_recv = (F_local - F_remote) + one_way_frames - input_delay.
     * Subtracting peer's signed adv yields 2*(F_local - F_remote) cleanly even when negative! */
    int32_t min_peer_ack = INT32_MAX;
    bool have_ack = false;
    for (int p = 0; p < g_net.cfg.player_count; ++p) {
        if (p == seat) continue;
        if (g_net.peer_ack_seen[p]) {
            have_ack = true;
            if (g_net.peer_ack_frame[p] < min_peer_ack) min_peer_ack = g_net.peer_ack_frame[p];
        }
    }
    int16_t adv = (int16_t)net_compute_signed_local_adv();

    /* 1. Always send the fresh trailing redundancy window (up to 16 frames, 100% wire-compatible!) */
    net_send_input_slice(start, count, adv);

    /* 2. ACK-driven gap recovery: if any peer's confirmed_frame fell behind our sliding window
     *    (e.g. after a >250ms UDP burst packet loss), immediately send a recovery slice starting
     *    at exact `need = min_peer_ack + 1`! Guarantees mathematical immunity to sliding-window deadlock! */
    if (have_ack) {
        int32_t need = min_peer_ack + 1;
        if (need < 0) need = 0;
        if (need < start && (latest_local_frame - need) < (YYH_NET_HIST_SIZE - 16)) {
            int rcount = (int)(latest_local_frame - need + 1);
            if (rcount > YYH_NET_REDUNDANT) rcount = YYH_NET_REDUNDANT;
            net_send_input_slice(need, rcount, adv);
        }
    } else if (latest_local_frame >= YYH_NET_REDUNDANT) {
        /* Before first peer ACK arrives, keep frame 0..15 alive if startup packets dropped */
        net_send_input_slice(0, YYH_NET_REDUNDANT, adv);
    }
}

static void net_check_desync_pair(int32_t frame, uint64_t h_local, uint64_t h_remote) {
    if (g_net.desync_detected) return;
    if (h_local != h_remote) {
        g_net.desync_detected = true;
        g_net.desync_frame = frame;
        g_net.desync_local_hash = h_local;
        g_net.desync_remote_hash = h_remote;
        fprintf(stderr, "[YYH-NET] DESYNC DETECTED at confirmed frame %d! local=%016llx remote=%016llx\n",
                frame, (unsigned long long)h_local, (unsigned long long)h_remote);
    }
}

static void net_record_local_cp(int32_t frame, uint64_t hash) {
    g_net.last_sent_sync_frame = frame;
    g_net.last_sent_sync_hash = hash;
    if (g_net.local_cp_cnt < YYH_NET_MAX_CP) {
        g_net.local_cp[g_net.local_cp_cnt].frame = frame;
        g_net.local_cp[g_net.local_cp_cnt].hash = hash;
        g_net.local_cp_cnt++;
    }
    /* Cross-check if remote already sent this frame's checkpoint */
    for (int i = 0; i < g_net.remote_cp_cnt; ++i) {
        if (g_net.remote_cp[i].frame == frame) {
            net_check_desync_pair(frame, hash, g_net.remote_cp[i].hash);
            break;
        }
    }
}

static void net_record_remote_cp(int32_t frame, uint64_t hash) {
    if (frame < 0) return;
    for (int i = 0; i < g_net.remote_cp_cnt; ++i) {
        if (g_net.remote_cp[i].frame == frame) return;
    }
    if (g_net.remote_cp_cnt < YYH_NET_MAX_CP) {
        g_net.remote_cp[g_net.remote_cp_cnt].frame = frame;
        g_net.remote_cp[g_net.remote_cp_cnt].hash = hash;
        g_net.remote_cp_cnt++;
    }
    for (int i = 0; i < g_net.local_cp_cnt; ++i) {
        if (g_net.local_cp[i].frame == frame) {
            net_check_desync_pair(frame, g_net.local_cp[i].hash, hash);
            break;
        }
    }
}

static void net_append_confirmed_log(const uint16_t masks[4]) {
    if (g_net.input_log_len >= g_net.input_log_cap) {
        int new_cap = (g_net.input_log_cap == 0) ? 4096 : (g_net.input_log_cap * 2);
        if (new_cap > 216000) return; /* 1-hour hard safety ceiling */
        uint16_t *nb = (uint16_t *)realloc(g_net.input_log, (size_t)new_cap * 4u * sizeof(uint16_t));
        if (!nb) return;
        g_net.input_log = nb;
        g_net.input_log_cap = new_cap;
    }
    uint16_t *dst = g_net.input_log + (size_t)g_net.input_log_len * 4u;
    dst[0] = masks[0]; dst[1] = masks[1]; dst[2] = masks[2]; dst[3] = masks[3];
    g_net.input_log_len++;
}

static void net_ensure_hist_slot(int32_t f) {
    NetFrameInput *fi = &g_net.hist[f & YYH_NET_HIST_MASK];
    if (fi->frame != f) {
        memset(fi, 0, sizeof(*fi));
        fi->frame = f;
    }
}

static uint16_t net_predict_input(int32_t f, int seat) {
    /* GGPO standard: repeat the most recently confirmed input for this seat */
    for (int back = 1; back <= 16; ++back) {
        int32_t pf = f - back;
        if (pf < 0) break;
        NetFrameInput *pfi = &g_net.hist[pf & YYH_NET_HIST_MASK];
        if (pfi->frame == pf && pfi->confirmed[seat]) {
            return pfi->input[seat];
        }
    }
    return 0u;
}

static bool net_all_confirmed(int32_t f) {
    if (f < 0) return false;
    NetFrameInput *fi = &g_net.hist[f & YYH_NET_HIST_MASK];
    if (fi->frame != f) return false;
    for (int p = 0; p < g_net.cfg.player_count; ++p) {
        if (!fi->confirmed[p]) return false;
    }
    return true;
}

static inline uint16_t net_sanitize_md_socd(uint16_t m) {
    const uint16_t ud = (uint16_t)((1u << ACT_UP) | (1u << ACT_DOWN));
    const uint16_t lr = (uint16_t)((1u << ACT_LEFT) | (1u << ACT_RIGHT));
    if ((m & ud) == ud) m = (uint16_t)(m & ~ud);
    if ((m & lr) == lr) m = (uint16_t)(m & ~lr);
    return m;
}

static void net_poll_udp(uint64_t now_us) {
    uint8_t buf[256];
    struct sockaddr_in from;

    for (int iter = 0; iter < 64; ++iter) {
        int from_len = sizeof(from);
        int n = recvfrom(g_net.sock, (char *)buf, sizeof(buf), 0, (struct sockaddr *)&from, &from_len);
        if (n < YYH_NET_HDR_SIZE) break;
        if (buf[0] != YYH_NET_MAGIC_0 || buf[1] != YYH_NET_MAGIC_1 ||
            buf[2] != YYH_NET_MAGIC_2 || buf[3] != YYH_NET_MAGIC_3 ||
            buf[4] != YYH_NET_PROTO_VER) {
            continue;
        }
        if (memcmp(buf + 8, g_net.cfg.session_token, 16) != 0) continue;

        uint8_t mtype = buf[5];
        uint8_t sender = buf[6];
        uint8_t flags = buf[7];
        g_net.packets_recv++;

        if (sender < (uint8_t)g_net.cfg.player_count) {
            g_net.last_recv_us[sender] = now_us;
            bool is_relay_fwd = ((flags & 0x02u) != 0);
            if (g_net.cfg.transport == NET_TRANSPORT_RELAY) {
                if (is_relay_fwd) {
                    g_net.relay_pkts_recv++;
                } else if ((int)sender != g_net.cfg.local_seat) {
                    /* Direct P2P UDP packet received straight from peer (bypassing Relay!) */
                    g_net.p2p_direct_pkts_recv++;
                    g_net.p2p_last_recv_us[sender] = now_us;
                    g_net.p2p_addr[sender] = from;
                    g_net.p2p_have_ep[sender] = true;
                }
            }
        }

        if (mtype == NET_MSG_RELAY_ACK && n >= 32) {
            g_net.relay_registered = true;
            g_net.spectator_count = (int)net_get_u16(buf + 26);
            /* Extended 64-byte RELAY_ACK carries public IP:port of all online seats for P2P hole punch! */
            if (n >= 64 && g_net.cfg.transport == NET_TRANSPORT_RELAY && g_net.cfg.p2p_hole_punch) {
                for (int s = 0; s < g_net.cfg.player_count && s < YYH_NET_MAX_PLAYERS; ++s) {
                    if (s == g_net.cfg.local_seat) continue;
                    const uint8_t *ep = buf + 32 + s * 8;
                    uint16_t ep_port = net_get_u16(ep + 4);
                    uint16_t ep_flag = net_get_u16(ep + 6);
                    uint32_t ip_be = 0;
                    memcpy(&ip_be, ep, 4);
                    if ((ep_flag & 1u) && ip_be != 0 && ep_port > 0) {
                        bool changed = (!g_net.p2p_have_ep[s]) ||
                                       (g_net.p2p_addr[s].sin_addr.s_addr != ip_be) ||
                                       (ntohs(g_net.p2p_addr[s].sin_port) != ep_port);
                        if (changed && !g_net.p2p_direct_ok[s]) {
                            memset(&g_net.p2p_addr[s], 0, sizeof(g_net.p2p_addr[s]));
                            g_net.p2p_addr[s].sin_family = AF_INET;
                            g_net.p2p_addr[s].sin_addr.s_addr = ip_be;
                            g_net.p2p_addr[s].sin_port = htons(ep_port);
                            g_net.p2p_have_ep[s] = true;
                            /* Fire an immediate punch packet as soon as peer endpoint is discovered! */
                            net_send_p2p_probe(s);
                        }
                    }
                }
            }
        } else if (mtype == NET_MSG_P2P_PROBE && n >= 32) {
            if (sender < (uint8_t)g_net.cfg.player_count && (int)sender != g_net.cfg.local_seat) {
                g_net.p2p_addr[sender] = from;
                g_net.p2p_have_ep[sender] = true;
                g_net.p2p_last_recv_us[sender] = now_us;
                net_send_p2p_probe_ack(&from, net_get_u64(buf + 24));
                if (!g_net.p2p_direct_ok[sender]) {
                    /* Immediately send our own probe so both directions confirm within 1 RTT */
                    net_send_p2p_probe((int)sender);
                }
            }
        } else if (mtype == NET_MSG_P2P_PROBE_ACK && n >= 32) {
            if (sender < (uint8_t)g_net.cfg.player_count && (int)sender != g_net.cfg.local_seat) {
                bool was_ok = g_net.p2p_direct_ok[sender];
                g_net.p2p_addr[sender] = from;
                g_net.p2p_have_ep[sender] = true;
                g_net.p2p_direct_ok[sender] = true;
                g_net.p2p_last_recv_us[sender] = now_us;
                uint64_t sent_us = net_get_u64(buf + 24);
                if (now_us >= sent_us && now_us - sent_us < 5000000ULL) {
                    double sample = (double)(now_us - sent_us) / 1000.0;
                    if (!was_ok) {
                        /* Snap RTT display & average immediately to the newly upgraded Direct P2P latency! */
                        g_net.rtt_ms = sample;
                        g_net.rtt_sum_ms = sample;
                        g_net.rtt_samples = 1;
                        g_net.p2p_upgrades++;
                        char ipbuf[32] = "";
                        inet_ntop(AF_INET, &from.sin_addr, ipbuf, sizeof(ipbuf));
                        printf("[YYH-NET] Direct P2P UPGRADED for seat %d (%s:%u, RTT=%.1fms)!\n",
                               (int)sender, ipbuf, (unsigned)ntohs(from.sin_port), sample);
                    } else {
                        g_net.rtt_ms = (g_net.rtt_samples == 0) ? sample : (g_net.rtt_ms * 0.75 + sample * 0.25);
                        g_net.rtt_sum_ms += sample;
                        g_net.rtt_samples++;
                    }
                } else if (!was_ok) {
                    g_net.p2p_upgrades++;
                    char ipbuf[32] = "";
                    inet_ntop(AF_INET, &from.sin_addr, ipbuf, sizeof(ipbuf));
                    printf("[YYH-NET] Direct P2P UPGRADED for seat %d (%s:%u)!\n",
                           (int)sender, ipbuf, (unsigned)ntohs(from.sin_port));
                }
            }
        } else if ((mtype == NET_MSG_HELLO || mtype == NET_MSG_HELLO_ACK) && n >= 40) {
            if (sender < (uint8_t)g_net.cfg.player_count && (int)sender != g_net.cfg.local_seat) {
                uint64_t peer_f0 = net_get_u64(buf + 24);
                uint32_t peer_crc = net_get_u32(buf + 32);
                if (peer_crc != g_net.match_crc) {
                    g_net.desync_detected = true;
                    g_net.desync_frame = 0;
                    fprintf(stderr, "[YYH-NET] Match config CRC mismatch! local=%08x remote=%08x\n",
                            g_net.match_crc, peer_crc);
                } else if (peer_f0 != g_net.frame0_hash) {
                    g_net.desync_detected = true;
                    g_net.desync_frame = 0;
                    g_net.desync_local_hash = g_net.frame0_hash;
                    g_net.desync_remote_hash = peer_f0;
                    fprintf(stderr, "[YYH-NET] Frame-0 ROM/State mismatch! local=%016llx remote=%016llx\n",
                            (unsigned long long)g_net.frame0_hash, (unsigned long long)peer_f0);
                } else {
                    g_net.peer_hello_mask |= (uint8_t)(1u << sender);
                    if (mtype == NET_MSG_HELLO) net_send_hello(NET_MSG_HELLO_ACK);
                }
            }
        } else if (mtype == NET_MSG_PING && n >= 32) {
            if ((int)sender != g_net.cfg.local_seat) {
                bool is_direct = (g_net.cfg.transport == NET_TRANSPORT_RELAY && (flags & 0x02u) == 0);
                net_send_pong_to(net_get_u64(buf + 24), is_direct ? &from : NULL);
            }
        } else if (mtype == NET_MSG_PONG && n >= 32) {
            if ((int)sender != g_net.cfg.local_seat) {
                uint64_t sent_us = net_get_u64(buf + 24);
                if (now_us >= sent_us && now_us - sent_us < 5000000ULL) {
                    double sample = (double)(now_us - sent_us) / 1000.0;
                    g_net.rtt_ms = (g_net.rtt_samples == 0) ? sample : (g_net.rtt_ms * 0.75 + sample * 0.25);
                    g_net.rtt_sum_ms += sample;
                    g_net.rtt_samples++;
                }
            }
        } else if (mtype == NET_MSG_BYE && n >= 28) {
            if (sender < (uint8_t)g_net.cfg.player_count) {
                g_net.peer_bye_mask |= (uint8_t)(1u << sender);
            }
        } else if (mtype == NET_MSG_INPUT && n >= 48) {
            if (sender < (uint8_t)g_net.cfg.player_count && (int)sender != g_net.cfg.local_seat) {
                int32_t start    = (int32_t)net_get_u32(buf + 24);
                int32_t peer_ack = (int32_t)net_get_u32(buf + 28);
                int16_t adv      = (int16_t)net_get_u16(buf + 32);
                int count        = (int)buf[34];
                int32_t sframe   = (int32_t)net_get_u32(buf + 36);
                uint64_t shash   = net_get_u64(buf + 40);

                if (!g_net.peer_ack_seen[sender] || peer_ack > g_net.peer_ack_frame[sender]) {
                    g_net.peer_ack_frame[sender] = peer_ack;
                    g_net.peer_ack_seen[sender] = true;
                }
                g_net.remote_advantage = (int)adv;
                if ((flags & 1u) && sframe >= 0) {
                    net_record_remote_cp(sframe, shash);
                }

                if (count > 0 && count <= 32 && n >= 48 + count * 2) {
                    for (int i = 0; i < count; ++i) {
                        int32_t f = start + i;
                        if (f < 0 || f <= g_net.confirmed_frame) continue;
                        if (f >= g_net.current_frame + 128) continue;
                        net_ensure_hist_slot(f);
                        NetFrameInput *fi = &g_net.hist[f & YYH_NET_HIST_MASK];
                        if (!fi->confirmed[sender]) {
                            uint16_t raw_m = net_get_u16(buf + 48 + i * 2);
                            uint16_t clean_m = net_sanitize_md_socd(raw_m);
                            if (clean_m != raw_m) {
                                g_net.remote_socd_sanitized++;
                                if (g_net.remote_socd_sanitized == 1) {
                                    fprintf(stderr, "[YYH-NET] Sanitized illegal SOCD input 0x%04x->0x%04x from seat %d at frame %d (outdated peer client?)\n",
                                            (unsigned)raw_m, (unsigned)clean_m, (int)sender, f);
                                }
                            }
                            fi->input[sender] = clean_m;
                            fi->confirmed[sender] = true;
                        }
                    }
                    /* Update contiguous received watermark for sender */
                    int32_t r = g_net.remote_recv_frame[sender];
                    while (r + 1 < g_net.current_frame + 64) {
                        NetFrameInput *fi = &g_net.hist[(r + 1) & YYH_NET_HIST_MASK];
                        if (fi->frame == r + 1 && fi->confirmed[sender]) r++;
                        else break;
                    }
                    g_net.remote_recv_frame[sender] = r;
                }
            }
        }
    }
}

/* Event-driven Winsock2 select() wait during inter-frame sleep or stall recovery:
 * wakes up within <0.3ms whenever ANY UDP packet arrives so PING->PONG replies instantly
 * (eliminating +17..33ms 60Hz frame-quantization RTT inflation) and incoming INPUT packets
 * are already unpacked before the next frame boundary! */
static bool net_wait_and_poll_udp(uint64_t wait_until_us, bool early_exit_on_pkt) {
    if (g_net.sock == INVALID_SOCKET) return false;
    bool got_any = false;
    for (;;) {
        uint64_t now = net_now_us();
        net_sim_flush(now);
        if (now >= wait_until_us) break;
        uint64_t rem_us = wait_until_us - now;
        /* Leave final ~1.2ms for tight QPC spin so frame pacing stays sub-0.1ms accurate */
        if (!early_exit_on_pkt && rem_us <= 1200ULL) break;

        uint64_t sel_us = early_exit_on_pkt ? rem_us : (rem_us - 1000ULL);
        if (sel_us > 4000ULL) sel_us = 4000ULL;
        /* If simulated-RTT queue has a packet due sooner, wake up on time to flush it! */
        if (g_net.cfg.sim_rtt_ms > 0 || g_net.cfg.sim_jitter_ms > 0) {
            for (int i = 0; i < YYH_NET_MAX_SIM_Q; ++i) {
                if (g_net.sim_q[i].used && g_net.sim_q[i].send_at_us > now) {
                    uint64_t d_us = g_net.sim_q[i].send_at_us - now;
                    if (d_us < sel_us) sel_us = d_us;
                }
            }
        }
        if (sel_us < 200ULL) sel_us = 200ULL;

        fd_set rfds;
        FD_ZERO(&rfds);
        FD_SET(g_net.sock, &rfds);
        struct timeval tv;
        tv.tv_sec = (long)(sel_us / 1000000ULL);
        tv.tv_usec = (long)(sel_us % 1000000ULL);
        int rv = select(0, &rfds, NULL, NULL, &tv);
        uint64_t after = net_now_us();
        net_sim_flush(after);
        if (rv > 0) {
            net_poll_udp(after);
            got_any = true;
            if (early_exit_on_pkt) break;
        }
    }
    return got_any;
}

/* Deterministic automated sparring scripts for headless local testing */
static uint16_t net_auto_script_input(int32_t frame, int seat) {
    const char *sc = g_net.cfg.auto_script;
    if (strcmp(sc, "idle") == 0) return 0u;
    if (strcmp(sc, "pause_resume") == 0) {
        /* Headless test script: pause at frame 360, stay paused for 600 frames (10s), unpause at frame 960 */
        if (seat == 0 && ((frame >= 360 && frame < 364) || (frame >= 960 && frame < 964)))
            return (1u << ACT_START);
        return 0u;
    }
    if (strcmp(sc, "walk_in") == 0) {
        /* Slowly walks toward opponent so test target stays in melee range */
        return (seat == 0) ? (1u << ACT_RIGHT) : (1u << ACT_LEFT);
    }
    if (strcmp(sc, "rush_ko") == 0) {
        /* Walks toward opponent and lands repeated standing heavy/light combos for fast deterministic KO */
        uint16_t fwd = (seat == 0) ? (1u << ACT_RIGHT) : (1u << ACT_LEFT);
        int ph = frame % 24;
        if (ph < 10) return fwd;
        if (ph < 14) return (1u << ACT_B);
        if (ph < 17) return 0u;
        if (ph < 21) return (1u << ACT_A);
        return 0u;
    }
    if (strcmp(sc, "bot_4f") == 0) {
        /* Intentionally robotic 4-frame cadence to verify our AI-fingerprint anti-cheat detector! */
        int step = frame / 4;
        uint16_t m = 0u;
        int phase = step % 6;
        if (phase == 0) m = (seat == 0) ? (1u << ACT_RIGHT) : (1u << ACT_LEFT);
        else if (phase == 1) m = (uint16_t)(((seat == 0) ? (1u << ACT_RIGHT) : (1u << ACT_LEFT)) | (1u << ACT_Z));
        else if (phase == 2) m = (1u << ACT_A);
        else if (phase == 3) m = (1u << ACT_B);
        else if (phase == 4) m = (uint16_t)((1u << ACT_DOWN) | (1u << ACT_A));
        else m = (1u << ACT_C);
        return m;
    }
    if (strcmp(sc, "fighter_a") == 0) {
        /* Aggressive varied-cadence human-like fighter moving forward & attacking */
        int ph = frame % 73;
        if (ph < 18) return (1u << ACT_RIGHT);
        if (ph < 23) return (uint16_t)((1u << ACT_RIGHT) | (1u << ACT_Z));
        if (ph < 29) return (1u << ACT_A);
        if (ph < 35) return 0u;
        if (ph < 42) return (1u << ACT_B);
        if (ph < 51) return (uint16_t)((1u << ACT_DOWN) | (1u << ACT_B));
        if (ph < 60) return (1u << ACT_C);
        if (ph < 66) return (uint16_t)((1u << ACT_UP) | (1u << ACT_RIGHT));
        return (1u << ACT_A);
    }
    if (strcmp(sc, "fighter_b") == 0) {
        /* Counter-poking fighter moving left, guarding, and attacking */
        int ph = frame % 67;
        if (ph < 16) return (1u << ACT_LEFT);
        if (ph < 25) return (1u << ACT_C);
        if (ph < 32) return (1u << ACT_A);
        if (ph < 40) return (uint16_t)((1u << ACT_LEFT) | (1u << ACT_B));
        if (ph < 48) return 0u;
        if (ph < 55) return (1u << ACT_Y); /* lane switch! */
        if (ph < 61) return (1u << ACT_A);
        return (1u << ACT_LEFT);
    }
    return 0u;
}

static bool net_write_result_json(void) {
    if (!g_net.cfg.result_out_utf8[0]) return true;
    wchar_t wout[MAX_PATH];
    if (MultiByteToWideChar(CP_UTF8, 0, g_net.cfg.result_out_utf8, -1, wout, MAX_PATH) <= 0)
        MultiByteToWideChar(CP_ACP, 0, g_net.cfg.result_out_utf8, -1, wout, MAX_PATH);
    FILE *f = _wfopen(wout, L"wb");
    if (!f) {
        fprintf(stderr, "[YYH-NET] Could not write result JSON: %s\n", g_net.cfg.result_out_utf8);
        return false;
    }

    uint64_t final_hash = g_net.frame0_hash;
    if (g_net.confirmed_frame >= 0) {
        NetFrameInput *fi = &g_net.hist[g_net.confirmed_frame & YYH_NET_HIST_MASK];
        if (fi->frame == g_net.confirmed_frame && fi->simulated)
            final_hash = fi->post_snap.wram_hash;
    }
    double avg_rtt = (g_net.rtt_samples > 0) ? (g_net.rtt_sum_ms / (double)g_net.rtt_samples) : g_net.rtt_ms;
    double avg_sim = (g_net.sim_ms_cnt > 0) ? (g_net.sim_ms_sum / (double)g_net.sim_ms_cnt) : 0.0;

    fprintf(f, "{\n");
    fprintf(f, "  \"match_id\": \"%s\",\n", g_net.cfg.match_id);
    fprintf(f, "  \"mode\": \"%s\",\n", g_net.cfg.mode);
    fprintf(f, "  \"transport\": \"%s\",\n",
            (g_net.cfg.transport == NET_TRANSPORT_LOCAL_AI) ? "local_ai" :
            ((g_net.cfg.transport == NET_TRANSPORT_RELAY) ? "relay" : "p2p"));
    fprintf(f, "  \"effective_transport\": \"%s\",\n",
            (g_net.cfg.transport == NET_TRANSPORT_LOCAL_AI) ? "local_ai" :
            ((g_net.cfg.transport == NET_TRANSPORT_P2P) ? "p2p" :
             (net_any_peer_p2p_direct() ? "p2p_direct" : "relay")));
    fprintf(f, "  \"p2p_upgraded\": %s,\n", (g_net.p2p_upgrades > 0) ? "true" : "false");
    fprintf(f, "  \"p2p_direct_pkts_recv\": %d,\n", g_net.p2p_direct_pkts_recv);
    fprintf(f, "  \"relay_pkts_recv\": %d,\n", g_net.relay_pkts_recv);
    fprintf(f, "  \"ranked\": %s,\n", g_net.cfg.ranked ? "true" : "false");
    fprintf(f, "  \"local_seat\": %d,\n", g_net.cfg.local_seat);
    fprintf(f, "  \"player_count\": %d,\n", g_net.cfg.player_count);
    fprintf(f, "  \"status\": \"%s\",\n", g_net.end_status[0] ? g_net.end_status : "completed");
    fprintf(f, "  \"winner_team\": %d,\n", g_net.winner_team);
    fprintf(f, "  \"rounds_to_win\": %d,\n", g_net.cfg.rounds_to_win);
    fprintf(f, "  \"rounds_won\": {\"1\": %d, \"2\": %d, \"3\": %d, \"4\": %d},\n",
            g_net.rounds_won[1], g_net.rounds_won[2], g_net.rounds_won[3], g_net.rounds_won[4]);
    fprintf(f, "  \"confirmed_frames\": %d,\n", g_net.confirmed_frame + 1);
    fprintf(f, "  \"current_frame\": %d,\n", g_net.current_frame);
    fprintf(f, "  \"frame0_hash\": \"%016llx\",\n", (unsigned long long)g_net.frame0_hash);
    fprintf(f, "  \"final_wram_hash\": \"%016llx\",\n", (unsigned long long)final_hash);
    fprintf(f, "  \"desync_detected\": %s,\n", g_net.desync_detected ? "true" : "false");
    fprintf(f, "  \"desync_frame\": %d,\n", g_net.desync_frame);
    fprintf(f, "  \"desync_local_hash\": \"%016llx\",\n", (unsigned long long)g_net.desync_local_hash);
    fprintf(f, "  \"desync_remote_hash\": \"%016llx\",\n", (unsigned long long)g_net.desync_remote_hash);
    fprintf(f, "  \"rollback_count\": %d,\n", g_net.rollback_count);
    fprintf(f, "  \"max_rollback_depth\": %d,\n", g_net.max_rollback_depth);
    fprintf(f, "  \"total_resim_frames\": %d,\n", g_net.total_resim_frames);
    fprintf(f, "  \"stall_frames\": %d,\n", g_net.stall_frames);
    fprintf(f, "  \"packets_sent\": %d,\n", g_net.packets_sent);
    fprintf(f, "  \"packets_recv\": %d,\n", g_net.packets_recv);
    fprintf(f, "  \"packets_dropped_sim\": %d,\n", g_net.packets_dropped_sim);
    fprintf(f, "  \"avg_rtt_ms\": %.2f,\n", avg_rtt);
    fprintf(f, "  \"avg_sim_ms\": %.3f,\n", avg_sim);
    fprintf(f, "  \"ai_reconnect_count\": %d,\n", g_net.ai_reconnect_count);

    /* Final fighter HP snapshot from last confirmed frame */
    NetBattleSnap *last_b = NULL;
    if (g_net.confirmed_frame >= 0) {
        NetFrameInput *fi = &g_net.hist[g_net.confirmed_frame & YYH_NET_HIST_MASK];
        if (fi->frame == g_net.confirmed_frame && fi->simulated) last_b = &fi->post_snap;
    }
    if (last_b) {
        fprintf(f, "  \"final_hp\": [%d, %d, %d, %d],\n",
                (int)last_b->hp[0], (int)last_b->hp[1], (int)last_b->hp[2], (int)last_b->hp[3]);
    } else {
        fprintf(f, "  \"final_hp\": [0, 0, 0, 0],\n");
    }

    /* Exact frame indices where each Round (R1, R2, R3...) begins in input_log_hex */
    fprintf(f, "  \"round_start_frames\": [");
    for (int i = 0; i < g_net.round_start_cnt; ++i) {
        fprintf(f, "%s%d", (i > 0) ? "," : "", g_net.round_start_frames[i]);
    }
    fprintf(f, "],\n");

    /* Exact confirmed winner team & end-of-round HP per completed round */
    fprintf(f, "  \"round_winners\": [");
    for (int i = 0; i < g_net.round_winner_cnt; ++i) {
        fprintf(f, "%s%d", (i > 0) ? "," : "", g_net.round_winners[i]);
    }
    fprintf(f, "],\n");
    fprintf(f, "  \"round_end_hp\": [");
    for (int i = 0; i < g_net.round_winner_cnt; ++i) {
        fprintf(f, "%s[%d,%d,%d,%d]", (i > 0) ? "," : "",
                (int)g_net.round_end_hp[i][0], (int)g_net.round_end_hp[i][1],
                (int)g_net.round_end_hp[i][2], (int)g_net.round_end_hp[i][3]);
    }
    fprintf(f, "],\n");
    fprintf(f, "  \"remote_socd_sanitized\": %d,\n", g_net.remote_socd_sanitized);

    /* Confirmed WRAM Checkpoints */
    fprintf(f, "  \"checkpoints\": [");
    for (int i = 0; i < g_net.local_cp_cnt; ++i) {
        fprintf(f, "%s[%d,\"%016llx\"]", (i > 0) ? "," : "",
                g_net.local_cp[i].frame, (unsigned long long)g_net.local_cp[i].hash);
    }
    fprintf(f, "],\n");

    /* Compact hex input log for server-side replay archival & AI-bot fingerprint auditing (4 x u16 LE per frame) */
    fprintf(f, "  \"input_frames\": %d,\n", g_net.input_log_len);
    fprintf(f, "  \"input_log_hex\": \"");
    for (int32_t i = 0; i < g_net.input_log_len; ++i) {
        const uint16_t *fr = g_net.input_log + (size_t)i * 4u;
        int ports = (g_net.cfg.player_count == 2) ? 2 : 4;
        for (int p = 0; p < ports; ++p) {
            uint16_t m = fr[p];
            fprintf(f, "%02x%02x", (unsigned)(m & 0xFFu), (unsigned)((m >> 8) & 0xFFu));
        }
    }
    fprintf(f, "\"\n}\n");
    fclose(f);
    return true;
}

#endif /* YYH_NETPLAY_H */
