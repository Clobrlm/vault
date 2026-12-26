#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
python3 -m pip install -q fastapi uvicorn python-multipart pyinstaller
pyinstaller --noconfirm --clean --paths . --collect-submodules vault_desktop --collect-submodules uvicorn --collect-submodules fastapi --collect-submodules starlette --collect-submodules anyio --collect-submodules multipart --collect-submodules python_multipart --onefile --name "Vault-Linux-x64" vault_app.py
./dist/Vault-Linux-x64 --self-test
tar -czf dist/Vault-Linux-x64.tar.gz -C dist Vault-Linux-x64
