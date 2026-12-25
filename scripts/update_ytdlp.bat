@echo off
chcp 65001 >nul
REM 一键升级 ytdl 环境中的 yt-dlp。

E:\PythonEnvironment\conda\envs\ytdl\python.exe -m pip install -U yt-dlp

echo.
echo yt-dlp 已升级完成。请重新双击 start_silent.vbs 重启后台服务以生效。
pause
