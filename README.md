# Vault (`v1.2.0`)

**Made by Clobr** (`clobr.org` · `clobrlm.com`)

**Standalone, local-first file organizer, 1:1 streaming SHA-256 deduplicator, instant SQLite FTS5 search engine, and portable USB-C backup tool for Windows, macOS, and Linux.**

Runs locally on `127.0.0.1` with zero cloud accounts, zero telemetry, and full cross-platform support.

## Headless Multi-Surface Backend Engine (`v1.2.0`)

Run `clobr-vault` as a pure headless JSON ingest, SHA-256 deduplication, and background `/Inbox` sorting engine behind self-hosted file drives and photo galleries (with zero frontend HTML served):

```bash
clobr-vault --engine-only --watch-inbox --host 127.0.0.1 --port 8765 --vault ~/Vault
```

- **`POST /api/v1/ingest`**: Atomic `.vault_part_*` streaming multipart upload (`file` or `assetData`) with 4 MB chunked SHA-256 deduplication (`201` created / `200` `duplicate: true`), `X-Vault-Target-Dir`, and `X-Vault-Conflict-Policy: skip | hardlink | rename | replace` (preserving folder placement via zero-extra-byte OS hardlinks).
- **Background `/Inbox` Watcher (`--watch-inbox` & `POST /api/v1/inbox/sync`)**: Automatically sorts completed drops in `<vault_root>/Inbox` into the 7 pillars by year, deletes 1:1 SHA-256 duplicates, ignores in-flight `.part`/`.tmp` transfers, and optionally fires webhook notifications (`CLOBR_VAULT_WEBHOOK_URLS`).
- **Probes & Telemetry**: `GET /api/healthz`, `GET /api/readyz` (live SQLite probe), `X-Request-ID`, and `X-Response-Time-Ms` headers on every response.

## Highlights

- **Streaming 4 MB SHA-256 Deduplication**: Hashes multi-gigabyte videos, disk images, and archives with flat memory usage and skips byte-identical duplicates automatically.
- **7-Pillar Auto-Organization**: Organizes imports cleanly into `Documents`, `Photos`, `Videos`, `Audio`, `Code_Data`, `Archives`, and `Other` by year.
- **Direct Local Disk & Volume Scanner**: Index or organize existing macOS (`~/Downloads`, `/Volumes/...`), Windows (`C:\Users\...`), and Linux directories in place.
- **Instant SQLite WAL + FTS5 Full-Text Search**: Sub-millisecond filename, extension, category, and path lookup (`/` keyboard shortcut) with live progress telemetry.
- **Duplicate Reclaimer & Portable USB-C Snapshot Exporter**: Reclaim duplicate storage safely and export self-verifying snapshots with a cryptographic `SHA256SUMS.txt` manifest.

## Run From Source (macOS / Windows / Linux)

```bash
pip install -r requirements.txt
python3 vault_app.py
```

Run headless self-verification and air-gap audit:

```bash
python3 scripts/airgap_audit.py .
python3 vault_app.py --self-test
```

## Build Native Standalone Executables

- **macOS**: `./scripts/build_macos.sh` -> `dist/Vault.app`
- **Windows (PowerShell)**: `.\scripts\build_windows.ps1` -> `dist\Vault-Windows-x64.exe`
- **Linux**: `./scripts/build_linux.sh` -> `dist/Vault-Linux-x64.tar.gz`

## License

MIT License · Copyright (c) 2026 **Clobr Contributors** (`clobr.org` · `clobrlm.com`)
