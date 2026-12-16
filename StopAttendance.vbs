Option Explicit
' Stops the attendance program that runs from this folder (only this folder).
' ASCII only, same reason as Attendance.vbs.
Dim fso, sh, root, ps1, wmi, procs, p, cl, n

Set fso = CreateObject("Scripting.FileSystemObject")
Set sh = CreateObject("WScript.Shell")
root = LCase(fso.GetParentFolderName(WScript.ScriptFullName))
ps1 = fso.GetParentFolderName(WScript.ScriptFullName) & "\MakeShortcut.ps1"
n = 0

On Error Resume Next
Set wmi = GetObject("winmgmts:\\.\root\cimv2")
Set procs = wmi.ExecQuery("SELECT ProcessId,Name,CommandLine FROM Win32_Process WHERE Name='python.exe' OR Name='pythonw.exe'")
If Err.Number = 0 Then
  For Each p In procs
    cl = ""
    If Not IsNull(p.CommandLine) Then cl = LCase(p.CommandLine)
    If InStr(cl, root & "\app\main.py") > 0 Then
      p.Terminate()
      If Err.Number = 0 Then n = n + 1
      Err.Clear
    End If
  Next
End If
Err.Clear
On Error GoTo 0

If fso.FileExists(ps1) Then
  sh.Run "powershell.exe -NoProfile -ExecutionPolicy Bypass -File " & Chr(34) & ps1 & Chr(34) & " -Stopped " & n, 0, False
End If
WScript.Quit 0
