#!/usr/bin/env python3
"""Launch YYH Stage Studio (幽游白书 · 魔强统一战 地图工坊)."""
from __future__ import annotations

import argparse
import sys
import threading
import webbrowser
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from stage_studio import DEFAULT_PORT, __version__
from stage_studio.server import start_server


def main() -> None:
    ap = argparse.ArgumentParser(description="YYH Stage Studio — Custom HD-2D Arena & Terrain Gimmick IDE")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=DEFAULT_PORT)
    ap.add_argument("--no-browser", action="store_true", help="Do not auto-open web browser")
    args = ap.parse_args()

    srv = start_server(args.host, args.port)
    actual_port = srv.server_address[1]
    url = f"http://{args.host}:{actual_port}/"
    print("===================================================================")
    print(f"  幽游白书 · 魔强统一战 — 地图工坊 (YYH Stage Studio v{__version__})")
    print(f"  可视化工作台 : {url}")
    print(f"  Agent API    : {url}api/v1/openapi.json")
    print(f"  Agent 指南   : {url}api/v1/agent-guide")
    print("  按 Ctrl+C 关闭地图工坊服务")
    print("===================================================================")

    if not args.no_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()

    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\n[Stage Studio] 已安全退出。")
        srv.shutdown()


if __name__ == "__main__":
    main()
