@echo off
chcp 65001 >nul
title KIETELA WEBUI
cd /d "%~dp0"
echo 啟動 KIETELA WEBUI...
python "%~dp0run_kietela.py"
pause
