# Copyright (c) 2026 hellojiaru (暴走的回车 | Runaway Enter Key)
# Licensed under the YYH-AI Non-Commercial Source-Available License v1.0
# See LICENSE in the repository root — Free for personal non-commercial use; commercial use,
# third-party platform/lobby integration, and rebranded redistribution are prohibited.
"""Concurrency-Safe Project Storage, Content Revisions, 3-Way Merge, Snapshots & Review Persistence.

Shared across Character Studio, HD Pack Studio, and Stage Studio to guarantee:
  1. Cross-process + cross-thread per-project write locking (`project_write_lock`).
  2. Atomic same-directory temp write + fsync + validate + `os.replace` (`atomic_write_bytes`, `atomic_write_json`).
  3. Deterministic content revision fingerprints (`r{seq}-{hash8}`) covering exported JSON + binary assets,
     strictly excluding `build/`, `.studio_meta/`, snapshots, review records, and timestamps.
  4. Structured 3-way merge (`three_way_merge`) that merges disjoint UI & SDK edits cleanly and surfaces
     explicit HTTP 409 conflict diffs on same-field or delete-vs-edit collisions.
  5. Deduplicated content-addressed snapshots & rollback (`create_snapshot`, `restore_snapshot`) that
     always advance to a fresh revision and never leak into `.yyhchar` / `.yyhpack` / `.yyhstage` packages.
"""
from __future__ import annotations

import contextlib
import copy
import hashlib
import json
import os
import shutil
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Callable, Iterator

if os.name == "nt":
    import msvcrt
else:
    import fcntl

META_DIR_NAME = ".studio_meta"
LOCK_FILE_NAME = ".studio_write.lock"
MAX_REV_CACHE = 40

# Volatile keys ignored when computing content hash or 3-way merge diffs
VOLATILE_TOP_KEYS = {"updated_at", "revision", "revision_seq", "content_hash"}

_THREAD_LOCKS_GUARD = threading.Lock()
_THREAD_LOCKS: dict[str, threading.RLock] = {}
_THREAD_LOCK_STATE = threading.local()


def _get_thread_lock(key: str) -> threading.RLock:
    with _THREAD_LOCKS_GUARD:
        lk = _THREAD_LOCKS.get(key)
        if lk is None:
            lk = threading.RLock()
            _THREAD_LOCKS[key] = lk
        return lk


@contextlib.contextmanager
def project_write_lock(pdir: Path, timeout_sec: float = 15.0) -> Iterator[None]:
    """Acquire BOTH an in-process re-entrant RLock and an OS-level cross-process file lock for `pdir`.

    Re-entrant calls on the SAME thread increment a local depth counter without reopening
    the Windows byte-range lock (preventing self-deadlock when a route handler wraps
    `save_project_json`).
    """
    pdir.mkdir(parents=True, exist_ok=True)
    resolved = str(pdir.resolve())
    tlock = _get_thread_lock(resolved)
    lock_path = pdir / LOCK_FILE_NAME
    deadline = time.monotonic() + max(0.5, float(timeout_sec))

    with tlock:
        held: dict[str, int] = getattr(_THREAD_LOCK_STATE, "held", None)
        if held is None:
            held = {}
            _THREAD_LOCK_STATE.held = held
        if held.get(resolved, 0) > 0:
            held[resolved] += 1
            try:
                yield
            finally:
                held[resolved] -= 1
            return

        fh = open(lock_path, "a+b")
        try:
            fh.seek(0, os.SEEK_END)
            if fh.tell() == 0:
                fh.write(b"0")
                fh.flush()
            locked = False
            while not locked:
                try:
                    if os.name == "nt":
                        fh.seek(0)
                        msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
                    else:
                        fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                    locked = True
                except OSError:
                    if time.monotonic() >= deadline:
                        raise TimeoutError(f"等待工程写锁超时 ({timeout_sec}s): {pdir.name}")
                    time.sleep(0.015)
            held[resolved] = 1
            try:
                yield
            finally:
                held[resolved] = max(0, held.get(resolved, 1) - 1)
                if held[resolved] == 0:
                    held.pop(resolved, None)
                try:
                    if os.name == "nt":
                        fh.seek(0)
                        msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
                    else:
                        fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
                except OSError:
                    pass
        finally:
            try:
                fh.close()
            except OSError:
                pass


