#!/usr/bin/env python3
"""Vault v2.0.0 Standalone Headless Engine & Desktop Launcher (Windows, macOS, Linux)."""
from __future__ import annotations

import argparse
import io
import json
import os
from pathlib import Path
import platform
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import urllib.request
import webbrowser

if sys.stdout is None or sys.stderr is None:
    try:
        _log_fh = open(Path.home() / ".vault_desktop.log", "a", encoding="utf-8")
    except Exception:
        _log_fh = io.StringIO()
    if sys.stdout is None:
        sys.stdout = _log_fh
    if sys.stderr is None:
        sys.stderr = _log_fh

from vault_desktop import __version__

if "--version" in sys.argv[1:] or "-V" in sys.argv[1:]:
    print(f"clobr-vault {__version__}")
    raise SystemExit(0)

import uvicorn
from vault_desktop.server import create_app


def _local_url(host: str, port: int) -> str:
    return urllib.parse.urlunsplit(("http", f"{host}:{port}", "", "", ""))


def pick_free_port(preferred: int = 8770) -> int:
    for p in [preferred] + list(range(8771, 8810)):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            if s.connect_ex(("127.0.0.1", p)) != 0:
                return p
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def wait_ready(url: str, timeout_s: float = 10.0) -> bool:
    t0 = time.time()
    while time.time() - t0 < timeout_s:
        try:
            if urllib.request.urlopen(url + "/api/health", timeout=1.0).status == 200:
                return True
        except Exception:
            time.sleep(0.12)
    return False


