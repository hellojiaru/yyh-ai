/* Copyright (c) 2026 hellojiaru (暴走的回车 | Runaway Enter Key)
 * Licensed under the YYH-AI Non-Commercial Source-Available License v1.0
 * See LICENSE in the repository root — Free for personal non-commercial use; commercial use,
 * third-party platform/lobby integration, and rebranded redistribution are prohibited. */
/*
 * Live AI TCP Bridge, Native GPGX Match-Builder Bootstrapper & Multi-Player Input Mapper
 * Supports 1v1 / 2v2 / 1v3 / 4P FFA, up to 4 independent Human/AI/ROM-CPU seats,
 * 2 isolated keyboard layouts + up to 4 XInput/SDL2 gamepads with zero cross-talk.
 * 100% wire-compatible with scripts/play_vs_ai.py ("<byte-length> <json>" framing).
 */
#ifndef YYH_AI_BRIDGE_H
#define YYH_AI_BRIDGE_H

#include <winsock2.h>
#include <ws2tcpip.h>
#include <stdint.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <ctype.h>

/* 12-bit pad action order matching yyh/native.py & libretro joypad bits */
enum {
    ACT_B = 0, ACT_A = 1, ACT_MODE = 2, ACT_START = 3,
    ACT_UP = 4, ACT_DOWN = 5, ACT_LEFT = 6, ACT_RIGHT = 7,
    ACT_C = 8, ACT_Y = 9, ACT_X = 10, ACT_Z = 11,
    ACT_COUNT = 12
};

/* Per-slot controller brain */
enum {
    BRAIN_NONE    = 0,
    BRAIN_HUMAN   = 1,
    BRAIN_AI      = 2,
    BRAIN_ROM_CPU = 3
};

/* Per-slot physical input device (when BRAIN_HUMAN) */
enum {
    DEV_NONE     = 0,
    DEV_KB1      = 1,
    DEV_KB2      = 2,
    DEV_KB1_PAD0 = 3, /* Single-player plug-and-play convenience: KB1 OR Pad #1 */
    DEV_PAD0     = 4,
    DEV_PAD1     = 5,
    DEV_PAD2     = 6,
    DEV_PAD3     = 7
};

typedef struct {
    bool     enabled;
    int      port;
    char     rom_utf8[1024];
    char     state_dir_utf8[1024];
    char     mode[32];        /* "1v1", "ai_vs_ai", "2v2", "1v3", "ffa" */
    char     hud_label[128];
    char     ai_badge[32];
    char     last_hud[256];
    bool     ai_p1;
    bool     ai_p2;
    int      toggle_port;     /* 1..4 (1-indexed pad port toggled by F11) */
    bool     sound_on;
    bool     compat_manual;
    bool     debug_hitboxes;
    bool     record_replay;
    bool     chromeless;
    int      test_frames;
    char     test_shot_out[1024];
    int      zoom;
    int      s0, s1, s2, s3;  /* 0=random, 1..11=char index for M68K slots 0..3 */
    int      stage;           /* -1=random, 0..14 even */
    unsigned seed;

    /* Flexible 4-Seat Roster (M68K Fighter Slots 0..3: 0x8400, 0x8800, 0x8C00, 0x9000) */
    bool     flexible_roster;
    int      rec_ports;       /* 4 for flexible_roster (8 bytes/frame), 2 for legacy (4 bytes/frame) */
    int      rom_diff;        /* 0=Easy, 2=Normal, 4=Hard, 6=Super (written to 0xFF13) */
    int      slot_brain[4];   /* BRAIN_NONE / BRAIN_HUMAN / BRAIN_AI / BRAIN_ROM_CPU */
    int      slot_team[4];    /* 0=inactive, 1..4=team */
    int      slot_dev[4];     /* DEV_* physical input source when BRAIN_HUMAN */
    int      slot_pad_port[4];/* -1=none/CPU, 0..3=MD logical pad port assigned to this fighter slot */
    char     slot_badge[4][32]; /* Per-slot AI badge text (e.g. "V2.4", "V6.4", "V5.0") */
    bool     ai_port[4];      /* Dynamic runtime AI-active flag per MD logical pad port 0..3 */

    /* Replay player mode (100% compatible with launcher replays!) */
    bool     replay_mode;
    char     replay_file_utf8[1024];
    char     replay_start_state_utf8[1024];
    char     replay_verify_out_utf8[1024];

    /* Optional external Modular HD Mod Pack directories (semicolon-separated UTF-8 paths) */
    char     hd_packs_utf8[4096];

    /* Optional runtime in-memory Character Mod binary delta (.yyhpatch, 0 ROM bytes on disk!) */
    char     mod_patch_utf8[1024];
    /* Optional custom Stage Mod directory (.yyhstage extracted dir or live Stage Studio project!) */
    char     stage_mod_dir_utf8[1024];
    /* Optional UTF-8 HUD display names & Mod IDs for modded fighter slots [1..11] */
    char     mod_name_utf8[12][32];
    char     mod_id_utf8[12][64];

    /* Vanilla-menu seamless compatibility & live dynamic AI routing */
    char     lang[8];                 /* "zh" or "en" */
    bool     has_launcher_ai;         /* true if launcher loaded neural AI models for this session */
    bool     init_ai_port[4];         /* snapshot of launcher-configured ai_port[0..3] */
    char     duel_ai_badge[32];       /* badge for 2-fighter vanilla-menu AI (e.g. V2.7S / V3.0S) */
    char     crowd_ai_badge[32];      /* badge for 3P/4P vanilla-menu AI (e.g. V1.5) */
    bool     match_from_builder;      /* true = launcher direct_build; false = vanilla in-game menu */
    int      out_of_battle_frames;    /* consecutive non-battle frames to detect leaving Match 1 */
    bool     vanilla_ai_takeover;     /* [F11] toggle: Neural AI takes over CPU slots in vanilla menus */
    bool     vanilla_match_bound;     /* true once vanilla_native_ctrl captured for current battle */
    bool     vanilla_is_training;     /* true when scene 0xF580==0x0040 (never hijack dummy or auto-record!) */
    bool     vanilla_is_demo;         /* true when scene 0xF580==0x001A (attract mode demo — never hijack/lock Start!) */
    int      vanilla_num_fighters;    /* active fighter count in current vanilla match */
    uint8_t  vanilla_native_ctrl[4];  /* ROM's original SB[s]+0x76 (0..3=Human, 0xFF=CPU) */
    int      live_slot_pad_port[4];   /* active MD pad port 0..3, or -1 = ROM CPU */
    bool     live_ai_port[4];         /* active Neural AI flag per MD pad port 0..3 */
    int      live_port_target_slot[4];/* target M68K slot 0..3 (or -1) per MD pad port 0..3 */
    char     live_slot_badge[4][32];  /* live HUD AI badge per slot 0..3 */
    uint8_t *vanilla_start_state;     /* in-RAM start snapshot for F5 instant rematch of vanilla matches */
    size_t   vanilla_start_sz;
    bool     vanilla_start_valid;
    bool     vanilla_playable_snapped;
    bool     menu_entry_seen;         /* true once ENTRY/CharSel WRAM updated after leaving Match 1 */
    uint8_t  menu_leave_a7c;
    uint8_t  menu_leave_cnt;
    uint8_t  menu_leave_mode;
    uint32_t osd_toast_cps[128];
    int      osd_toast_frames;
    bool     osd_toast_gold;

    /* Keyboard profiles: [0] = KB1 (WASD/Custom), [1] = KB2 (Arrows+Numpad/Custom) */
    bool     has_custom_kb;
    bool     has_kb_profile[2];
    int      kb_scancode[2][ACT_COUNT];
    int      kb_vk[2][ACT_COUNT];

    /* Gamepad button token profiles: shared default + optional per-gamepad overrides [0..3] */
    bool     has_custom_pad;
    char     pad_tokens[ACT_COUNT][128];
    bool     has_pad_override[4];
    char     pad_override_tokens[4][ACT_COUNT][128];

    /* Optional live-reload controls sidecar file (hot-reloaded when user clicks Save & Apply mid-session!) */
    char     live_keys_path_utf8[1024];
    FILETIME live_keys_mtime;
    bool     has_live_keys_mtime;
    int      live_keys_poll_div;

    /* Winsock2 TCP connection */
    SOCKET   sock;
    bool     wsa_init;

    /* Match & Lockstep Runtime State */
    uint8_t *builder_state_buf;
    size_t   builder_state_sz;
    uint16_t q_pad[4][4];     /* [pad_port 0..3][subframe 0..3] */
    int      q_idx;           /* 0..3 active, >=4 need next AI step */
    bool     was_in_battle;
    int      in_battle_frames;
    int      round_patch_frames;
    int      intro_frames;
    int      init_x0;
    int      battle_frames;
    uint64_t frame_counter;
    bool     rec_active;
    bool     ko_tail_active;
    int      ko_tail_frames;
    uint16_t rec_buf[4096];   /* interleaved pad masks (2 or 4 uint16s per frame) */
    int      rec_len;
    char     last_valid_fighters_json[4096];
    bool     done_requested;
} AIBridge;

