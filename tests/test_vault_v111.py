"""Automated Hardening & Security Unit Tests for Clobr Vault v1.1.1."""
from __future__ import annotations

import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unicodedata
import unittest

from vault_desktop import __version__
from vault_desktop.engine import (
    VaultEngine,
    normalize_rel_path,
    sanitize_fts5_query,
    sha256_file,
    win_long_path,
)


class VaultHardeningV111Tests(unittest.TestCase):
    def test_cli_version_flag(self) -> None:
        self.assertEqual(__version__, "2.0.0")
        repo_root = Path(__file__).resolve().parent.parent
        out = subprocess.check_output(
            [sys.executable, str(repo_root / "vault_app.py"), "--version"],
            text=True,
        ).strip()
        self.assertEqual(out, "clobr-vault 2.0.0")

    def test_atomic_macos_bundles_and_vcs_trees_excluded(self) -> None:
        with tempfile.TemporaryDirectory(prefix="vault_bundle_test_") as td:
            tp = Path(td)
            eng = VaultEngine(tp / "VaultRoot")
            src = tp / "ScanTarget"
            src.mkdir()

            (src / "notes.md").write_text("# Clean note\n", encoding="utf-8")
            for bundle_name in ("Sample.app", "Family.photoslibrary", "Song.logicx", "App.xcodeproj", "Core.framework"):
                bdir = src / bundle_name / "Contents"
                bdir.mkdir(parents=True)
                (bdir / "Info.plist").write_text(f"<plist>{bundle_name}</plist>", encoding="utf-8")
            for vcs_name in (".git", ".venv", "node_modules"):
                vdir = src / vcs_name
                vdir.mkdir()
                (vdir / "internal.txt").write_text(vcs_name, encoding="utf-8")

            res = eng.scan_folder(str(src), copy_into_vault=True)
            self.assertTrue(res["ok"])
            self.assertEqual(res["imported"], 1)

            direct = eng.ingest_file(src / "Sample.app" / "Contents" / "Info.plist", scan_root=src)
            self.assertFalse(direct["ok"])
            self.assertEqual(direct["status"], "skipped_bundle_or_excluded")

            dups = eng.scan_folder_duplicates(str(src))
            self.assertEqual(dups["duplicate_groups"], 0)

    def test_symlinks_and_fifos_never_followed(self) -> None:
        with tempfile.TemporaryDirectory(prefix="vault_symlink_test_") as td:
            tp = Path(td)
            eng = VaultEngine(tp / "VaultRoot")
            outside = tp / "outside_secret.txt"
            outside.write_text("DO_NOT_FOLLOW_SYMLINK", encoding="utf-8")

            src = tp / "incoming"
            src.mkdir()
            (src / "real.txt").write_text("REAL_CONTENT", encoding="utf-8")
            os.symlink(outside, src / "link_to_secret.txt")
            ext_dir = tp / "ext_dir"
            ext_dir.mkdir()
            (ext_dir / "nested.txt").write_text("OUTSIDE_DIR", encoding="utf-8")
            os.symlink(ext_dir, src / "linked_dir")

            if hasattr(os, "mkfifo"):
                os.mkfifo(src / "named_pipe.fifo")

            res = eng.scan_folder(str(src), copy_into_vault=True)
            self.assertTrue(res["ok"])
            self.assertEqual(res["imported"], 1)
            self.assertGreaterEqual(res["skipped_special_or_symlinks"], 2)
            items = eng.search("DO_NOT_FOLLOW")
            self.assertEqual(len(items), 0)

    def test_two_phase_quarantine_duplicate_reclamation(self) -> None:
        with tempfile.TemporaryDirectory(prefix="vault_quarantine_test_") as td:
            tp = Path(td)
            eng = VaultEngine(tp / "VaultRoot")
            folder = tp / "dups"
            folder.mkdir()
            payload = b"DUPLICATE-PAYLOAD-BYTES-2026" * 32
            f1 = folder / "alpha.bin"
            f2 = folder / "beta_copy.bin"
            f1.write_bytes(payload)
            f2.write_bytes(payload)

            dry = eng.purge_duplicates(str(folder), dry_run=True)
            self.assertEqual(dry["mode"], "dry_run")
            self.assertEqual(dry["duplicate_files"], 1)
            self.assertTrue(f1.is_file() and f2.is_file())

            bad = eng.purge_duplicates(str(folder), dry_run=False, permanent_from_manifest=str(folder / "fake.json"))
            self.assertFalse(bad["ok"])

            staged = eng.purge_duplicates(str(folder), dry_run=False)
            self.assertTrue(staged["ok"])
            self.assertEqual(staged["mode"], "quarantined")
            self.assertEqual(staged["quarantined_files"], 1)
            self.assertTrue(Path(staged["manifest"]).is_file())
            remaining = [p for p in [f1, f2] if p.is_file()]
            self.assertEqual(len(remaining), 1)

            purged = eng.purge_duplicates(str(folder), dry_run=False, permanent_from_manifest=staged["manifest"])
            self.assertTrue(purged["ok"])
            self.assertEqual(purged["deleted_files"], 1)
            self.assertEqual(len(remaining), 1)

    def test_unicode_nfc_windows_long_paths_and_verified_usbc_snapshot(self) -> None:
        nfd_name = unicodedata.normalize("NFD", "Caf\u00e9_R\u00e9sum\u00e9_2026.txt")
        nfc_name = unicodedata.normalize("NFC", "Caf\u00e9_R\u00e9sum\u00e9_2026.txt")
        self.assertNotEqual(nfd_name, nfc_name)
        self.assertEqual(normalize_rel_path(f"Documents\\2026\\{nfd_name}"), f"Documents/2026/{nfc_name}")

        self.assertEqual(win_long_path(r"C:\Vault\Documents\2026\report.pdf", force_nt=True), r"\\?\C:\Vault\Documents\2026\report.pdf")
        self.assertEqual(win_long_path(r"\\nas\share\archive.zip", force_nt=True), r"\\?\UNC\nas\share\archive.zip")

        with tempfile.TemporaryDirectory(prefix="vault_usbc_test_") as td:
            tp = Path(td)
            eng = VaultEngine(tp / "VaultRoot")
            src_file = tp / nfd_name
            src_file.write_bytes(b"UNICODE-NFC-USBC-SNAPSHOT-VERIFIED")
            ing = eng.ingest_file(src_file)
            self.assertTrue(ing["ok"])
            self.assertEqual(ing["rel_path"], unicodedata.normalize("NFC", ing["rel_path"]))

            found = eng.search("Café_Résumé")
            self.assertEqual(len(found), 1)

            snap = eng.export_snapshot_manifest(str(tp / "USBC_Drive"))
            self.assertTrue(snap["ok"])
            self.assertEqual(snap["files_exported"], 1)
            self.assertEqual(snap["files_sha256_verified"], 1)
            self.assertTrue(snap["fsync_verified"])
            sums_text = Path(snap["manifest"]).read_text(encoding="utf-8").strip()
            digest, rel = sums_text.split("  ", 1)
            exported_file = Path(snap["snapshot_dir"]) / rel
            self.assertEqual(sha256_file(exported_file), digest)

    def test_wal_and_fts5_hostile_query_sanitization(self) -> None:
        with tempfile.TemporaryDirectory(prefix="vault_fts5_test_") as td:
            tp = Path(td)
            eng = VaultEngine(tp / "VaultRoot")
            f = tp / "quarterly_budget_2026.csv"
            f.write_text("col1,col2\n1,2\n", encoding="utf-8")
            eng.ingest_file(f)

            with __import__('contextlib').closing(sqlite3.connect(str(eng.db_path))) as con:
                mode = con.execute("PRAGMA journal_mode").fetchone()[0].lower()
                self.assertEqual(mode, "wal")

            hostile_queries = [
                '"unterminated quote * : () ^ NEAR/2 NOT OR AND',
                'pillar:Photos OR rel_path:* NOT (filename:"x"',
                '*** ::: ((( ))) """ ---',
                "quarterly_budget OR NEAR(a b, 5)",
            ]
            for hq in hostile_queries:
                safe = sanitize_fts5_query(hq)
                if safe:
                    with __import__('contextlib').closing(sqlite3.connect(str(eng.db_path))) as con:
                        con.execute("SELECT rowid FROM vault_fts WHERE vault_fts MATCH ?", (safe,)).fetchall()
                res = eng.search(hq)
                self.assertIsInstance(res, list)

            hits = eng.search('quarterly_budget "OR" * : ()')
            self.assertEqual(len(hits), 1)


if __name__ == "__main__":
    unittest.main()
