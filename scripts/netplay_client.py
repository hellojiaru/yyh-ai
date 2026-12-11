"""YYH-NET Client SDK & Pure-DLL Subprocess Netplay Launcher (Zero-ROM, Pure Stdlib).

Handles:
  - Persistent local Ed25519 player keypair (zero PII: no email/phone/password!)
  - Challenge-response authentication with any YYH-NET Lobby Server (local or community node)
  - Custom Room creation/joining with strict local Mod SHA-256 manifest hashing (zero file upload!)
  - Official Ranked 1v1 auto-matchmaking (enforcing canonical JP ROM 71CEAC6F & Zero-Mod)
  - Launching hd_client/bin/yyh_hd.dll (`yyh_hd_run_net_cfg`) in an isolated Python child process
  - Automatic post-match result submission for dual-client Zero-ROM Elo consensus settlement
"""
from __future__ import annotations

import ctypes
import gzip
import hashlib
import http.client
import json
import os
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
from platform_runtime import resolve_gpgx_core_lib, resolve_hd_client_lib, resolve_host_python  # noqa: E402

HD_DLL = resolve_hd_client_lib(ROOT)
CORE_DLL = resolve_gpgx_core_lib(ROOT)
_FILE_SHA_CACHE: dict[tuple[str, float, int], str] = {}

# Direct subprocess entry point: `python scripts/netplay_client.py --run-net-dll <cfg_path>`
if len(sys.argv) >= 3 and sys.argv[1] == "--run-net-dll":
    if sys.platform == "win32" and hasattr(os, "add_dll_directory"):
        os.add_dll_directory(str(HD_DLL.parent))
    _lib = ctypes.CDLL(str(HD_DLL))
    _lib.yyh_hd_run_net_cfg.argtypes = [ctypes.c_char_p]
    _lib.yyh_hd_run_net_cfg.restype = ctypes.c_int
    sys.exit(int(_lib.yyh_hd_run_net_cfg(sys.argv[2].encode("utf-8"))))

import updater_crypto as uc  # noqa: E402
from online_server.name_policy import derive_player_nickname  # noqa: E402

LOGIN_SIGN_DOMAIN = b"YYH-ONLINE-LOGIN-V1\n"
DEFAULT_KEY_FILE = ROOT / "online_server" / "data" / "client_identity.json"
DEFAULT_CLIENT_VERSION = "3.2.0"


def compute_file_sha256(path: Path) -> str:
    try:
        st = path.stat()
        ck = (str(path.resolve()), float(st.st_mtime), int(st.st_size))
        cached = _FILE_SHA_CACHE.get(ck)
        if cached:
            return cached
    except Exception:
        ck = None
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            chunk = f.read(65536)
            if not chunk:
                break
            h.update(chunk)
    digest = h.hexdigest().upper()
    if ck is not None:
        _FILE_SHA_CACHE[ck] = digest
    return digest


def resolve_netplay_state_dir(
    rom_path: Path,
    *,
    mod_patch_path: Path | None = None,
    ranked: bool = False,
) -> Path:
    """Return an isolated per-(ROM, GPGX core DLL, Mod) builder-state directory.

    Prevents Frame-0 WRAM desync caused by sharing a single un-namespaced
    `hd_client/states/build_2p_tp.gpgxstate` across CN/JP/BR ROMs, older core DLLs,
    or modded single-player runs.
    """
    rom_key = compute_file_sha256(rom_path)[:12].lower()
    core_key = compute_file_sha256(CORE_DLL)[:8].lower() if CORE_DLL.is_file() else "nocore"
    if (not ranked) and mod_patch_path and mod_patch_path.is_file():
        mod_key = compute_file_sha256(mod_patch_path)[:8].lower()
    else:
        mod_key = "vanilla"
    state_dir = ROOT / "hd_client" / "states" / f"net_{rom_key}_{core_key}_{mod_key}"
    state_dir.mkdir(parents=True, exist_ok=True)
    return state_dir


