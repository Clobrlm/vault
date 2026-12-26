#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
python3 -m pip install -q fastapi uvicorn python-multipart pyinstaller
pyinstaller --noconfirm --clean --paths . --collect-submodules vault_desktop --collect-submodules uvicorn --collect-submodules fastapi --collect-submodules starlette --collect-submodules anyio --collect-submodules multipart --collect-submodules python_multipart --windowed --name "Vault" vault_app.py
./dist/Vault.app/Contents/MacOS/Vault --self-test
cd dist && ditto -c -k --sequesterRsrc --keepParent Vault.app Vault-macOS-$(uname -m).zip