def atomic_write_bytes(path: Path, data: bytes) -> None:
    """Write `data` to a same-directory temp file, fsync, and atomically replace `path`."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.parent / f".{path.name}.{os.getpid()}.{threading.get_ident()}.{uuid.uuid4().hex[:8]}.tmp"
    try:
        with open(tmp, "wb") as f:
            f.write(data)
            f.flush()
            try:
                os.fsync(f.fileno())
            except OSError:
                pass
        # On Windows, a concurrent reader thread (e.g., HTTP static/JSON read) can momentarily hold
        # a handle to `path`, causing `os.replace` to raise PermissionError (WinError 5 / 32).
        # Retry briefly with backoff before giving up.
        last_exc: BaseException | None = None
        for attempt in range(12):
            try:
                os.replace(tmp, path)
                last_exc = None
                break
            except PermissionError as exc:
                last_exc = exc
                time.sleep(min(0.05, 0.005 * (attempt + 1)))
            except OSError as exc:
                if getattr(exc, "winerror", None) in (5, 32):
                    last_exc = exc
                    time.sleep(min(0.05, 0.005 * (attempt + 1)))
                else:
                    raise
        if last_exc is not None:
            raise last_exc
    except BaseException:
        try:
            if tmp.exists():
                tmp.unlink()
        except OSError:
            pass
        raise


def atomic_write_json(path: Path, payload: Any, *, indent: int = 2) -> None:
    """Serialize JSON, validate round-trip parseability, and write atomically."""
    text = json.dumps(payload, ensure_ascii=False, indent=indent)
    # Validate JSON integrity before replacing target
    json.loads(text)
    atomic_write_bytes(path, text.encode("utf-8"))


def meta_dir(pdir: Path) -> Path:
    return pdir / META_DIR_NAME


def _strip_volatile(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {k: v for k, v in obj.items() if k not in VOLATILE_TOP_KEYS}
    return obj


def _canonical_json_bytes(obj: Any) -> bytes:
    clean = _strip_volatile(obj)
    return json.dumps(clean, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _hash_files_incremental(pdir: Path, rel_paths: list[str]) -> list[tuple[str, str]]:
    """Compute SHA-256 for each relative file path using an mtime+size cache under `.studio_meta`."""
    mdir = meta_dir(pdir)
    cache_path = mdir / "hash_cache.json"
    cache: dict[str, dict[str, Any]] = {}
    if cache_path.is_file():
        try:
            cache = json.loads(cache_path.read_text(encoding="utf-8"))
        except Exception:
            cache = {}

    results: list[tuple[str, str]] = []
    cache_dirty = False
    seen_keys: set[str] = set()
    for rel in sorted(set(rel_paths)):
        fp = pdir / rel
        if not fp.is_file():
            continue
        seen_keys.add(rel)
        try:
            st = fp.stat()
        except OSError:
            continue
        ent = cache.get(rel)
        if ent and ent.get("size") == st.st_size and ent.get("mtime_ns") == st.st_mtime_ns and ent.get("sha256"):
            digest = str(ent["sha256"])
        else:
            h = hashlib.sha256()
            with open(fp, "rb") as f:
                while True:
                    chunk = f.read(65536)
                    if not chunk:
                        break
                    h.update(chunk)
            digest = h.hexdigest()
            cache[rel] = {"size": st.st_size, "mtime_ns": st.st_mtime_ns, "sha256": digest}
            cache_dirty = True
        results.append((rel, digest))

    stale = [k for k in list(cache.keys()) if k not in seen_keys]
    if stale:
        for k in stale:
            cache.pop(k, None)
        cache_dirty = True

    if cache_dirty:
        try:
            mdir.mkdir(parents=True, exist_ok=True)
            atomic_write_json(cache_path, cache, indent=0)
        except Exception:
            pass
    return results


def compute_content_hash(pdir: Path, config_obj: dict[str, Any], asset_rel_paths: list[str]) -> str:
    """Compute a deterministic SHA-256 fingerprint over normalized config JSON + exported binary assets."""
    h = hashlib.sha256()
    h.update(b"CFG:")
    h.update(_canonical_json_bytes(config_obj))
    for rel, fhash in _hash_files_incremental(pdir, asset_rel_paths):
        h.update(b"\nFILE:")
        h.update(rel.encode("utf-8"))
        h.update(b"=")
        h.update(fhash.encode("ascii"))
    return h.hexdigest()


def _rev_state_path(pdir: Path) -> Path:
    return meta_dir(pdir) / "rev_state.json"


def _rev_cache_dir(pdir: Path) -> Path:
    return meta_dir(pdir) / "rev_cache"


def _load_rev_state(pdir: Path) -> dict[str, Any]:
    rp = _rev_state_path(pdir)
    if rp.is_file():
        try:
            d = json.loads(rp.read_text(encoding="utf-8"))
            if isinstance(d, dict) and "seq" in d and "content_hash" in d:
                return d
        except Exception:
            pass
    return {}


def _cache_revision_config(pdir: Path, revision: str, config_obj: dict[str, Any]) -> None:
    """Store stripped config JSON snapshot for `revision` to support reliable server-side 3-way merge."""
    cdir = _rev_cache_dir(pdir)
    try:
        cdir.mkdir(parents=True, exist_ok=True)
        fp = cdir / f"{revision}.json"
        if not fp.is_file():
            atomic_write_json(fp, _strip_volatile(config_obj), indent=0)
        # Prune oldest cache entries beyond MAX_REV_CACHE
        entries = sorted(cdir.glob("*.json"), key=lambda p: p.stat().st_mtime)
        if len(entries) > MAX_REV_CACHE:
            for old in entries[: len(entries) - MAX_REV_CACHE]:
                try:
                    old.unlink()
                except OSError:
                    pass
    except Exception:
        pass


def load_cached_revision_config(pdir: Path, revision: str) -> dict[str, Any] | None:
    if not revision:
        return None
    fp = _rev_cache_dir(pdir) / f"{revision}.json"
    if fp.is_file():
        try:
            return json.loads(fp.read_text(encoding="utf-8"))
        except Exception:
            return None
    return None


def sync_project_revision(
    pdir: Path,
    config_obj: dict[str, Any],
    asset_rel_paths: list[str],
    *,
    force_bump: bool = False,
) -> dict[str, Any]:
    """Compute or advance the project's deterministic revision `r{seq}-{hash8}`.

    - Reading/viewing reports does NOT bump revision when content is unchanged.
    - Any external or API edit to JSON or binary assets automatically advances `seq`.
    - `force_bump=True` (used by snapshot rollback) guarantees a brand-new revision even when restoring older bytes.
    """
    chash = compute_content_hash(pdir, config_obj, asset_rel_paths)
    cur = _load_rev_state(pdir)
    if cur and cur.get("content_hash") == chash and not force_bump:
        rev = str(cur.get("revision") or f"r{int(cur.get('seq', 1))}-{chash[:8]}")
        _cache_revision_config(pdir, rev, config_obj)
        return {
            "revision": rev,
            "seq": int(cur.get("seq", 1)),
            "content_hash": chash,
            "updated_at": cur.get("updated_at") or time.strftime("%Y-%m-%d %H:%M:%S"),
        }

    next_seq = int(cur.get("seq", 0)) + 1 if cur else 1
    rev = f"r{next_seq}-{chash[:8]}"
    state = {
        "revision": rev,
        "seq": next_seq,
        "content_hash": chash,
        "updated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    try:
        meta_dir(pdir).mkdir(parents=True, exist_ok=True)
        atomic_write_json(_rev_state_path(pdir), state, indent=2)
        _cache_revision_config(pdir, rev, config_obj)
    except Exception:
        pass
    return state


# =============================================================================
# Structured 3-Way Merge (JSON configs with keyed arrays & animation keyframes)
# =============================================================================
class RevisionConflictError(Exception):
    """Raised when concurrent edits collide on the same field or stale baseline cannot merge."""

    def __init__(
        self,
        message: str,
        *,
        current_revision: str,
        base_revision: str | None,
        conflicts: list[dict[str, Any]],
        server_project: dict[str, Any] | None = None,
        reason: str = "field_conflict",
    ) -> None:
        super().__init__(message)
        self.current_revision = current_revision
        self.base_revision = base_revision
        self.conflicts = conflicts
        self.server_project = server_project
        self.reason = reason

    def to_response_dict(self) -> dict[str, Any]:
        return {
            "ok": False,
            "conflict": True,
            "reason": self.reason,
            "error": str(self),
            "current_revision": self.current_revision,
            "base_revision": self.base_revision,
            "conflicts": self.conflicts,
            "server_project": self.server_project,
        }

    def to_dict(self) -> dict[str, Any]:
        return self.to_response_dict()


_KEYED_LIST_FIELDS: dict[str, str] = {
    "hitboxes": "id",
    "voices": "slot",
    "gimmicks": "id",
    "poses": "pose_id",
}


def _merge_keyed_list(
    base_list: list[dict[str, Any]],
    ours_list: list[dict[str, Any]],
    theirs_list: list[dict[str, Any]],
    key_field: str,
    path: str,
    conflicts: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    b_map = {str(it.get(key_field)): it for it in base_list if isinstance(it, dict) and key_field in it}
    o_map = {str(it.get(key_field)): it for it in ours_list if isinstance(it, dict) and key_field in it}
    t_map = {str(it.get(key_field)): it for it in theirs_list if isinstance(it, dict) and key_field in it}

    order: list[str] = []
    for lst in (theirs_list, ours_list):
        for it in lst:
            if isinstance(it, dict) and key_field in it:
                k = str(it.get(key_field))
                if k not in order:
                    order.append(k)

    out: list[dict[str, Any]] = []
    for k in order:
        in_b = k in b_map
        in_o = k in o_map
        in_t = k in t_map
        sub_path = f"{path}[{key_field}={k}]"
        if in_o and in_t:
            if in_b:
                out.append(_merge_node(b_map[k], o_map[k], t_map[k], sub_path, conflicts))
            elif o_map[k] == t_map[k]:
                out.append(copy.deepcopy(o_map[k]))
            else:
                conflicts.append({"path": sub_path, "base": None, "local": o_map[k], "server": t_map[k]})
                out.append(copy.deepcopy(t_map[k]))
        elif in_o and not in_t:
            if not in_b:
                # Added locally
                out.append(copy.deepcopy(o_map[k]))
            elif o_map[k] == b_map[k]:
                # Deleted on server, untouched locally -> honor delete
                pass
            else:
                # Delete vs edit conflict
                conflicts.append({"path": sub_path, "base": b_map[k], "local": o_map[k], "server": None, "kind": "delete_vs_edit"})
        elif in_t and not in_o:
            if not in_b:
                # Added on server
                out.append(copy.deepcopy(t_map[k]))
            elif t_map[k] == b_map[k]:
                # Deleted locally, untouched on server -> honor delete
                pass
            else:
                conflicts.append({"path": sub_path, "base": b_map[k], "local": None, "server": t_map[k], "kind": "delete_vs_edit"})
                out.append(copy.deepcopy(t_map[k]))
    return out


def _merge_node(base: Any, ours: Any, theirs: Any, path: str, conflicts: list[dict[str, Any]]) -> Any:
    if ours == base:
        return copy.deepcopy(theirs)
    if theirs == base:
        return copy.deepcopy(ours)
    if ours == theirs:
        return copy.deepcopy(ours)

    # Dict merge
    if isinstance(base, dict) and isinstance(ours, dict) and isinstance(theirs, dict):
        merged: dict[str, Any] = {}
        all_keys = list(dict.fromkeys([*theirs.keys(), *ours.keys(), *base.keys()]))
        for k in all_keys:
            if k in VOLATILE_TOP_KEYS and not path:
                continue
            sub_path = f"{path}.{k}" if path else str(k)
            in_b = k in base
            in_o = k in ours
            in_t = k in theirs
            if in_o and in_t:
                if in_b:
                    merged[k] = _merge_node(base[k], ours[k], theirs[k], sub_path, conflicts)
                elif ours[k] == theirs[k]:
                    merged[k] = copy.deepcopy(ours[k])
                elif isinstance(ours[k], dict) and isinstance(theirs[k], dict):
                    merged[k] = _merge_node({}, ours[k], theirs[k], sub_path, conflicts)
                else:
                    conflicts.append({"path": sub_path, "base": None, "local": ours[k], "server": theirs[k]})
                    merged[k] = copy.deepcopy(theirs[k])
            elif in_o and not in_t:
                if not in_b:
                    merged[k] = copy.deepcopy(ours[k])
                elif ours[k] == base[k]:
                    pass  # Server deleted cleanly
                else:
                    conflicts.append({"path": sub_path, "base": base[k], "local": ours[k], "server": None, "kind": "delete_vs_edit"})
            elif in_t and not in_o:
                if not in_b:
                    merged[k] = copy.deepcopy(theirs[k])
                elif theirs[k] == base[k]:
                    pass  # Client deleted cleanly
                else:
                    conflicts.append({"path": sub_path, "base": base[k], "local": None, "server": theirs[k], "kind": "delete_vs_edit"})
                    merged[k] = copy.deepcopy(theirs[k])
        return merged

    # Keyed list merge (hitboxes, voices, gimmicks, poses)
    leaf = path.rsplit(".", 1)[-1]
    if (
        leaf in _KEYED_LIST_FIELDS
        and isinstance(base, list)
        and isinstance(ours, list)
        and isinstance(theirs, list)
    ):
        key_f = _KEYED_LIST_FIELDS[leaf]
        if all(isinstance(x, dict) and key_f in x for x in (*base, *ours, *theirs)):
            return _merge_keyed_list(base, ours, theirs, key_f, path, conflicts)

    # Same-length animation keyframe list merge (compare field-by-field per keyframe index, NEVER blindly concat!)
    if (
        path.startswith("animations.")
        and isinstance(base, list)
        and isinstance(ours, list)
        and isinstance(theirs, list)
        and len(base) == len(ours) == len(theirs)
        and all(isinstance(x, dict) for x in (*base, *ours, *theirs))
    ):
        merged_kfs = []
        for idx in range(len(base)):
            merged_kfs.append(_merge_node(base[idx], ours[idx], theirs[idx], f"{path}[{idx}]", conflicts))
        return merged_kfs

    # Leaf / incompatible container conflict
    conflicts.append({
        "path": path or "<root>",
        "base": copy.deepcopy(base),
        "local": copy.deepcopy(ours),
        "server": copy.deepcopy(theirs),
    })
    return copy.deepcopy(theirs)


def three_way_merge(base: dict[str, Any], ours: dict[str, Any], theirs: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Perform a structured 3-way merge of `ours` onto `theirs` relative to `base`."""
    conflicts: list[dict[str, Any]] = []
    merged = _merge_node(_strip_volatile(base), _strip_volatile(ours), _strip_volatile(theirs), "", conflicts)
    return merged, conflicts


