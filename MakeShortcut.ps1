param([string]$LaunchError = "", [int]$Stopped = -1)

# بيعمل اختصار على سطح المكتب باسم البرنامج وبأيقونة الشعار، بيفتح من غير شاشة سودا.
# الملف ده UTF-8 مع BOM عشان العربي يظهر صح على أي ويندوز.

$ErrorActionPreference = "Stop"
$script:LogPath = ""

function Get-LogPath {
  $cands = @()
  if ($env:TEMP) { $cands += (Join-Path $env:TEMP "AttendanceShortcut.log") }
  if ($PSScriptRoot) { $cands += (Join-Path $PSScriptRoot "AttendanceShortcut.log") }
  $enc = New-Object System.Text.UTF8Encoding($false)
  foreach ($c in $cands) {
    try { [System.IO.File]::AppendAllText($c, "", $enc); return $c } catch {}
  }
  return ""
}

function Write-Log([string]$m) {
  if (-not $script:LogPath) { return }
  try {
    $enc = New-Object System.Text.UTF8Encoding($false)
    $line = "[" + (Get-Date -Format "yyyy-MM-dd HH:mm:ss") + "] " + $m + "`r`n"
    [System.IO.File]::AppendAllText($script:LogPath, $line, $enc)
  } catch {}
}

function Show-Box([string]$text, [int]$icon = 64) {
  try {
    $sh = New-Object -ComObject WScript.Shell
    [void]$sh.Popup($text, 0, "برنامج حضور والانصراف", $icon)
  } catch {}
}

$script:LogPath = Get-LogPath
Write-Log ("---- run ---- launch_error='" + $LaunchError + "' stopped=" + $Stopped)

if ($LaunchError -ne "") {
  switch ($LaunchError) {
    "missing_python" { Show-Box "فولدر python مش موجود جنب البرنامج.`n`nفك ضغط النسخة كاملة تاني في نفس الفولدر (لازم يكون فيه فولدر python جنب START.bat)." 16 }
    "missing_app"    { Show-Box "ملف app\main.py مش موجود.`n`nفك ضغط النسخة كاملة تاني في نفس الفولدر." 16 }
    default          { Show-Box ("البرنامج مفتحش.`n`nجرّب START.bat، ولو ظهرت رسالة ابعتهالي مع الملف ده:`n" + $script:LogPath) 16 }
  }
  exit 0
}

if ($Stopped -ge 0) {
  if ($Stopped -gt 0) { Show-Box "تم إيقاف البرنامج." 64 }
  else { Show-Box "البرنامج مش شغال أصلاً." 64 }
  exit 0
}

$root = $PSScriptRoot
if (-not $root) { $root = Split-Path -Parent $MyInvocation.MyCommand.Path }
$vbs = Join-Path $root "Attendance.vbs"
$ico = Join-Path $root "app\logo.ico"
$name = "برنامج حضور والانصراف"
Write-Log ("root=" + $root)
Write-Log ("vbs=" + (Test-Path -LiteralPath $vbs) + " ico=" + (Test-Path -LiteralPath $ico))

if (-not (Test-Path -LiteralPath $vbs)) {
  Show-Box ("ملف Attendance.vbs مش موجود جنب MakeShortcut.ps1.`n`nحطهم في نفس الفولدر (مثلا C:\Attendance) وجرب تاني.") 16
  exit 1
}

# سطح المكتب الحقيقي: اللي ويندوز بيقوله، وبعده OneDrive، وبعده سطح المكتب العام
$desks = New-Object System.Collections.ArrayList
try { $d = [Environment]::GetFolderPath("Desktop"); if ($d) { [void]$desks.Add($d) } } catch {}
if ($env:USERPROFILE) {
  try {
    Get-ChildItem -LiteralPath $env:USERPROFILE -Directory -Filter "OneDrive*" -ErrorAction SilentlyContinue |
      ForEach-Object { [void]$desks.Add((Join-Path $_.FullName "Desktop")) }
  } catch {}
  [void]$desks.Add((Join-Path $env:USERPROFILE "Desktop"))
}
if ($env:PUBLIC) { [void]$desks.Add((Join-Path $env:PUBLIC "Desktop")) }

$desk = $null
foreach ($d in ($desks | Select-Object -Unique)) {
  $ok = Test-Path -LiteralPath $d
  Write-Log ("desktop try: " + $d + " exists=" + $ok)
  if ($ok -and -not $desk) { $desk = $d }
}
if (-not $desk) {
  foreach ($d in ($desks | Select-Object -Unique)) {
    try {
      [void][System.IO.Directory]::CreateDirectory($d)
      $desk = $d
      Write-Log ("desktop created: " + $d)
      break
    } catch { Write-Log ("desktop create failed: " + $d + " : " + $_.Exception.Message) }
  }
}
if (-not $desk) {
  Show-Box ("مقدرتش ألاقي فولدر سطح المكتب.`n`nالتفاصيل في الملف:`n" + $script:LogPath) 16
  exit 1
}

$wscript = Join-Path $env:SystemRoot "System32\wscript.exe"
$lnk = Join-Path $desk ($name + ".lnk")
Write-Log ("desktop used: " + $desk)
Write-Log ("lnk: " + $lnk)

function Set-Props($s) {
  $s.TargetPath = $wscript
  $s.Arguments = '"' + $vbs + '"'
  $s.WorkingDirectory = $root
  $s.WindowStyle = 7
  $s.IconLocation = $ico + ",0"
  $s.Description = $name
}

$sh = New-Object -ComObject WScript.Shell
$saved = $false
try {
  $s = $sh.CreateShortcut($lnk)
  Set-Props $s
  $s.Save()
  $saved = Test-Path -LiteralPath $lnk
  Write-Log ("save 1 ok=" + $saved)
} catch {
  $e = $_.Exception
  Write-Log ("save 1 failed: " + $e.GetType().FullName + " hresult=" + $e.HResult + " msg=" + $e.Message)
}

if (-not $saved) {
  $tmp = Join-Path $desk "AttendanceShortcut.tmp.lnk"
  try {
    $s2 = $sh.CreateShortcut($tmp)
    Set-Props $s2
    $s2.Save()
    if (Test-Path -LiteralPath $tmp) {
      if (Test-Path -LiteralPath $lnk) { Remove-Item -LiteralPath $lnk -Force -ErrorAction SilentlyContinue }
      [System.IO.File]::Move($tmp, $lnk)
      $saved = Test-Path -LiteralPath $lnk
    }
    Write-Log ("save 2 ok=" + $saved)
  } catch {
    $e = $_.Exception
    Write-Log ("save 2 failed: " + $e.GetType().FullName + " hresult=" + $e.HResult + " msg=" + $e.Message)
    try { Remove-Item -LiteralPath $tmp -Force -ErrorAction SilentlyContinue } catch {}
  }
}

if ($saved) {
  Show-Box ("تم. الاختصار بقى على سطح المكتب:`n" + $lnk + "`n`nافتح البرنامج من الأيقونة دي، وهيفتح على الشاشة كلها من غير أي شاشة سودا.") 64
  exit 0
} else {
  Show-Box ("مقدرتش أحفظ الاختصار.`n`nالمسار اللي جربت فيه:`n" + $desk + "`n`nالتفاصيل الكاملة في الملف:`n" + $script:LogPath) 16
  exit 1
}