static AIBridge g_ai;

static int parse_brain_str(const char *v) {
    if (!v) return BRAIN_NONE;
    if (_stricmp(v, "human") == 0 || strcmp(v, "1") == 0) return BRAIN_HUMAN;
    if (_stricmp(v, "ai") == 0 || strcmp(v, "2") == 0) return BRAIN_AI;
    if (_stricmp(v, "rom_cpu") == 0 || _stricmp(v, "cpu") == 0 || strcmp(v, "3") == 0) return BRAIN_ROM_CPU;
    return BRAIN_NONE;
}

static int parse_dev_str(const char *v) {
    if (!v) return DEV_NONE;
    if (_stricmp(v, "kb1") == 0) return DEV_KB1;
    if (_stricmp(v, "kb2") == 0) return DEV_KB2;
    if (_stricmp(v, "kb1_pad0") == 0 || _stricmp(v, "auto_solo") == 0) return DEV_KB1_PAD0;
    if (_stricmp(v, "pad0") == 0) return DEV_PAD0;
    if (_stricmp(v, "pad1") == 0) return DEV_PAD1;
    if (_stricmp(v, "pad2") == 0) return DEV_PAD2;
    if (_stricmp(v, "pad3") == 0) return DEV_PAD3;
    return DEV_NONE;
}

/* Map BizHawk key name (e.g. "W", "Comma", "Period", "Slash", "Semicolon", "Apostrophe", "Enter") -> SDL scancode */
static int bizhawk_key_to_scancode(const char *name) {
    if (!name || !name[0]) return 0;
    if (strlen(name) == 1) {
        char c = (char)toupper((unsigned char)name[0]);
        if (c >= 'A' && c <= 'Z') return 4 + (c - 'A');
        if (c >= '1' && c <= '9') return 30 + (c - '1');
        if (c == '0') return 39;
    }
    if (name[0] == 'D' && name[1] >= '0' && name[1] <= '9' && name[2] == '\0') {
        return (name[1] == '0') ? 39 : (30 + (name[1] - '1'));
    }
    if (_strnicmp(name, "Number", 6) == 0 && name[6] >= '0' && name[6] <= '9' && name[7] == '\0') {
        return (name[6] == '0') ? 39 : (30 + (name[6] - '1'));
    }
    struct { const char *k; int sc; } tbl[] = {
        {"Up", 82}, {"Down", 81}, {"Left", 80}, {"Right", 79},
        {"Enter", 40}, {"Return", 40}, {"Space", 44}, {"Tab", 43}, {"Back", 42}, {"Backspace", 42},
        {"Comma", 54}, {"Period", 55}, {"Slash", 56}, {"Semicolon", 51}, {"Apostrophe", 52},
        {"Minus", 45}, {"Equals", 46}, {"OpenBracket", 47}, {"LeftBracket", 47},
        {"CloseBracket", 48}, {"RightBracket", 48}, {"Backslash", 49}, {"Grave", 53}, {"CapsLock", 57},
        {"LeftShift", 225}, {"LShift", 225}, {"RightShift", 229}, {"RShift", 229},
        {"LeftControl", 224}, {"LControl", 224}, {"LCtrl", 224},
        {"RightControl", 228}, {"RControl", 228}, {"RCtrl", 228},
        {"LeftAlt", 226}, {"LAlt", 226}, {"RightAlt", 230}, {"RAlt", 230},
        {"NumPad0", 98}, {"NumPad1", 89}, {"NumPad2", 90}, {"NumPad3", 91}, {"NumPad4", 92},
        {"NumPad5", 93}, {"NumPad6", 94}, {"NumPad7", 95}, {"NumPad8", 96}, {"NumPad9", 97},
        {"Keypad0", 98}, {"Keypad1", 89}, {"Keypad2", 90}, {"Keypad3", 91}, {"Keypad4", 92},
        {"Keypad5", 93}, {"Keypad6", 94}, {"Keypad7", 95}, {"Keypad8", 96}, {"Keypad9", 97},
        {"KeypadEnter", 88}, {"NumPadEnter", 88},
        {"KeypadDivide", 84}, {"KeypadMultiply", 85}, {"KeypadSubtract", 86}, {"KeypadAdd", 87}, {"KeypadDecimal", 99},
        {"Insert", 73}, {"Home", 74}, {"PageUp", 75}, {"Delete", 76}, {"End", 77}, {"PageDown", 78},
        {NULL, 0}
    };
    for (int i = 0; tbl[i].k; ++i) {
        if (_stricmp(name, tbl[i].k) == 0) return tbl[i].sc;
    }
    return 0;
}

