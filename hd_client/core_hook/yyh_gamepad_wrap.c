/* Copyright (c) 2026 hellojiaru (暴走的回车 | Runaway Enter Key)
 * Licensed under the Genesis Plus GX Non-Commercial Open-Source License (see THIRD_PARTY_LICENSES.md).
 *
 * Zero-upstream-edit wrapper around core/input_hw/gamepad.c exporting raw 6-button controller
 * state machine persistence (State, Counter, Timeout, Latency, flipflop, latch) for bit-exact
 * GGPO rollback determinism across frame boundaries when the 68000 is mid-controller-poll. */
#include "../third_party/Genesis-Plus-GX/core/input_hw/gamepad.c"
#include <stddef.h>
#include <string.h>

size_t yyh_gamepad_state_size(void) {
    return sizeof(gamepad) + sizeof(flipflop) + sizeof(latch);
}

void yyh_gamepad_save_raw(void *out, size_t cap) {
    size_t need = yyh_gamepad_state_size();
    if (!out || cap < need) return;
    unsigned char *p = (unsigned char *)out;
    memcpy(p, gamepad, sizeof(gamepad));   p += sizeof(gamepad);
    memcpy(p, flipflop, sizeof(flipflop)); p += sizeof(flipflop);
    memcpy(p, &latch, sizeof(latch));
}

void yyh_gamepad_load_raw(const void *in, size_t len) {
    size_t need = yyh_gamepad_state_size();
    if (!in || len < need) return;
    const unsigned char *p = (const unsigned char *)in;
    memcpy(gamepad, p, sizeof(gamepad));   p += sizeof(gamepad);
    memcpy(flipflop, p, sizeof(flipflop)); p += sizeof(flipflop);
    memcpy(&latch, p, sizeof(latch));
}
