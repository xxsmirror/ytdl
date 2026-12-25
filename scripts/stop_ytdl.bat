@echo off
chcp 65001 >nul
REM 精准停止 ytdl 后台服务：通过端口 18923 获取监听 PID 并结束进程。

powershell -NoProfile -Command ^
  "$conn = Get-NetTCPConnection -LocalPort 18923 -State Listen -ErrorAction SilentlyContinue; " ^
  "if ($conn) { " ^
  "  $procId = $conn[0].OwningProcess; " ^
  "  Write-Host ('正在停止 ytdl 后台服务 PID=' + $procId + ' ...'); " ^
  "  Stop-Process -Id $procId -Force; " ^
  "  Write-Host 'ytdl 后台服务已停止。' " ^
  "} else { " ^
  "  Write-Host '未发现监听 18923 端口的 ytdl 进程，无需操作。' " ^
  "}"

timeout /t 2 >nul
