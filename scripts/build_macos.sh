#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p build dist

swiftc -O scripts/macos_vision_ocr.swift -o build/clobr-vision-ocr \
  -framework Vision -framework AppKit

python3 -m pip install -q --upgrade pip \
  fastapi uvicorn python-multipart pyinstaller pillow

pyinstaller --noconfirm --clean --paths . \
  --collect-submodules vault_desktop \
  --collect-submodules uvicorn \
  --collect-submodules fastapi \
  --collect-submodules starlette \
  --collect-submodules anyio \
  --collect-submodules multipart \
  --collect-submodules python_multipart \
  --collect-submodules PIL \
  --windowed --name "Clobr Vault" vault_app.py

cp build/clobr-vision-ocr "dist/Clobr Vault.app/Contents/MacOS/clobr-vision-ocr"
chmod +x "dist/Clobr Vault.app/Contents/MacOS/clobr-vision-ocr"
codesign --force --deep --sign - "dist/Clobr Vault.app"

"./dist/Clobr Vault.app/Contents/MacOS/Clobr Vault" --self-test

rm -rf dist/dmg_stage
mkdir -p dist/dmg_stage
cp -R "dist/Clobr Vault.app" "dist/dmg_stage/Clobr Vault.app"
ln -s /Applications "dist/dmg_stage/Applications"

ARCH="$(uname -m)"
hdiutil create -volname "Clobr Vault" \
  -srcfolder dist/dmg_stage -ov -format UDZO \
  "dist/Clobr-Vault-macOS-${ARCH}.dmg"

(cd dist && ditto -c -k --sequesterRsrc --keepParent \
  "Clobr Vault.app" "Clobr-Vault-macOS-${ARCH}.zip")