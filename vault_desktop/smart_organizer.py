"""Clobr Vault v2.0 Smart Folder-Size Organizer, Corrupt-File Quarantine,
EXIF + Perceptual Photo Deduplicator, Offline OCR Indexer & Undo Journal."""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import struct
import subprocess
import sys
from typing import Any, Dict, List, Optional, Sequence, Tuple
import uuid
import xml.etree.ElementTree as ET
import zipfile

from .engine import (
    VaultEngine,
    classify_pillar,
    fsync_file_and_parent,
    lstat_regular_file,
    normalize_rel_path,
    normalize_unicode_nfc,
    sha256_file,
    should_skip_walk_dir,
    win_long_path,
)

OS_CRUFT_NAMES = {
    ".ds_store",
    "thumbs.db",
    "desktop.ini",
    "ehthumbs.db",
    "icon\r",
}
PARTIAL_EXTS = (".crdownload", ".part", ".partial", ".download", ".tmp")
BMFF_EXTS = {".heic", ".heif", ".avif", ".mp4", ".mov", ".m4v"}
ZIP_CONTAINER_EXTS = {".zip", ".docx", ".xlsx", ".pptx", ".epub"}
PHOTO_EXTS = {
    ".jpg", ".jpeg", ".png", ".heic", ".heif",
    ".webp", ".tif", ".tiff", ".bmp", ".dng", ".cr2", ".nef", ".arw",
}
RAW_PREF_BONUS = {
    ".dng": 4, ".cr2": 4, ".nef": 4, ".arw": 4,
    ".png": 3, ".tif": 3, ".tiff": 3, ".heic": 2,
}
TEXT_PLAIN_EXTS = {
    ".txt", ".md", ".csv", ".tsv", ".json", ".yaml", ".yml",
    ".log", ".py", ".js", ".ts", ".html", ".xml", ".swift", ".sh",
}


def inspect_file_health(path: Path, st: os.stat_result) -> Tuple[bool, str]:
    """Return (is_healthy, reason). Catches OS junk, 0-byte, and truncated media/docs."""
    name = path.name
    low = name.lower()
    if low in OS_CRUFT_NAMES or name.startswith("._"):
        return False, "os_cruft"
    if name.startswith("~$") or low.endswith(PARTIAL_EXTS):
        return False, "partial_or_lockfile"
    if st.st_size == 0:
        return False, "zero_byte"

    ext = path.suffix.lower()
    try:
        with open(win_long_path(path), "rb") as fh:
            head = fh.read(1024)
            if ext in (".jpg", ".jpeg"):
                if len(head) < 4 or head[:3] != b"\xff\xd8\xff":
                    return False, "corrupt_jpeg_header"
                tail_len = min(st.st_size, 4096)
                fh.seek(max(0, st.st_size - tail_len))
                tail = fh.read(tail_len)
                if b"\xff\xd9" not in tail:
                    return False, "truncated_jpeg_missing_eoi"
            elif ext == ".png":
                if len(head) < 24 or head[:8] != b"\x89PNG\r\n\x1a\n":
                    return False, "corrupt_png_header"
                tail_len = min(st.st_size, 96)
                fh.seek(max(0, st.st_size - tail_len))
                tail = fh.read(tail_len)
                if b"IEND" not in tail:
                    return False, "truncated_png_missing_iend"
            elif ext == ".pdf":
                if b"%PDF-" not in head:
                    return False, "corrupt_pdf_header"
                tail_len = min(st.st_size, 4096)
                fh.seek(max(0, st.st_size - tail_len))
                tail = fh.read(tail_len)
                if b"%%EOF" not in tail:
                    return False, "truncated_pdf_missing_eof"
            elif ext in BMFF_EXTS:
                if len(head) < 12 or head[4:8] != b"ftyp":
                    return False, "corrupt_bmff_missing_ftyp"
                pos = 0
                boxes = 0
                while pos + 8 <= st.st_size and boxes < 64:
                    fh.seek(pos)
                    bh = fh.read(16)
                    if len(bh) < 8:
                        break
                    sz = struct.unpack(">I", bh[:4])[0]
                    if sz == 1:
                        if len(bh) < 16:
                            return False, "truncated_bmff_ext_box"
                        sz = struct.unpack(">Q", bh[8:16])[0]
                    elif sz == 0:
                        break
                    if sz < 8 or pos + sz > st.st_size:
                        return False, "truncated_bmff_box_overflow"
                    pos += sz
                    boxes += 1
            elif ext in ZIP_CONTAINER_EXTS:
                if not zipfile.is_zipfile(win_long_path(path)):
                    return False, "corrupt_zip_or_office_container"
    except OSError:
        return False, "unreadable_io_error"
    return True, "ok"


