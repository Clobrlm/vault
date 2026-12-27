"""Headless Multi-Surface Atomic Ingest, Hardlink Dedup & Inbox Watcher for Vault v1.2.0."""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile
import threading
import time
from typing import Any, BinaryIO, Dict, List, Optional, Sequence
import urllib.request
import uuid

from .engine import (
    VaultEngine,
    classify_pillar,
    fsync_file_and_parent,
    lstat_regular_file,
    normalize_rel_path,
    normalize_unicode_nfc,
    should_skip_walk_dir,
    win_long_path,
)

PARTIAL_SUFFIXES = (
    ".part",
    ".tmp",
    ".crdownload",
    ".partial",
    ".download",
)


def is_partial_or_hidden(filename: str) -> bool:
    name = filename.strip()
    if not name or name.startswith((".", "~$")):
        return True
    low = name.lower()
    if ".vault_part_" in low:
        return True
    return low.endswith(PARTIAL_SUFFIXES)


def notify_webhooks_async(
    urls: Optional[Sequence[str]], payload: Dict[str, Any]
) -> None:
    clean_urls = [u.strip() for u in (urls or []) if u and u.strip()]
    if not clean_urls:
        return
    raw = json.dumps(payload).encode("utf-8")

    def _fire() -> None:
        for u in clean_urls:
            try:
                req = urllib.request.Request(
                    u,
                    data=raw,
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=3.0):
                    pass
            except Exception:
                continue

    threading.Thread(target=_fire, daemon=True).start()


def _safe_target_subdir(raw_dir: str) -> str:
    cleaned = normalize_rel_path(raw_dir or "").strip("/")
    if not cleaned:
        return ""
    parts = [p for p in cleaned.split("/") if p and p not in (".", "..")]
    return "/".join(parts)


def ingest_stream_atomic(
    engine: VaultEngine,
    filename: str,
    stream: BinaryIO,
    target_rel_dir: str = "",
    conflict_policy: str = "skip",
    webhook_urls: Optional[Sequence[str]] = None,
    chunk_size: int = 4 * 1024 * 1024,
) -> Dict[str, Any]:
    """Stream an incoming upload atomically into Vault with 1:1 SHA-256 deduplication."""
    safe_name = Path(normalize_unicode_nfc(filename or "upload.bin")).name
    if not safe_name or safe_name in (".", ".."):
        safe_name = "upload.bin"
    policy = (conflict_policy or "skip").strip().lower()
    if policy not in ("skip", "hardlink", "rename", "replace"):
        policy = "skip"

    staging_dir = engine.root / ".vault" / "staging"
    staging_dir.mkdir(parents=True, exist_ok=True)
    part_path = staging_dir / f".vault_part_{uuid.uuid4().hex}_{safe_name}"

    hasher = hashlib.sha256()
    total_bytes = 0
    try:
        with part_path.open("wb") as out_f:
            while True:
                buf = stream.read(chunk_size)
                if not buf:
                    break
                hasher.update(buf)
                out_f.write(buf)
                total_bytes += len(buf)
            out_f.flush()
            with __import__('contextlib').suppress(OSError):
                os.fsync(out_f.fileno())
        fsync_file_and_parent(part_path)
        digest = hasher.hexdigest()

        existing_rel: Optional[str] = None
        with engine._conn() as con:
            row = con.execute(
                "SELECT rel_path FROM vault_files WHERE sha256 = ? LIMIT 1",
                (digest,),
            ).fetchone()
            if row:
                existing_rel = str(row["rel_path"])

        subdir = _safe_target_subdir(target_rel_dir)

        if existing_rel:
            existing_abs = engine.root / existing_rel
            if policy == "skip" or (policy == "hardlink" and not subdir):
                part_path.unlink(missing_ok=True)
                return {
                    "ok": True,
                    "status": "duplicate_skipped",
                    "duplicate": True,
                    "hardlinked": False,
                    "sha256": digest,
                    "size_bytes": total_bytes,
                    "rel_path": existing_rel,
                    "pillar": classify_pillar(safe_name),
                }

            if policy == "hardlink" and subdir and existing_abs.exists():
                part_path.unlink(missing_ok=True)
                dest_dir = engine.root / subdir
                dest_dir.mkdir(parents=True, exist_ok=True)
                dest_abs = dest_dir / safe_name
                if dest_abs.exists():
                    dest_abs = engine._unique_dest(dest_dir, safe_name, digest)
                linked = False
                try:
                    os.link(existing_abs, dest_abs)
                    linked = True
                except OSError:
                    shutil.copy2(win_long_path(existing_abs), win_long_path(dest_abs))
                rel_out = normalize_rel_path(str(dest_abs.relative_to(engine.root)))
                return {
                    "ok": True,
                    "status": "hardlinked_duplicate",
                    "duplicate": True,
                    "hardlinked": linked,
                    "sha256": digest,
                    "size_bytes": total_bytes,
                    "rel_path": rel_out,
                    "canonical_rel_path": existing_rel,
                    "pillar": classify_pillar(safe_name),
                }

        pillar = classify_pillar(safe_name)
        if subdir:
            dest_dir = engine.root / subdir
        else:
            yr = dt.datetime.now(dt.timezone.utc).strftime("%Y")
            dest_dir = engine.root / pillar / yr
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest_abs = dest_dir / safe_name
        if dest_abs.exists():
            if policy == "rename":
                stem = Path(safe_name).stem
                suf = Path(safe_name).suffix
                idx = 2
                while dest_abs.exists():
                    dest_abs = dest_dir / f"{stem} ({idx}){suf}"
                    idx += 1
            elif policy != "replace":
                dest_abs = engine._unique_dest(dest_dir, safe_name, digest)

        os.replace(win_long_path(part_path), win_long_path(dest_abs))
        fsync_file_and_parent(dest_abs)
        rel_out = normalize_rel_path(str(dest_abs.relative_to(engine.root)))
        dst_name_nfc = normalize_unicode_nfc(dest_abs.name)
        ext = Path(dst_name_nfc).suffix.lower()
        now_str = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        dst_st = os.lstat(win_long_path(dest_abs))

        with engine._conn() as con:
            if existing_rel is None:
                cur = con.execute(
                    "INSERT INTO vault_files"
                    "(sha256, filename, ext, pillar, rel_path, abs_path, "
                    "size_bytes, mtime, added_at, source_hint) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (
                        digest,
                        dst_name_nfc,
                        ext,
                        pillar,
                        rel_out,
                        str(dest_abs),
                        total_bytes,
                        dst_st.st_mtime,
                        now_str,
                        "headless_api",
                    ),
                )
                rid = cur.lastrowid
                con.execute(
                    "INSERT INTO vault_fts"
                    "(rowid, filename, pillar, rel_path, ext, source_hint) "
                    "VALUES (?,?,?,?,?,?)",
                    (rid, dst_name_nfc, pillar, rel_out, ext, "headless_api"),
                )
            engine._log(con, "HEADLESS_INGEST", rel_out)

        out = {
            "ok": True,
            "status": "imported",
            "duplicate": False,
            "hardlinked": False,
            "sha256": digest,
            "size_bytes": total_bytes,
            "rel_path": rel_out,
            "pillar": pillar,
        }
        notify_webhooks_async(webhook_urls, out)
        return out
    finally:
        if part_path.exists():
            part_path.unlink(missing_ok=True)


