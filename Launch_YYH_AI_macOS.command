#!/usr/bin/env bash
set -euo pipefail

# Yu Yu Hakusho: Makyou Toitsusen — YYH-AI Unified Desktop Client (macOS Launcher)
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$SCRIPT_DIR"

ELEC_BIN="$SCRIPT_DIR/electron_client/node_modules/electron/dist/Electron.app/Contents/MacOS/Electron"

if [[ ! -x "$ELEC_BIN" ]]; then
  echo "[YYH-AI] Electron runtime not found. Installing dependencies in electron_client/ ..."
  if ! command -v npm >/dev/null 2>&1; then
    echo "[ERROR] npm not found. Please install Node.js (e.g. brew install node) or use the packaged macOS release."
    exit 1
  fi
  (cd "$SCRIPT_DIR/electron_client" && npm install --no-audit --no-fund)
fi

if [[ ! -x "$ELEC_BIN" ]]; then
  echo "[ERROR] Electron binary missing: $ELEC_BIN"
  exit 1
fi

# Auto-build native macOS dylibs in source checkouts if not built yet
if [[ ! -f "$SCRIPT_DIR/hd_client/bin/libgenesis_plus_gx_hd.dylib" && -f "$SCRIPT_DIR/hd_client/build_core.py" ]]; then
  echo "[YYH-AI] Building native macOS Genesis Plus GX core (libgenesis_plus_gx_hd.dylib)..."
  python3 "$SCRIPT_DIR/hd_client/build_core.py"
fi

if [[ ! -f "$SCRIPT_DIR/hd_client/bin/libyyh_hd.dylib" && -f "$SCRIPT_DIR/hd_client/build_client.py" ]]; then
  echo "[YYH-AI] Building native macOS HD-2D OpenGL 3.3 client (libyyh_hd.dylib)..."
  python3 "$SCRIPT_DIR/hd_client/build_client.py"
fi

exec "$ELEC_BIN" "$SCRIPT_DIR/electron_client" "$@"