def open_chromeless_app_window(url: str) -> bool:
    sys_name = platform.system()
    candidates = []
    if sys_name == "Windows":
        for env_k in ("PROGRAMFILES(X86)", "PROGRAMFILES", "LOCALAPPDATA"):
            base = os.environ.get(env_k, "")
            if base:
                candidates.extend([
                    os.path.join(base, "Microsoft", "Edge", "Application", "msedge.exe"),
                    os.path.join(base, "Google", "Chrome", "Application", "chrome.exe"),
                ])
    elif sys_name == "Darwin":
        candidates.extend([
            "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
            "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
            "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
        ])
    else:
        for b in ("chromium", "chromium-browser", "google-chrome", "microsoft-edge"):
            found = shutil.which(b)
            if found:
                candidates.append(found)
    for exe in candidates:
        if os.path.isfile(exe):
            try:
                subprocess.Popen(
                    [exe, f"--app={url}", "--window-size=1260,820"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                return True
            except Exception:
                pass
    webbrowser.open(url)
    return True


def run_self_test() -> int:
    with tempfile.TemporaryDirectory(prefix="vault_selftest_", ignore_cleanup_errors=True) as td:
        tp = Path(td)
        port = pick_free_port(18770)
        url = _local_url("127.0.0.1", port)
        srv_holder = []
        app = create_app(
            str(tp / "VaultData"),
            on_shutdown=lambda: setattr(srv_holder[0], "should_exit", True),
            engine_only=True,
            watch_inbox=True,
            inbox_interval=0.3,
        )
        cfg = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error", log_config=None)
        srv = uvicorn.Server(cfg)
        srv_holder.append(srv)
        th = threading.Thread(target=srv.run, daemon=True)
        th.start()
        assert wait_ready(url, 10.0), "Server failed to become ready"

        with urllib.request.urlopen(url + "/api/healthz", timeout=4.0) as rh:
            assert rh.status == 200 and rh.headers.get("X-Request-ID")
        with urllib.request.urlopen(url + "/api/readyz", timeout=4.0) as rr:
            assert json.loads(rr.read().decode("utf-8"))["status"] == "ready"

        src = tp / "incoming"
        src.mkdir()
        (src / "invoice_2026.pdf").write_bytes(b"VAULT-SELFTEST-PDF-001")
        (src / "invoice_2026_copy.pdf").write_bytes(b"VAULT-SELFTEST-PDF-001")
        (src / "vacation.jpg").write_bytes(b"VAULT-SELFTEST-JPG-002")

        req = urllib.request.Request(
            url + "/api/vault/scan-folder",
            data=json.dumps({"folder": str(src), "copy_into_vault": True}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        scan_res = json.loads(urllib.request.urlopen(req, timeout=5.0).read().decode("utf-8"))
        assert scan_res["ok"] and scan_res["imported"] == 2 and scan_res["duplicates_skipped"] == 1

        srch = json.loads(urllib.request.urlopen(url + "/api/vault/search?q=invoice_2026", timeout=5.0).read().decode("utf-8"))
        assert len(srch["items"]) == 1 and srch["items"][0]["pillar"] == "Documents", f"Bad search: {srch}"

        sreq = urllib.request.Request(
            url + "/api/vault/export-snapshot",
            data=json.dumps({"target_dir": str(tp / "usb_backup")}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        snap_res = json.loads(urllib.request.urlopen(sreq, timeout=5.0).read().decode("utf-8"))
        assert snap_res["ok"] and snap_res["files_exported"] == 2 and snap_res.get("fsync_verified") is True

        srv.should_exit = True
        th.join(timeout=3.0)
    print(f"[VAULT SELF-TEST PASS] clobr-vault v{__version__} ({platform.system()} {platform.machine()})")
    return 0


def main() -> None:
    ap = argparse.ArgumentParser(prog="clobr-vault", description=f"Vault v{__version__} — Made by Clobr")
    ap.add_argument("-V", "--version", action="version", version=f"clobr-vault {__version__}")
    ap.add_argument("--host", default="127.0.0.1", help="Bind address (default: 127.0.0.1)")
    ap.add_argument("--port", type=int, default=0, help="Port (0 = auto-select free port)")
    ap.add_argument("--vault", default="", help="Custom Vault directory path (default: ~/Vault)")
    ap.add_argument("--engine-only", action="store_true", help="Run pure headless JSON ingest/search engine without frontend HTML")
    ap.add_argument("--watch-inbox", action="store_true", help="Start background Inbox auto-sort and SHA-256 deduplication watcher")
    ap.add_argument("--inbox-interval", type=float, default=2.0, help="Inbox watcher poll interval in seconds (default: 2.0)")
    ap.add_argument("--headless", action="store_true", help="Run server without opening a desktop window")
    ap.add_argument("--self-test", action="store_true", help="Run automated binary self-test and exit")
    ap.add_argument("--organize", default="", help="Source folder to smart-organize")
    ap.add_argument("--out", default="", help="Output folder for --organize")
    ap.add_argument("--max-gb", type=float, default=25.0, help="Max GB per volume folder")
    ap.add_argument("--move", action="store_true", help="Move & quarantine instead of safe copy")
    ap.add_argument("--execute", action="store_true", help="Execute changes (default is dry-run)")
    args = ap.parse_args()
    if args.organize:
        from vault_desktop.smart_organizer import SmartOrganizer
        res = SmartOrganizer().run([args.organize], args.out, max_folder_gb=args.max_gb, move_files=args.move, dry_run=(not args.execute))
        print(json.dumps(res, indent=2))
        raise SystemExit(0 if res.get('ok') else 1)

    if args.self_test:
        try:
            rc = run_self_test()
        except Exception as exc:
            try:
                (Path.home() / ".vault_selftest_err.log").write_text(str(exc), encoding="utf-8")
            except Exception:
                pass
            os._exit(1)
        os._exit(rc)

    port = args.port or pick_free_port(8770)
    url = _local_url(args.host, port)
    srv_ref = []
    is_headless = bool(args.headless or args.engine_only)
    hooks_env = [
        u.strip()
        for u in os.environ.get("CLOBR_VAULT_WEBHOOK_URLS", "").split(",")
        if u.strip()
    ]
    app = create_app(
        args.vault or None,
        on_shutdown=(None if is_headless else (lambda: setattr(srv_ref[0], "should_exit", True))),
        engine_only=bool(args.engine_only),
        watch_inbox=bool(args.watch_inbox),
        inbox_interval=float(args.inbox_interval),
        webhook_urls=hooks_env,
    )
    cfg = uvicorn.Config(app, host=args.host, port=port, log_level="warning", log_config=None)
    srv = uvicorn.Server(cfg)
    srv_ref.append(srv)

    if is_headless:
        mode_lbl = "Headless Engine" if args.engine_only else "Vault Server"
        print(f"[{mode_lbl} v{__version__}] Listening on {url}")
        srv.run()
        return

    th = threading.Thread(target=srv.run, daemon=True)
    th.start()
    wait_ready(url)

    try:
        import webview  # type: ignore
        webview.create_window("Vault", url, width=1260, height=820, min_size=(900, 620))
        webview.start()
        srv.should_exit = True
        return
    except Exception:
        pass

    open_chromeless_app_window(url)
    try:
        while th.is_alive() and not srv.should_exit:
            if app.state.ever_connected and app.state.clients:
                now = time.time()
                app.state.clients = {k: ts for k, ts in app.state.clients.items() if now - ts < 180.0}
                if not app.state.clients:
                    srv.should_exit = True
                    break
            time.sleep(0.5)
    except KeyboardInterrupt:
        srv.should_exit = True


if __name__ == "__main__":
    main()