def process_inbox_once(
    engine: VaultEngine,
    webhook_urls: Optional[Sequence[str]] = None,
) -> Dict[str, int]:
    """Auto-sort and SHA-256 deduplicate completed files in <vault_root>/Inbox."""
    inbox_dir = engine.root / "Inbox"
    inbox_dir.mkdir(parents=True, exist_ok=True)
    imported = 0
    duplicates_removed = 0
    skipped_partial = 0

    candidates: List[Path] = []
    for cur_root, dirs, files in os.walk(inbox_dir):
        dirs[:] = [
            d for d in sorted(dirs)
            if not should_skip_walk_dir(d) and not d.startswith(".")
        ]
        rp = Path(cur_root)
        for fn in sorted(files):
            if is_partial_or_hidden(fn):
                skipped_partial += 1
                continue
            fp = rp / fn
            if lstat_regular_file(fp) is not None:
                candidates.append(fp)

    if candidates:
        tmp_stage = Path(tempfile.mkdtemp(prefix="clobr_inbox_"))
        try:
            for fp in candidates:
                tmp_in = tmp_stage / fp.name
                if tmp_in.exists():
                    tmp_in = tmp_stage / f"{uuid.uuid4().hex[:8]}_{fp.name}"
                shutil.move(win_long_path(fp), win_long_path(tmp_in))
                res = engine.ingest_file(
                    tmp_in, move_file=True, source_hint="inbox_watcher"
                )
                st = res.get("status")
                if st == "imported":
                    imported += 1
                    notify_webhooks_async(webhook_urls, res)
                elif st == "duplicate_skipped":
                    tmp_in.unlink(missing_ok=True)
                    duplicates_removed += 1
        finally:
            shutil.rmtree(tmp_stage, ignore_errors=True)

    for cur_root, _dirs, _files in os.walk(inbox_dir, topdown=False):
        cp = Path(cur_root)
        if cp != inbox_dir and not any(cp.iterdir()):
            try:
                cp.rmdir()
            except OSError:
                pass

    return {
        "imported": imported,
        "duplicates_removed": duplicates_removed,
        "skipped_partial": skipped_partial,
    }


class InboxWatcher:
    """Background polling watcher for <vault_root>/Inbox."""

    def __init__(
        self,
        engine: VaultEngine,
        interval_s: float = 2.0,
        webhook_urls: Optional[Sequence[str]] = None,
    ) -> None:
        self.engine = engine
        self.interval_s = max(0.25, float(interval_s))
        self.webhook_urls = list(webhook_urls or [])
        self._stop_evt = threading.Event()
        self._thread: Optional[threading.Thread] = None

    @property
    def is_running(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    def start(self) -> None:
        if self.is_running:
            return
        self._stop_evt.clear()
        self._thread = threading.Thread(
            target=self._loop, name="clobr-vault-inbox-watcher", daemon=True
        )
        self._thread.start()

    def stop(self, timeout_s: float = 3.0) -> None:
        self._stop_evt.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=timeout_s)

    def _loop(self) -> None:
        while not self._stop_evt.is_set():
            try:
                process_inbox_once(self.engine, self.webhook_urls)
            except Exception:
                pass
            self._stop_evt.wait(self.interval_s)
