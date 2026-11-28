default:
    @just --list

run:
    python prox_local.py

test:
    python -m unittest discover -s tests -v

build:
    python -m pip install -r requirements-build.txt
    python -m PyInstaller --noconfirm --clean --windowed --name ProxLocal --collect-all tkinterdnd2 prox_local.py