def load_or_create_identity(key_file: Path = DEFAULT_KEY_FILE) -> dict[str, str]:
    """Load or generate a local Ed25519 keypair (never leaves the user's disk)."""
    key_file.parent.mkdir(parents=True, exist_ok=True)
    if key_file.is_file():
        try:
            obj = json.loads(key_file.read_text(encoding="utf-8"))
            if len(obj.get("seed_hex", "")) == 64 and len(obj.get("public_key_hex", "")) == 64:
                pid = str(obj.get("player_id") or uc.compute_key_id(bytes.fromhex(obj["public_key_hex"])))
                obj["player_id"] = pid
                derived = derive_player_nickname(pid)
                if obj.get("nickname") != derived:
                    obj["nickname"] = derived
                    try:
                        key_file.write_text(json.dumps(obj, indent=2, ensure_ascii=False), encoding="utf-8")
                    except Exception:
                        pass
                return obj
        except Exception:
            pass
    seed, pub = uc.generate_keypair()
    pid = uc.compute_key_id(pub)
    obj = {
        "seed_hex": seed.hex(),
        "public_key_hex": pub.hex(),
        "player_id": pid,
        "nickname": derive_player_nickname(pid),
    }
    key_file.write_text(json.dumps(obj, indent=2, ensure_ascii=False), encoding="utf-8")
    return obj


