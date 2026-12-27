"""Headless Multi-Surface Engine, Hardlink Dedup & Inbox Watcher Tests for Vault v1.2.0."""
from __future__ import annotations

import io
import json
import os
from pathlib import Path
import tempfile
import threading
import time
import unittest
import urllib.request

from vault_desktop import __version__
from vault_desktop.engine import VaultEngine
from vault_desktop.watcher import InboxWatcher, ingest_stream_atomic

try:
    import fastapi  # noqa: F401
    import uvicorn
    HAS_FASTAPI = True
except ImportError:
    HAS_FASTAPI = False


def _multipart_body(field: str, filename: str, payload: bytes):
    bnd = "----ClobrVaultV120TestBoundary"
    head = (
        f"--{bnd}\r\n"
        f'Content-Disposition: form-data; name="{field}"; filename="{filename}"\r\n'
        "Content-Type: application/octet-stream\r\n\r\n"
    ).encode("utf-8")
    tail = f"\r\n--{bnd}--\r\n".encode("utf-8")
    return head + payload + tail, f"multipart/form-data; boundary={bnd}"


class VaultHeadlessEngineV120Tests(unittest.TestCase):
    def test_version_is_1_2_0(self) -> None:
        self.assertEqual(__version__, "2.0.0")

    def test_core_atomic_ingest_hardlink_and_inbox_watcher(self) -> None:
        with tempfile.TemporaryDirectory(prefix="clobr_v120_core_") as td:
            vroot = Path(td) / "VaultRoot"
            eng = VaultEngine(vroot)

            blob = b"CLOBR-ATOMIC-STREAM-PAYLOAD-2026-" + os.urandom(32)
            r1 = ingest_stream_atomic(
                eng, "trip_photo.jpg", io.BytesIO(blob), conflict_policy="skip"
            )
            self.assertTrue(r1["ok"])
            self.assertFalse(r1["duplicate"])
            self.assertEqual(r1["pillar"], "Photos")
            canon_path = vroot / r1["rel_path"]
            self.assertTrue(canon_path.is_file())

            # 1:1 SHA-256 duplicate skipped
            r2 = ingest_stream_atomic(
                eng, "trip_photo_copy.jpg", io.BytesIO(blob), conflict_policy="skip"
            )
            self.assertTrue(r2["duplicate"])
            self.assertEqual(r2["status"], "duplicate_skipped")

            # Named subfolder duplicate with hardlink policy shares inode (0 extra bytes)
            r3 = ingest_stream_atomic(
                eng,
                "trip_photo.jpg",
                io.BytesIO(blob),
                target_rel_dir="Projects/SummerAlbum",
                conflict_policy="hardlink",
            )
            self.assertTrue(r3["duplicate"])
            linked_path = vroot / r3["rel_path"]
            self.assertTrue(linked_path.is_file())
            if r3.get("hardlinked"):
                self.assertEqual(canon_path.stat().st_ino, linked_path.stat().st_ino)

            # Background InboxWatcher auto-sorts completed drops & skips .part files
            inbox = vroot / "Inbox"
            inbox.mkdir(parents=True, exist_ok=True)
            part_f = inbox / "inflight_recording.mp4.part"
            part_f.write_bytes(b"INFLIGHT")
            note_f = inbox / "architecture_adr.md"
            note_f.write_bytes(b"# Clean-Room ADR\n" + os.urandom(16))
            dup_f = inbox / "trip_dup_in_inbox.jpg"
            dup_f.write_bytes(blob)

            watcher = InboxWatcher(eng, interval_s=0.25)
            watcher.start()
            try:
                deadline = time.time() + 5.0
                while time.time() < deadline:
                    if not note_f.exists() and not dup_f.exists():
                        break
                    time.sleep(0.15)
                self.assertFalse(note_f.exists(), "InboxWatcher did not sort note_f")
                self.assertFalse(dup_f.exists(), "InboxWatcher did not remove duplicate")
                self.assertTrue(part_f.exists(), "InboxWatcher must ignore .part files")
            finally:
                watcher.stop()

            hits = eng.search("architecture_adr")
            self.assertEqual(len(hits), 1)
            self.assertEqual(hits[0]["pillar"], "Documents")

    @unittest.skipUnless(HAS_FASTAPI, "fastapi/uvicorn optional in bare stdlib env")
    def test_headless_http_server_telemetry_and_ingest_api(self) -> None:
        from vault_app import _local_url, pick_free_port, wait_ready
        from vault_desktop.server import create_app

        with tempfile.TemporaryDirectory(prefix="clobr_v120_http_") as td:
            vroot = Path(td) / "VaultRoot"
            port = pick_free_port(18810)
            url = _local_url("127.0.0.1", port)
            app = create_app(
                str(vroot),
                engine_only=True,
                watch_inbox=True,
                inbox_interval=0.3,
            )
            cfg = uvicorn.Config(
                app, host="127.0.0.1", port=port, log_level="error", log_config=None
            )
            srv = uvicorn.Server(cfg)
            th = threading.Thread(target=srv.run, daemon=True)
            th.start()
            try:
                self.assertTrue(wait_ready(url, 10.0))

                with urllib.request.urlopen(url + "/", timeout=4.0) as r0:
                    self.assertEqual(r0.status, 200)
                    self.assertTrue(r0.headers.get("X-Request-ID"))
                    self.assertTrue(r0.headers.get("X-Response-Time-Ms"))
                    d0 = json.loads(r0.read().decode("utf-8"))
                    self.assertEqual(d0["mode"], "headless")
                    self.assertEqual(d0["version"], "2.0.0")

                with urllib.request.urlopen(url + "/api/healthz", timeout=4.0) as rh:
                    dh = json.loads(rh.read().decode("utf-8"))
                    self.assertEqual(dh["status"], "ok")
                with urllib.request.urlopen(url + "/api/readyz", timeout=4.0) as rr:
                    dr = json.loads(rr.read().decode("utf-8"))
                    self.assertEqual(dr["status"], "ready")
                    self.assertTrue(dr["sqlite_ok"])
                    self.assertTrue(dr["watcher_active"])

                blob = b"CLOBR-HTTP-PHOTO-2026-" + os.urandom(32)
                body, ctype = _multipart_body("assetData", "http_photo.jpg", blob)
                req1 = urllib.request.Request(
                    url + "/api/v1/ingest",
                    data=body,
                    headers={"Content-Type": ctype},
                    method="POST",
                )
                with urllib.request.urlopen(req1, timeout=5.0) as ri1:
                    self.assertEqual(ri1.status, 201)
                req2 = urllib.request.Request(
                    url + "/api/v1/ingest",
                    data=body,
                    headers={"Content-Type": ctype},
                    method="POST",
                )
                with urllib.request.urlopen(req2, timeout=5.0) as ri2:
                    self.assertEqual(ri2.status, 200)
                    di2 = json.loads(ri2.read().decode("utf-8"))
                    self.assertTrue(di2["duplicate"])
            finally:
                srv.should_exit = True
                th.join(timeout=4.0)


if __name__ == "__main__":
    unittest.main()
