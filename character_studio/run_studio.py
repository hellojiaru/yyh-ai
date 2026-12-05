#!/usr/bin/env python3
# Copyright (c) 2026 hellojiaru (暴走的回车 | Runaway Enter Key)
# Licensed under the YYH-AI Non-Commercial Source-Available License v1.0
# See LICENSE in the repository root — Free for personal non-commercial use; commercial use,
# third-party platform/lobby integration, and rebranded redistribution are prohibited.
"""Launch YYH Character Studio (幽游白书 · 魔强统一战 角色工坊)."""
from __future__ import annotations

import argparse
import sys
import threading
import time
import webbrowser
from pathlib import Path

# Allow running directly via `python character_studio/run_studio.py`
REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from character_studio.project_io import create_original_demo_project, list_projects
from character_studio.server import start_server


def main() -> None:
    ap = argparse.ArgumentParser(description="YYH Character Studio — Mega Drive Fighter IDE & Agent API")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=19940)
    ap.add_argument("--no-browser", action="store_true", help="Do not auto-open web browser")
    args = ap.parse_args()

    # Auto-seed 100% original IP-clean official demo fighter (苍锋 Azure Fang) on first launch!
    if not list_projects():
        print("[Character Studio] 首次启动：正在生成 100% 原创官方示例角色「苍锋 (Azure Fang)」...")
        try:
            create_original_demo_project(force=False)
            print("[Character Studio] 原创示例角色「苍锋」生成完成！")
        except Exception as e:
            print(f"[Character Studio] 自动生成示例角色跳过: {e}")

    srv = start_server(args.host, args.port)
    actual_port = srv.server_address[1]
    url = f"http://{args.host}:{actual_port}/"
    print("===================================================================")
    print("  幽游白书 · 魔强统一战 — 角色工坊 (YYH Character Studio v1.3)")
    print(f"  可视化工作台 : {url}")
    print(f"  Agent API    : {url}api/v1/openapi.json")
    print(f"  Agent 指南   : {url}api/v1/agent-guide")
    print("  按 Ctrl+C 关闭工坊服务")
    print("===================================================================")

    if not args.no_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()

    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\n[Character Studio] 已安全退出。")
        srv.shutdown()


if __name__ == "__main__":
    main()
