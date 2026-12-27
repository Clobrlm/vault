"""Cross-Platform Vault Engine v1.1.1 (Windows, macOS, Linux): SHA-256 Dedup, 7-Pillar Organizer, Hardened FTS5 Search & Verified USB-C Backup."""
from __future__ import annotations

import contextlib
import datetime as dt
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import re
import shutil
import sqlite3
import stat
import string
import time
from typing import Any, Dict, List, Optional, Tuple
import unicodedata

from . import __version__

PILLARS: Dict[str, set[str]] = {
    "Documents": {".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".txt", ".md", ".rtf", ".csv", ".tsv", ".epub", ".odt", ".pages", ".numbers"},
    "Photos": {".jpg", ".jpeg", ".png", ".heic", ".heif", ".webp", ".gif", ".bmp", ".tif", ".tiff", ".svg", ".raw", ".cr2", ".nef", ".arw", ".dng"},
    "Videos": {".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v", ".wmv", ".flv", ".mpeg", ".mpg", ".mts"},
    "Audio": {".mp3", ".m4a", ".flac", ".wav", ".aac", ".ogg", ".opus", ".wma", ".aiff"},
    "Code_Data": {".py", ".js", ".ts", ".tsx", ".jsx", ".rs", ".go", ".c", ".cpp", ".h", ".cs", ".java", ".sql", ".json", ".yaml", ".yml", ".toml", ".xml", ".sh", ".ps1", ".html", ".css"},
    "Archives": {".zip", ".7z", ".rar", ".tar", ".gz", ".bz2", ".xz", ".zst", ".dmg", ".iso", ".pkg"},
}
PRECOMP_EXTS = PILLARS["Photos"] | PILLARS["Videos"] | PILLARS["Audio"] | PILLARS["Archives"] | {".pdf", ".docx", ".xlsx", ".pptx", ".epub"}

ATOMIC_BUNDLE_EXTS = frozenset({
    ".app",
    ".photoslibrary",
    ".photolibrary",
    ".logicx",
    ".xcodeproj",
    ".xcworkspace",
    ".playground",
    ".band",
    ".scptd",
    ".framework",
    ".xcframework",
    ".kext",
    ".plugin",
    ".prefpane",
    ".qlgenerator",
    ".saver",
    ".rtfd",
})

EXCLUDED_DIR_NAMES = frozenset({
    ".git",
    ".hg",
    ".svn",
    ".venv",
    "venv",
    "node_modules",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".vault",
    "$RECYCLE.BIN",
    "System Volume Information",
    ".Spotlight-V100",
    ".fseventsd",
    ".Trashes",
})

FTS5_RESERVED_KEYWORDS = frozenset({"AND", "OR", "NOT", "NEAR"})


def normalize_unicode_nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text or "")


def normalize_rel_path(rel_path: str) -> str:
    return normalize_unicode_nfc((rel_path or "").replace("\\", "/"))


def win_long_path(path: Path | str, force_nt: bool = False) -> str:
    raw = str(path)
    if not (force_nt or os.name == "nt"):
        return raw
    norm = raw.replace("/", "\\")
    if norm.startswith("\\\\?\\"):
        return norm
    if norm.startswith("\\\\"):
        return "\\\\?\\UNC\\" + norm.lstrip("\\")
    if len(norm) >= 2 and norm[1] == ":":
        return "\\\\?\\" + norm
    return norm


def is_atomic_bundle_name(dirname: str) -> bool:
    lower = normalize_unicode_nfc(dirname).lower()
    for ext in ATOMIC_BUNDLE_EXTS:
        if lower.endswith(ext) and len(lower) > len(ext):
            return True
    return False


def should_skip_walk_dir(dirname: str) -> bool:
    clean = normalize_unicode_nfc(dirname)
    if not clean or clean.startswith("."):
        return True
    if clean in EXCLUDED_DIR_NAMES:
        return True
    if is_atomic_bundle_name(clean):
        return True
    return False