/* Map BizHawk key name -> Win32 Virtual-Key code (for IME-proof hardware GetAsyncKeyState polling!) */
static int bizhawk_key_to_vk(const char *name) {
    if (!name || !name[0]) return 0;
    if (strlen(name) == 1) {
        char c = (char)toupper((unsigned char)name[0]);
        if (c >= 'A' && c <= 'Z') return (int)c;
        if (c >= '0' && c <= '9') return (int)c;
    }
    if (name[0] == 'D' && name[1] >= '0' && name[1] <= '9' && name[2] == '\0') {
        return (int)name[1];
    }
    if (_strnicmp(name, "Number", 6) == 0 && name[6] >= '0' && name[6] <= '9' && name[7] == '\0') {
        return (int)name[6];
    }
    struct { const char *k; int vk; } tbl[] = {
        {"Up", VK_UP}, {"Down", VK_DOWN}, {"Left", VK_LEFT}, {"Right", VK_RIGHT},
        {"Enter", VK_RETURN}, {"Return", VK_RETURN}, {"Space", VK_SPACE},
        {"Tab", VK_TAB}, {"Back", VK_BACK}, {"Backspace", VK_BACK},
        {"Comma", VK_OEM_COMMA}, {"Period", VK_OEM_PERIOD}, {"Slash", VK_OEM_2},
        {"Semicolon", VK_OEM_1}, {"Apostrophe", VK_OEM_7},
        {"Minus", VK_OEM_MINUS}, {"Equals", VK_OEM_PLUS},
        {"OpenBracket", VK_OEM_4}, {"LeftBracket", VK_OEM_4},
        {"CloseBracket", VK_OEM_6}, {"RightBracket", VK_OEM_6},
        {"Backslash", VK_OEM_5}, {"Grave", VK_OEM_3}, {"CapsLock", VK_CAPITAL},
        {"LeftShift", VK_LSHIFT}, {"LShift", VK_LSHIFT}, {"RightShift", VK_RSHIFT}, {"RShift", VK_RSHIFT},
        {"LeftControl", VK_LCONTROL}, {"LControl", VK_LCONTROL}, {"LCtrl", VK_LCONTROL},
        {"RightControl", VK_RCONTROL}, {"RControl", VK_RCONTROL}, {"RCtrl", VK_RCONTROL},
        {"LeftAlt", VK_LMENU}, {"LAlt", VK_LMENU}, {"RightAlt", VK_RMENU}, {"RAlt", VK_RMENU},
        {"NumPad0", VK_NUMPAD0}, {"NumPad1", VK_NUMPAD1}, {"NumPad2", VK_NUMPAD2}, {"NumPad3", VK_NUMPAD3}, {"NumPad4", VK_NUMPAD4},
        {"NumPad5", VK_NUMPAD5}, {"NumPad6", VK_NUMPAD6}, {"NumPad7", VK_NUMPAD7}, {"NumPad8", VK_NUMPAD8}, {"NumPad9", VK_NUMPAD9},
        {"Keypad0", VK_NUMPAD0}, {"Keypad1", VK_NUMPAD1}, {"Keypad2", VK_NUMPAD2}, {"Keypad3", VK_NUMPAD3}, {"Keypad4", VK_NUMPAD4},
        {"Keypad5", VK_NUMPAD5}, {"Keypad6", VK_NUMPAD6}, {"Keypad7", VK_NUMPAD7}, {"Keypad8", VK_NUMPAD8}, {"Keypad9", VK_NUMPAD9},
        {"KeypadEnter", 0}, {"NumPadEnter", 0}, /* Distinguishable via SDL scancode 88 so it won't collide with main Enter! */
        {"KeypadDivide", VK_DIVIDE}, {"KeypadMultiply", VK_MULTIPLY}, {"KeypadSubtract", VK_SUBTRACT},
        {"KeypadAdd", VK_ADD}, {"KeypadDecimal", VK_DECIMAL},
        {"Insert", VK_INSERT}, {"Home", VK_HOME}, {"PageUp", VK_PRIOR},
        {"Delete", VK_DELETE}, {"End", VK_END}, {"PageDown", VK_NEXT},
        {NULL, 0}
    };
    for (int i = 0; tbl[i].k; ++i) {
        if (_stricmp(name, tbl[i].k) == 0) return tbl[i].vk;
    }
    return 0;
}

static int parse_act_name(const char *s) {
    static const struct { const char *n; int a; } amap[] = {
        {"Up", ACT_UP}, {"Down", ACT_DOWN}, {"Left", ACT_LEFT}, {"Right", ACT_RIGHT},
        {"A", ACT_A}, {"B", ACT_B}, {"C", ACT_C}, {"X", ACT_X}, {"Y", ACT_Y}, {"Z", ACT_Z},
        {"Start", ACT_START}, {"Mode", ACT_MODE}, {NULL, -1}
    };
    for (int i = 0; amap[i].n; ++i) {
        if (_stricmp(s, amap[i].n) == 0) return amap[i].a;
    }
    return -1;
}

