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
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = Path(__file__).resolve().parent
HD_DLL = ROOT / "hd_client" / "bin" / "yyh_hd.dll"

# Direct subprocess entry point: `python scripts/netplay_client.py --run-net-dll <cfg_path>`
if len(sys.argv) >= 3 and sys.argv[1] == "--run-net-dll":
    if sys.platform == "win32" and hasattr(os, "add_dll_directory"):
        os.add_dll_directory(str(HD_DLL.parent))
    _lib = ctypes.CDLL(str(HD_DLL))
    _lib.yyh_hd_run_net_cfg.argtypes = [ctypes.c_char_p]
    _lib.yyh_hd_run_net_cfg.restype = ctypes.c_int
    sys.exit(int(_lib.yyh_hd_run_net_cfg(sys.argv[2].encode("utf-8"))))

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
import updater_crypto as uc  # noqa: E402
from online_server.name_policy import derive_player_nickname  # noqa: E402

LOGIN_SIGN_DOMAIN = b"YYH-ONLINE-LOGIN-V1\n"
DEFAULT_KEY_FILE = ROOT / "online_server" / "data" / "client_identity.json"


def compute_file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            chunk = f.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest().upper()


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
        identity_path: Path = DEFAULT_KEY_FILE,
    ) -> None:
        self.server_url = server_url.rstrip("/")
        self.identity_path = identity_path
        self.identity = load_or_create_identity(identity_path)
        self.session_token: str = ""
        self.player: dict[str, Any] | None = None
        self.relay_info: dict[str, Any] = {}

    def _http(self, method: str, path: str, body: dict[str, Any] | None = None, timeout: float = 8.0) -> dict[str, Any]:
        url = f"{self.server_url}{path}"
        headers = {
            "Accept": "application/json",
            "User-Agent": "YYH-AI-NetClient/1.0",
        }
        if self.session_token:
            headers["X-Session-Token"] = self.session_token
        data_bytes = None
        if body is not None:
            headers["Content-Type"] = "application/json"
            data_bytes = json.dumps(body, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(url, data=data_bytes, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            raw = e.read().decode("utf-8", errors="replace")
            try:
                err_obj = json.loads(raw)
                err_obj.setdefault("http_status", e.code)
                return err_obj
            except Exception:
                return {"ok": False, "error": f"HTTP {e.code}: {raw[:200]}", "http_status": e.code}
        except Exception as e:
            return {"ok": False, "error": f"无法连接联机服务器 ({self.server_url}): {e}"}

    def server_status(self) -> dict[str, Any]:
        return self._http("GET", "/api/net/status")

    def login(self, nickname: str | None = None) -> dict[str, Any]:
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

    def profile(self) -> dict[str, Any]:
        res = self._http("GET", "/api/net/profile")
        if res.get("ok") and res.get("player"):
            self.player = res["player"]
        return res

    def list_rooms(self, mode: str = "", vanilla_only: bool = False) -> dict[str, Any]:
        qs = urllib.parse.urlencode({
            k: v for k, v in [("mode", mode), ("vanilla_only", "1" if vanilla_only else "")] if v
        })
        return self._http("GET", f"/api/net/rooms{'?' + qs if qs else ''}")

    def create_room(self, **kwargs: Any) -> dict[str, Any]:
        return self._http("POST", "/api/net/rooms/create", kwargs)

    def join_room(self, **kwargs: Any) -> dict[str, Any]:
        return self._http("POST", "/api/net/rooms/join", kwargs)

    def update_room(self, **kwargs: Any) -> dict[str, Any]:
        return self._http("POST", "/api/net/rooms/update", kwargs)

    def leave_room(self) -> dict[str, Any]:
        return self._http("POST", "/api/net/rooms/leave", {})

    def start_room(self) -> dict[str, Any]:
        return self._http("POST", "/api/net/rooms/start", {})

    def queue_ranked(self, **kwargs: Any) -> dict[str, Any]:
        return self._http("POST", "/api/net/ranked/queue", kwargs)

    def start_ranked_ai(self, **kwargs: Any) -> dict[str, Any]:
        return self._http("POST", "/api/net/ranked/ai_start", kwargs)

    def cancel_ranked(self) -> dict[str, Any]:
        return self._http("POST", "/api/net/ranked/cancel", {})

    def ranked_status(self) -> dict[str, Any]:
        return self._http("GET", "/api/net/ranked/status")

    def leaderboard(self, limit: int = 160, kind: str = "all") -> dict[str, Any]:
        return self._http("GET", f"/api/net/leaderboard?limit={limit}&kind={urllib.parse.quote(kind)}")

    def recent_matches(self, limit: int = 20) -> dict[str, Any]:
        return self._http("GET", f"/api/net/matches?limit={limit}")

    def report_match(self, match_id: str, report: dict[str, Any], claim_disconnect: bool = False) -> dict[str, Any]:
        return self._http("POST", "/api/net/match/report", {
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
    custom_kb: dict[str, str] | None = None,
    custom_pad: dict[str, list[str]] | None = None,
    sound_on: bool = True,
    zoom: int = 4,
    chromeless: bool = False,
    auto_script: str = "none",
    ai_port: int = 0,
    rom_cpu_diff: int = -1,
    pace_60hz: bool = False,
    max_frames: int = 0,
    sim_rtt_ms: int = 0,
    sim_jitter_ms: int = 0,
    sim_loss_pct: int = 0,
    sim_tamper_frame: int = 0,
    disconnect_timeout_ms: int = 12000,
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

    lines = [
        f"rom={rom_path.resolve()}",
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
        f"bind_port={bind_port}",
        f"peer_ip={peer_ip or '127.0.0.1'}",
        f"peer_port={peer_port or 19993}",
        f"relay_ip={match.get('relay_host', '127.0.0.1')}",
        f"relay_port={match.get('relay_port', 19991)}",
        f"zoom={zoom}",
        f"sound={1 if sound_on else 0}",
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

    if hd_packs:
        lines.append("hd_packs=" + ";".join(str(p) for p in hd_packs))
    if eff_transport == "local_ai":
        lines.append(f"rom_cpu_diff={int(rom_cpu_diff)}")
        if int(rom_cpu_diff) < 0 and ai_port > 0:
            lines.append(f"ai_port={int(ai_port)}")
    elif not match.get("ranked"):
        if ai_port > 0:
            lines.append(f"ai_port={int(ai_port)}")
        if mod_patch_path and mod_patch_path.is_file():
            lines.append(f"mod_patch={mod_patch_path.resolve()}")
        if stage_mod_dir and stage_mod_dir.is_dir():
            lines.append(f"stage_mod_dir={stage_mod_dir.resolve()}")

    if custom_kb:
        for act, key in custom_kb.items():
            if key:
                lines.append(f"kb_{act}={key}")
    if custom_pad:
        for act, toks in custom_pad.items():
            if toks:
                lines.append(f"pad_{act}=" + ",".join(str(t) for t in toks))

    cfg_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return cfg_path


def spawn_netplay_process(
    cfg_path: Path,
    python_exe: str | None = None,
    headless: bool = False,
) -> subprocess.Popen[bytes]:
    """Launch yyh_hd.dll in an isolated Python child process (pure-DLL zero-EXE)."""
    exe = python_exe or sys.executable
    env = os.environ.copy()
    if headless:
        env["YYH_HEADLESS"] = "1"
    return subprocess.Popen(
        [exe, str(Path(__file__).resolve()), "--run-net-dll", str(cfg_path.resolve())],
        cwd=str(ROOT),
        env=env,
    )