def is_inside_atomic_bundle_or_excluded(path: Path, stop_at: Optional[Path] = None) -> bool:
    cur = path.parent
    while True:
        if stop_at is not None and cur == stop_at:
            break
        name = cur.name
        if not name:
            break
        if name in EXCLUDED_DIR_NAMES or is_atomic_bundle_name(name):
            return True
        if cur.parent == cur:
            break
        cur = cur.parent
    return False


def lstat_regular_file(path: Path) -> Optional[os.stat_result]:
    try:
        st = os.lstat(win_long_path(path))
    except OSError:
        return None
    if stat.S_ISLNK(st.st_mode) or not stat.S_ISREG(st.st_mode):
        return None
    return st


def sanitize_fts5_query(raw_query: str, max_tokens: int = 12) -> str:
    norm = normalize_unicode_nfc(raw_query or "").strip()
    if not norm:
        return ""
    cleaned = re.sub(r'["*:()^{}\[\]~+|\\<>?!@#$%&=,;]+', " ", norm)
    tokens: List[str] = []
    for raw_tok in cleaned.split():
        tok = raw_tok.strip(".-_'")
        if not tok or tok.upper() in FTS5_RESERVED_KEYWORDS:
            continue
        safe_tok = tok.replace('"', '""')
        tokens.append(f'"{safe_tok}"*')
        if len(tokens) >= max_tokens:
            break
    return " ".join(tokens)


def fsync_file_and_parent(path: Path) -> None:
    with contextlib.suppress(OSError, PermissionError):
        with open(win_long_path(path), "r+b") as fh:
            os.fsync(fh.fileno())
    if os.name != "nt":
        with contextlib.suppress(OSError):
            dir_fd = os.open(str(path.parent), os.O_RDONLY)
            try:
                os.fsync(dir_fd)
            finally:
                os.close(dir_fd)


def default_vault_root() -> Path:
    env_p = os.environ.get("VAULT_HOME", "").strip()
    if env_p:
        return Path(env_p).expanduser().resolve()
    return (Path.home() / "Vault").resolve()


def classify_pillar(filename: str) -> str:
    ext = Path(normalize_unicode_nfc(filename)).suffix.lower()
    for pillar, exts in PILLARS.items():
        if ext in exts:
            return pillar
    return "Other"


def sha256_file(path: Path, chunk_size: int = 4 * 1024 * 1024) -> str:
    h = hashlib.sha256()
    with open(win_long_path(path), "rb") as f:
        while True:
            blk = f.read(chunk_size)
            if not blk:
                break
            h.update(blk)
    return h.hexdigest()


def detect_removable_drives() -> List[Dict[str, Any]]:
    drives: List[Dict[str, Any]] = []
    sys_name = platform.system()
    candidates: List[Path] = []
    if sys_name == "Windows":
        sys_drive = os.environ.get("SystemDrive", "C:").upper().rstrip("\\/")
        for letter in string.ascii_uppercase:
            dp = f"{letter}:"
            if dp == sys_drive:
                continue
            p = Path(f"{dp}\\")
            if p.exists():
                candidates.append(p)
    elif sys_name == "Darwin":
        skip = {"Macintosh HD", "Macintosh HD - Data", "Recovery", "Preboot", "VM", "Update"}
        vol = Path("/Volumes")
        if vol.exists():
            for d in sorted(vol.iterdir()):
                if d.is_dir() and not d.is_symlink() and d.name not in skip and not d.name.startswith("."):
                    candidates.append(d)
    else:
        for base in (Path("/media"), Path("/mnt"), Path("/run/media")):
            if base.exists():
                for sub in sorted(base.glob("*")):
                    if sub.is_dir() and not sub.is_symlink():
                        candidates.append(sub)
                        for child in sorted(sub.glob("*")):
                            if child.is_dir() and not child.is_symlink():
                                candidates.append(child)
    seen = set()
    for c in candidates:
        try:
            rp = str(c.resolve())
            if rp in seen:
                continue
            seen.add(rp)
            du = shutil.disk_usage(c)
            if du.total > 0:
                drives.append({
                    "name": c.name or str(c),
                    "path": str(c),
                    "total_gb": round(du.total / (1024 ** 3), 1),
                    "free_gb": round(du.free / (1024 ** 3), 1),
                })
        except Exception:
            pass
    return drives