# =============================================================================
# Deduplicated Content-Addressed Snapshots & Rollback (Excluded from Exports!)
# =============================================================================
def _blobs_dir(pdir: Path) -> Path:
    return meta_dir(pdir) / "blobs"


def _snapshots_dir(pdir: Path) -> Path:
    return meta_dir(pdir) / "snapshots"


def _store_blob(pdir: Path, src_file: Path) -> str:
    raw = src_file.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    bdir = _blobs_dir(pdir)
    bdir.mkdir(parents=True, exist_ok=True)
    bpath = bdir / digest
    if not bpath.is_file():
        atomic_write_bytes(bpath, raw)
    return digest


def create_project_snapshot(
    pdir: Path,
    *,
    label: str,
    revision: str,
    config_rel_path: str,
    asset_rel_paths: list[str],
    note: str = "",
    source: str = "manual",
) -> dict[str, Any]:
    """Create a lightweight content-addressed snapshot inside `.studio_meta/snapshots/`."""
    with project_write_lock(pdir):
        snap_id = f"snap_{time.strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}"
        files_manifest: dict[str, str] = {}
        all_rels = sorted(set([config_rel_path, *asset_rel_paths]))
        for rel in all_rels:
            fp = pdir / rel
            if fp.is_file():
                files_manifest[rel] = _store_blob(pdir, fp)

        record = {
            "id": snap_id,
            "snapshot_id": snap_id,
            "label": str(label or "手动快照").strip(),
            "note": str(note or "").strip(),
            "source": str(source or "manual").strip(),
            "revision": revision,
            "created_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "config_rel_path": config_rel_path,
            "file_count": len(files_manifest),
            "files": files_manifest,
        }
        sdir = _snapshots_dir(pdir)
        sdir.mkdir(parents=True, exist_ok=True)
        atomic_write_json(sdir / f"{snap_id}.json", record, indent=2)
        return record