class NetplayClient:
    def __init__(
        self,
        server_url: str = "https://lobby.yyh-ai.com",
        identity_path: Path | None = None,
        client_version: str = DEFAULT_CLIENT_VERSION,
        lang: str = "zh",
    ) -> None:
        self.server_url = server_url.rstrip("/")
        if identity_path is None:
            env_id = str(os.environ.get("YYH_ONLINE_IDENTITY") or "").strip()
            identity_path = Path(env_id) if env_id else DEFAULT_KEY_FILE
        self.identity_path = identity_path
        self.client_version = str(client_version or DEFAULT_CLIENT_VERSION).strip()
        self.lang = "en" if str(lang).lower().startswith("en") else "zh"
        self.identity = load_or_create_identity(identity_path)
        self.session_token: str = ""
        self.player: dict[str, Any] | None = None
        self.relay_info: dict[str, Any] = {}
        self._auth_lock = threading.RLock()
        self._ssl_ctx = ssl.create_default_context()
        self._tls_local = threading.local()

    def _get_conn_map(self) -> dict[tuple[str, str, int], tuple[http.client.HTTPConnection, float]]:
        cmap = getattr(self._tls_local, "conns", None)
        if cmap is None:
            cmap = {}
            self._tls_local.conns = cmap
        return cmap

    def _drop_conn(self, key: tuple[str, str, int]) -> None:
        cmap = self._get_conn_map()
        ent = cmap.pop(key, None)
        if ent is not None:
            try:
                ent[0].close()
            except Exception:
                pass

    def _http(self, method: str, path: str, body: dict[str, Any] | None = None, timeout: float = 8.0) -> dict[str, Any]:
        url = f"{self.server_url}{path}"
        parsed = urllib.parse.urlsplit(url)
        scheme = (parsed.scheme or "https").lower()
        host = parsed.hostname or ""
        port = parsed.port or (443 if scheme == "https" else 80)
        req_path = parsed.path or "/"
        if parsed.query:
            req_path = f"{req_path}?{parsed.query}"

        headers = {
            "Accept": "application/json",
            "Accept-Encoding": "gzip",
            "Accept-Language": "en-US,en;q=0.9" if self.lang == "en" else "zh-CN,zh;q=0.9",
            "Connection": "keep-alive",
            "User-Agent": f"YYH-AI-NetClient/1.2 (v{self.client_version})",
            "X-Client-Version": self.client_version,
        }
        tok = self.session_token
        if tok:
            headers["X-Session-Token"] = tok
        data_bytes: bytes | None = None
        if body is not None:
            headers["Content-Type"] = "application/json"
            data_bytes = json.dumps(body, ensure_ascii=False).encode("utf-8")

        key = (scheme, host, port)
        cmap = self._get_conn_map()

        for attempt in range(2):
            ent = cmap.get(key)
            reused = False
            conn: http.client.HTTPConnection | None = None
            now_m = time.monotonic()
            if ent is not None and (now_m - ent[1]) < 25.0:
                conn = ent[0]
                conn.timeout = timeout
                reused = True
            else:
                if ent is not None:
                    self._drop_conn(key)
                if scheme == "https":
                    conn = http.client.HTTPSConnection(host, port, timeout=timeout, context=self._ssl_ctx)
                else:
                    conn = http.client.HTTPConnection(host, port, timeout=timeout)

            try:
                conn.request(method, req_path, body=data_bytes, headers=headers)
                resp = conn.getresponse()
                raw_bytes = resp.read()
                status = int(resp.status)
                enc = (resp.getheader("Content-Encoding") or "").lower()
                conn_hdr = (resp.getheader("Connection") or "").lower()
                if resp.will_close or conn_hdr == "close":
                    try:
                        conn.close()
                    except Exception:
                        pass
                    cmap.pop(key, None)
                else:
                    cmap[key] = (conn, time.monotonic())

                if enc == "gzip" and raw_bytes:
                    try:
                        raw_bytes = gzip.decompress(raw_bytes)
                    except Exception:
                        pass
                raw = raw_bytes.decode("utf-8", errors="replace")
                if status >= 400:
                    try:
                        err_obj = json.loads(raw)
                        if isinstance(err_obj, dict):
                            err_obj.setdefault("ok", False)
                            err_obj.setdefault("http_status", status)
                            return err_obj
                    except Exception:
                        pass
                    return {"ok": False, "error": f"HTTP {status}: {raw[:200]}", "http_status": status}
                return json.loads(raw)
            except (http.client.HTTPException, ConnectionError, BrokenPipeError, OSError) as e:
                self._drop_conn(key)
                if reused and attempt == 0:
                    continue
                msg = (
                    f"Cannot reach online server ({self.server_url}): {e}"
                    if self.lang == "en"
                    else f"无法连接联机服务器 ({self.server_url}): {e}"
                )
                return {"ok": False, "error": msg, "network_error": True}
            except Exception as e:
                self._drop_conn(key)
                msg = (
                    f"Cannot reach online server ({self.server_url}): {e}"
                    if self.lang == "en"
                    else f"无法连接联机服务器 ({self.server_url}): {e}"
                )
                return {"ok": False, "error": msg, "network_error": True}
        msg = (
            f"Cannot reach online server ({self.server_url})"
            if self.lang == "en"
            else f"无法连接联机服务器 ({self.server_url})"
        )
        return {"ok": False, "error": msg, "network_error": True}

    def _http_auth(self, method: str, path: str, body: dict[str, Any] | None = None, timeout: float = 8.0) -> dict[str, Any]:
        """Authenticated request: auto-logs in if token empty and retries ONCE strictly on HTTP 401."""
        if not self.session_token:
            with self._auth_lock:
                if not self.session_token:
                    lres = self.login()
                    if not lres.get("ok"):
                        return lres
        used_tok = self.session_token
        res = self._http(method, path, body, timeout=timeout)
        if not res.get("ok") and res.get("http_status") == 401:
            with self._auth_lock:
                if self.session_token == used_tok:
                    lres = self.login()
                    if not lres.get("ok"):
                        return res
            res = self._http(method, path, body, timeout=timeout)
        return res

    def _http_bytes(self, path: str, timeout: float = 45.0) -> tuple[bool, bytes, str]:
        """Authenticated binary GET for ephemeral room mod downloads."""
        if not self.session_token:
            with self._auth_lock:
                if not self.session_token:
                    lres = self.login()
                    if not lres.get("ok"):
                        return False, b"", str(lres.get("error") or "Auth failed")
        url = f"{self.server_url}{path}"
        headers = {
            "Accept": "application/octet-stream",
            "User-Agent": f"YYH-AI-NetClient/1.2 (v{self.client_version})",
            "X-Client-Version": self.client_version,
            "X-Session-Token": self.session_token,
        }
        req = urllib.request.Request(url, headers=headers, method="GET")
        try:
            with urllib.request.urlopen(req, timeout=timeout, context=self._ssl_ctx if url.startswith("https://") else None) as resp:
                data = resp.read()
                return True, data, ""
        except urllib.error.HTTPError as he:
            try:
                raw = he.read().decode("utf-8", errors="replace")
                obj = json.loads(raw)
                return False, b"", str(obj.get("error") or f"HTTP {he.code}")
            except Exception:
                return False, b"", f"HTTP {he.code}"
        except Exception as exc:
            return False, b"", str(exc)

    def server_status(self, timeout: float = 6.0) -> dict[str, Any]:
        return self._http("GET", "/api/net/status", timeout=timeout)

    def login(self, nickname: str | None = None) -> dict[str, Any]:
        with self._auth_lock:
            # Nickname is deterministically derived from Ed25519 player_id on both client and server
            nick = derive_player_nickname(self.identity.get("player_id") or "")
            self.identity["nickname"] = nick
            try:
                self.identity_path.write_text(json.dumps(self.identity, indent=2, ensure_ascii=False), encoding="utf-8")
            except Exception:
                pass

            pub_hex = self.identity["public_key_hex"]
            seed_b = bytes.fromhex(self.identity["seed_hex"])
            chal = self._http("POST", "/api/net/auth/challenge", {"public_key_hex": pub_hex})
            if not chal.get("ok"):
                return chal
            nonce = chal["nonce"]
            sig = uc.sign(seed_b, LOGIN_SIGN_DOMAIN + f"{nonce}:{nick}".encode("utf-8"))
            res = self._http("POST", "/api/net/auth/login", {
                "public_key_hex": pub_hex,
                "nonce": nonce,
                "nickname": nick,
                "signature_hex": sig.hex(),
            })
            if res.get("ok"):
                self.session_token = str(res["session_token"])
                self.player = res["player"]
                self.relay_info = res.get("relay") or {}
                if self.player and self.player.get("nickname"):
                    self.identity["nickname"] = str(self.player["nickname"])
            return res

    def profile(self, timeout: float = 6.0) -> dict[str, Any]:
        res = self._http_auth("GET", "/api/net/profile", timeout=timeout)
        if res.get("ok") and res.get("player"):
            self.player = res["player"]
        return res

    def list_rooms(self, mode: str = "", vanilla_only: bool = False, timeout: float = 6.0) -> dict[str, Any]:
        qs = urllib.parse.urlencode({
            k: v for k, v in [("mode", mode), ("vanilla_only", "1" if vanilla_only else "")] if v
        })
        return self._http("GET", f"/api/net/rooms{'?' + qs if qs else ''}", timeout=timeout)

    def create_room(self, **kwargs: Any) -> dict[str, Any]:
        return self._http_auth("POST", "/api/net/rooms/create", kwargs)

    def join_room(self, **kwargs: Any) -> dict[str, Any]:
        return self._http_auth("POST", "/api/net/rooms/join", kwargs)

    def update_room(self, **kwargs: Any) -> dict[str, Any]:
        return self._http_auth("POST", "/api/net/rooms/update", kwargs)

    def leave_room(self, timeout: float = 8.0) -> dict[str, Any]:
        return self._http_auth("POST", "/api/net/rooms/leave", {}, timeout=timeout)

    def start_room(self) -> dict[str, Any]:
        return self._http_auth("POST", "/api/net/rooms/start", {})

    def request_room_mod(self, sha256: str) -> dict[str, Any]:
        return self._http_auth("POST", "/api/net/rooms/mods/request", {"sha256": sha256}, timeout=12.0)

    def upload_room_mod_chunk(
        self,
        *,
        sha256: str,
        chunk_index: int,
        total_chunks: int,
        total_bytes: int,
        data_b64: str,
    ) -> dict[str, Any]:
        return self._http_auth(
            "POST",
            "/api/net/rooms/mods/upload_chunk",
            {
                "sha256": sha256,
                "chunk_index": int(chunk_index),
                "total_chunks": int(total_chunks),
                "total_bytes": int(total_bytes),
                "data_b64": data_b64,
            },
            timeout=25.0,
        )

    def room_mod_status(self, room_id: str, sha256: str) -> dict[str, Any]:
        return self._http_auth(
            "GET",
            f"/api/net/rooms/mods/status/{urllib.parse.quote(room_id)}/{urllib.parse.quote(sha256)}",
            timeout=10.0,
        )

    def download_room_mod(self, room_id: str, sha256: str, timeout: float = 45.0) -> tuple[bool, bytes, str]:
        return self._http_bytes(
            f"/api/net/rooms/mods/download/{urllib.parse.quote(room_id)}/{urllib.parse.quote(sha256)}",
            timeout=timeout,
        )

    def queue_ranked(self, **kwargs: Any) -> dict[str, Any]:
        return self._http_auth("POST", "/api/net/ranked/queue", kwargs)

    def start_ranked_ai(self, **kwargs: Any) -> dict[str, Any]:
        return self._http_auth("POST", "/api/net/ranked/ai_start", kwargs)

    def cancel_ranked(self, timeout: float = 8.0) -> dict[str, Any]:
        return self._http_auth("POST", "/api/net/ranked/cancel", {}, timeout=timeout)

    def ranked_status(self) -> dict[str, Any]:
        return self._http_auth("GET", "/api/net/ranked/status")

    def leaderboard(self, limit: int = 160, kind: str = "all", timeout: float = 10.0) -> dict[str, Any]:
        return self._http("GET", f"/api/net/leaderboard?limit={limit}&kind={urllib.parse.quote(kind)}", timeout=timeout)

    def recent_matches(self, limit: int = 20, timeout: float = 10.0) -> dict[str, Any]:
        return self._http("GET", f"/api/net/matches?limit={limit}", timeout=timeout)

    def report_match(self, match_id: str, report: dict[str, Any], claim_disconnect: bool = False) -> dict[str, Any]:
        return self._http_auth("POST", "/api/net/match/report", {
            "match_id": match_id,
            "report": report,
            "claim_disconnect": claim_disconnect,
        })