/* Check if any pipe- or comma-separated BizHawk pad token in spec (e.g. "X1 X|J1 B1", "X2 A", or "A") is active on SDL controller */
static bool eval_pad_tokens(SDL2API *sdl, SDL_GameController *gc, const char *spec) {
    if (!gc || !spec || !spec[0]) return false;
    char buf[128];
    strncpy(buf, spec, sizeof(buf) - 1);
    buf[sizeof(buf) - 1] = '\0';
    char *tok = strtok(buf, "|,");
    while (tok) {
        while (*tok == ' ' || *tok == '\t') tok++;
        size_t tlen = strlen(tok);
        while (tlen > 0 && (tok[tlen - 1] == ' ' || tok[tlen - 1] == '\t')) tok[--tlen] = '\0';
        const char *b = tok;
        /* Strip optional "X1 ".."X4 " or "J1 ".."J4 " device prefix so one layout works on ANY gamepad! */
        if ((b[0] == 'X' || b[0] == 'x' || b[0] == 'J' || b[0] == 'j') && b[1] >= '1' && b[1] <= '4' && b[2] == ' ') {
            b += 3;
            while (*b == ' ') b++;
        }
        if (_stricmp(b, "DpadUp") == 0    || _stricmp(b, "POV1U") == 0) { if (sdl->GameControllerGetButton(gc, 11)) return true; }
        else if (_stricmp(b, "DpadDown") == 0  || _stricmp(b, "POV1D") == 0) { if (sdl->GameControllerGetButton(gc, 12)) return true; }
        else if (_stricmp(b, "DpadLeft") == 0  || _stricmp(b, "POV1L") == 0) { if (sdl->GameControllerGetButton(gc, 13)) return true; }
        else if (_stricmp(b, "DpadRight") == 0 || _stricmp(b, "POV1R") == 0) { if (sdl->GameControllerGetButton(gc, 14)) return true; }
        else if (_stricmp(b, "LStickUp") == 0)    { if (sdl->GameControllerGetAxis(gc, 1) < -10000) return true; }
        else if (_stricmp(b, "LStickDown") == 0)  { if (sdl->GameControllerGetAxis(gc, 1) >  10000) return true; }
        else if (_stricmp(b, "LStickLeft") == 0)  { if (sdl->GameControllerGetAxis(gc, 0) < -10000) return true; }
        else if (_stricmp(b, "LStickRight") == 0) { if (sdl->GameControllerGetAxis(gc, 0) >  10000) return true; }
        else if (_stricmp(b, "RStickUp") == 0)    { if (sdl->GameControllerGetAxis(gc, 3) < -10000) return true; }
        else if (_stricmp(b, "RStickDown") == 0)  { if (sdl->GameControllerGetAxis(gc, 3) >  10000) return true; }
        else if (_stricmp(b, "RStickLeft") == 0)  { if (sdl->GameControllerGetAxis(gc, 2) < -10000) return true; }
        else if (_stricmp(b, "RStickRight") == 0) { if (sdl->GameControllerGetAxis(gc, 2) >  10000) return true; }
        else if (_stricmp(b, "A") == 0 || _stricmp(b, "B2") == 0) { if (sdl->GameControllerGetButton(gc, 0)) return true; }
        else if (_stricmp(b, "B") == 0 || _stricmp(b, "B3") == 0) { if (sdl->GameControllerGetButton(gc, 1)) return true; }
        else if (_stricmp(b, "X") == 0 || _stricmp(b, "B1") == 0) { if (sdl->GameControllerGetButton(gc, 2)) return true; }
        else if (_stricmp(b, "Y") == 0 || _stricmp(b, "B4") == 0) { if (sdl->GameControllerGetButton(gc, 3)) return true; }
        else if (_stricmp(b, "Back") == 0 || _stricmp(b, "B9") == 0) { if (sdl->GameControllerGetButton(gc, 4)) return true; }
        else if (_stricmp(b, "Start") == 0 || _stricmp(b, "B10") == 0) { if (sdl->GameControllerGetButton(gc, 6)) return true; }
        else if (_stricmp(b, "LeftThumb") == 0 || _stricmp(b, "B11") == 0) { if (sdl->GameControllerGetButton(gc, 7)) return true; }
        else if (_stricmp(b, "RightThumb") == 0 || _stricmp(b, "B12") == 0) { if (sdl->GameControllerGetButton(gc, 8)) return true; }
        else if (_stricmp(b, "LeftShoulder") == 0 || _stricmp(b, "B5") == 0) { if (sdl->GameControllerGetButton(gc, 9)) return true; }
        else if (_stricmp(b, "RightShoulder") == 0 || _stricmp(b, "B6") == 0) { if (sdl->GameControllerGetButton(gc, 10)) return true; }
        else if (_stricmp(b, "LeftTrigger") == 0 || _stricmp(b, "B7") == 0) { if (sdl->GameControllerGetAxis(gc, 4) > 8000) return true; }
        else if (_stricmp(b, "RightTrigger") == 0 || _stricmp(b, "B8") == 0) { if (sdl->GameControllerGetAxis(gc, 5) > 8000) return true; }
        tok = strtok(NULL, "|,");
    }
    return false;
}

/* Open file whose path may be UTF-8 or Windows ACP (safe for Chinese Windows usernames in %TEMP%!) */
static FILE *fopen_utf8_or_acp(const char *path, const wchar_t *mode) {
    if (!path || !path[0]) return NULL;
    wchar_t wpath[MAX_PATH * 2];
    if (MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, path, -1, wpath, MAX_PATH * 2) > 0) {
        FILE *f = _wfopen(wpath, mode);
        if (f) return f;
    }
    if (MultiByteToWideChar(CP_ACP, 0, path, -1, wpath, MAX_PATH * 2) > 0) {
        return _wfopen(wpath, mode);
    }
    return NULL;
}

static bool get_file_mtime_utf8_or_acp(const char *path, FILETIME *out_ft) {
    if (!path || !path[0] || !out_ft) return false;
    wchar_t wpath[MAX_PATH * 2];
    WIN32_FILE_ATTRIBUTE_DATA fad;
    if (MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, path, -1, wpath, MAX_PATH * 2) > 0) {
        if (GetFileAttributesExW(wpath, GetFileExInfoStandard, &fad)) {
            *out_ft = fad.ftLastWriteTime;
            return true;
        }
    }
    if (MultiByteToWideChar(CP_ACP, 0, path, -1, wpath, MAX_PATH * 2) > 0) {
        if (GetFileAttributesExW(wpath, GetFileExInfoStandard, &fad)) {
            *out_ft = fad.ftLastWriteTime;
            return true;
        }
    }
    return false;
}

typedef struct {
    bool has_kb_profile[2];
    int  kb_scancode[2][ACT_COUNT];
    int  kb_vk[2][ACT_COUNT];
    bool has_custom_pad;
    char pad_tokens[ACT_COUNT][128];
    bool has_pad_override[4];
    char pad_override_tokens[4][ACT_COUNT][128];
    bool has_slot_dev[4];
    int  slot_dev[4];
} LiveControlSnapshot;

