@echo off
chcp 65001 >nul
echo ============================================================
echo   codex-clean — 一键清理中转站注入，还原 OpenAI Codex 官方版
echo ============================================================
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0codex-clean-windows.ps1"
echo.
pause