def list_project_snapshots(pdir: Path) -> list[dict[str, Any]]:
    sdir = _snapshots_dir(pdir)
    if not sdir.is_dir():
        return []
    out: list[dict[str, Any]] = []
    for fp in sorted(sdir.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True):
        try:
            d = json.loads(fp.read_text(encoding="utf-8"))
            sid_val = d.get("snapshot_id", fp.stem)
            out.append({
                "id": sid_val,
                "snapshot_id": sid_val,
                "label": d.get("label", fp.stem),
                "note": d.get("note", ""),
                "source": d.get("source", "manual"),
                "revision": d.get("revision", ""),
                "created_at": d.get("created_at", ""),
                "file_count": int(d.get("file_count", len(d.get("files") or {}))),
            })
        except Exception:
            continue
    return out


def restore_project_snapshot(
    pdir: Path,
    snapshot_id: str,
    *,
    current_revision: str,
    config_rel_path: str,
    current_asset_rel_paths: list[str],
    reload_config_fn: Callable[[], dict[str, Any]],
    list_assets_fn: Callable[[], list[str]],
    auto_backup: bool = True,
) -> dict[str, Any]:
    """Restore `snapshot_id` atomically, creating a safety backup first and advancing to a brand-new revision."""
    with project_write_lock(pdir):
        snap_path = _snapshots_dir(pdir) / f"{snapshot_id}.json"
        if not snap_path.is_file():
            raise FileNotFoundError(f"快照不存在: {snapshot_id}")
        snap = json.loads(snap_path.read_text(encoding="utf-8"))
        target_files: dict[str, str] = snap.get("files") or {}
        if not target_files:
            raise ValueError(f"快照 {snapshot_id} 不含可恢复文件")

        # Verify every blob exists before mutating anything
        bdir = _blobs_dir(pdir)
        for rel, digest in target_files.items():
            if not (bdir / digest).is_file():
                raise FileNotFoundError(f"快照内容块缺失: {rel} ({digest[:12]})")

        backup_snap = None
        if auto_backup:
            backup_snap = create_project_snapshot(
                pdir,
                label=f"恢复 {snap.get('label', snapshot_id)} 前自动备份",
                revision=current_revision,
                config_rel_path=config_rel_path,
                asset_rel_paths=current_asset_rel_paths,
            )

        # Remove tracked assets that did not exist in the target snapshot
        for rel in current_asset_rel_paths:
            if rel != config_rel_path and rel not in target_files:
                fp = pdir / rel
                if fp.is_file():
                    fp.unlink()

        # Atomically restore every snapshot file
        for rel, digest in target_files.items():
            dst = pdir / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            atomic_write_bytes(dst, (bdir / digest).read_bytes())

        restored_cfg = reload_config_fn()
        restored_assets = list_assets_fn()
        rev_info = sync_project_revision(pdir, restored_cfg, restored_assets, force_bump=True)

        return {
            "ok": True,
            "restored_snapshot_id": snapshot_id,
            "restored_from_revision": snap.get("revision"),
            "revision": rev_info["revision"],
            "new_revision": rev_info["revision"],
            "backup_snapshot_id": backup_snap["snapshot_id"] if backup_snap else None,
            "restored_files": len(target_files),
        }


