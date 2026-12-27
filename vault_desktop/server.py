"""Vault v1.2.0 FastAPI Server — Headless Multi-Surface Engine & Optional Local Desktop UI."""
from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from pathlib import Path
import platform
import shutil
import subprocess
import tempfile
import threading
import time
from typing import Callable, Dict, List, Optional, Sequence
import uuid

from fastapi import FastAPI, File, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse

from . import __version__
from .engine import VaultEngine
from .smart_organizer import SmartOrganizer, list_organize_runs, undo_organize_run
from .ui import render_vault_desktop_html
from .watcher import InboxWatcher, ingest_stream_atomic, process_inbox_once


def native_pick_folder(prompt: str = "Select Folder") -> str:
    sys_name = platform.system()
    try:
        if sys_name == "Darwin":
            scr = f'POSIX path of (choose folder with prompt "{prompt}")'
            r = subprocess.run(
                ["osascript", "-e", scr],
                capture_output=True, text=True, timeout=120,
            )
            if r.returncode == 0:
                return r.stdout.strip()
        elif sys_name == "Windows":
            ps = (
                "Add-Type -AssemblyName System.Windows.Forms; "
                "$f = New-Object System.Windows.Forms.FolderBrowserDialog; "
                f"$f.Description = '{prompt}'; $f.ShowNewFolderButton = $true; "
                "if ($f.ShowDialog() -eq 'OK') { Write-Output $f.SelectedPath }"
            )
            r = subprocess.run(
                ["powershell", "-NoProfile", "-STA", "-Command", ps],
                capture_output=True, text=True, timeout=120,
            )
            if r.returncode == 0:
                return r.stdout.strip()
        else:
            for cmd in (
                ["zenity", "--file-selection", "--directory", f"--title={prompt}"],
                ["kdialog", "--getexistingdirectory", str(Path.home())],
            ):
                if shutil.which(cmd[0]):
                    r = subprocess.run(
                        cmd, capture_output=True, text=True, timeout=120
                    )
                    if r.returncode == 0:
                        return r.stdout.strip()
    except Exception:
        pass
    try:
        import tkinter as tk
        from tkinter import filedialog
        root = tk.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        sel = filedialog.askdirectory(title=prompt)
        root.destroy()
        return sel or ""
    except Exception:
        return ""