static bool parse_control_kv(const char *k, const char *v, LiveControlSnapshot *dst) {
    if (strncmp(k, "kb1_", 4) == 0) {
        int a = parse_act_name(k + 4);
        if (a >= 0) {
            dst->kb_scancode[0][a] = bizhawk_key_to_scancode(v);
            dst->kb_vk[0][a]       = bizhawk_key_to_vk(v);
            dst->has_kb_profile[0] = true;
            return true;
        }
    } else if (strncmp(k, "kb2_", 4) == 0) {
        int a = parse_act_name(k + 4);
        if (a >= 0) {
            dst->kb_scancode[1][a] = bizhawk_key_to_scancode(v);
            dst->kb_vk[1][a]       = bizhawk_key_to_vk(v);
            dst->has_kb_profile[1] = true;
            return true;
        }
    } else if (strncmp(k, "kb_", 3) == 0) {
        int a = parse_act_name(k + 3);
        if (a >= 0) {
            dst->kb_scancode[0][a] = bizhawk_key_to_scancode(v);
            dst->kb_vk[0][a]       = bizhawk_key_to_vk(v);
            dst->has_kb_profile[0] = true;
            return true;
        }
    } else if (strncmp(k, "pad", 3) == 0 && k[3] >= '0' && k[3] <= '3' && k[4] == '_') {
        int pi = k[3] - '0';
        int a = parse_act_name(k + 5);
        if (a >= 0) {
            strncpy(dst->pad_override_tokens[pi][a], v, sizeof(dst->pad_override_tokens[0][0]) - 1);
            dst->pad_override_tokens[pi][a][sizeof(dst->pad_override_tokens[0][0]) - 1] = '\0';
            dst->has_pad_override[pi] = true;
            return true;
        }
    } else if (strncmp(k, "pad_", 4) == 0) {
        int a = parse_act_name(k + 4);
        if (a >= 0) {
            strncpy(dst->pad_tokens[a], v, sizeof(dst->pad_tokens[0]) - 1);
            dst->pad_tokens[a][sizeof(dst->pad_tokens[0]) - 1] = '\0';
            dst->has_custom_pad = true;
            return true;
        }
    } else if (strncmp(k, "slot_dev_", 9) == 0 && k[9] >= '0' && k[9] <= '3' && k[10] == '\0') {
        int s = k[9] - '0';
        dst->slot_dev[s] = parse_dev_str(v);
        dst->has_slot_dev[s] = true;
        return true;
    }
    return false;
}

static bool ai_check_live_controls_reload(bool force) {
    if (!g_ai.live_keys_path_utf8[0]) return false;
    if (!force) {
        if ((++g_ai.live_keys_poll_div) < 30) return false;
        g_ai.live_keys_poll_div = 0;
    }
    FILETIME ft;
    if (!get_file_mtime_utf8_or_acp(g_ai.live_keys_path_utf8, &ft)) return false;
    if (!force && g_ai.has_live_keys_mtime &&
        ft.dwLowDateTime == g_ai.live_keys_mtime.dwLowDateTime &&
        ft.dwHighDateTime == g_ai.live_keys_mtime.dwHighDateTime) {
        return false;
    }
    FILE *f = fopen_utf8_or_acp(g_ai.live_keys_path_utf8, L"rb");
    if (!f) return false;

    LiveControlSnapshot snap;
    memset(&snap, 0, sizeof(snap));
    char line[1536];
    int parsed = 0;
    while (fgets(line, sizeof(line), f)) {
        size_t len = strlen(line);
        while (len > 0 && (line[len - 1] == '\r' || line[len - 1] == '\n')) line[--len] = '\0';
        char *eq = strchr(line, '=');
        if (!eq) continue;
        *eq = '\0';
        if (parse_control_kv(line, eq + 1, &snap)) parsed++;
    }
    fclose(f);
    if (parsed == 0) return false;

    if (snap.has_kb_profile[0]) {
        g_ai.has_kb_profile[0] = true;
        g_ai.has_custom_kb = true;
        memcpy(g_ai.kb_scancode[0], snap.kb_scancode[0], sizeof(snap.kb_scancode[0]));
        memcpy(g_ai.kb_vk[0], snap.kb_vk[0], sizeof(snap.kb_vk[0]));
    }
    if (snap.has_kb_profile[1]) {
        g_ai.has_kb_profile[1] = true;
        memcpy(g_ai.kb_scancode[1], snap.kb_scancode[1], sizeof(snap.kb_scancode[1]));
        memcpy(g_ai.kb_vk[1], snap.kb_vk[1], sizeof(snap.kb_vk[1]));
    }
    if (snap.has_custom_pad) {
        g_ai.has_custom_pad = true;
        memcpy(g_ai.pad_tokens, snap.pad_tokens, sizeof(snap.pad_tokens));
    }
    for (int pi = 0; pi < 4; ++pi) {
        g_ai.has_pad_override[pi] = snap.has_pad_override[pi];
        if (snap.has_pad_override[pi])
            memcpy(g_ai.pad_override_tokens[pi], snap.pad_override_tokens[pi], sizeof(snap.pad_override_tokens[pi]));
        else
            memset(g_ai.pad_override_tokens[pi], 0, sizeof(g_ai.pad_override_tokens[pi]));
    }
    for (int s = 0; s < 4; ++s) {
        if (snap.has_slot_dev[s] && g_ai.slot_brain[s] == BRAIN_HUMAN)
            g_ai.slot_dev[s] = snap.slot_dev[s];
    }
    g_ai.live_keys_mtime = ft;
    g_ai.has_live_keys_mtime = true;
    printf("[YYH-HD] Hot-reloaded live controller/keybind config (%d entries).\n", parsed);
    return true;
}

static bool ai_any_port_ai(void) {
    return g_ai.live_ai_port[0] || g_ai.live_ai_port[1] || g_ai.live_ai_port[2] || g_ai.live_ai_port[3];
}

static void ai_sync_legacy_flags(void) {
    g_ai.ai_p1 = g_ai.ai_port[0];
    g_ai.ai_p2 = g_ai.ai_port[1];
}

static void ai_sync_live_from_builder(void) {
    for (int p = 0; p < 4; ++p) {
        g_ai.live_ai_port[p] = g_ai.ai_port[p];
        g_ai.live_port_target_slot[p] = -1;
    }
    for (int s = 0; s < 4; ++s) {
        int pp = g_ai.slot_pad_port[s];
        /* If an AI-only seat (DEV_NONE) is toggled OFF via [F11], hand it to 1994 ROM CPU (-1 -> 0xFF)
         * instead of leaving it orphaned on a pad port with zero inputs! */
        if (g_ai.flexible_roster && g_ai.slot_brain[s] == BRAIN_AI && g_ai.slot_dev[s] == DEV_NONE &&
            pp >= 0 && pp < 4 && !g_ai.ai_port[pp]) {
            g_ai.live_slot_pad_port[s] = -1;
            g_ai.live_slot_badge[s][0] = '\0';
        } else {
            g_ai.live_slot_pad_port[s] = pp;
            if (pp >= 0 && pp < 4) {
                g_ai.live_port_target_slot[pp] = s;
            }
            strncpy(g_ai.live_slot_badge[s], g_ai.slot_badge[s], sizeof(g_ai.live_slot_badge[0]) - 1);
            g_ai.live_slot_badge[s][sizeof(g_ai.live_slot_badge[0]) - 1] = '\0';
        }
    }
}

