@echo off
cd /d "%~dp0"
python prox_local.py
if errorlevel 1 pause
