@echo off
cd /d "%~dp0"
py -3.15 prox_local.py
if errorlevel 1 pause