static bool ai_load_cfg_file(const char *path) {
    memset(&g_ai, 0, sizeof(g_ai));
    g_ai.sock = INVALID_SOCKET;
    g_ai.sound_on = true;
    g_ai.zoom = 4;
    g_ai.stage = -1;
    g_ai.toggle_port = 2;
    g_ai.rom_diff = 6; /* Default: SUPER (highest official difficulty) */
    g_ai.q_idx = 5;
    for (int i = 0; i < 4; ++i) {
        g_ai.slot_pad_port[i] = -1;
        g_ai.live_slot_pad_port[i] = -1;
        g_ai.live_port_target_slot[i] = -1;
        g_ai.vanilla_native_ctrl[i] = 0xFFu;
    }
    strcpy(g_ai.mode, "1v1");
    strcpy(g_ai.ai_badge, "AI");
    strcpy(g_ai.lang, "zh");
    strcpy(g_ai.crowd_ai_badge, "V1.5");

    FILE *f = fopen_utf8_or_acp(path, L"rb");
    if (!f) {
        fprintf(stderr, "[YYH-HD] Failed to open AI cfg: %s\n", path);
        return false;
    }
    char line[1536];
    while (fgets(line, sizeof(line), f)) {
        size_t len = strlen(line);
        while (len > 0 && (line[len - 1] == '\r' || line[len - 1] == '\n')) line[--len] = '\0';
        char *eq = strchr(line, '=');
        if (!eq) continue;
        *eq = '\0';
        const char *k = line;
        const char *v = eq + 1;

        if (strcmp(k, "port") == 0)               g_ai.port = atoi(v);
        else if (strcmp(k, "rom") == 0)           strncpy(g_ai.rom_utf8, v, sizeof(g_ai.rom_utf8) - 1);
        else if (strcmp(k, "state_dir") == 0)     strncpy(g_ai.state_dir_utf8, v, sizeof(g_ai.state_dir_utf8) - 1);
        else if (strcmp(k, "mode") == 0)          strncpy(g_ai.mode, v, sizeof(g_ai.mode) - 1);
        else if (strcmp(k, "hud_label") == 0)     strncpy(g_ai.hud_label, v, sizeof(g_ai.hud_label) - 1);
        else if (strcmp(k, "ai_badge") == 0)      strncpy(g_ai.ai_badge, v, sizeof(g_ai.ai_badge) - 1);
        else if (strcmp(k, "duel_ai_badge") == 0) strncpy(g_ai.duel_ai_badge, v, sizeof(g_ai.duel_ai_badge) - 1);
        else if (strcmp(k, "crowd_ai_badge") == 0) strncpy(g_ai.crowd_ai_badge, v, sizeof(g_ai.crowd_ai_badge) - 1);
        else if (strcmp(k, "lang") == 0)          strncpy(g_ai.lang, v, sizeof(g_ai.lang) - 1);
        else if (strcmp(k, "ai_p1") == 0)         g_ai.ai_p1 = (atoi(v) != 0);
        else if (strcmp(k, "ai_p2") == 0)         g_ai.ai_p2 = (atoi(v) != 0);
        else if (strcmp(k, "toggle_port") == 0)   g_ai.toggle_port = atoi(v);
        else if (strcmp(k, "sound_on") == 0)      g_ai.sound_on = (atoi(v) != 0);
        else if (strcmp(k, "compat_manual") == 0) g_ai.compat_manual = (atoi(v) != 0);
        else if (strcmp(k, "debug_hitboxes") == 0) g_ai.debug_hitboxes = (atoi(v) != 0);
        else if (strcmp(k, "record_replay") == 0) g_ai.record_replay = (atoi(v) != 0);
        else if (strcmp(k, "chromeless") == 0)    g_ai.chromeless = (atoi(v) != 0);
        else if (strcmp(k, "test_frames") == 0)   g_ai.test_frames = atoi(v);
        else if (strcmp(k, "test_shot_out") == 0) strncpy(g_ai.test_shot_out, v, sizeof(g_ai.test_shot_out) - 1);
        else if (strcmp(k, "hd_packs") == 0)      strncpy(g_ai.hd_packs_utf8, v, sizeof(g_ai.hd_packs_utf8) - 1);
        else if (strcmp(k, "mod_patch") == 0)     strncpy(g_ai.mod_patch_utf8, v, sizeof(g_ai.mod_patch_utf8) - 1);
        else if (strcmp(k, "stage_mod") == 0)     strncpy(g_ai.stage_mod_dir_utf8, v, sizeof(g_ai.stage_mod_dir_utf8) - 1);
        else if (strncmp(k, "mod_name_", 9) == 0) {
            int ms = atoi(k + 9);
            if (ms >= 1 && ms <= 11) strncpy(g_ai.mod_name_utf8[ms], v, sizeof(g_ai.mod_name_utf8[0]) - 1);
        }
        else if (strncmp(k, "mod_id_", 7) == 0) {
            int ms = atoi(k + 7);
            if (ms >= 1 && ms <= 11) strncpy(g_ai.mod_id_utf8[ms], v, sizeof(g_ai.mod_id_utf8[0]) - 1);
        }
        else if (strcmp(k, "zoom") == 0)          g_ai.zoom = atoi(v);
        else if (strcmp(k, "s0") == 0)            g_ai.s0 = atoi(v);
        else if (strcmp(k, "s1") == 0)            g_ai.s1 = atoi(v);
        else if (strcmp(k, "s2") == 0)            g_ai.s2 = atoi(v);
        else if (strcmp(k, "s3") == 0)            g_ai.s3 = atoi(v);
        else if (strcmp(k, "stage") == 0)         g_ai.stage = atoi(v);
        else if (strcmp(k, "seed") == 0)          g_ai.seed = (unsigned)strtoul(v, NULL, 10);
        else if (strcmp(k, "flexible_roster") == 0) g_ai.flexible_roster = (atoi(v) != 0);
        else if (strcmp(k, "rec_ports") == 0)     g_ai.rec_ports = atoi(v);
        else if (strcmp(k, "rom_diff") == 0)      g_ai.rom_diff = atoi(v);
        else if (strncmp(k, "slot_brain_", 11) == 0 && k[11] >= '0' && k[11] <= '3' && k[12] == '\0') {
            int s = k[11] - '0';
            g_ai.slot_brain[s] = parse_brain_str(v);
            g_ai.flexible_roster = true;
        } else if (strncmp(k, "slot_team_", 10) == 0 && k[10] >= '0' && k[10] <= '3' && k[11] == '\0') {
            int s = k[10] - '0';
            g_ai.slot_team[s] = atoi(v);
            g_ai.flexible_roster = true;
        } else if (strncmp(k, "slot_dev_", 9) == 0 && k[9] >= '0' && k[9] <= '3' && k[10] == '\0') {
            int s = k[9] - '0';
            g_ai.slot_dev[s] = parse_dev_str(v);
        } else if (strncmp(k, "slot_badge_", 11) == 0 && k[11] >= '0' && k[11] <= '3' && k[12] == '\0') {
            int s = k[11] - '0';
            strncpy(g_ai.slot_badge[s], v, sizeof(g_ai.slot_badge[0]) - 1);
        } else if (strcmp(k, "replay_mode") == 0)   g_ai.replay_mode = (atoi(v) != 0);
        else if (strcmp(k, "replay_file") == 0)   strncpy(g_ai.replay_file_utf8, v, sizeof(g_ai.replay_file_utf8) - 1);
        else if (strcmp(k, "replay_start_state") == 0) strncpy(g_ai.replay_start_state_utf8, v, sizeof(g_ai.replay_start_state_utf8) - 1);
        else if (strcmp(k, "replay_verify_out") == 0)  strncpy(g_ai.replay_verify_out_utf8, v, sizeof(g_ai.replay_verify_out_utf8) - 1);
        else if (strcmp(k, "live_keys_file") == 0)     strncpy(g_ai.live_keys_path_utf8, v, sizeof(g_ai.live_keys_path_utf8) - 1);
        else if (strncmp(k, "kb1_", 4) == 0) {
            int a = parse_act_name(k + 4);
            if (a >= 0) {
                g_ai.kb_scancode[0][a] = bizhawk_key_to_scancode(v);
                g_ai.kb_vk[0][a]       = bizhawk_key_to_vk(v);
                g_ai.has_kb_profile[0] = true;
                g_ai.has_custom_kb = true;
            }
        } else if (strncmp(k, "kb2_", 4) == 0) {
            int a = parse_act_name(k + 4);
            if (a >= 0) {
                g_ai.kb_scancode[1][a] = bizhawk_key_to_scancode(v);
                g_ai.kb_vk[1][a]       = bizhawk_key_to_vk(v);
                g_ai.has_kb_profile[1] = true;
            }
        } else if (strncmp(k, "kb_", 3) == 0) {
            int a = parse_act_name(k + 3);
            if (a >= 0) {
                g_ai.kb_scancode[0][a] = bizhawk_key_to_scancode(v);
                g_ai.kb_vk[0][a]       = bizhawk_key_to_vk(v);
                g_ai.has_kb_profile[0] = true;
                g_ai.has_custom_kb = true;
            }
        } else if (strncmp(k, "pad", 3) == 0 && k[3] >= '0' && k[3] <= '3' && k[4] == '_') {
            int pi = k[3] - '0';
            int a = parse_act_name(k + 5);
            if (a >= 0) {
                strncpy(g_ai.pad_override_tokens[pi][a], v, sizeof(g_ai.pad_override_tokens[0][0]) - 1);
                g_ai.has_pad_override[pi] = true;
            }
        } else if (strncmp(k, "pad_", 4) == 0) {
            int a = parse_act_name(k + 4);
            if (a >= 0) {
                strncpy(g_ai.pad_tokens[a], v, sizeof(g_ai.pad_tokens[0]) - 1);
                g_ai.has_custom_pad = true;
            }
        }
    }
    fclose(f);
    if (g_ai.zoom < 2) g_ai.zoom = 2;
    if (g_ai.zoom > 4) g_ai.zoom = 4;
    if (g_ai.rom_diff != 0 && g_ai.rom_diff != 2 && g_ai.rom_diff != 4 && g_ai.rom_diff != 6)
        g_ai.rom_diff = 6;
    if (g_ai.seed == 0) g_ai.seed = (unsigned)GetTickCount();
    srand(g_ai.seed);
    strncpy(g_ai.last_hud, g_ai.hud_label, sizeof(g_ai.last_hud) - 1);

    /* Populate slot_pad_port[0..3] and ai_port[0..3] */
    if (g_ai.flexible_roster) {
        bool is_2p = (strcmp(g_ai.mode, "1v1") == 0 || strcmp(g_ai.mode, "ai_vs_ai") == 0);
        for (int s = 0; s < 4; ++s) {
            if (!g_ai.slot_badge[s][0]) strncpy(g_ai.slot_badge[s], g_ai.ai_badge, sizeof(g_ai.slot_badge[0]) - 1);
            if (is_2p) {
                if (s == 0 && (g_ai.slot_brain[0] == BRAIN_HUMAN || g_ai.slot_brain[0] == BRAIN_AI)) {
                    g_ai.slot_pad_port[0] = 0;
                    g_ai.ai_port[0] = (g_ai.slot_brain[0] == BRAIN_AI);
                } else if (s == 3 && (g_ai.slot_brain[3] == BRAIN_HUMAN || g_ai.slot_brain[3] == BRAIN_AI)) {
                    g_ai.slot_pad_port[3] = 1;
                    g_ai.ai_port[1] = (g_ai.slot_brain[3] == BRAIN_AI);
                } else {
                    g_ai.slot_pad_port[s] = -1;
                }
            } else {
                if (g_ai.slot_brain[s] == BRAIN_HUMAN || g_ai.slot_brain[s] == BRAIN_AI) {
                    g_ai.slot_pad_port[s] = s;
                    g_ai.ai_port[s] = (g_ai.slot_brain[s] == BRAIN_AI);
                } else {
                    g_ai.slot_pad_port[s] = -1;
                }
            }
        }
        ai_sync_legacy_flags();
    } else {
        /* Legacy 2-port mode (100% backward compatible!) */
        g_ai.ai_port[0] = g_ai.ai_p1;
        g_ai.ai_port[1] = g_ai.ai_p2;
        g_ai.ai_port[2] = false;
        g_ai.ai_port[3] = false;
        g_ai.slot_pad_port[0] = 0;
        g_ai.slot_pad_port[3] = 1;
        for (int s = 0; s < 4; ++s)
            strncpy(g_ai.slot_badge[s], g_ai.ai_badge, sizeof(g_ai.slot_badge[0]) - 1);
    }

    if (g_ai.rec_ports != 2 && g_ai.rec_ports != 4)
        g_ai.rec_ports = (g_ai.flexible_roster || !g_ai.replay_mode) ? 4 : 2;
    g_ai.has_launcher_ai = g_ai.ai_port[0] || g_ai.ai_port[1] || g_ai.ai_port[2] || g_ai.ai_port[3];
    memcpy(g_ai.init_ai_port, g_ai.ai_port, sizeof(g_ai.init_ai_port));
    if (!g_ai.duel_ai_badge[0]) {
        for (int s = 0; s < 4; ++s) {
            if (g_ai.slot_brain[s] == BRAIN_AI && g_ai.slot_badge[s][0]) {
                strncpy(g_ai.duel_ai_badge, g_ai.slot_badge[s], sizeof(g_ai.duel_ai_badge) - 1);
                break;
            }
        }
        if (!g_ai.duel_ai_badge[0])
            strncpy(g_ai.duel_ai_badge, g_ai.ai_badge[0] ? g_ai.ai_badge : "AI", sizeof(g_ai.duel_ai_badge) - 1);
    }
    if (!g_ai.crowd_ai_badge[0]) strcpy(g_ai.crowd_ai_badge, "V1.5");
    g_ai.match_from_builder = !g_ai.compat_manual;
    g_ai.vanilla_ai_takeover = g_ai.has_launcher_ai;
    g_ai.menu_entry_seen = g_ai.compat_manual;
    ai_sync_live_from_builder();
    if (g_ai.live_keys_path_utf8[0]) {
        FILETIME ft;
        if (get_file_mtime_utf8_or_acp(g_ai.live_keys_path_utf8, &ft)) {
            g_ai.live_keys_mtime = ft;
            g_ai.has_live_keys_mtime = true;
        }
    }
    g_ai.enabled = (g_ai.port > 0) || g_ai.replay_mode;
    return g_ai.enabled;
}

