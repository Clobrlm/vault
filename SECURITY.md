# Security Policy — Clobr Vault (`v1.1.1`)

**Made by Clobr** &middot; Copyright (c) 2026 **Clobr Contributors**

## Supported Versions

| Version | Supported |
| --- | --- |
| `1.1.1` | Yes (Active Hardened Release) |
| `< 1.1.1` | Upgrade to `1.1.1` |

## Security Architecture Highlights

- **Local-First Air-Gapped Execution**: Runs strictly on `127.0.0.1` with zero telemetry or cloud accounts.
- **Symlink, Special-File & Atomic Bundle Protection**: Traversal uses `os.lstat` (`follow_symlinks=False`), skips symlinks/FIFOs/devices, and excludes macOS atomic bundles (`.app`, `.photoslibrary`, `.logicx`, `.xcodeproj`, `.framework`) and VCS/env trees (`.git`, `.venv`, `node_modules`).
- **Two-Phase Quarantine Duplicate Reclamation**: Defaults to non-destructive `dry_run` preview and stages duplicates into quarantine with a verified SHA-256 JSON manifest before any permanent deletion.
- **Hardened SQLite WAL + FTS5 Sanitizer & Fsync-Verified USB-C Snapshots**: Escapes FTS5 operators (`"`, `*`, `:`, `NEAR`, `NOT`, `OR`, `()`) and verifies post-copy SHA-256 + `os.fsync` on snapshot exports.

## Reporting a Vulnerability

Please **do not open public GitHub issues** for suspected security, cryptographic, or isolation vulnerabilities.

Report vulnerabilities privately through either official channel:
1. **GitHub Private Vulnerability Reporting**: `https://github.com/Clobrlm/vault/security/advisories/new`
2. **Clobr Security Disclosure Portal**: `https://clobrlm.com/security`

Include reproduction steps, affected version/commit SHA, and platform details. We acknowledge verified reports within 48 hours and coordinate patched releases and advisories with credit to reporters.
