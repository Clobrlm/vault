$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)
python -m pip install fastapi uvicorn python-multipart pyinstaller
pyinstaller --noconfirm --clean --paths . --collect-submodules vault_desktop --collect-submodules uvicorn --collect-submodules fastapi --collect-submodules starlette --collect-submodules anyio --collect-submodules multipart --collect-submodules python_multipart --noconsole --onefile --name "Vault-Windows-x64" vault_app.py
.\dist\Vault-Windows-x64.exe --self-test
