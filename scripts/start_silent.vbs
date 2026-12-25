' ytdl silent server launcher (no console)
Option Explicit

Dim fso, sh, scriptDir, projectRoot, pythonw

Set fso = CreateObject("Scripting.FileSystemObject")
Set sh = CreateObject("WScript.Shell")

scriptDir = fso.GetParentFolderName(WScript.ScriptFullName)
projectRoot = fso.GetParentFolderName(scriptDir)
pythonw = "E:\PythonEnvironment\conda\envs\ytdl\pythonw.exe"

' Write a launcher batch file and execute it hidden
Dim batFile, batFso, batTs
Set batFso = CreateObject("Scripting.FileSystemObject")
batFile = projectRoot & "\scripts\_start_server.bat"
Set batTs = batFso.CreateTextFile(batFile, True)
batTs.WriteLine "@echo off"
batTs.WriteLine "cd /d """ & projectRoot & """"
batTs.WriteLine "start " & Chr(34) & Chr(34) & " " & Chr(34) & pythonw & Chr(34) & " -m backend.run_server"
batTs.Close

sh.Run """" & batFile & """", 0, False