def create_app(
    vault_root: Optional[str] = None,
    on_shutdown: Optional[Callable[[], None]] = None,
    engine_only: bool = False,
    watch_inbox: bool = False,
    inbox_interval: float = 2.0,
    webhook_urls: Optional[Sequence[str]] = None,
) -> FastAPI:
    eng = VaultEngine(Path(vault_root) if vault_root else None)
    hooks = list(webhook_urls or [])
    watcher: Optional[InboxWatcher] = (
        InboxWatcher(eng, interval_s=inbox_interval, webhook_urls=hooks)
        if watch_inbox
        else None
    )

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        if watcher is not None:
            watcher.start()
        try:
            yield
        finally:
            if watcher is not None:
                watcher.stop()

    app = FastAPI(
        title="Vault — Made by Clobr",
        version=__version__,
        docs_url=None,
        redoc_url=None,
        lifespan=lifespan,
    )
    app.state.engine = eng
    app.state.engine_only = engine_only
    app.state.watcher = watcher
    app.state.webhook_urls = hooks
    app.state.clients: Dict[str, float] = {}
    app.state.ever_connected = False

    @app.middleware("http")
    async def telemetry_headers_mw(request: Request, call_next):
        req_id = (
            request.headers.get("x-request-id") or uuid.uuid4().hex
        ).strip()
        request.state.request_id = req_id
        t0 = time.perf_counter()
        response = await call_next(request)
        ms = (time.perf_counter() - t0) * 1000.0
        response.headers["X-Request-ID"] = req_id
        response.headers["X-Response-Time-Ms"] = f"{ms:.2f}"
        return response

    @app.get("/")
    async def index():
        if engine_only:
            return JSONResponse({
                "ok": True,
                "engine": "clobr-vault",
                "mode": "headless",
                "version": __version__,
                "vault_root": str(eng.root),
            })
        return HTMLResponse(render_vault_desktop_html())

    @app.get("/health")
    @app.get("/api/health")
    async def health():
        return JSONResponse({
            "ok": True,
            "app": "Vault Engine" if engine_only else "Vault Desktop",
            "mode": "headless" if engine_only else "desktop",
            "version": __version__,
            "vault_root": str(eng.root),
        })

    @app.get("/api/healthz")
    async def healthz():
        return JSONResponse({
            "status": "ok",
            "version": __version__,
            "mode": "headless" if engine_only else "desktop",
        })

    @app.get("/api/readyz")
    async def readyz(request: Request):
        def _probe_db() -> bool:
            with eng._conn() as con:
                row = con.execute("SELECT 1").fetchone()
                return bool(row and row[0] == 1)

        try:
            db_ok = await asyncio.wait_for(
                asyncio.to_thread(_probe_db), timeout=2.0
            )
        except Exception as exc:
            rid = getattr(request.state, "request_id", uuid.uuid4().hex)
            return JSONResponse(
                {
                    "error": {
                        "code": "STORAGE_NOT_READY",
                        "message": str(exc),
                        "request_id": rid,
                        "fields": {},
                    }
                },
                status_code=503,
            )
        return JSONResponse({
            "status": "ready" if db_ok else "degraded",
            "sqlite_ok": db_ok,
            "watcher_active": bool(watcher and watcher.is_running),
            "vault_root": str(eng.root),
        })

    @app.post("/api/v1/ingest")
    async def headless_ingest(
        request: Request,
        file: Optional[UploadFile] = File(default=None),
        assetData: Optional[UploadFile] = File(default=None),
    ):
        rid = getattr(request.state, "request_id", uuid.uuid4().hex)
        up = file or assetData
        if up is None:
            return JSONResponse(
                {
                    "error": {
                        "code": "MISSING_FILE",
                        "message": "Multipart field 'file' or 'assetData' is required.",
                        "request_id": rid,
                        "fields": {"file": "required"},
                    }
                },
                status_code=400,
            )
        target_dir = request.headers.get("x-vault-target-dir", "")
        policy = request.headers.get("x-vault-conflict-policy", "skip")
        fname = (
            up.filename
            or request.headers.get("x-vault-filename")
            or "upload.bin"
        )
        res = await asyncio.to_thread(
            ingest_stream_atomic,
            eng,
            fname,
            up.file,
            target_dir,
            policy,
            hooks,
        )
        code = 200 if res.get("duplicate") else 201
        return JSONResponse(res, status_code=code)

    @app.post("/api/v1/inbox/sync")
    async def headless_inbox_sync():
        stats = await asyncio.to_thread(process_inbox_once, eng, hooks)
        return JSONResponse({"ok": True, **stats})

    @app.get("/api/vault/overview")
    async def overview():
        data = await asyncio.to_thread(eng.overview)
        return JSONResponse(data)

    @app.post("/api/vault/pick-folder")
    async def pick_folder(request: Request):
        body = await request.json()
        chosen = await asyncio.to_thread(
            native_pick_folder, str(body.get("prompt") or "Select Folder")
        )
        return JSONResponse({"ok": bool(chosen), "path": chosen})

    @app.post("/api/vault/heartbeat")
    async def heartbeat(cid: str = "default"):
        app.state.clients[cid] = time.time()
        app.state.ever_connected = True
        return JSONResponse({"ok": True})

    @app.post("/api/vault/client-close")
    async def client_close(cid: str = "default"):
        app.state.clients.pop(cid, None)
        if on_shutdown and app.state.ever_connected and not app.state.clients:
            def _delayed_check():
                time.sleep(6.0)
                if not app.state.clients and on_shutdown:
                    on_shutdown()
            threading.Thread(target=_delayed_check, daemon=True).start()
        return JSONResponse({"ok": True})

    @app.post("/api/vault/shutdown")
    async def shutdown():
        if on_shutdown:
            threading.Thread(
                target=lambda: (time.sleep(0.25), on_shutdown()),
                daemon=True,
            ).start()
        return JSONResponse({"ok": True, "shutting_down": True})

    @app.post("/api/vault/set-root")
    async def set_root(request: Request):
        body = await request.json()
        res = await asyncio.to_thread(
            eng.set_root, str(body.get("vault_root") or "")
        )
        return JSONResponse(res)

    @app.post("/api/vault/import-upload")
    async def import_upload(files: List[UploadFile] = File(...)):
        imported = dups = 0
        tmp_dir = Path(tempfile.mkdtemp(prefix="vault_up_"))
        try:
            for uf in files:
                dst = tmp_dir / Path(uf.filename or "upload.bin").name
                with dst.open("wb") as out:
                    shutil.copyfileobj(uf.file, out)
                res = await asyncio.to_thread(
                    eng.ingest_file, dst, True, "drag_drop"
                )
                if res.get("status") == "imported":
                    imported += 1
                elif res.get("status") == "duplicate_skipped":
                    dups += 1
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)
        return JSONResponse({
            "ok": True, "imported": imported, "duplicates_skipped": dups
        })

    @app.post("/api/vault/scan-folder")
    async def scan_folder(request: Request):
        body = await request.json()
        res = await asyncio.to_thread(
            eng.scan_folder,
            str(body.get("folder") or ""),
            bool(body.get("copy_into_vault", True)),
            bool(body.get("move_files", False)),
        )
        return JSONResponse(res)

    @app.get("/api/vault/search")
    async def search(q: str = "", pillar: str = ""):
        items = await asyncio.to_thread(eng.search, q, pillar)
        return JSONResponse({"ok": True, "items": items})

    @app.post("/api/vault/duplicates")
    async def duplicates(request: Request):
        body = await request.json()
        res = await asyncio.to_thread(
            eng.scan_folder_duplicates, str(body.get("folder") or "")
        )
        return JSONResponse(res)

    @app.post("/api/vault/purge-duplicates")
    async def purge_duplicates(request: Request):
        body = await request.json()
        res = await asyncio.to_thread(
            eng.purge_duplicates,
            str(body.get("folder") or ""),
            bool(body.get("dry_run", True)),
            body.get("quarantine_dir") or None,
            body.get("permanent_from_manifest") or None,
        )
        return JSONResponse(res, status_code=200 if res.get("ok") else 400)

    @app.post("/api/vault/export-snapshot")
    async def export_snapshot(request: Request):
        body = await request.json()
        res = await asyncio.to_thread(
            eng.export_snapshot_manifest, str(body.get("target_dir") or "")
        )
        return JSONResponse(res)


    organizer = SmartOrganizer(eng)

    @app.post("/api/vault/smart-organize/plan")
    async def smart_organize_plan(request: Request):
        body = await request.json()
        srcs = body.get("source_dirs") or ([body["source_dir"]] if body.get("source_dir") else [])
        res = await asyncio.to_thread(
            organizer.run,
            srcs,
            str(body.get("output_dir") or ""),
            float(body.get("max_folder_gb", 25.0)),
            str(body.get("layout") or "category_date"),
            bool(body.get("move_files", False)),
            True,
            bool(body.get("quarantine_bad", True)),
            bool(body.get("perceptual_dedup", True)),
            bool(body.get("enable_ocr", True)),
        )
        return JSONResponse(res, status_code=200 if res.get("ok") else 400)

    @app.post("/api/vault/smart-organize/execute")
    async def smart_organize_execute(request: Request):
        body = await request.json()
        srcs = body.get("source_dirs") or ([body["source_dir"]] if body.get("source_dir") else [])
        res = await asyncio.to_thread(
            organizer.run,
            srcs,
            str(body.get("output_dir") or ""),
            float(body.get("max_folder_gb", 25.0)),
            str(body.get("layout") or "category_date"),
            bool(body.get("move_files", False)),
            False,
            bool(body.get("quarantine_bad", True)),
            bool(body.get("perceptual_dedup", True)),
            bool(body.get("enable_ocr", True)),
        )
        return JSONResponse(res, status_code=200 if res.get("ok") else 400)

    @app.get("/api/vault/smart-organize/runs")
    async def smart_organize_runs(output_dir: str = ""):
        target = output_dir.strip() or str(eng.root / "Organized")
        runs = await asyncio.to_thread(list_organize_runs, target)
        return JSONResponse({"ok": True, "output_dir": target, "runs": runs})

    @app.post("/api/vault/smart-organize/undo")
    async def smart_organize_undo(request: Request):
        body = await request.json()
        target = str(body.get("output_dir") or "").strip() or str(eng.root / "Organized")
        res = await asyncio.to_thread(undo_organize_run, target, body.get("run_id"))
        return JSONResponse(res, status_code=200 if res.get("ok") else 400)

    return app
