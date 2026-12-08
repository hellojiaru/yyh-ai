"""Zero-dependency pure-Python Ed25519 implementation (RFC 8032) & Update Manifest signing.

Designed specifically for the portable Windows Python 3.12 runtime (which ships with
zero external cryptography packages and zero custom .exe binaries).
Implements RFC 8032 Ed25519 using twisted Edwards extended homogeneous coordinates
over GF(2^255 - 19), using only Python's standard library (`hashlib`, `secrets`, `json`).
"""
from __future__ import annotations

import hashlib
import json
import secrets
from typing import Any

# ---- RFC 8032 Ed25519 curve constants ---------------------------------------
_B = 256
_Q = (1 << 255) - 19
_L = (1 << 252) + 27742317777372353535851937790883648493
_D = (-121665 * pow(121666, _Q - 2, _Q)) % _Q
_I = pow(2, (_Q - 1) // 4, _Q)

# Domain separation prefix for update manifests (prevents cross-context replay)
MANIFEST_SIGN_DOMAIN = b"YYH-AI-UPDATE-MANIFEST-V1\n"


def _sha512(data: bytes) -> bytes:
    return hashlib.sha512(data).digest()


def _inv(z: int) -> int:
    return pow(z, _Q - 2, _Q)


def _xrecover(y: int) -> int:
    xx = (y * y - 1) * _inv(_D * y * y + 1) % _Q
    x = pow(xx, (_Q + 3) // 8, _Q)
    if (x * x - xx) % _Q != 0:
        x = (x * _I) % _Q
    if x % 2 != 0:
        x = _Q - x
    return x


_BY = (4 * _inv(5)) % _Q
_BX = _xrecover(_BY)
# Extended coordinates (X, Y, Z, T) where x = X/Z, y = Y/Z, x*y = T/Z
_BASE_EXT = (_BX % _Q, _BY % _Q, 1, (_BX * _BY) % _Q)
_NEUTRAL_EXT = (0, 1, 1, 0)


def _point_add(p: tuple[int, int, int, int], q: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
    x1, y1, z1, t1 = p
    x2, y2, z2, t2 = q
    a = ((y1 - x1) * (y2 - x2)) % _Q
    b = ((y1 + x1) * (y2 + x2)) % _Q
    c = (2 * t1 * t2 * _D) % _Q
    d = (2 * z1 * z2) % _Q
    e = (b - a) % _Q
    f = (d - c) % _Q
    g = (d + c) % _Q
    h = (b + a) % _Q
    return (e * f) % _Q, (g * h) % _Q, (f * g) % _Q, (e * h) % _Q


def _point_double(p: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
    x1, y1, z1, _t1 = p
    a = (x1 * x1) % _Q
    b = (y1 * y1) % _Q
    c = (2 * z1 * z1) % _Q
    h = (a + b) % _Q
    e = (h - ((x1 + y1) * (x1 + y1))) % _Q
    g = (a - b) % _Q
    f = (c + g) % _Q
    return (e * f) % _Q, (g * h) % _Q, (f * g) % _Q, (e * h) % _Q


def _scalar_mult(p: tuple[int, int, int, int], e: int) -> tuple[int, int, int, int]:
    q = _NEUTRAL_EXT
    acc = p
    while e > 0:
        if e & 1:
            q = _point_add(q, acc)
        acc = _point_double(acc)
        e >>= 1
    return q


def _encode_point(p: tuple[int, int, int, int]) -> bytes:
    x, y, z, _t = p
    zi = _inv(z)
    xp = (x * zi) % _Q
    yp = (y * zi) % _Q
    enc = yp | ((xp & 1) << 255)
    return enc.to_bytes(32, "little")


def _decode_point(s: bytes) -> tuple[int, int, int, int]:
    if len(s) != 32:
        raise ValueError("Ed25519 encoded point must be 32 bytes.")
    raw = int.from_bytes(s, "little")
    y = raw & ((1 << 255) - 1)
    if y >= _Q:
        raise ValueError("Ed25519 y coordinate out of range.")
    sign_bit = raw >> 255
    u = (y * y - 1) % _Q
    v = (_D * y * y + 1) % _Q
    # RFC 8032 Section 5.1.3 square root computation: x = u * v^3 * (u * v^7)^((q-5)/8)
    v3 = (v * v * v) % _Q
    v7 = (v3 * v3 * v) % _Q
    x = (u * v3 * pow((u * v7) % _Q, (_Q - 5) // 8, _Q)) % _Q
    vx2 = (v * x * x) % _Q
    if vx2 == u:
        pass
    elif vx2 == (-u) % _Q:
        x = (x * _I) % _Q
    else:
        raise ValueError("Ed25519 point is not on the curve.")
    if x == 0 and sign_bit == 1:
        raise ValueError("Invalid non-canonical Ed25519 point encoding.")
    if (x & 1) != sign_bit:
        x = _Q - x
    return x, y, 1, (x * y) % _Q


def _clamp_scalar(digest_prefix: bytes) -> int:
    ba = bytearray(digest_prefix[:32])
    ba[0] &= 248
    ba[31] &= 127
    ba[31] |= 64
    return int.from_bytes(ba, "little")


def generate_keypair() -> tuple[bytes, bytes]:
    """Return a fresh (seed_32bytes, public_key_32bytes) Ed25519 keypair."""
    seed = secrets.token_bytes(32)
    return seed, public_key_from_seed(seed)


def public_key_from_seed(seed: bytes) -> bytes:
    """Derive 32-byte Ed25519 public key from 32-byte private seed."""
    if len(seed) != 32:
        raise ValueError("Ed25519 private seed must be exactly 32 bytes.")
    h = _sha512(seed)
    a = _clamp_scalar(h[:32])
    return _encode_point(_scalar_mult(_BASE_EXT, a))


def compute_key_id(public_key: bytes) -> str:
    """Short human-readable key fingerprint (first 16 hex chars of SHA-256)."""
    return hashlib.sha256(public_key).hexdigest()[:16]


def sign(seed: bytes, message: bytes) -> bytes:
    """Sign `message` with 32-byte Ed25519 private `seed`; returns 64-byte signature."""
    if len(seed) != 32:
        raise ValueError("Ed25519 private seed must be exactly 32 bytes.")
    h = _sha512(seed)
    a = _clamp_scalar(h[:32])
    prefix = h[32:]
    pk = _encode_point(_scalar_mult(_BASE_EXT, a))

    r_int = int.from_bytes(_sha512(prefix + message), "little") % _L
    r_point = _encode_point(_scalar_mult(_BASE_EXT, r_int))
    k_int = int.from_bytes(_sha512(r_point + pk + message), "little") % _L
    s_int = (r_int + k_int * a) % _L
    return r_point + s_int.to_bytes(32, "little")


def verify(public_key: bytes, message: bytes, signature: bytes) -> bool:
    """Verify 64-byte Ed25519 `signature` over `message` against 32-byte `public_key`."""
    if len(public_key) != 32 or len(signature) != 64:
        return False
    r_bytes = signature[:32]
    s_int = int.from_bytes(signature[32:], "little")
    if s_int >= _L:
        return False
    try:
        a_pt = _decode_point(public_key)
        r_pt = _decode_point(r_bytes)
    except ValueError:
        return False
    k_int = int.from_bytes(_sha512(r_bytes + public_key + message), "little") % _L
    lhs = _scalar_mult(_BASE_EXT, s_int)
    rhs = _point_add(r_pt, _scalar_mult(a_pt, k_int))
    # Compare affine coordinates via constant projective cross-multiplication (or canonical encode)
    return _encode_point(lhs) == _encode_point(rhs)


def canonical_manifest_bytes(manifest: dict[str, Any]) -> bytes:
    """Canonical deterministic byte representation of an update manifest excluding `signature`."""
    payload = {k: v for k, v in manifest.items() if k != "signature"}
    body = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return MANIFEST_SIGN_DOMAIN + body


def sign_manifest(manifest: dict[str, Any], seed_hex: str) -> dict[str, Any]:
    """Return a copy of `manifest` signed with the hex-encoded 32-byte Ed25519 seed."""
    seed = bytes.fromhex(seed_hex.strip())
    pub = public_key_from_seed(seed)
    msg = canonical_manifest_bytes(manifest)
    sig = sign(seed, msg)
    out = {k: v for k, v in manifest.items() if k != "signature"}
    out["signature"] = {
        "alg": "Ed25519",
        "key_id": compute_key_id(pub),
        "sig_hex": sig.hex(),
    }
    return out


def verify_manifest_signature(manifest: dict[str, Any], public_key_hex: str) -> tuple[bool, str]:
    """Verify a manifest's embedded Ed25519 signature against `public_key_hex`.

    Returns `(ok, detail_message)`.
    """
    if not isinstance(manifest, dict):
        return False, "Invalid manifest object."
    pk_clean = str(public_key_hex or "").strip()
    if len(pk_clean) != 64:
        return False, "Client public key is not configured or invalid."
    try:
        pub = bytes.fromhex(pk_clean)
    except ValueError:
        return False, "Client public key hex is malformed."

    sig_obj = manifest.get("signature")
    if not isinstance(sig_obj, dict):
        return False, "Manifest is missing required Ed25519 signature block."
    if str(sig_obj.get("alg") or "") != "Ed25519":
        return False, f"Unsupported signature algorithm: {sig_obj.get('alg')!r}"

    expected_kid = compute_key_id(pub)
    got_kid = str(sig_obj.get("key_id") or "").strip()
    if got_kid and got_kid != expected_kid:
        return False, f"Signing key_id mismatch (expected {expected_kid}, got {got_kid})."

    sig_hex = str(sig_obj.get("sig_hex") or "").strip()
    if len(sig_hex) != 128:
        return False, "Invalid Ed25519 signature length."
    try:
        sig_bytes = bytes.fromhex(sig_hex)
    except ValueError:
        return False, "Malformed Ed25519 signature hex."

    msg = canonical_manifest_bytes(manifest)
    if not verify(pub, msg, sig_bytes):
        return False, "Ed25519 signature verification FAILED (manifest may be tampered)."
    return True, f"Ed25519 verified (key {expected_kid})"