def head_tail_fingerprint(path: Path, size: int) -> str:
    h = hashlib.blake2b(digest_size=16)
    h.update(struct.pack("<Q", size))
    win = 65536
    with open(win_long_path(path), "rb") as fh:
        h.update(fh.read(win))
        if size > win:
            fh.seek(max(0, size - win))
            h.update(fh.read(win))
    return h.hexdigest()


def _parse_exif_tiff(tiff: bytes) -> Tuple[Optional[str], int, int]:
    if len(tiff) < 8:
        return None, 0, 0
    bo = tiff[:2]
    end = "<" if bo == b"II" else (">" if bo == b"MM" else "")
    if not end:
        return None, 0, 0
    try:
        magic, ifd0 = struct.unpack(end + "HI", tiff[2:8])
        if magic != 42 or ifd0 + 2 > len(tiff):
            return None, 0, 0
    except struct.error:
        return None, 0, 0

    dt_str: Optional[str] = None
    w = h = 0

    def _read_ifd(off: int) -> Optional[int]:
        nonlocal dt_str, w, h
        if off + 2 > len(tiff):
            return None
        cnt = struct.unpack(end + "H", tiff[off : off + 2])[0]
        sub_off: Optional[int] = None
        pos = off + 2
        for _ in range(min(cnt, 128)):
            if pos + 12 > len(tiff):
                break
            tag, typ, n_val, v_raw = struct.unpack(
                end + "HHII", tiff[pos : pos + 12]
            )
            pos += 12
            if tag == 0x8769:
                sub_off = v_raw
            elif tag in (0x9003, 0x9004, 0x0132) and typ == 2 and n_val >= 10:
                s_off = v_raw if n_val > 4 else (pos - 4)
                if s_off + n_val <= len(tiff):
                    raw_s = (
                        tiff[s_off : s_off + n_val]
                        .split(b"\x00", 1)[0]
                        .decode("ascii", errors="ignore")
                        .strip()
                    )
                    if re.match(r"^\d{4}:\d{2}:\d{2}", raw_s):
                        if tag == 0x9003 or dt_str is None:
                            dt_str = raw_s
            elif tag in (0xA002, 0x0100):
                val = (
                    struct.unpack(end + "H", struct.pack(end + "I", v_raw)[:2])[0]
                    if typ == 3
                    else v_raw
                )
                w = max(w, int(val))
            elif tag in (0xA003, 0x0101):
                val = (
                    struct.unpack(end + "H", struct.pack(end + "I", v_raw)[:2])[0]
                    if typ == 3
                    else v_raw
                )
                h = max(h, int(val))
        return sub_off

    sub = _read_ifd(ifd0)
    if sub:
        _read_ifd(sub)
    return dt_str, w, h


def extract_capture_info(path: Path, st: os.stat_result) -> Tuple[str, int, int]:
    ext = path.suffix.lower()
    w = h = 0
    ym: Optional[str] = None
    try:
        if ext in (".jpg", ".jpeg"):
            with open(win_long_path(path), "rb") as fh:
                if fh.read(2) == b"\xff\xd8":
                    for _ in range(48):
                        b = fh.read(1)
                        while b == b"\xff":
                            b = fh.read(1)
                        if not b:
                            break
                        mk = b[0]
                        if mk in (0xD9, 0xDA):
                            break
                        ln_b = fh.read(2)
                        if len(ln_b) < 2:
                            break
                        seg_len = struct.unpack(">H", ln_b)[0]
                        if seg_len < 2:
                            break
                        if mk == 0xE1 and seg_len <= 65535:
                            seg = fh.read(seg_len - 2)
                            if seg.startswith(b"Exif\x00\x00"):
                                dt_s, ew, eh = _parse_exif_tiff(seg[6:])
                                if dt_s:
                                    ym = dt_s[:4] + "-" + dt_s[5:7]
                                w, h = max(w, ew), max(h, eh)
                        elif mk in (0xC0, 0xC1, 0xC2) and seg_len >= 9:
                            seg = fh.read(seg_len - 2)
                            sh, sw = struct.unpack(">HH", seg[1:5])
                            w, h = max(w, int(sw)), max(h, int(sh))
                        else:
                            fh.seek(seg_len - 2, os.SEEK_CUR)
        elif ext == ".png":
            with open(win_long_path(path), "rb") as fh:
                hdr = fh.read(24)
                if len(hdr) == 24 and hdr[12:16] == b"IHDR":
                    pw, ph = struct.unpack(">II", hdr[16:24])
                    w, h = int(pw), int(ph)
    except Exception:
        pass

    if not ym or not re.match(r"^(19|20)\d{2}-(0[1-9]|1[0-2])$", ym):
        ts = getattr(st, "st_birthtime", None) or st.st_mtime
        ym = dt.datetime.fromtimestamp(max(0.0, float(ts))).strftime("%Y-%m")
    return ym, w, h


