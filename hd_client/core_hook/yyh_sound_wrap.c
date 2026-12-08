/* Copyright (c) 2026 hellojiaru (暴走的回车 | Runaway Enter Key)
 * Licensed under the Genesis Plus GX Non-Commercial Open-Source License (see THIRD_PARTY_LICENSES.md).
 *
 * Zero-upstream-edit wrapper around core/sound/sound.c exporting fm_cycles_busy persistence
 * so YM2612 busy-flag status reads remain 100% deterministic across GGPO rollbacks. */
#include "../third_party/Genesis-Plus-GX/core/sound/sound.c"

int yyh_sound_get_fm_cycles_busy(void) {
    return fm_cycles_busy;
}

void yyh_sound_set_fm_cycles_busy(int val) {
    fm_cycles_busy = val;
}
