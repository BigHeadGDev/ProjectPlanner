@echo off
cd /d "%~dp0"
".venv\Scripts\python.exe" planner.py
if errorlevel 1 pause