def write_netplay_cfg(
    match: dict[str, Any],
    *,
    rom_path: Path,
    result_out: Path,
    hd_packs: list[str] | None = None,
    mod_patch_path: Path | None = None,
    stage_mod_dir: Path | None = None,
    mod_names: dict[int, str] | None = None,
    mod_ids: dict[int, str] | None = None,
    custom_kb: dict[str, str] | None = None,
    custom_pad: dict[str, list[str]] | None = None,
    live_keys_file: Path | None = None,
    sound_on: bool = True,
    zoom: int = 4,
    render_mode: int = 0,
    lang: str = "zh",
    chromeless: bool = False,
    auto_script: str = "none",
    ai_port: int = 0,
    rom_cpu_diff: int = -1,
    rom_cpu_mask: int | None = None,
    local_ai_mask: int | None = None,
    pace_60hz: bool = False,
    max_frames: int = 0,
    sim_rtt_ms: int = 0,
    sim_jitter_ms: int = 0,
    sim_loss_pct: int = 0,
    sim_tamper_frame: int = 0,
    disconnect_timeout_ms: int = 12000,
    p2p_hole_punch: bool = True,
    cfg_path: Path | None = None,
) -> Path:
    """Serialize deterministic server-issued match config into an INI file for yyh_hd.dll."""
    if cfg_path is None:
        cfg_path = Path(tempfile.gettempdir()) / f"yyh_net_{match['match_id']}_s{match['local_seat']}.cfg"
    slots = match["slots"]
    teams = match["teams"]
    players = match.get("players") or []

    raw_transport = str(match.get("transport", "relay")).lower()
    peer_ip = str(match.get("peer_ip") or "").strip()
    peer_port = int(match.get("peer_port") or 0)
    bind_port = int(match.get("bind_port") or 0)
    if raw_transport == "local_ai":
        eff_transport = "local_ai"
    else:
        # Cloud rooms selecting 'p2p' without explicit peer LAN IP/port safely fall back to UDP Relay
        use_p2p = (raw_transport == "p2p") and bool(peer_ip) and (peer_port > 0)
        eff_transport = "p2p" if use_p2p else "relay"

    raw_relay_host = str(match.get("relay_host") or "127.0.0.1").strip()
    relay_port = int(match.get("relay_port") or 19991)
    resolved_relay_ip = raw_relay_host
    if eff_transport == "relay" and raw_relay_host:
        try:
            socket.inet_aton(raw_relay_host)
        except OSError:
            try:
                infos = socket.getaddrinfo(raw_relay_host, relay_port, socket.AF_INET, socket.SOCK_DGRAM)
                if infos:
                    resolved_relay_ip = str(infos[0][4][0])
            except Exception:
                resolved_relay_ip = raw_relay_host

    state_dir = resolve_netplay_state_dir(
        rom_path,
        mod_patch_path=mod_patch_path,
        ranked=bool(match.get("ranked")),
    )

    lines = [
        f"rom={rom_path.resolve()}",
        f"state_dir={state_dir.resolve()}",
        f"match_id={match['match_id']}",
        f"session_token={match['session_token']}",
        f"mode={match['mode']}",
        f"ranked={1 if match.get('ranked') else 0}",
        f"player_count={match['player_count']}",
        f"local_seat={match['local_seat']}",
        f"slots={slots[0]},{slots[1]},{slots[2]},{slots[3]}",
        f"teams={teams[0]},{teams[1]},{teams[2]},{teams[3]}",
        f"stage={match['stage']}",
        f"rounds_to_win={match.get('rounds_to_win', 2)}",
        f"input_delay={match.get('input_delay', 2)}",
        f"max_rollback={match.get('max_rollback', 8)}",
        "sync_interval=30",
        f"transport={eff_transport}",
        f"p2p_hole_punch={1 if p2p_hole_punch else 0}",
        f"bind_port={bind_port}",
        f"peer_ip={peer_ip or '127.0.0.1'}",
        f"peer_port={peer_port or 19993}",
        f"relay_ip={resolved_relay_ip}",
        f"relay_port={relay_port}",
        f"zoom={zoom}",
        f"render_mode={int(render_mode) if int(render_mode) in (0, 1, 2) else 0}",
        f"sound={1 if sound_on else 0}",
        f"lang={'en' if str(lang).lower().startswith('en') else 'zh'}",
        f"chromeless={1 if chromeless else 0}",
        f"auto_script={auto_script}",
        f"pace_60hz={1 if pace_60hz else 0}",
        f"max_frames={max_frames}",
        f"sim_rtt_ms={sim_rtt_ms}",
        f"sim_jitter_ms={sim_jitter_ms}",
        f"sim_loss_pct={sim_loss_pct}",
        f"sim_tamper_frame={sim_tamper_frame}",
        f"disconnect_timeout_ms={disconnect_timeout_ms}",
        f"result_out={result_out.resolve()}",
    ]
    for pl in players:
        s = int(pl.get("seat", 0))
        if 0 <= s < 4:
            nick = str(pl.get("nickname") or f"P{s+1}").replace("\n", " ").replace("=", "")
            lines.append(f"p{s}_name={nick}")

    eff_rom_cpu_mask = int(match.get("rom_cpu_mask", 0)) if rom_cpu_mask is None else int(rom_cpu_mask)
    eff_local_ai_mask = int(match.get("local_ai_mask", 0)) if local_ai_mask is None else int(local_ai_mask)
    eff_rom_cpu_diff = int(rom_cpu_diff)
    if eff_rom_cpu_diff < 0 and match.get("rom_cpu_diff") is not None:
        eff_rom_cpu_diff = int(match["rom_cpu_diff"])

    if hd_packs:
        lines.append("hd_packs=" + ";".join(str(p) for p in hd_packs))
    if eff_transport == "local_ai":
        if eff_rom_cpu_mask > 0:
            lines.append(f"rom_cpu_mask={eff_rom_cpu_mask}")
        if eff_local_ai_mask > 0:
            lines.append(f"local_ai_mask={eff_local_ai_mask}")
        lines.append(f"rom_cpu_diff={eff_rom_cpu_diff}")
        if ai_port > 0 and (eff_local_ai_mask > 0 or eff_rom_cpu_diff < 0):
            lines.append(f"ai_port={int(ai_port)}")
        if not match.get("ranked"):
            if mod_patch_path and mod_patch_path.is_file():
                lines.append(f"mod_patch={mod_patch_path.resolve()}")
            if stage_mod_dir and stage_mod_dir.is_dir():
                lines.append(f"stage_mod_dir={stage_mod_dir.resolve()}")
            if mod_names:
                for ms, mnm in sorted(mod_names.items()):
                    if 1 <= int(ms) <= 11 and mnm:
                        lines.append(f"mod_name_{int(ms)}={str(mnm).replace(chr(10), ' ')}")
            if mod_ids:
                for ms, mid in sorted(mod_ids.items()):
                    if 1 <= int(ms) <= 11 and mid:
                        lines.append(f"mod_id_{int(ms)}={str(mid).replace(chr(10), ' ')}")
    elif not match.get("ranked"):
        if eff_rom_cpu_mask > 0:
            lines.append(f"rom_cpu_mask={eff_rom_cpu_mask}")
        if eff_rom_cpu_diff >= 0 and eff_rom_cpu_mask > 0:
            lines.append(f"rom_cpu_diff={eff_rom_cpu_diff}")
        if eff_local_ai_mask > 0:
            lines.append(f"local_ai_mask={eff_local_ai_mask}")
        if ai_port > 0:
            lines.append(f"ai_port={int(ai_port)}")
        if mod_patch_path and mod_patch_path.is_file():
            lines.append(f"mod_patch={mod_patch_path.resolve()}")
        if stage_mod_dir and stage_mod_dir.is_dir():
            lines.append(f"stage_mod_dir={stage_mod_dir.resolve()}")
        if mod_names:
            for ms, mnm in sorted(mod_names.items()):
                if 1 <= int(ms) <= 11 and mnm:
                    lines.append(f"mod_name_{int(ms)}={str(mnm).replace(chr(10), ' ')}")
        if mod_ids:
            for ms, mid in sorted(mod_ids.items()):
                if 1 <= int(ms) <= 11 and mid:
                    lines.append(f"mod_id_{int(ms)}={str(mid).replace(chr(10), ' ')}")

    if live_keys_file is not None:
        lines.append(f"live_keys_file={live_keys_file.resolve()}")
    if custom_kb:
        for act, key in custom_kb.items():
            if key:
                lines.append(f"kb_{act}={key}")
    if custom_pad:
        for act, toks in custom_pad.items():
            if toks:
                lines.append(f"pad_{act}=" + "|".join(str(t) for t in toks))

    cfg_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return cfg_path


def spawn_netplay_process(
    cfg_path: Path,
    python_exe: str | None = None,
    headless: bool = False,
    log_path: Path | None = None,
) -> subprocess.Popen[bytes]:
    """Launch yyh_hd shared library in an isolated Python child process (pure-lib zero-EXE)."""
    exe = python_exe or resolve_host_python()
    env = os.environ.copy()
    if headless:
        env["YYH_HEADLESS"] = "1"
    stderr_target: Any = None
    log_fp = None
    if log_path is not None:
        try:
            log_fp = open(log_path, "wb")
            stderr_target = log_fp
        except Exception:
            stderr_target = None
    try:
        return subprocess.Popen(
            [exe, str(Path(__file__).resolve()), "--run-net-dll", str(cfg_path.resolve())],
            cwd=str(ROOT),
            env=env,
            stderr=stderr_target,
        )
    finally:
        if log_fp is not None:
            try:
                log_fp.close()
            except Exception:
                pass
