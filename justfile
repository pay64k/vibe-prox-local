set windows-shell := ["powershell.exe", "-NoLogo", "-Command"]

python := env_var_or_default("PYTHON", "py -3.15")
version := trim(read("VERSION"))

default:
    @just --list

init:
    {{python}} -m pip install -r requirements.txt
    {{python}} -c "import PySide6.QtCore" 2>$null; if ($LASTEXITCODE -ne 0) { {{python}} -m pip install --force-reinstall --no-deps PySide6_Essentials; if ($LASTEXITCODE -ne 0) { throw "PySide6 Essentials reinstall failed" }; {{python}} -c "import PySide6.QtCore"; if ($LASTEXITCODE -ne 0) { throw "PySide6.QtCore still cannot be imported after reinstall" } }

run: init
    {{python}} prox_local.py

test: init
    {{python}} -m unittest discover -s tests -v

build: init
    {{python}} -m pip install -r requirements-build.txt
    {{python}} -m PyInstaller --noconfirm --clean --windowed --name ProxLocal-{{version}} --icon "assets/prox_local.ico" --add-data "assets;assets" --add-data "VERSION;." --add-data "prox_local_core/upscaler/cpu_inference_worker.py;prox_local_core/upscaler" prox_local.py

installer: build
    $iscc = (Get-Command iscc -ErrorAction SilentlyContinue).Source; \
    if (-not $iscc) { foreach ($candidate in @("$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe", "$env:ProgramFiles\Inno Setup 6\ISCC.exe", "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe")) { if (Test-Path -LiteralPath $candidate) { $iscc = $candidate; break } } }; \
    if (-not $iscc) { throw "Inno Setup 6 (ISCC.exe) was not found. Install it with: winget install --id JRSoftware.InnoSetup" }; \
    & $iscc "/DAppVersion={{version}}" "/DSourceDir=dist/ProxLocal-{{version}}" installer.iss; \
    if ($LASTEXITCODE -ne 0) { throw "Inno Setup compilation failed with exit code $LASTEXITCODE" }; \
    Write-Host "Installer created: dist/ProxLocal-{{version}}-Setup.exe"