def compute_photo_dhash(path: Path) -> Optional[int]:
    if path.suffix.lower() not in PHOTO_EXTS:
        return None
    try:
        from PIL import Image  # type: ignore
        with Image.open(win_long_path(path)) as im:
            gray = im.convert("L").resize((9, 8))
            px = list(gray.getdata())
            bits = 0
            for row in range(8):
                off = row * 9
                for col in range(8):
                    bits = (bits << 1) | (1 if px[off + col] > px[off + col + 1] else 0)
            return bits
    except Exception:
        return None


def hamming64(a: int, b: int) -> int:
    return (a ^ b).bit_count()


def _resolve_macos_vision_bin() -> Optional[str]:
    if platform.system() != "Darwin":
        return None
    exe_dir = Path(sys.executable).resolve().parent
    bundled = exe_dir / "clobr-vision-ocr"
    if bundled.is_file() and os.access(bundled, os.X_OK):
        return str(bundled)
    cache_bin = Path.home() / ".clobr_vault" / "bin" / "clobr-vision-ocr"
    if cache_bin.is_file() and os.access(cache_bin, os.X_OK):
        return str(cache_bin)
    swiftc = shutil.which("swiftc")
    src = Path(__file__).resolve().parent.parent / "scripts" / "macos_vision_ocr.swift"
    if swiftc and src.is_file():
        try:
            cache_bin.parent.mkdir(parents=True, exist_ok=True)
            r = subprocess.run(
                [swiftc, "-O", str(src), "-o", str(cache_bin)],
                capture_output=True, timeout=45,
            )
            if r.returncode == 0 and cache_bin.is_file():
                return str(cache_bin)
        except Exception:
            pass
    return None


def extract_searchable_text(path: Path, max_chars: int = 16000) -> str:
    ext = path.suffix.lower()
    try:
        if ext in TEXT_PLAIN_EXTS:
            with open(win_long_path(path), "rb") as fh:
                raw = fh.read(131072)
            return raw.decode("utf-8", errors="ignore")[:max_chars].strip()

        if ext == ".docx":
            with zipfile.ZipFile(win_long_path(path), "r") as zf:
                if "word/document.xml" in zf.namelist():
                    root = ET.fromstring(zf.read("word/document.xml"))
                    chunks = [el.text for el in root.iter() if el.text]
                    return " ".join(chunks)[:max_chars].strip()

        if ext == ".xlsx":
            with zipfile.ZipFile(win_long_path(path), "r") as zf:
                if "xl/sharedStrings.xml" in zf.namelist():
                    root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
                    chunks = [el.text for el in root.iter() if el.text]
                    return " ".join(chunks)[:max_chars].strip()

        if ext == ".pdf":
            pdftotext = shutil.which("pdftotext")
            if pdftotext:
                r = subprocess.run(
                    [pdftotext, "-l", "15", "-q", str(path), "-"],
                    capture_output=True, text=True, timeout=12,
                )
                if r.returncode == 0 and r.stdout.strip():
                    return r.stdout[:max_chars].strip()
            with open(win_long_path(path), "rb") as fh:
                pdf_b = fh.read(524288)
            lits = re.findall(rb"\(([A-Za-z0-9 ,.;:'\"\-/]{4,120})\)", pdf_b)
            if lits:
                return " ".join(
                    x.decode("latin1", errors="ignore") for x in lits
                )[:max_chars].strip()

        if ext in {".png", ".jpg", ".jpeg", ".heic", ".tif", ".tiff"}:
            vbin = _resolve_macos_vision_bin()
            if vbin:
                r = subprocess.run(
                    [vbin, str(path)],
                    capture_output=True, text=True, timeout=15,
                )
                if r.returncode == 0 and r.stdout.strip():
                    return r.stdout[:max_chars].strip()
    except Exception:
        return ""
    return ""


