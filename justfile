set windows-shell := ["powershell.exe", "-NoLogo", "-Command"]

python := env_var_or_default("PYTHON", "py -3.15")
version := trim(read("VERSION"))

default:
    @just --list

init:
    {{python}} -m pip install -r requirements.txt

run: init
    {{python}} prox_local.py

test: init
    {{python}} -m unittest discover -s tests -v

build: init
    {{python}} -m pip install -r requirements-build.txt
    {{python}} -m PyInstaller --noconfirm --clean --windowed --name ProxLocal-{{version}} --icon "assets/prox_local.ico" --add-data "assets/prox_local_logo.png;assets" --add-data "assets/library.svg;assets" --add-data "assets/upscale.svg;assets" --add-data "assets/arrange.svg;assets" --add-data "assets/export.svg;assets" --add-data "assets/undo.svg;assets" --add-data "assets/redo.svg;assets" --add-data "assets/save.svg;assets" --add-data "assets/settings.svg;assets" --add-data "VERSION;." --add-data "prox_local_core/upscaler/cpu_inference_worker.py;prox_local_core/upscaler" prox_local.py
