/* Copyright (c) 2026 hellojiaru (暴走的回车 | Runaway Enter Key)
 * Licensed under the Genesis Plus GX Non-Commercial Open-Source License (see THIRD_PARTY_LICENSES.md).
 *
 * Zero-upstream-edit wrapper around core/input_hw/teamplayer.c exporting Port 2 SEGA Team Player
 * 4P multitap state machine persistence (State, Counter, Table) for bit-exact GGPO rollback. */
#include "../third_party/Genesis-Plus-GX/core/input_hw/teamplayer.c"
#include <stddef.h>
#include <string.h>

size_t yyh_teamplayer_state_size(void) {
    return sizeof(teamplayer);
}

void yyh_teamplayer_save_raw(void *out, size_t cap) {
    if (!out || cap < sizeof(teamplayer)) return;
    memcpy(out, teamplayer, sizeof(teamplayer));
}

void yyh_teamplayer_load_raw(const void *in, size_t len) {
    if (!in || len < sizeof(teamplayer)) return;
    memcpy(teamplayer, in, sizeof(teamplayer));
}
