"""Unit & Integration Tests for Clobr Vault v2.0.0 Smart Organizer,
Bad-File Quarantine, EXIF Parser, Folder-Size Budgeter, OCR FTS5 & Undo."""
from __future__ import annotations

import io
import json
from pathlib import Path
import struct
import tempfile
import threading
import time
import unittest
import urllib.parse
import urllib.request
import zipfile

import uvicorn

from vault_desktop.engine import VaultEngine
from vault_desktop.server import create_app
from vault_desktop.smart_organizer import (
    SmartOrganizer,
    extract_capture_info,
    inspect_file_health,
    undo_organize_run,
)


def _local_http(port: int, path: str) -> str:
    return urllib.parse.urlunsplit(("http", f"127.0.0.1:{port}", path, "", ""))


def _make_valid_jpeg_with_exif(date_str: str = "2025:07:19 14:22:10") -> bytes:
    dt_bytes = date_str.encode("ascii") + b"\x00"
    tiff = (
        b"II"
        + struct.pack("<HI", 42, 8)
        + struct.pack("<H", 1)
        + struct.pack("<HHII", 0x9003, 2, len(dt_bytes), 26)
        + struct.pack("<I", 0)
        + dt_bytes
    )
    app1_payload = b"Exif\x00\x00" + tiff
    app1 = b"\xff\xe1" + struct.pack(">H", len(app1_payload) + 2) + app1_payload
    sof0_payload = b"\x08" + struct.pack(">HH", 480, 640) + b"\x01\x01\x11\x00"
    sof0 = b"\xff\xc0" + struct.pack(">H", len(sof0_payload) + 2) + sof0_payload
    sos = b"\xff\xda\x00\x08\x01\x01\x00\x00\x3f\x00"
    return b"\xff\xd8" + app1 + sof0 + sos + (b"A" * 1800) + b"\xff\xd9"


def _make_docx(text: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        xml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<w:document xmlns:w="urn:word">'
            f"<w:body><w:p><w:r><w:t>{text}</w:t></w:r></w:p></w:body>"
            "</w:document>"
        )
        zf.writestr("word/document.xml", xml.encode("utf-8"))
    return buf.getvalue()


class VaultV200SmartOrganizerTests(unittest.TestCase):
    def test_corrupt_and_exif_and_budget_and_undo(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            messy = base / "MessyDrive"
            out = base / "CleanVault"
            messy.mkdir()

            jpg_bytes = _make_valid_jpeg_with_exif("2025:08:14 09:30:00")
            (messy / "IMG_1001.jpg").write_bytes(jpg_bytes)
            (messy / "sub").mkdir()
            (messy / "sub" / "IMG_1001_copy.jpg").write_bytes(jpg_bytes)

            (messy / ".DS_Store").write_bytes(b"junk")
            (messy / "empty.txt").write_bytes(b"")
            (messy / "half_copied.jpg").write_bytes(b"\xff\xd8\xff\xe0truncated")
            (messy / "broken.pdf").write_bytes(b"%PDF-1.7 missing trailer")
            (messy / "video.crdownload").write_bytes(b"partial")

            (messy / "Tax_Invoice_2025.docx").write_bytes(
                _make_docx(" EmeraldHarborInvoice99421 paid in full ")
            )
            (messy / "clip_a.bin").write_bytes(b"X" * 700_000)
            (messy / "clip_b.bin").write_bytes(b"Y" * 700_000)

            st_jpg = (messy / "IMG_1001.jpg").stat()
            self.assertEqual(
                inspect_file_health(messy / "IMG_1001.jpg", st_jpg), (True, "ok")
            )
            ym, w, h = extract_capture_info(messy / "IMG_1001.jpg", st_jpg)
            self.assertEqual(ym, "2025-08")
            self.assertEqual((w, h), (640, 480))

            org = SmartOrganizer()
            plan = org.run(
                [str(messy)],
                str(out),
                max_folder_gb=0.001,
                move_files=True,
                dry_run=True,
            )
            self.assertTrue(plan["ok"])
            self.assertEqual(plan["bad_files_eliminated"], 5)
            self.assertEqual(plan["duplicates_eliminated"], 1)
            self.assertEqual(plan["clean_files_count"], 4)
            self.assertGreaterEqual(len(plan["volumes"]), 2)
            self.assertFalse(out.exists())

            exec_res = org.run(
                [str(messy)],
                str(out),
                max_folder_gb=0.001,
                move_files=True,
                dry_run=False,
            )
            self.assertTrue(exec_res["ok"])
            self.assertTrue((out / "Folder_001").is_dir())
            self.assertTrue((out / "Folder_002").is_dir())
            self.assertTrue((out / "_Quarantine_Bad_Files").is_dir())
            self.assertTrue((out / "_Quarantine_Duplicates").is_dir())

            out_eng = VaultEngine(out)
            hits = out_eng.search("EmeraldHarborInvoice99421")
            self.assertEqual(len(hits), 1)
            self.assertIn("Tax_Invoice_2025.docx", hits[0]["filename"])

            undo_res = undo_organize_run(str(out), exec_res["run_id"])
            self.assertTrue(undo_res["ok"])
            self.assertTrue((messy / "IMG_1001.jpg").is_file())
            self.assertTrue((messy / "sub" / "IMG_1001_copy.jpg").is_file())
            self.assertTrue((messy / "half_copied.jpg").is_file())

    def test_http_smart_organize_endpoints(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            src = base / "Src"
            dst = base / "Dst"
            src.mkdir()
            (src / "note.txt").write_text("AlpineSummitCode771", encoding="utf-8")
            (src / "dup.txt").write_text("AlpineSummitCode771", encoding="utf-8")
            (src / "bad.png").write_bytes(b"\x89PNG\r\n\x1a\ntruncated")

            port = 18794
            app = create_app(str(base / "VaultRoot"))
            cfg = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error")
            srv = uvicorn.Server(cfg)
            th = threading.Thread(target=srv.run, daemon=True)
            th.start()
            try:
                for _ in range(40):
                    try:
                        urllib.request.urlopen(_local_http(port, "/api/health"), timeout=1)
                        break
                    except Exception:
                        time.sleep(0.08)

                payload = json.dumps({
                    "source_dirs": [str(src)],
                    "output_dir": str(dst),
                    "max_folder_gb": 25.0,
                    "move_files": False,
                }).encode("utf-8")
                req = urllib.request.Request(
                    _local_http(port, "/api/vault/smart-organize/execute"),
                    data=payload,
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=5.0) as rs:
                    body = json.loads(rs.read().decode("utf-8"))
                self.assertTrue(body["ok"])
                self.assertEqual(body["clean_files_count"], 1)
                self.assertEqual(body["duplicates_eliminated"], 1)
                self.assertEqual(body["bad_files_eliminated"], 1)
            finally:
                srv.should_exit = True
                th.join(timeout=3.0)


if __name__ == "__main__":
    unittest.main()
