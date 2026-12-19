"""High-performance Async UDP Relay for YYH-NET v1 Rollback Netplay.

Routes tiny ~50-byte session-tagged rollback packets between matched players & spectators
without ever touching, storing, or inspecting any game ROM or Mod assets.
Tracks per-seat packet liveness for Ranked disconnect / rage-quit adjudication.
"""
from __future__ import annotations

import asyncio
import socket
import struct
import time
from dataclasses import dataclass, field
from typing import Any

YYH_NET_MAGIC = b"YYHN"
YYH_NET_PROTO_VER = 1
YYH_NET_HDR_SIZE = 24

NET_MSG_HELLO = 1
NET_MSG_HELLO_ACK = 2
NET_MSG_INPUT = 3
NET_MSG_PING = 4
NET_MSG_PONG = 5
NET_MSG_BYE = 6
NET_MSG_RELAY_REG = 7
NET_MSG_RELAY_ACK = 8
NET_MSG_P2P_PROBE = 9
NET_MSG_P2P_PROBE_ACK = 10


@dataclass
class RelayEndpoint:
    seat: int
    addr: tuple[str, int]
    first_seen: float
    last_seen: float
    packets_in: int = 0
    bytes_in: int = 0
    saw_bye: bool = False


@dataclass
class RelaySession:
    token_hex: str
    token_bytes: bytes
    match_id: str
    player_count: int = 2
    created_at: float = field(default_factory=time.time)
    last_activity: float = field(default_factory=time.time)
    seats: dict[int, RelayEndpoint] = field(default_factory=dict)
    spectators: dict[tuple[str, int], float] = field(default_factory=dict)
    cached_hellos: dict[int, bytes] = field(default_factory=dict)
    input_history: list[bytes] = field(default_factory=list)
    total_packets: int = 0
    total_bytes: int = 0

    def peer_mask(self) -> int:
        m = 0
        for s in self.seats:
            if 0 <= s < 4:
                m |= (1 << s)
        return m


