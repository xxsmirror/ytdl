@echo off
chcp 65001 >nul
REM 精准停止 ytdl 后台服务：仅结束命令行包含 backend.server:app 的 pythonw/python 进程。
REM 严禁误杀其他无关 Python 进程。

powershell -NoProfile -Command "Get-CimInstance Win32_Process -Filter \"Name='pythonw.exe' OR Name='python.exe'\" | Where-Object { $_.CommandLine -like '*backend.server:app*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }"

echo ytdl 后台服务已停止。
timeout /t 2 >nul
