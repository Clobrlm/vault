# Clobr Vault v2.0.0

Standalone local-first file & photo organizer, bad/corrupt file quarantine tool, streaming SHA-256 + perceptual photo deduplicator, manageable folder-size packer, and offline Apple Vision OCR + SQLite FTS5 search engine.

## Download & Install (100% Local - Zero Cloud Dependencies)

- **macOS Apple Silicon Installer (`.dmg`)**: Download `Clobr-Vault-macOS-arm64.dmg` from [GitHub Releases](https://github.com/Clobrlm/vault/releases/latest) and drag **Clobr Vault.app** to `/Applications`.
- **Homebrew (macOS / Linux)**:
  ```bash
  brew install clobrlm/tap/clobr-vault
  clobr-vault
  ```
- **From Source (Python 3.10+)**:
  ```bash
  pip install -r requirements.txt
  python3 vault_app.py
  ```

## Key Capabilities in v2.0.0

1. **Manageable Folder-Size Budget Packer (`Folder_001`, `Folder_002`, ...)**: Packs clean originals into size-capped folders (`10 GB`, `25 GB`, `50 GB`, `100 GB`) organized by `Category / Capture YYYY-MM` via binary EXIF `DateTimeOriginal` parsing.
2. **Bad & Corrupt File Eliminator**: Quarantines `0`-byte files, OS cruft (`.DS_Store`, `Thumbs.db`, `._*`), incomplete `.crdownload`/`.part` files, truncated JPEGs/PNGs/PDFs, broken `HEIC`/`MP4`/`MOV` containers, and corrupted `ZIP`/Office archives into `_Quarantine_Bad_Files/`.
3. **2-Stage Exact + Perceptual Photo Deduplication**: Size-bucket + 64 KiB head/tail pre-filter + streaming 4 MiB `SHA-256` exact dedup paired with 64-bit `dHash` near-duplicate photo grouping keeping the highest-resolution master.
4. **Offline Document & Apple Vision OCR Search**: Indexes `.pdf`, `.docx`, `.xlsx`, text files, and macOS `Vision.framework` (`VNRecognizeTextRequest`) image OCR into local SQLite FTS5.
5. **Dry-Run Preview & 1-Click Undo**: Preview space savings and planned folder volumes before touching files, backed by JSON run journals for instant rollback.

## License

MIT License - Copyright (c) 2026 Clobr Contributors.
