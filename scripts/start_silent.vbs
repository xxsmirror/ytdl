' ytdl 静默常驻启动脚本（无黑框）
' 使用 ytdl Conda 环境的 pythonw.exe 后台启动 uvicorn；启动前探测端口避免重复。

Option Explicit

Dim fso, sh, scriptDir, projectRoot, pythonw, host, port, url, http, cmd

Set fso = CreateObject("Scripting.FileSystemObject")
Set sh = CreateObject("WScript.Shell")

' 脚本位于 <项目根>/scripts/ 下，项目根 = scripts 的上一级目录。
scriptDir = fso.GetParentFolderName(WScript.ScriptFullName)
projectRoot = fso.GetParentFolderName(scriptDir)

pythonw = "E:\PythonEnvironment\conda\envs\ytdl\pythonw.exe"
host = "127.0.0.1"
port = 18923
url = "http://" & host & ":" & port

' 启动前探测：若本地服务已在监听则直接退出，避免重复冲突。
On Error Resume Next
Set http = CreateObject("WinHttp.WinHttpRequest.5.1")
http.SetTimeouts 1000, 1000, 1000, 1000
http.Open "GET", url & "/health", False
http.Send
If Err.Number = 0 And http.Status = 200 Then
    On Error GoTo 0
    WScript.Quit 0
End If
On Error GoTo 0

' 切换到项目根目录后用 pythonw 无黑框启动 uvicorn（仅绑定 127.0.0.1）。
sh.CurrentDirectory = projectRoot
cmd = """" & pythonw & """ -m uvicorn backend.server:app --host " & host & " --port " & port & ""
sh.Run cmd, 0, False