static void ai_socket_drop_conn(void) {
    if (g_ai.sock != INVALID_SOCKET && g_ai.sock != 0) {
        closesocket(g_ai.sock);
    }
    g_ai.sock = INVALID_SOCKET;
}

static bool ai_socket_connect(void) {
    if (!g_ai.wsa_init) {
        WSADATA wsa;
        if (WSAStartup(MAKEWORD(2, 2), &wsa) != 0) return false;
        g_ai.wsa_init = true;
    }
    ai_socket_drop_conn();

    SOCKET s = socket(AF_INET, SOCK_STREAM, IPPROTO_TCP);
    if (s == INVALID_SOCKET) return false;
    int nodelay = 1;
    setsockopt(s, IPPROTO_TCP, TCP_NODELAY, (const char *)&nodelay, sizeof(nodelay));
    BOOL keepalive = TRUE;
    setsockopt(s, SOL_SOCKET, SO_KEEPALIVE, (const char *)&keepalive, sizeof(keepalive));
    DWORD timeout_ms = 15000;
    setsockopt(s, SOL_SOCKET, SO_RCVTIMEO, (const char *)&timeout_ms, sizeof(timeout_ms));
    setsockopt(s, SOL_SOCKET, SO_SNDTIMEO, (const char *)&timeout_ms, sizeof(timeout_ms));

    struct sockaddr_in addr;
    memset(&addr, 0, sizeof(addr));
    addr.sin_family = AF_INET;
    addr.sin_port   = htons((u_short)g_ai.port);
    addr.sin_addr.s_addr = htonl(INADDR_LOOPBACK);

    if (connect(s, (struct sockaddr *)&addr, sizeof(addr)) != 0) {
        fprintf(stderr, "[YYH-HD] Failed connecting AI TCP socket 127.0.0.1:%d (err=%d)\n", g_ai.port, WSAGetLastError());
        closesocket(s);
        return false;
    }
    g_ai.sock = s;
    return true;
}