class SmartOrganizer:
    def __init__(self, default_engine: Optional[VaultEngine] = None) -> None:
        self.default_engine = default_engine

    def run(
        self,
        source_dirs: Sequence[str],
        output_dir: str,
        max_folder_gb: float = 25.0,
        layout: str = "category_date",
        move_files: bool = False,
        dry_run: bool = True,
        quarantine_bad: bool = True,
        perceptual_dedup: bool = True,
        enable_ocr: bool = True,
    ) -> Dict[str, Any]:
        srcs: List[Path] = []
        for raw_s in source_dirs:
            s_str = (raw_s or "").strip()
            if not s_str:
                continue
            sp = Path(s_str).expanduser().resolve()
            if not sp.exists() or not sp.is_dir():
                return {"ok": False, "error": f"Source folder not found: {s_str}"}
            srcs.append(sp)
        if not srcs:
            return {"ok": False, "error": "At least one source folder is required."}

        out_str = (output_dir or "").strip()
        if not out_str:
            if self.default_engine is not None:
                out_root = (self.default_engine.root / "Organized").resolve()
            else:
                return {"ok": False, "error": "Output destination folder is required."}
        else:
            out_root = Path(out_str).expanduser().resolve()

        for sp in srcs:
            if out_root == sp:
                return {
                    "ok": False,
                    "error": "Output folder must be separate from source folder.",
                }

        max_bytes = int(float(max_folder_gb) * (1024 ** 3)) if float(max_folder_gb) > 0 else 0
        lay = layout if layout in ("category_date", "date_category", "category_flat") else "category_date"

        bad_files: List[Dict[str, Any]] = []
        healthy: List[Dict[str, Any]] = []
        seen_paths = set()

        for sp in srcs:
            for cur_r, dirs, files in os.walk(win_long_path(sp)):
                clean_r = cur_r[4:] if cur_r.startswith("\\\\?\\") else cur_r
                dirs[:] = [
                    d for d in sorted(dirs)
                    if not should_skip_walk_dir(d)
                    and not d.startswith("_Quarantine_")
                    and Path(clean_r, d).resolve() != out_root
                ]
                rp = Path(clean_r)
                for fn in sorted(files):
                    fp = rp / fn
                    key_p = str(fp)
                    if key_p in seen_paths:
                        continue
                    seen_paths.add(key_p)
                    st = lstat_regular_file(fp)
                    if st is None:
                        continue
                    ok_h, reason = inspect_file_health(fp, st)
                    if not ok_h:
                        bad_files.append({
                            "path": str(fp),
                            "filename": fn,
                            "size_bytes": int(st.st_size),
                            "reason": reason,
                        })
                        continue
                    ym, pw, ph = extract_capture_info(fp, st)
                    ext = fp.suffix.lower()
                    healthy.append({
                        "path": fp,
                        "filename": normalize_unicode_nfc(fn),
                        "ext": ext,
                        "pillar": classify_pillar(fn),
                        "size_bytes": int(st.st_size),
                        "mtime": float(st.st_mtime),
                        "ym": ym,
                        "pixels": int(pw * ph),
                        "bonus": RAW_PREF_BONUS.get(ext, 1),
                    })

        by_size: Dict[int, List[Dict[str, Any]]] = {}
        for item in healthy:
            by_size.setdefault(item["size_bytes"], []).append(item)

        exact_masters: List[Dict[str, Any]] = []
        duplicates: List[Dict[str, Any]] = []

        for sz, bucket in by_size.items():
            if len(bucket) == 1:
                exact_masters.append(bucket[0])
                continue
            by_ht: Dict[str, List[Dict[str, Any]]] = {}
            for it in bucket:
                try:
                    ht = head_tail_fingerprint(it["path"], sz)
                except OSError:
                    bad_files.append({
                        "path": str(it["path"]),
                        "filename": it["filename"],
                        "size_bytes": sz,
                        "reason": "unreadable_io_error",
                    })
                    continue
                by_ht.setdefault(ht, []).append(it)

            for ht_grp in by_ht.values():
                if len(ht_grp) == 1:
                    exact_masters.append(ht_grp[0])
                    continue
                by_sha: Dict[str, List[Dict[str, Any]]] = {}
                for it in ht_grp:
                    try:
                        it["sha256"] = sha256_file(it["path"])
                        by_sha.setdefault(it["sha256"], []).append(it)
                    except OSError:
                        bad_files.append({
                            "path": str(it["path"]),
                            "filename": it["filename"],
                            "size_bytes": sz,
                            "reason": "unreadable_io_error",
                        })
                for sha, s_grp in by_sha.items():
                    s_grp.sort(
                        key=lambda x: (-x["pixels"], -x["bonus"], x["mtime"], len(str(x["path"])))
                    )
                    master = s_grp[0]
                    exact_masters.append(master)
                    for dup in s_grp[1:]:
                        duplicates.append({
                            "path": str(dup["path"]),
                            "filename": dup["filename"],
                            "size_bytes": dup["size_bytes"],
                            "kind": "exact_sha256",
                            "sha256": sha,
                            "kept_master": str(master["path"]),
                        })

        clean_masters: List[Dict[str, Any]] = []
        if perceptual_dedup:
            photos: List[Dict[str, Any]] = []
            non_photos: List[Dict[str, Any]] = []
            for it in exact_masters:
                dh = compute_photo_dhash(it["path"])
                if dh is not None:
                    it["dhash"] = dh
                    photos.append(it)
                else:
                    non_photos.append(it)
            photos.sort(
                key=lambda x: (-x["pixels"], -x["bonus"], -x["size_bytes"], x["mtime"])
            )
            kept_photos: List[Dict[str, Any]] = []
            for ph_it in photos:
                matched_master = None
                for kp in kept_photos:
                    if kp["ym"] == ph_it["ym"] and hamming64(kp["dhash"], ph_it["dhash"]) <= 4:
                        matched_master = kp
                        break
                if matched_master is not None:
                    duplicates.append({
                        "path": str(ph_it["path"]),
                        "filename": ph_it["filename"],
                        "size_bytes": ph_it["size_bytes"],
                        "kind": "perceptual_photo_dhash",
                        "sha256": ph_it.get("sha256", ""),
                        "kept_master": str(matched_master["path"]),
                    })
                else:
                    kept_photos.append(ph_it)
            clean_masters = non_photos + kept_photos
        else:
            clean_masters = exact_masters

        clean_masters.sort(key=lambda x: (x["ym"], x["pillar"], x["filename"].lower()))
        volumes: List[Dict[str, Any]] = []
        cur_vol_idx = 1
        cur_vol_bytes = 0
        cur_vol_count = 0
        planned_ops: List[Dict[str, Any]] = []

        for it in clean_masters:
            f_sz = it["size_bytes"]
            if max_bytes > 0 and cur_vol_count > 0 and (cur_vol_bytes + f_sz) > max_bytes:
                volumes.append({
                    "folder": f"Folder_{cur_vol_idx:03d}",
                    "file_count": cur_vol_count,
                    "size_bytes": cur_vol_bytes,
                    "size_gb": round(cur_vol_bytes / (1024 ** 3), 3),
                    "budget_gb": round(max_bytes / (1024 ** 3), 3),
                    "fill_pct": round(min(100.0, (cur_vol_bytes / max_bytes) * 100.0), 1),
                })
                cur_vol_idx += 1
                cur_vol_bytes = 0
                cur_vol_count = 0

            vol_prefix = f"Folder_{cur_vol_idx:03d}/" if max_bytes > 0 else ""
            if lay == "category_date":
                sub = f"{vol_prefix}{it['pillar']}/{it['ym']}"
            elif lay == "date_category":
                sub = f"{vol_prefix}{it['ym']}/{it['pillar']}"
            else:
                sub = f"{vol_prefix}{it['pillar']}"

            rel_dst = f"{sub}/{it['filename']}"
            cur_vol_bytes += f_sz
            cur_vol_count += 1
            planned_ops.append({"item": it, "rel_dest": rel_dst})

        if cur_vol_count > 0:
            volumes.append({
                "folder": f"Folder_{cur_vol_idx:03d}" if max_bytes > 0 else "(Root)",
                "file_count": cur_vol_count,
                "size_bytes": cur_vol_bytes,
                "size_gb": round(cur_vol_bytes / (1024 ** 3), 3),
                "budget_gb": round(max_bytes / (1024 ** 3), 3) if max_bytes > 0 else 0.0,
                "fill_pct": round(min(100.0, (cur_vol_bytes / max_bytes) * 100.0), 1)
                if max_bytes > 0
                else 100.0,
            })

        dup_bytes = sum(int(d["size_bytes"]) for d in duplicates)
        bad_bytes = sum(int(b["size_bytes"]) for b in bad_files)
        clean_bytes = sum(int(x["item"]["size_bytes"]) for x in planned_ops)

        summary: Dict[str, Any] = {
            "ok": True,
            "dry_run": bool(dry_run),
            "mode": "move" if move_files else "copy",
            "output_dir": str(out_root),
            "max_folder_gb": float(max_folder_gb),
            "layout": lay,
            "total_scanned": len(seen_paths),
            "clean_files_count": len(planned_ops),
            "clean_bytes": clean_bytes,
            "duplicates_eliminated": len(duplicates),
            "duplicate_bytes_saved": dup_bytes,
            "bad_files_eliminated": len(bad_files),
            "bad_bytes_isolated": bad_bytes,
            "total_bytes_reclaimed": dup_bytes + bad_bytes,
            "volumes": volumes,
            "bad_files_sample": bad_files[:80],
            "duplicates_sample": duplicates[:80],
            "planned_sample": [
                {
                    "filename": op["item"]["filename"],
                    "pillar": op["item"]["pillar"],
                    "ym": op["item"]["ym"],
                    "size_bytes": op["item"]["size_bytes"],
                    "rel_dest": op["rel_dest"],
                }
                for op in planned_ops[:100]
            ],
        }
        if dry_run:
            return summary

        out_root.mkdir(parents=True, exist_ok=True)
        out_eng = VaultEngine(out_root)
        runs_dir = out_root / ".vault" / "runs"
        runs_dir.mkdir(parents=True, exist_ok=True)
        run_id = dt.datetime.now().strftime("%Y%m%d_%H%M%S") + "_" + uuid.uuid4().hex[:6]

        journal_ops: List[Dict[str, Any]] = []
        ocr_indexed = 0
        now_s = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        for op in planned_ops:
            it = op["item"]
            src_p: Path = it["path"]
            dst_p = out_root / op["rel_dest"]
            dst_p.parent.mkdir(parents=True, exist_ok=True)
            digest = it.get("sha256") or sha256_file(src_p)
            if dst_p.exists():
                stem, suf = dst_p.stem, dst_p.suffix
                dst_p = dst_p.parent / f"{stem}_{digest[:8]}{suf}"

            act = "move" if move_files else "copy"
            if move_files:
                shutil.move(win_long_path(src_p), win_long_path(dst_p))
            else:
                shutil.copy2(win_long_path(src_p), win_long_path(dst_p))
            fsync_file_and_parent(dst_p)

            rel_norm = normalize_rel_path(str(dst_p.relative_to(out_root)))
            journal_ops.append({
                "action": act,
                "src": str(src_p),
                "dst": str(dst_p),
                "sha256": digest,
            })

            ocr_txt = extract_searchable_text(dst_p) if enable_ocr else ""
            if ocr_txt:
                ocr_indexed += 1

            with out_eng._conn() as con:
                ex = con.execute(
                    "SELECT id FROM vault_files WHERE sha256 = ?", (digest,)
                ).fetchone()
                if not ex:
                    cur = con.execute(
                        "INSERT INTO vault_files"
                        "(sha256, filename, ext, pillar, rel_path, abs_path, "
                        "size_bytes, mtime, added_at, source_hint) "
                        "VALUES (?,?,?,?,?,?,?,?,?,?)",
                        (
                            digest,
                            dst_p.name,
                            it["ext"],
                            it["pillar"],
                            rel_norm,
                            str(dst_p),
                            it["size_bytes"],
                            it["mtime"],
                            now_s,
                            "smart_organizer_v2",
                        ),
                    )
                    rid = cur.lastrowid
                    con.execute(
                        "INSERT INTO vault_fts"
                        "(rowid, filename, pillar, rel_path, ext, source_hint) "
                        "VALUES (?,?,?,?,?,?)",
                        (rid, dst_p.name, it["pillar"], rel_norm, it["ext"], "smart_organizer_v2"),
                    )
                if ocr_txt:
                    con.execute(
                        "INSERT INTO vault_content_fts"
                        "(rel_path, filename, pillar, content_text) VALUES (?,?,?,?)",
                        (rel_norm, dst_p.name, it["pillar"], ocr_txt),
                    )

        if move_files and quarantine_bad:
            q_bad = out_root / "_Quarantine_Bad_Files"
            for bf in bad_files:
                bp = Path(bf["path"])
                if not bp.exists():
                    continue
                q_dst = q_bad / bf["reason"] / bp.name
                q_dst.parent.mkdir(parents=True, exist_ok=True)
                if q_dst.exists():
                    q_dst = q_dst.parent / f"{uuid.uuid4().hex[:6]}_{bp.name}"
                shutil.move(win_long_path(bp), win_long_path(q_dst))
                journal_ops.append({
                    "action": "quarantine_bad",
                    "src": str(bp),
                    "dst": str(q_dst),
                    "reason": bf["reason"],
                })

            q_dup = out_root / "_Quarantine_Duplicates"
            for df in duplicates:
                dp = Path(df["path"])
                if not dp.exists():
                    continue
                qd_dst = q_dup / dp.name
                qd_dst.parent.mkdir(parents=True, exist_ok=True)
                if qd_dst.exists():
                    qd_dst = qd_dst.parent / f"{uuid.uuid4().hex[:6]}_{dp.name}"
                shutil.move(win_long_path(dp), win_long_path(qd_dst))
                journal_ops.append({
                    "action": "quarantine_dup",
                    "src": str(dp),
                    "dst": str(qd_dst),
                    "kept_master": df["kept_master"],
                })

        journal_path = runs_dir / f"run_{run_id}.json"
        journal_payload = {
            "run_id": run_id,
            "created_at": now_s,
            "output_dir": str(out_root),
            "mode": "move" if move_files else "copy",
            "undone": False,
            "ocr_indexed": ocr_indexed,
            "operations": journal_ops,
        }
        journal_path.write_text(
            json.dumps(journal_payload, indent=2), encoding="utf-8"
        )
        fsync_file_and_parent(journal_path)

        summary["run_id"] = run_id
        summary["journal_path"] = str(journal_path)
        summary["ocr_indexed"] = ocr_indexed
        return summary