class YYHUdpRelayProtocol(asyncio.DatagramProtocol):
    def __init__(self) -> None:
        self.transport: asyncio.DatagramTransport | None = None
        self.sessions: dict[bytes, RelaySession] = {}
        self.total_packets_forwarded: int = 0
        self.total_bytes_forwarded: int = 0
        self._last_unknown_log: float = 0.0

    def connection_made(self, transport: asyncio.BaseTransport) -> None:
        self.transport = transport  # type: ignore[assignment]

    def register_session(self, token_hex: str, match_id: str, player_count: int = 2) -> RelaySession:
        tok_b = bytes.fromhex(token_hex)
        if len(tok_b) != 16:
            raise ValueError("session_token must be 32 hex chars (16 bytes)")
        sess = RelaySession(
            token_hex=token_hex.lower(),
            token_bytes=tok_b,
            match_id=match_id,
            player_count=player_count,
        )
        self.sessions[tok_b] = sess
        return sess

    def unregister_session(self, token_hex: str) -> None:
        try:
            self.sessions.pop(bytes.fromhex(token_hex), None)
        except ValueError:
            pass

    def prune_stale(self, max_idle_sec: float = 900.0) -> int:
        now = time.time()
        stale = [k for k, s in self.sessions.items() if now - s.last_activity > max_idle_sec]
        for k in stale:
            self.sessions.pop(k, None)
        return len(stale)

    def get_session_liveness(self, token_hex: str) -> dict[str, Any]:
        try:
            sess = self.sessions.get(bytes.fromhex(token_hex))
        except ValueError:
            sess = None
        if sess is None:
            return {"exists": False, "seats": {}}
        now = time.time()
        return {
            "exists": True,
            "match_id": sess.match_id,
            "total_packets": sess.total_packets,
            "total_bytes": sess.total_bytes,
            "spectator_count": len(sess.spectators),
            "seats": {
                str(seat): {
                    "packets_in": ep.packets_in,
                    "bytes_in": ep.bytes_in,
                    "last_seen": ep.last_seen,
                    "idle_sec": round(max(0.0, now - ep.last_seen), 3),
                    "saw_bye": ep.saw_bye,
                }
                for seat, ep in sess.seats.items()
            },
        }

    def get_stats(self) -> dict[str, Any]:
        return {
            "active_sessions": len(self.sessions),
            "total_packets_forwarded": self.total_packets_forwarded,
            "total_bytes_forwarded": self.total_bytes_forwarded,
        }

    def _build_relay_ack(self, sess: RelaySession, seq: int) -> bytes:
        """Build 64-byte backward-compatible RELAY_ACK carrying public IP:port of all seats for P2P hole punch."""
        ack = bytearray(64)
        ack[0:4] = YYH_NET_MAGIC
        ack[4] = YYH_NET_PROTO_VER
        ack[5] = NET_MSG_RELAY_ACK
        ack[6] = 0xFE
        ack[7] = 0x02  # relay_forwarded bit
        ack[8:24] = sess.token_bytes
        ack[24] = sess.player_count
        ack[25] = sess.peer_mask()
        struct.pack_into("<HI", ack, 26, min(65535, len(sess.spectators)), seq)
        for s in range(4):
            ep = sess.seats.get(s)
            if ep is None:
                continue
            try:
                ip4 = socket.inet_aton(ep.addr[0])
            except OSError:
                continue
            off = 32 + s * 8
            ack[off:off + 4] = ip4
            struct.pack_into("<HH", ack, off + 4, int(ep.addr[1]) & 0xFFFF, 1)
        return bytes(ack)

    def datagram_received(self, data: bytes, addr: tuple[str, int]) -> None:
        if len(data) < YYH_NET_HDR_SIZE or self.transport is None:
            return
        if data[:4] != YYH_NET_MAGIC or data[4] != YYH_NET_PROTO_VER:
            return

        msg_type = data[5]
        sender_seat = data[6]
        token_b = data[8:24]

        sess = self.sessions.get(token_b)
        if sess is None:
            now_u = time.time()
            if now_u - self._last_unknown_log >= 5.0:
                self._last_unknown_log = now_u
                print(
                    f"[YYH-RELAY] UNKNOWN_TOKEN tok={token_b.hex()[:8]} seat={sender_seat} "
                    f"msg={msg_type} from={addr[0]}:{addr[1]}",
                    flush=True,
                )
            return

        now = time.time()
        sess.last_activity = now
        sess.total_packets += 1
        sess.total_bytes += len(data)

        # Register / refresh sender endpoint
        is_new_spec = False
        ep_changed = False
        if sender_seat == 0xFF:
            is_new_spec = addr not in sess.spectators
            sess.spectators[addr] = now
        elif sender_seat < 4:
            ep = sess.seats.get(sender_seat)
            if ep is None:
                ep = RelayEndpoint(seat=sender_seat, addr=addr, first_seen=now, last_seen=now)
                sess.seats[sender_seat] = ep
                ep_changed = True
                print(
                    f"[YYH-RELAY] SEAT_ONLINE match={sess.match_id} seat={sender_seat} "
                    f"addr={addr[0]}:{addr[1]} msg={msg_type} peer_mask=0x{sess.peer_mask():02x}",
                    flush=True,
                )
            else:
                if ep.addr != addr:
                    ep_changed = True
                    print(
                        f"[YYH-RELAY] SEAT_REBIND match={sess.match_id} seat={sender_seat} "
                        f"old={ep.addr[0]}:{ep.addr[1]} new={addr[0]}:{addr[1]}",
                        flush=True,
                    )
                ep.addr = addr
                if msg_type != NET_MSG_BYE:
                    ep.last_seen = now
            ep.packets_in += 1
            ep.bytes_in += len(data)
            if msg_type == NET_MSG_BYE:
                ep.saw_bye = True

        # Proactively push updated peer endpoints to other seats when any seat joins/rebinds
        # (lets both sides start Direct P2P UDP hole punching within 1 RTT instead of waiting for heartbeat!)
        if (ep_changed or is_new_spec) and len(sess.seats) >= 2:
            push_ack = self._build_relay_ack(sess, 0)
            pushed_addrs: set[tuple[str, int]] = set()
            if not is_new_spec:
                pushed_addrs.add(addr)
            for other_s, other_ep in list(sess.seats.items()):
                if is_new_spec or other_s != sender_seat:
                    if other_ep.addr in pushed_addrs:
                        continue
                    pushed_addrs.add(other_ep.addr)
                    self.transport.sendto(push_ack, other_ep.addr)

        # Direct P2P probe packets should never be relayed
        if msg_type in (NET_MSG_P2P_PROBE, NET_MSG_P2P_PROBE_ACK):
            return

        # Handle Relay Registration ACK
        if msg_type == NET_MSG_RELAY_REG:
            seq = struct.unpack_from("<I", data, 28)[0] if len(data) >= 32 else 0
            self.transport.sendto(self._build_relay_ack(sess, seq), addr)
            # Replay cached player HELLOs immediately to newly registered player/spectator seats!
            if sender_seat == 0xFF:
                for h_pkt in sess.cached_hellos.values():
                    self.transport.sendto(h_pkt, addr)
                if is_new_spec and sess.input_history:
                    for hist_pkt in sess.input_history:
                        self.transport.sendto(hist_pkt, addr)
            elif sender_seat < 4 and sess.cached_hellos and (ep_changed or (not sess.input_history and (now - sess.created_at) <= 25.0)):
                for other_s, h_pkt in list(sess.cached_hellos.items()):
                    other_ep = sess.seats.get(other_s)
                    if other_s == sender_seat:
                        continue
                    if other_ep is not None:
                        if other_ep.addr == addr or other_ep.saw_bye or (now - other_ep.last_seen) > 5.0:
                            continue
                    self.transport.sendto(h_pkt, addr)
                    self.total_packets_forwarded += 1
                    self.total_bytes_forwarded += len(h_pkt)
            return

        # Spectators are receive-only
        if sender_seat == 0xFF:
            return

        # Forward to all other player seats in this session (dedup by endpoint so a Host driving
        # multiple seats — e.g. local human + Host-hosted Neural AI seats — never gets echoed/duplicated!)
        fwd = bytearray(data)
        fwd[7] |= 0x02  # mark relay_forwarded
        fwd_bytes = bytes(fwd)

        if msg_type in (NET_MSG_HELLO, NET_MSG_HELLO_ACK) and sender_seat < 4:
            sess.cached_hellos[sender_seat] = fwd_bytes
        elif msg_type == NET_MSG_INPUT and len(sess.input_history) < 20000:
            sess.input_history.append(fwd_bytes)

        sent_addrs: set[tuple[str, int]] = {addr}
        for other_seat, other_ep in list(sess.seats.items()):
            if other_seat == sender_seat or other_ep.addr in sent_addrs:
                continue
            sent_addrs.add(other_ep.addr)
            self.transport.sendto(fwd_bytes, other_ep.addr)
            self.total_packets_forwarded += 1
            self.total_bytes_forwarded += len(fwd_bytes)

        # Fan-out confirmed/redundant input & handshake frames to live spectators!
        if sess.spectators and msg_type in (NET_MSG_HELLO, NET_MSG_HELLO_ACK, NET_MSG_INPUT, NET_MSG_BYE):
            dead_specs = []
            for spec_addr, spec_ts in list(sess.spectators.items()):
                if now - spec_ts > 30.0:
                    dead_specs.append(spec_addr)
                    continue
                self.transport.sendto(fwd_bytes, spec_addr)
                self.total_packets_forwarded += 1
                self.total_bytes_forwarded += len(fwd_bytes)
            for ds in dead_specs:
                sess.spectators.pop(ds, None)