class VaultEngine:
    def __init__(self, root: Optional[Path] = None) -> None:
        self.config_path = Path.home() / ".vault_desktop.json"
        saved_root = ""
        if root is None and self.config_path.is_file():
            try:
                saved_root = json.loads(self.config_path.read_text(encoding="utf-8")).get("vault_root", "")
            except Exception:
                saved_root = ""
        self.root = Path(root or saved_root or default_vault_root()).expanduser().resolve()
        self._init_storage()

    def set_root(self, new_root: str) -> Dict[str, Any]:
        self.root = Path(new_root).expanduser().resolve()
        self._init_storage()
        try:
            self.config_path.write_text(json.dumps({"vault_root": str(self.root)}, indent=2), encoding="utf-8")
        except Exception:
            pass
        return self.overview()

    def _init_storage(self) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        for p in list(PILLARS.keys()) + ["Other"]:
            (self.root / p).mkdir(parents=True, exist_ok=True)
        self.meta_dir = self.root / ".vault"
        self.meta_dir.mkdir(parents=True, exist_ok=True)
        self.quarantine_root = self.meta_dir / "quarantine"
        self.quarantine_root.mkdir(parents=True, exist_ok=True)
        self.db_path = self.meta_dir / "vault_catalog.sqlite3"
        with self._conn() as con:
            con.execute("""
                CREATE TABLE IF NOT EXISTS vault_files (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    sha256 TEXT UNIQUE NOT NULL,
                    filename TEXT NOT NULL,
                    ext TEXT NOT NULL,
                    pillar TEXT NOT NULL,
                    rel_path TEXT NOT NULL,
                    abs_path TEXT NOT NULL,
                    size_bytes INTEGER NOT NULL,
                    mtime REAL NOT NULL,
                    added_at TEXT NOT NULL,
                    source_hint TEXT DEFAULT ''
                )
            """)
            con.execute("CREATE INDEX IF NOT EXISTS idx_vf_pillar ON vault_files(pillar)")
            con.execute("CREATE INDEX IF NOT EXISTS idx_vf_size ON vault_files(size_bytes DESC)")
            con.execute("""
                CREATE VIRTUAL TABLE IF NOT EXISTS vault_fts USING fts5(
                    filename, pillar, rel_path, ext, source_hint, content='vault_files', content_rowid='id'
                )
            """)
            con.execute(
                "CREATE VIRTUAL TABLE IF NOT EXISTS vault_content_fts "
                "USING fts5(rel_path, filename, pillar, content_text)"
            )
            con.execute("""
                CREATE TABLE IF NOT EXISTS vault_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts TEXT NOT NULL,
                    kind TEXT NOT NULL,
                    detail TEXT NOT NULL
                )
            """)
            con.commit()

    @contextlib.contextmanager
    def _conn(self):
        con = sqlite3.connect(str(self.db_path), timeout=15.0)
        con.row_factory = sqlite3.Row
        try:
            try:
                con.execute("PRAGMA journal_mode=WAL;")
            except sqlite3.OperationalError:
                con.execute("PRAGMA journal_mode=DELETE;")
            con.execute("PRAGMA synchronous=NORMAL;")
            con.execute("PRAGMA foreign_keys=ON;")
            yield con
            con.commit()
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()

    def _log(self, con: sqlite3.Connection, kind: str, detail: str) -> None:
        now = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        con.execute("INSERT INTO vault_events(ts, kind, detail) VALUES (?,?,?)", (now, kind, detail[:300]))

    def _unique_dest(self, dest_dir: Path, filename: str, digest: str) -> Path:
        nfc_name = normalize_unicode_nfc(Path(filename).name)
        clean = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", nfc_name).strip() or f"file_{digest[:8]}"
        cand = dest_dir / clean
        if not cand.exists():
            return cand
        return dest_dir / f"{cand.stem}_{digest[:8]}{cand.suffix}"

    def ingest_file(self, src_path: Path, move_file: bool = False, source_hint: str = "local", scan_root: Optional[Path] = None) -> Dict[str, Any]:
        raw_src = Path(src_path).expanduser()
        st = lstat_regular_file(raw_src)
        if st is None:
            return {"ok": False, "status": "skipped_special_or_symlink", "path": str(raw_src)}
        if is_inside_atomic_bundle_or_excluded(raw_src, stop_at=scan_root):
            return {"ok": False, "status": "skipped_bundle_or_excluded", "path": str(raw_src)}

        src = raw_src.resolve()
        digest = sha256_file(src)
        sz = int(st.st_size)
        nfc_filename = normalize_unicode_nfc(src.name)
        with self._conn() as con:
            dup = con.execute("SELECT id, rel_path FROM vault_files WHERE sha256=?", (digest,)).fetchone()
            if dup:
                return {"ok": True, "status": "duplicate_skipped", "sha256": digest, "existing_path": dup["rel_path"], "bytes_saved": sz}
            pillar = classify_pillar(nfc_filename)
            if str(src).startswith(str(self.root) + os.sep):
                dst = src
            else:
                year_dir = dt.datetime.fromtimestamp(st.st_mtime).strftime("%Y")
                target_dir = self.root / pillar / year_dir
                target_dir.mkdir(parents=True, exist_ok=True)
                dst = self._unique_dest(target_dir, nfc_filename, digest)
                if move_file:
                    shutil.move(win_long_path(src), win_long_path(dst))
                else:
                    shutil.copy2(win_long_path(src), win_long_path(dst))
            rel = normalize_rel_path(str(dst.relative_to(self.root)))
            dst_name_nfc = normalize_unicode_nfc(dst.name)
            now = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            ext = Path(dst_name_nfc).suffix.lower()
            dst_st = os.lstat(win_long_path(dst))
            cur = con.execute(
                """INSERT INTO vault_files(sha256, filename, ext, pillar, rel_path, abs_path, size_bytes, mtime, added_at, source_hint)
                   VALUES (?,?,?,?,?,?,?,?,?,?)""",
                (digest, dst_name_nfc, ext, pillar, rel, str(dst), sz, dst_st.st_mtime, now, normalize_unicode_nfc(source_hint)),
            )
            rid = cur.lastrowid
            con.execute(
                "INSERT INTO vault_fts(rowid, filename, pillar, rel_path, ext, source_hint) VALUES (?,?,?,?,?,?)",
                (rid, dst_name_nfc, pillar, rel, ext, normalize_unicode_nfc(source_hint)),
            )
            self._log(con, "IMPORT", f"[{pillar}] {dst_name_nfc} ({round(sz / 1048576.0, 2)} MiB)")
            con.commit()
            return {"ok": True, "status": "imported", "id": rid, "pillar": pillar, "rel_path": rel, "sha256": digest, "size_bytes": sz}

    def _walk_safe_regular_files(self, target: Path) -> Tuple[List[Tuple[Path, os.stat_result]], int]:
        regular_files: List[Tuple[Path, os.stat_result]] = []
        skipped_special = 0
        if is_atomic_bundle_name(target.name) or target.name in EXCLUDED_DIR_NAMES:
            return regular_files, skipped_special
        if lstat_regular_file(target) is None and target.is_symlink():
            return regular_files, 1

        for root, dirs, files in os.walk(win_long_path(target), followlinks=False):
            if root.startswith("\\\\?\\"):
                root = root[4:]
            kept_dirs: List[str] = []
            for d in dirs:
                if should_skip_walk_dir(d):
                    continue
                dp = Path(root) / d
                try:
                    dst = os.lstat(win_long_path(dp))
                    if stat.S_ISLNK(dst.st_mode) or not stat.S_ISDIR(dst.st_mode):
                        skipped_special += 1
                        continue
                except OSError:
                    continue
                kept_dirs.append(d)
            dirs[:] = kept_dirs

            for fn in files:
                if fn.startswith(".") or fn in {"Thumbs.db", "desktop.ini"}:
                    continue
                fp = Path(root) / fn
                st = lstat_regular_file(fp)
                if st is None:
                    skipped_special += 1
                    continue
                regular_files.append((fp, st))
        return regular_files, skipped_special

    def scan_folder(self, folder_path: str, copy_into_vault: bool = True, move_files: bool = False) -> Dict[str, Any]:
        raw_target = Path(folder_path).expanduser()
        if raw_target.is_symlink() or not raw_target.is_dir():
            return {"ok": False, "error": f"Folder not found or is a symlink: {folder_path}"}
        target = raw_target.resolve()
        t0 = time.perf_counter()
        imported = skipped_dups = errors = bytes_added = bytes_saved = 0
        files_to_process, skipped_special = self._walk_safe_regular_files(target)

        for fp, st in files_to_process:
            try:
                if copy_into_vault or str(fp).startswith(str(self.root)):
                    res = self.ingest_file(fp, move_file=move_files, source_hint=str(target), scan_root=target)
                else:
                    digest = sha256_file(fp)
                    sz = int(st.st_size)
                    nfc_name = normalize_unicode_nfc(fp.name)
                    rel_norm = normalize_rel_path(str(fp.relative_to(target)))
                    with self._conn() as con:
                        dup = con.execute("SELECT id FROM vault_files WHERE sha256=?", (digest,)).fetchone()
                        if dup:
                            res = {"status": "duplicate_skipped", "bytes_saved": sz}
                        else:
                            pil = classify_pillar(nfc_name)
                            now = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                            ext = Path(nfc_name).suffix.lower()
                            cur = con.execute(
                                "INSERT INTO vault_files(sha256, filename, ext, pillar, rel_path, abs_path, size_bytes, mtime, added_at, source_hint) VALUES (?,?,?,?,?,?,?,?,?,?)",
                                (digest, nfc_name, ext, pil, rel_norm, str(fp), sz, st.st_mtime, now, "indexed_in_place"),
                            )
                            con.execute(
                                "INSERT INTO vault_fts(rowid, filename, pillar, rel_path, ext, source_hint) VALUES (?,?,?,?,?,?)",
                                (cur.lastrowid, nfc_name, pil, rel_norm, ext, "indexed_in_place"),
                            )
                            con.commit()
                            res = {"status": "imported", "size_bytes": sz}
                if res.get("status") == "imported":
                    imported += 1
                    bytes_added += int(res.get("size_bytes", 0))
                elif res.get("status") == "duplicate_skipped":
                    skipped_dups += 1
                    bytes_saved += int(res.get("bytes_saved", 0))
            except Exception:
                errors += 1
        elapsed = round(time.perf_counter() - t0, 2)
        with self._conn() as con:
            self._log(con, "SCAN", f"Scanned {target.name}: +{imported} imported, {skipped_dups} duplicates skipped ({round(bytes_saved/1048576.0, 2)} MiB saved) in {elapsed}s")
            con.commit()
        return {
            "ok": True,
            "folder": str(target),
            "imported": imported,
            "duplicates_skipped": skipped_dups,
            "skipped_special_or_symlinks": skipped_special,
            "errors": errors,
            "added_mb": round(bytes_added / 1048576.0, 2),
            "saved_mb": round(bytes_saved / 1048576.0, 2),
            "elapsed_sec": elapsed,
        }

    def _collect_duplicate_groups(self, target: Path) -> Tuple[List[Dict[str, Any]], int, int]:
        by_size: Dict[int, List[Path]] = {}
        files_list, skipped_special = self._walk_safe_regular_files(target)
        for fp, st in files_list:
            sz = int(st.st_size)
            if sz > 0:
                by_size.setdefault(sz, []).append(fp)

        groups: List[Dict[str, Any]] = []
        reclaim_bytes = 0
        for sz, paths in by_size.items():
            if len(paths) < 2:
                continue
            by_hash: Dict[str, List[str]] = {}
            for p in sorted(paths, key=lambda x: normalize_unicode_nfc(str(x))):
                try:
                    if lstat_regular_file(p) is None:
                        continue
                    by_hash.setdefault(sha256_file(p), []).append(str(p))
                except Exception:
                    pass
            for dg, hpaths in by_hash.items():
                if len(hpaths) > 1:
                    waste = sz * (len(hpaths) - 1)
                    reclaim_bytes += waste
                    groups.append({
                        "sha256_full": dg,
                        "sha256": dg[:16],
                        "size_bytes": sz,
                        "count": len(hpaths),
                        "each_mb": round(sz / 1048576.0, 2),
                        "reclaim_mb": round(waste / 1048576.0, 2),
                        "keeper": hpaths[0],
                        "duplicates": hpaths[1:],
                        "paths": hpaths[:10],
                    })
        groups.sort(key=lambda g: g["reclaim_mb"], reverse=True)
        return groups, reclaim_bytes, skipped_special

    def scan_folder_duplicates(self, folder_path: str) -> Dict[str, Any]:
        raw_target = Path(folder_path).expanduser()
        if raw_target.is_symlink() or not raw_target.is_dir():
            return {"ok": False, "error": f"Folder not found or is a symlink: {folder_path}"}
        target = raw_target.resolve()
        groups, reclaim_bytes, skipped_special = self._collect_duplicate_groups(target)
        public_groups = [
            {
                "sha256": g["sha256"],
                "count": g["count"],
                "each_mb": g["each_mb"],
                "reclaim_mb": g["reclaim_mb"],
                "keeper": g["keeper"],
                "paths": g["paths"],
            }
            for g in groups[:60]
        ]
        return {
            "ok": True,
            "folder": str(target),
            "duplicate_groups": len(groups),
            "skipped_special_or_symlinks": skipped_special,
            "reclaimable_mb": round(reclaim_bytes / 1048576.0, 2),
            "groups": public_groups,
        }

    def purge_duplicates(
        self,
        folder_path: str,
        dry_run: bool = True,
        quarantine_dir: Optional[str] = None,
        permanent_from_manifest: Optional[str] = None,
    ) -> Dict[str, Any]:
        if permanent_from_manifest:
            mp = Path(permanent_from_manifest).expanduser().resolve()
            if not mp.is_file() or mp.name != "quarantine_manifest.json":
                return {"ok": False, "error": "Permanent purge requires a valid staged quarantine_manifest.json"}
            manifest = json.loads(mp.read_text(encoding="utf-8"))
            q_dir = Path(manifest.get("quarantine_dir", "")).resolve()
            if mp.parent != q_dir:
                return {"ok": False, "error": "Quarantine manifest path mismatch"}
            deleted = 0
            freed = 0
            for item in manifest.get("staged_files", []):
                qf = Path(item["quarantine_path"]).resolve()
                if q_dir not in qf.parents:
                    continue
                st = lstat_regular_file(qf)
                if st is not None and sha256_file(qf) == item["sha256"]:
                    os.unlink(win_long_path(qf))
                    deleted += 1
                    freed += int(st.st_size)
            return {
                "ok": True,
                "mode": "permanent_quarantine_purge",
                "deleted_files": deleted,
                "freed_bytes": freed,
                "manifest": str(mp),
            }

        raw_target = Path(folder_path).expanduser()
        if raw_target.is_symlink() or not raw_target.is_dir():
            return {"ok": False, "error": f"Folder not found or is a symlink: {folder_path}"}
        target = raw_target.resolve()
        groups, reclaim_bytes, skipped_special = self._collect_duplicate_groups(target)
        candidates: List[Dict[str, Any]] = []
        for g in groups:
            for dup_path in g["duplicates"]:
                candidates.append({
                    "sha256": g["sha256_full"],
                    "keeper": g["keeper"],
                    "duplicate_path": dup_path,
                    "size_bytes": g["size_bytes"],
                })

        if dry_run:
            return {
                "ok": True,
                "mode": "dry_run",
                "folder": str(target),
                "duplicate_files": len(candidates),
                "reclaimable_bytes": reclaim_bytes,
                "reclaimable_mb": round(reclaim_bytes / 1048576.0, 2),
                "skipped_special_or_symlinks": skipped_special,
                "candidates": candidates,
            }

        stamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        q_base = Path(quarantine_dir).expanduser().resolve() if quarantine_dir else (self.quarantine_root / f"dup_{stamp}")
        q_base.mkdir(parents=True, exist_ok=True)
        staged: List[Dict[str, Any]] = []
        for idx, item in enumerate(candidates):
            src_dup = Path(item["duplicate_path"])
            keeper_p = Path(item["keeper"])
            if lstat_regular_file(src_dup) is None or lstat_regular_file(keeper_p) is None:
                continue
            if sha256_file(keeper_p) != item["sha256"] or sha256_file(src_dup) != item["sha256"]:
                continue
            rel = normalize_rel_path(str(src_dup.relative_to(target)))
            q_dst = q_base / f"{idx:05d}_{Path(rel).name}"
            shutil.move(win_long_path(src_dup), win_long_path(q_dst))
            staged.append({
                "sha256": item["sha256"],
                "keeper": str(keeper_p),
                "original_path": str(src_dup),
                "rel_path": rel,
                "quarantine_path": str(q_dst),
                "size_bytes": item["size_bytes"],
            })

        manifest_path = q_base / "quarantine_manifest.json"
        manifest_payload = {
            "version": __version__,
            "created_at": dt.datetime.now(dt.timezone.utc).isoformat(),
            "source_folder": str(target),
            "quarantine_dir": str(q_base),
            "staged_count": len(staged),
            "staged_files": staged,
        }
        manifest_path.write_text(json.dumps(manifest_payload, indent=2), encoding="utf-8")
        fsync_file_and_parent(manifest_path)
        return {
            "ok": True,
            "mode": "quarantined",
            "quarantine_dir": str(q_base),
            "manifest": str(manifest_path),
            "quarantined_files": len(staged),
            "reclaimable_bytes": sum(int(x["size_bytes"]) for x in staged),
        }

    def search(self, query: str = "", pillar: str = "", limit: int = 120) -> List[Dict[str, Any]]:
        q = normalize_unicode_nfc(query).strip()
        pil = normalize_unicode_nfc(pillar).strip()
        if pil == "All":
            pil = ""
        with self._conn() as con:
            if q:
                safe_q = sanitize_fts5_query(q)
                if safe_q:
                    merged: List[Dict[str, Any]] = []
                    seen_rel = set()
                    sql = "SELECT vf.* FROM vault_fts fts JOIN vault_files vf ON vf.id = fts.rowid WHERE vault_fts MATCH ?"
                    params: List[Any] = [safe_q]
                    if pil:
                        sql += " AND vf.pillar = ?"
                        params.append(pil)
                    sql += " ORDER BY vf.id DESC LIMIT ?"
                    params.append(int(limit))
                    for r in con.execute(sql, params):
                        d = dict(r)
                        seen_rel.add(str(d.get("rel_path")))
                        merged.append(d)

                    c_sql = (
                        "SELECT vf.*, snippet(vault_content_fts, 3, '[', ']', '...', 14) AS ocr_snippet "
                        "FROM vault_content_fts "
                        "JOIN vault_files vf ON vf.rel_path = vault_content_fts.rel_path "
                        "WHERE vault_content_fts MATCH ?"
                    )
                    c_params: List[Any] = [safe_q]
                    if pil:
                        c_sql += " AND vf.pillar = ?"
                        c_params.append(pil)
                    c_sql += " ORDER BY vf.id DESC LIMIT ?"
                    c_params.append(int(limit))
                    for cr in con.execute(c_sql, c_params):
                        cd = dict(cr)
                        rk = str(cd.get("rel_path"))
                        if rk not in seen_rel:
                            seen_rel.add(rk)
                            merged.append(cd)
                    if merged:
                        return merged[: int(limit)]

            sql2 = "SELECT * FROM vault_files WHERE 1=1"
            p2: List[Any] = []
            if pil:
                sql2 += " AND pillar = ?"
                p2.append(pil)
            if q:
                like_escaped = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
                sql2 += " AND (filename LIKE ? ESCAPE '\\' OR rel_path LIKE ? ESCAPE '\\')"
                p2.extend([f"%{like_escaped}%", f"%{like_escaped}%"])
            sql2 += " ORDER BY id DESC LIMIT ?"
            p2.append(int(limit))
            return [dict(r) for r in con.execute(sql2, p2)]

    def export_snapshot_manifest(self, target_dir: str) -> Dict[str, Any]:
        dst_root = Path(target_dir).expanduser().resolve()
        dst_root.mkdir(parents=True, exist_ok=True)
        stamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
        snap_dir = dst_root / f"Vault_Snapshot_{stamp}"
        snap_dir.mkdir(parents=True, exist_ok=True)
        copied = 0
        verified = 0
        manifest_lines: List[str] = []
        with self._conn() as con:
            rows = [dict(r) for r in con.execute("SELECT * FROM vault_files ORDER BY pillar, filename")]
        for r in rows:
            sp_f = Path(r["abs_path"])
            if lstat_regular_file(sp_f) is None:
                continue
            rel = normalize_rel_path(r["rel_path"] if not Path(r["rel_path"]).is_absolute() else f"{r['pillar']}/{sp_f.name}")
            dp_f = snap_dir / rel
            dp_f.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(win_long_path(sp_f), win_long_path(dp_f))
            fsync_file_and_parent(dp_f)
            actual_sha = sha256_file(dp_f)
            if actual_sha != r["sha256"]:
                raise IOError(f"Post-copy USB-C SHA-256 verification failed for {rel}: expected {r['sha256']}, got {actual_sha}")
            verified += 1
            manifest_lines.append(f"{actual_sha}  {rel}")
            copied += 1
        sums_path = snap_dir / "SHA256SUMS.txt"
        sums_path.write_text("\n".join(manifest_lines) + ("\n" if manifest_lines else ""), encoding="utf-8")
        fsync_file_and_parent(sums_path)
        return {
            "ok": True,
            "snapshot_dir": str(snap_dir),
            "files_exported": copied,
            "files_sha256_verified": verified,
            "fsync_verified": True,
            "manifest": str(sums_path),
        }

    def overview(self) -> Dict[str, Any]:
        with self._conn() as con:
            tot = con.execute("SELECT COUNT(*) AS c, COALESCE(SUM(size_bytes),0) AS b FROM vault_files").fetchone()
            total_files = int(tot["c"] or 0)
            total_bytes = int(tot["b"] or 0)
            by_pil = {p: {"files": 0, "bytes": 0, "mb": 0.0} for p in list(PILLARS.keys()) + ["Other"]}
            for r in con.execute("SELECT pillar, COUNT(*) AS c, COALESCE(SUM(size_bytes),0) AS b FROM vault_files GROUP BY pillar"):
                by_pil[r["pillar"]] = {"files": int(r["c"]), "bytes": int(r["b"]), "mb": round(int(r["b"]) / 1048576.0, 2)}
            est_comp = 0
            for r in con.execute("SELECT ext, COALESCE(SUM(size_bytes),0) AS b FROM vault_files GROUP BY ext"):
                ratio = 0.96 if (r["ext"] or "") in PRECOMP_EXTS else 0.54
                est_comp += int(int(r["b"]) * ratio)
            events = [dict(r) for r in con.execute("SELECT * FROM vault_events ORDER BY id DESC LIMIT 25")]
        du = shutil.disk_usage(self.root)
        enc_gib = round(est_comp / (1024 ** 3), 2)
        usbc_512 = max(1, int(math.ceil(max(0.01, enc_gib) / 435.0)))
        return {
            "ok": True,
            "app": "Vault Desktop",
            "version": __version__,
            "os": f"{platform.system()} {platform.release()} ({platform.machine()})",
            "vault_root": str(self.root),
            "total_files": total_files,
            "total_mb": round(total_bytes / 1048576.0, 2),
            "total_gib": round(total_bytes / (1024 ** 3), 3),
            "disk_free_gib": round(du.free / (1024 ** 3), 1),
            "disk_total_gib": round(du.total / (1024 ** 3), 1),
            "pillars": by_pil,
            "backup_plan": {
                "estimated_archive_gib": enc_gib,
                "usbc_512gb_drives_needed": usbc_512,
                "removable_drives": detect_removable_drives(),
            },
            "events": events,
        }