def list_organize_runs(output_dir: str) -> List[Dict[str, Any]]:
    runs_dir = Path(output_dir).expanduser().resolve() / ".vault" / "runs"
    if not runs_dir.is_dir():
        return []
    out: List[Dict[str, Any]] = []
    for jf in sorted(runs_dir.glob("run_*.json"), reverse=True)[:25]:
        try:
            d = json.loads(jf.read_text(encoding="utf-8"))
            out.append({
                "run_id": d.get("run_id"),
                "created_at": d.get("created_at"),
                "mode": d.get("mode"),
                "undone": bool(d.get("undone")),
                "op_count": len(d.get("operations") or []),
            })
        except Exception:
            continue
    return out


def undo_organize_run(output_dir: str, run_id: Optional[str] = None) -> Dict[str, Any]:
    root = Path(output_dir).expanduser().resolve()
    runs_dir = root / ".vault" / "runs"
    if not runs_dir.is_dir():
        return {"ok": False, "error": "No organizer run journals found."}
    if run_id:
        jf = runs_dir / f"run_{run_id}.json"
    else:
        cands = sorted(runs_dir.glob("run_*.json"), reverse=True)
        jf = next(
            (
                p for p in cands
                if not json.loads(p.read_text(encoding="utf-8")).get("undone")
            ),
            Path(""),
        )
    if not jf.is_file():
        return {"ok": False, "error": "No active run journal found to undo."}

    data = json.loads(jf.read_text(encoding="utf-8"))
    if data.get("undone"):
        return {"ok": False, "error": f"Run {data.get('run_id')} was already undone."}

    restored = removed = 0
    for op in reversed(data.get("operations") or []):
        act = op.get("action")
        src_p = Path(op["src"])
        dst_p = Path(op["dst"])
        if act in ("move", "quarantine_bad", "quarantine_dup"):
            if dst_p.exists():
                src_p.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(win_long_path(dst_p), win_long_path(src_p))
                restored += 1
        elif act == "copy":
            if dst_p.exists():
                dst_p.unlink(missing_ok=True)
                removed += 1

    data["undone"] = True
    data["undone_at"] = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    jf.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return {
        "ok": True,
        "run_id": data.get("run_id"),
        "restored_moved_files": restored,
        "removed_copied_files": removed,
    }