def load_snapshot_record(pdir: Path, snapshot_id: str) -> tuple[dict[str, Any] | None, dict[str, Any] | None, str | None]:
    """Read snapshot manifest + main JSON config AND verify blob SHA-256 integrity.

    Returns `(record, config_dict, error_reason)`. Never silently falls back when missing or corrupted.
    """
    sid = str(snapshot_id or "").strip()
    if not sid:
        return None, None, "缺少基准快照 ID"
    snap_path = _snapshots_dir(pdir) / f"{sid}.json"
    if not snap_path.is_file():
        return None, None, f"基准快照文件缺失 ({sid})"
    try:
        snap = json.loads(snap_path.read_text(encoding="utf-8"))
        if not isinstance(snap, dict):
            return None, None, f"基准快照元数据损坏 ({sid})"
        cfg_rel = snap.get("config_rel_path") or "character.json"
        digest = (snap.get("files") or {}).get(cfg_rel)
        if not digest:
            return None, None, f"基准快照缺少配置清单 ({sid})"
        bpath = _blobs_dir(pdir) / str(digest)
        if not bpath.is_file():
            return None, None, f"基准快照内容块缺失 ({sid}, blob={str(digest)[:12]})"
        raw = bpath.read_bytes()
        actual_digest = hashlib.sha256(raw).hexdigest()
        if actual_digest != str(digest):
            return None, None, f"基准快照内容块校验失败 ({sid})"
        cfg = json.loads(raw.decode("utf-8"))
        if not isinstance(cfg, dict):
            return None, None, f"基准快照配置内容损坏 ({sid})"
        return snap, cfg, None
    except Exception as exc:
        return None, None, f"读取基准快照失败 ({sid}): {exc}"


