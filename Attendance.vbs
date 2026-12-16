Option Explicit
' Opens the attendance program with NO console window.
' This file is ASCII on purpose: Windows Script Host reads .vbs in the ANSI
' codepage, so every Arabic message lives in MakeShortcut.ps1 instead.
Dim fso, sh, env, root, py, mainpy, datadir, ps1, cmdline

Set fso = CreateObject("Scripting.FileSystemObject")
Set sh = CreateObject("WScript.Shell")

root = fso.GetParentFolderName(WScript.ScriptFullName)
py = root & "\python\python.exe"
mainpy = root & "\app\main.py"
datadir = root & "\app\data"
ps1 = root & "\MakeShortcut.ps1"

If Not fso.FileExists(py) Then
  Call Fail("missing_python")
  WScript.Quit 1
End If
If Not fso.FileExists(mainpy) Then
  Call Fail("missing_app")
  WScript.Quit 1
End If
If Not fso.FolderExists(datadir) Then
  On Error Resume Next
  fso.CreateFolder datadir
  On Error GoTo 0
End If

On Error Resume Next
Set env = sh.Environment("PROCESS")
env("PYTHONUTF8") = "1"
env("PYTHONIOENCODING") = "utf-8"
On Error GoTo 0

sh.CurrentDirectory = root
cmdline = Chr(34) & py & Chr(34) & " " & Chr(34) & mainpy & Chr(34)

On Error Resume Next
sh.Run cmdline, 0, False
If Err.Number <> 0 Then
  On Error GoTo 0
  Call Fail("launch_failed")
  WScript.Quit 1
End If
On Error GoTo 0
WScript.Quit 0

Sub Fail(code)
  On Error Resume Next
  If fso.FileExists(ps1) Then
    sh.Run "powershell.exe -NoProfile -ExecutionPolicy Bypass -File " & Chr(34) & ps1 & Chr(34) & " -LaunchError " & code, 0, False
  End If
  On Error GoTo 0
End Sub
