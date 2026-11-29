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
    {{python}} -m PyInstaller --noconfirm --clean --windowed --name ProxLocal-{{version}} --add-data "VERSION;." --collect-all tkinterdnd2 prox_local.py