def load_snapshot_config_json(pdir: Path, snapshot_id: str) -> dict[str, Any] | None:
    """Read the main JSON config captured in `snapshot_id` without mutating disk."""
    _, cfg, _ = load_snapshot_record(pdir, snapshot_id)
    return cfg


# =============================================================================
# Review / Feedback / Co-Creation State Persistence (Excluded from Exports!)
# =============================================================================
def _review_path(pdir: Path) -> Path:
    return meta_dir(pdir) / "review.json"


def _acceptance_path(pdir: Path) -> Path:
    return meta_dir(pdir) / "acceptance_latest.json"


def _acceptance_history_path(pdir: Path) -> Path:
    return meta_dir(pdir) / "acceptance_history.json"


def load_project_review(pdir: Path, current_revision: str | None = None) -> dict[str, Any]:
    rp = _review_path(pdir)
    default_rec: dict[str, Any] = {
        "status": "pending",
        "revision": current_revision,
        "approved_revision": None,
        "playtested_revision": None,
        "approved_items": [],
        "feedback_history": [],
        "active_round": None,
        "delivery": {
            "exported": False,
            "installed": False,
            "activated": False,
            "sha256": None,
            "verified_readback": False,
            "revision": None,
        },
        "updated_at": None,
    }
    if not rp.is_file():
        return default_rec
    try:
        data = json.loads(rp.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return default_rec
        out = {**default_rec, **data}
        deliv = dict(default_rec["delivery"])
        if isinstance(data.get("delivery"), dict):
            deliv.update(data["delivery"])
        out["delivery"] = deliv
        # Strict revision binding (L02 / L03): never carry approval, playtest, or delivery green lights across revisions!
        if current_revision:
            app_rev = out.get("approved_revision") or out.get("revision")
            if out.get("status") == "approved" and app_rev and app_rev != current_revision:
                out["stale_approval"] = True
                out["approved_revision"] = app_rev
                out["status"] = "pending"
            elif out.get("status") == "approved":
                out["approved_revision"] = current_revision
            out["playtested_current_revision"] = bool(
                out.get("playtested_revision") and out.get("playtested_revision") == current_revision
            )
            deliv_rev = deliv.get("revision")
            out["delivered_current_revision"] = bool(
                (deliv.get("exported") or deliv.get("installed") or deliv.get("activated"))
                and (not deliv_rev or deliv_rev == current_revision)
            )
        else:
            out["playtested_current_revision"] = bool(out.get("playtested_revision"))
            out["delivered_current_revision"] = bool(
                deliv.get("exported") or deliv.get("installed") or deliv.get("activated")
            )
        return out
    except Exception:
        return default_rec


def save_project_review(pdir: Path, patch: dict[str, Any], *, current_revision: str | None = None) -> dict[str, Any]:
    with project_write_lock(pdir):
        cur = load_project_review(pdir, current_revision=current_revision)
        for k, v in patch.items():
            if k == "delivery" and isinstance(v, dict):
                merged_deliv = dict(cur.get("delivery") or {})
                merged_deliv.update(v)
                if current_revision and any(v.get(dk) for dk in ("exported", "installed", "activated")):
                    merged_deliv["revision"] = current_revision
                cur["delivery"] = merged_deliv
            else:
                cur[k] = v
        if current_revision:
            cur["revision"] = current_revision
            if patch.get("status") == "approved":
                cur["approved_revision"] = current_revision
                cur["stale_approval"] = False
            elif patch.get("status") in ("pending", "needs_changes"):
                cur["stale_approval"] = False
            if patch.get("playtested") is True:
                cur["playtested_revision"] = current_revision
        cur["updated_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
        meta_dir(pdir).mkdir(parents=True, exist_ok=True)
        atomic_write_json(_review_path(pdir), cur, indent=2)
        return load_project_review(pdir, current_revision=current_revision)


def save_acceptance_report(pdir: Path, report: dict[str, Any]) -> None:
    """Persist latest acceptance report + rolling history under `.studio_meta/` (never bumps content revision)."""
    with project_write_lock(pdir):
        meta_dir(pdir).mkdir(parents=True, exist_ok=True)
        atomic_write_json(_acceptance_path(pdir), report, indent=2)
        hist: list[dict[str, Any]] = []
        hp = _acceptance_history_path(pdir)
        if hp.is_file():
            try:
                hist = json.loads(hp.read_text(encoding="utf-8"))
                if not isinstance(hist, list):
                    hist = []
            except Exception:
                hist = []
        summary_entry = {
            "run_id": report.get("run_id"),
            "revision": report.get("revision"),
            "timestamp": report.get("timestamp") or time.strftime("%Y-%m-%d %H:%M:%S"),
            "ok": report.get("ok"),
            "static_ok": report.get("static_ok"),
            "emulator_ok": report.get("emulator_ok"),
            "all_moves_passed": report.get("all_moves_passed"),
            "runtime_status": (report.get("runtime") or {}).get("status"),
            "backend": (report.get("runtime") or {}).get("backend"),
            "executed": (report.get("runtime") or {}).get("executed"),
            "planned": (report.get("runtime") or {}).get("planned"),
            "content_status": (report.get("content") or {}).get("status"),
        }
        hist.insert(0, summary_entry)
        atomic_write_json(hp, hist[:20], indent=2)


def load_latest_acceptance_report(pdir: Path, current_revision: str | None = None) -> dict[str, Any] | None:
    ap = _acceptance_path(pdir)
    if not ap.is_file():
        return None
    try:
        rep = json.loads(ap.read_text(encoding="utf-8"))
        if not isinstance(rep, dict):
            return None
        if current_revision and rep.get("revision") and rep.get("revision") != current_revision:
            rep["stale"] = True
            rep["current_revision"] = current_revision
            rep["ok"] = False
            if isinstance(rep.get("runtime"), dict) and rep["runtime"].get("status") == "pass":
                rep["runtime"] = {**rep["runtime"], "status": "stale", "stale_reason": "工程内容已变更，需对新版本复测"}
        else:
            rep["stale"] = False
        return rep
    except Exception:
        return None


def load_acceptance_history(pdir: Path) -> list[dict[str, Any]]:
    hp = _acceptance_history_path(pdir)
    if not hp.is_file():
        return []
    try:
        d = json.loads(hp.read_text(encoding="utf-8"))
        return d if isinstance(d, list) else []
    except Exception:
        return []