static void ai_socket_close(void) {
    ai_socket_drop_conn();
    if (g_ai.wsa_init) {
        WSACleanup();
        g_ai.wsa_init = false;
    }
    free(g_ai.builder_state_buf);
    g_ai.builder_state_buf = NULL;
    free(g_ai.vanilla_start_state);
    g_ai.vanilla_start_state = NULL;
    g_ai.vanilla_start_sz = 0;
    g_ai.vanilla_start_valid = false;
}

static bool ai_send_all(const char *buf, int len) {
    int sent = 0;
    while (sent < len) {
        int n = send(g_ai.sock, buf + sent, len - sent, 0);
        if (n <= 0) return false;
        sent += n;
    }
    return true;
}

static bool ai_recv_all(char *buf, int len) {
    int got = 0;
    while (got < len) {
        int n = recv(g_ai.sock, buf + got, len - got, 0);
        if (n <= 0) return false;
        got += n;
    }
    return true;
}

/* Framed request-response: "<len> <json>" in both directions */
static bool ai_send_recv(const char *json_payload, char *resp_buf, int resp_cap) {
    if (g_ai.sock == INVALID_SOCKET) return false;
    int plen = (int)strlen(json_payload);
    char hdr[32];
    int hlen = snprintf(hdr, sizeof(hdr), "%d ", plen);
    if (!ai_send_all(hdr, hlen) || !ai_send_all(json_payload, plen)) return false;

    char len_str[24];
    int li = 0;
    while (li < 22) {
        char ch = 0;
        if (!ai_recv_all(&ch, 1)) return false;
        if (ch == ' ') break;
        len_str[li++] = ch;
    }
    len_str[li] = '\0';
    int rlen = atoi(len_str);
    if (rlen <= 0 || rlen >= resp_cap) return false;
    if (!ai_recv_all(resp_buf, rlen)) return false;
    resp_buf[rlen] = '\0';
    return true;
}

/* Tiny JSON array & string extractors for {"p1":[a,b,c,d],"p2":[...],"p3":[...],"p4":[...],"hud":"..."} */
static bool ai_parse_int4(const char *json, const char *key, uint16_t out[4]) {
    char pat[32];
    snprintf(pat, sizeof(pat), "\"%s\"", key);
    const char *p = strstr(json, pat);
    if (!p) return false;
    p = strchr(p, '[');
    if (!p) return false;
    p++;
    for (int i = 0; i < 4; ++i) {
        while (*p && !isdigit((unsigned char)*p) && *p != '-') p++;
        if (!*p) return false;
        out[i] = (uint16_t)strtol(p, (char **)&p, 10);
    }
    return true;
}

static bool ai_parse_str(const char *json, const char *key, char *out, int cap) {
    char pat[32];
    snprintf(pat, sizeof(pat), "\"%s\"", key);
    const char *p = strstr(json, pat);
    if (!p) return false;
    p = strchr(p, ':');
    if (!p) return false;
    p = strchr(p, '"');
    if (!p) return false;
    p++;
    int i = 0;
    while (*p && *p != '"' && i + 1 < cap) {
        if (*p == '\\' && p[1]) p++;
        out[i++] = *p++;
    }
    out[i] = '\0';
    return i > 0;
}

#endif /* YYH_AI_BRIDGE_H */
