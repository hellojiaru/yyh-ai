"""Automated E2E & unit test suite for scripts/mod_subscriptions.py and launcher_api subs routes."""
from __future__ import annotations

import hashlib
import io
import json
import sys
import tempfile
import threading
import time
import urllib.request
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(SCRIPTS))

import mod_subscriptions as ms


def _build_valid_char_mod_bytes(mod_id: str = "test_fighter", pad_bytes: int = 260_000) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_STORED) as zf:
        zf.writestr(
            "character.json",
            json.dumps({"id": mod_id, "name": "Test Fighter", "version": "1.2"}, ensure_ascii=False),
        )
        zf.writestr("sprites/dummy.bin", b"\x11\x22\x33\x44" * (pad_bytes // 4))
    return buf.getvalue()


def _build_forbidden_rom_zip() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_STORED) as zf:
        zf.writestr("character.json", json.dumps({"id": "bad", "name": "Bad"}))
        zf.writestr("payload.bin", b"\x00" * 256 + b"SEGA MEGA DRIVE (C)SEGA 1994" + b"\x00" * 300)
    return buf.getvalue()


def test_proxy_normalization() -> None:
    assert ms.normalize_proxy_url("") == ""
    assert ms.normalize_proxy_url("   ") == ""
    assert ms.normalize_proxy_url("127.0.0.1:7890") == "http://127.0.0.1:7890"
    assert ms.normalize_proxy_url("http://127.0.0.1:7890") == "http://127.0.0.1:7890"
    assert ms.normalize_proxy_url("https://proxy.example.com:8443") == "https://proxy.example.com:8443"

    for bad in ("socks5://127.0.0.1:7891", "ftp://127.0.0.1:21", "http://127.0.0.1:99999", "http://bad host:7890"):
        try:
            ms.normalize_proxy_url(bad)
            raise AssertionError(f"Expected ValueError for proxy: {bad}")
        except ValueError:
            pass
    print("[PASS] test_proxy_normalization")


def test_range_resume_mirrors_security_and_feed() -> None:
    valid_zip = _build_valid_char_mod_bytes("resumable_hero", pad_bytes=300_000)
    valid_md5 = hashlib.md5(valid_zip).hexdigest().lower()
    valid_sha256 = hashlib.sha256(valid_zip).hexdigest().lower()
    bad_rom_zip = _build_forbidden_rom_zip()
    total_len = len(valid_zip)

    state = {
        "flaky_hits": 0,
        "flaky_ranges": [],
        "cross_hits": 0,
        "cross_ranges": [],
        "mirror_primary_hits": 0,
        "mirror_secondary_hits": 0,
        "proxy_seen": 0,
    }

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            pass

        def _send_range_payload(self, data: bytes, *, cut_after: int | None = None) -> None:
            rng = self.headers.get("Range")
            start = 0
            if rng and rng.startswith("bytes="):
                spec = rng[6:].split("-", 1)[0].strip()
                if spec.isdigit():
                    start = int(spec)
                if start >= len(data):
                    self.send_response(416)
                    self.send_header("Content-Range", f"bytes */{len(data)}")
                    self.end_headers()
                    return
                chunk = data[start:]
                self.send_response(206)
                self.send_header("Content-Range", f"bytes {start}-{len(data) - 1}/{len(data)}")
                self.send_header("Content-Length", str(len(chunk)))
                self.send_header("ETag", '"yyh-test-etag-1"')
                self.end_headers()
            else:
                chunk = data
                self.send_response(200)
                self.send_header("Content-Length", str(len(chunk)))
                self.send_header("ETag", '"yyh-test-etag-1"')
                self.end_headers()

            if cut_after is not None and len(chunk) > cut_after:
                self.wfile.write(chunk[:cut_after])
                self.wfile.flush()
                # Prematurely close socket to simulate flaky cross-border TCP drop!
                self.close_connection = True
                return
            self.wfile.write(chunk)

        def do_GET(self):
            # Support HTTP proxy request form (full URL in self.path)
            if self.path.startswith("http://"):
                state["proxy_seen"] += 1
                parsed = urllib.request.urlparse(self.path)
                path = parsed.path
            else:
                path = self.path

            if path == "/flaky.yyhchar":
                state["flaky_hits"] += 1
                state["flaky_ranges"].append(self.headers.get("Range") or "")
                # Drop after 110 KB on attempts 1 & 2, finish cleanly on attempt 3
                cut = 110_000 if state["flaky_hits"] <= 2 else None
                self._send_range_payload(valid_zip, cut_after=cut)
                return

            if path == "/cross_retry.yyhchar":
                state["cross_hits"] += 1
                state["cross_ranges"].append(self.headers.get("Range") or "")
                if state["cross_hits"] == 1:
                    # Send 120 KB then drop; subsequent attempts inside call 1 return 503
                    self._send_range_payload(valid_zip, cut_after=120_000)
                elif state["cross_hits"] <= 3:
                    self.send_response(503)
                    self.end_headers()
                else:
                    self._send_range_payload(valid_zip, cut_after=None)
                return

            if path == "/mirror_bad.yyhchar":
                state["mirror_primary_hits"] += 1
                self.send_response(503)
                self.end_headers()
                return

            if path == "/mirror_good.yyhchar":
                state["mirror_secondary_hits"] += 1
                self._send_range_payload(valid_zip)
                return

            if path == "/bad_rom.yyhchar":
                self._send_range_payload(bad_rom_zip)
                return

            if path == "/unsafe_redirect.yyhchar":
                self.send_response(302)
                self.send_header("Location", "http://example.com/downgraded.zip")
                self.end_headers()
                return

            if path == "/feed.json":
                base = f"http://127.0.0.1:{srv.server_port}"
                payload = {
                    "schema_version": 1,
                    "source_name": "CN Community Mirror Feed",
                    "packs": [
                        {
                            "id": "resumable_hero",
                            "name": "Resumable Hero",
                            "type": "char_mod",
                            "version": "1.2",
                            "author": "Community",
                            "thumb": f"{base}/thumb.png",
                            "download_url": f"{base}/mirror_bad.yyhchar",
                            "mirrors": [
                                {"url": f"{base}/mirror_good.yyhchar", "label": "CNB Mirror"},
                                f"{base}/mirror_good.yyhchar",  # duplicate should be deduped
                            ],
                            "md5": valid_md5,
                            "sha256": valid_sha256,
                            "size_bytes": total_len,
                        }
                    ],
                }
                raw = json.dumps(payload).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
                return

            self.send_response(404)
            self.end_headers()

    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    base = f"http://127.0.0.1:{srv.server_port}"

    try:
        # 1. Single-call mid-stream TCP drop -> Range resume -> MD5/SHA256 pass
        statuses: list[dict] = []
        tmp_p, kind, raw_bytes = ms.download_and_inspect_mod_archive(
            f"{base}/flaky.yyhchar",
            expected_md5=valid_md5,
            expected_sha256=valid_sha256,
            status_cb=statuses.append,
            max_retries=3,
        )
        try:
            assert kind == "char_mod"
            assert raw_bytes == valid_zip
            assert state["flaky_hits"] == 3, state
            assert state["flaky_ranges"][1] == "bytes=110000-", state["flaky_ranges"]
            assert state["flaky_ranges"][2] == "bytes=220000-", state["flaky_ranges"]
            assert any(s.get("resumed") for s in statuses), "Expected resumed=True telemetry"
        finally:
            tmp_p.unlink(missing_ok=True)
        print("[PASS] test_midstream_range_resume")

        # 2. Cross-invocation persistent .part resume (simulating user clicking 'Retry' after timeout!)
        with tempfile.TemporaryDirectory() as cache_dir:
            cd = Path(cache_dir)
            try:
                ms.download_and_inspect_mod_archive(
                    f"{base}/cross_retry.yyhchar",
                    expected_sha256=valid_sha256,
                    max_retries=2,
                    resume_cache_dir=cd,
                )
                raise AssertionError("First call should fail after 503 retries")
            except RuntimeError:
                pass
            parts = list(cd.glob("mod_*.part"))
            assert len(parts) == 1 and parts[0].stat().st_size == 120_000, f"Unexpected part files: {parts}"

            # Second call resumes directly from 120_000 bytes!
            tmp_p2, kind2, raw2 = ms.download_and_inspect_mod_archive(
                f"{base}/cross_retry.yyhchar",
                expected_sha256=valid_sha256,
                max_retries=2,
                resume_cache_dir=cd,
            )
            try:
                assert kind2 == "char_mod" and raw2 == valid_zip
                assert "bytes=120000-" in state["cross_ranges"], state["cross_ranges"]
                assert not list(cd.glob("mod_*.part")), "Part file should be cleaned after success"
            finally:
                tmp_p2.unlink(missing_ok=True)
        print("[PASS] test_cross_invocation_part_resume")

        # 3. feed.json with mirrors + automatic failover from primary 503 to mirror #2
        feed = ms.fetch_subscription_feed(f"{base}/feed.json")
        assert feed["source_type"] == "json_feed"
        assert len(feed["items"]) == 1
        it = feed["items"][0]
        assert it["thumb"] == f"{base}/thumb.png"
        assert it["mirrors"] == [f"{base}/mirror_good.yyhchar"], it["mirrors"]

        mirror_events: list[dict] = []
        tmp_p3, kind3, raw3 = ms.download_and_inspect_mod_archive(
            it["download_url"],
            mirror_urls=it["mirrors"],
            expected_md5=it["md5"],
            expected_sha256=it["sha256"],
            status_cb=mirror_events.append,
            max_retries=1,
        )
        try:
            assert kind3 == "char_mod" and raw3 == valid_zip
            assert state["mirror_primary_hits"] >= 1
            assert state["mirror_secondary_hits"] == 1
            assert any(e.get("stage") == "failover" for e in mirror_events)
        finally:
            tmp_p3.unlink(missing_ok=True)
        print("[PASS] test_feed_json_and_mirror_failover")

        # 4. Security check: ROM header inside archive MUST NOT failover to another mirror
        try:
            ms.download_and_inspect_mod_archive(
                f"{base}/bad_rom.yyhchar",
                mirror_urls=[f"{base}/mirror_good.yyhchar"],
                max_retries=1,
            )
            raise AssertionError("Expected ArchiveSecurityError for ROM header")
        except ms.ArchiveSecurityError:
            pass
        assert state["mirror_secondary_hits"] == 1, "Security rejection must not bypass to fallback mirror"
        print("[PASS] test_security_rejection_no_bypass")

        # 5. Safe redirect check: downgrading redirect to external http:// must be blocked
        try:
            ms.download_and_inspect_mod_archive(f"{base}/unsafe_redirect.yyhchar", max_retries=1)
            raise AssertionError("Expected ValueError blocking downgrade redirect")
        except ValueError as ve:
            assert "https://" in str(ve) or "安全限制" in str(ve)
        print("[PASS] test_safe_redirect_blocks_http_downgrade")

        # 6. Explicit HTTP proxy routing test
        feed_via_proxy = ms.fetch_subscription_feed(f"{base}/feed.json", proxy_url=f"127.0.0.1:{srv.server_port}")
        assert len(feed_via_proxy["items"]) == 1
        assert state["proxy_seen"] >= 1, "Expected request to route through configured HTTP proxy"
        print("[PASS] test_explicit_http_proxy_routing")

    finally:
        srv.shutdown()
        srv.server_close()


def test_gamebanana_concurrent_fetch_and_cache() -> None:
    ms.clear_feed_cache()
    call_count = {"n": 0}
    lock = threading.Lock()

    def fake_get_json(url: str, timeout: int = 18, *, proxy_url: str = "", max_retries: int = 2):
        with lock:
            call_count["n"] += 1
        time.sleep(0.12)
        if "/Subfeed" in url:
            return {"_aRecords": [{"_sModelName": "Mod", "_bHasFiles": True, "_idRow": 100 + i} for i in range(12)]}
        if "/Game/" in url and "/ProfilePage" in url:
            return {"_sName": "Yu Yu Hakusho: Makyo Toitsusen"}
        if "/Mod/" in url:
            mid = int(url.split("/Mod/")[1].split("/")[0])
            return {
                "_idRow": mid,
                "_sName": f"Mod {mid}",
                "_sVersion": "1.0",
                "_aSubmitter": {"_sName": "Author"},
                "_aFiles": [
                    {
                        "_sFile": f"mod_{mid}.yyhchar",
                        "_sDownloadUrl": f"https://gamebanana.com/dl/{mid}",
                        "_nFilesize": 1024,
                        "_sMd5Checksum": "0" * 32,
                    }
                ],
            }
        raise AssertionError(f"Unexpected URL: {url}")

    with mock.patch.object(ms, "_http_get_json", side_effect=fake_get_json):
        t0 = time.monotonic()
        res1 = ms.fetch_subscription_feed("https://gamebanana.com/games/26581")
        dt1 = time.monotonic() - t0
        assert res1["source_name"] == "GB · Yu Yu Hakusho: Makyo Toitsusen"
        assert [it["uid"] for it in res1["items"]] == [f"gb_mod_{100 + i}" for i in range(12)]
        # 12 profiles @ 120ms serial would take >= 1.56s; with 6 workers should take ~0.36-0.7s
        assert dt1 < 1.15, f"Expected concurrent speedup, took {dt1:.2f}s"
        first_calls = call_count["n"]
        assert first_calls == 14  # 1 subfeed + 1 game meta + 12 mod profiles

        # Second fetch without force_refresh reuses profile + game meta cache (only 1 subfeed call!)
        res2 = ms.fetch_subscription_feed("https://gamebanana.com/games/26581", force_refresh=False)
        assert len(res2["items"]) == 12
        assert call_count["n"] == first_calls + 1, f"Expected cache hit, calls={call_count['n']}"

        # Force refresh bypasses cache
        res3 = ms.fetch_subscription_feed("https://gamebanana.com/games/26581", force_refresh=True)
        assert len(res3["items"]) == 12
        assert call_count["n"] == first_calls + 1 + 14
    print(f"[PASS] test_gamebanana_concurrent_fetch_and_cache (12 mods fetched in {dt1:.2f}s)")


def test_launcher_api_subs_e2e() -> None:
    import play_vs_ai as pva
    import launcher_api as la

    zip_bytes = _build_valid_char_mod_bytes("demo_e2e_char", pad_bytes=80_000)

    class MockModSrv(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            if self.path == "/feed.json":
                b = f"http://127.0.0.1:{mod_srv.server_port}"
                raw = json.dumps({
                    "source_name": "CN Mirror Demo",
                    "packs": [{
                        "id": "demo_e2e_char",
                        "name": "Demo E2E Fighter",
                        "type": "char_mod",
                        "download_url": f"{b}/fail.yyhchar",
                        "mirrors": [f"{b}/good.yyhchar"],
                    }],
                }).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
            elif self.path == "/fail.yyhchar":
                self.send_response(503)
                self.end_headers()
            elif self.path == "/good.yyhchar":
                self.send_response(200)
                self.send_header("Content-Length", str(len(zip_bytes)))
                self.end_headers()
                self.wfile.write(zip_bytes)
            else:
                self.send_response(404)
                self.end_headers()

    mod_srv = ThreadingHTTPServer(("127.0.0.1", 0), MockModSrv)
    threading.Thread(target=mod_srv.serve_forever, daemon=True).start()

    try:
        with tempfile.TemporaryDirectory() as td:
            tmp_settings = Path(td) / "user_settings.json"
            with mock.patch.object(pva, "SETTINGS_PATH", tmp_settings), \
                 mock.patch.object(pva, "install_char_mod_bytes_launcher", return_value={"id": "demo_e2e_char", "name": "Demo E2E"}), \
                 mock.patch.object(la.UnifiedLauncherController, "_start_background_warmup", lambda self: None):
                ctrl = la.UnifiedLauncherController("testtok")
                srv_holder: dict = {}
                handler = la.make_handler(ctrl, srv_holder)
                api_srv = ThreadingHTTPServer(("127.0.0.1", 0), handler)
                srv_holder["server"] = api_srv
                threading.Thread(target=api_srv.serve_forever, daemon=True).start()
                api_base = f"http://127.0.0.1:{api_srv.server_port}"

                try:
                    def post(path: str, data: dict):
                        req = urllib.request.Request(
                            api_base + path,
                            data=json.dumps(data).encode("utf-8"),
                            headers={"Content-Type": "application/json", "X-YYH-Token": "testtok"},
                            method="POST",
                        )
                        try:
                            with urllib.request.urlopen(req, timeout=10) as r:
                                return r.status, json.loads(r.read().decode("utf-8"))
                        except urllib.error.HTTPError as he:
                            return he.code, json.loads(he.read().decode("utf-8"))

                    def get(path: str):
                        req = urllib.request.Request(api_base + path, headers={"X-YYH-Token": "testtok"})
                        with urllib.request.urlopen(req, timeout=10) as r:
                            return r.status, json.loads(r.read().decode("utf-8"))

                    # 1. Proxy validation + persistence + clear
                    code, r = post("/api/v1/mods/subs/proxy", {"proxy_url": "socks5://127.0.0.1:7891"})
                    assert code == 400 and not r["ok"], (code, r)
                    code, r = post("/api/v1/mods/subs/proxy", {"proxy_url": "127.0.0.1:7890"})
                    assert code == 200 and r["mod_download_proxy"] == "http://127.0.0.1:7890", (code, r)
                    assert ctrl._load_normalized_settings()["mod_download_proxy"] == "http://127.0.0.1:7890"
                    code, r = post("/api/v1/mods/subs/proxy", {"proxy_url": ""})
                    assert code == 200 and r["mod_download_proxy"] == "", (code, r)

                    # 2. Add & fetch feed concurrently
                    feed_url = f"http://127.0.0.1:{mod_srv.server_port}/feed.json"
                    code, r = post("/api/v1/mods/subs/add", {"url": feed_url})
                    assert code == 200 and len(r["subscriptions"]) == 1
                    code, r = post("/api/v1/mods/subs/fetch", {"force": True})
                    assert code == 200 and r["feeds"][0]["ok"] and len(r["feeds"][0]["items"]) == 1
                    it = r["feeds"][0]["items"][0]
                    assert len(it["mirrors"]) == 1

                    # 3. Download with automatic mirror failover via HTTP API
                    code, r = post(
                        "/api/v1/mods/subs/download",
                        {"item": it, "file_url": it["download_url"], "mirror_urls": it["mirrors"]},
                    )
                    assert code == 200 and r["ok"]
                    dl = {}
                    for _ in range(80):
                        _, st = get("/api/v1/status")
                        dl = st["download"]
                        if not dl["active"]:
                            break
                        time.sleep(0.1)
                    assert dl.get("done") and dl.get("mirror_idx") == 2 and dl.get("mirror_total") == 2, dl

                    # 4. Verify sub_installed_records survived settings reload
                    reloaded = ctrl._load_normalized_settings()
                    assert it["uid"] in reloaded["sub_installed_records"], reloaded["sub_installed_records"]
                finally:
                    api_srv.shutdown()
                    api_srv.server_close()
    finally:
        mod_srv.shutdown()
        mod_srv.server_close()
    print("[PASS] test_launcher_api_subs_e2e")


def main() -> None:
    test_proxy_normalization()
    test_range_resume_mirrors_security_and_feed()
    test_gamebanana_concurrent_fetch_and_cache()
    test_launcher_api_subs_e2e()
    print("\nALL MOD SUBSCRIPTION ENGINE TESTS PASSED!")


if __name__ == "__main__":
    main()
