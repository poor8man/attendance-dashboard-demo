param([string]$Root)
# يعمل اختصار واحد على سطح المكتب بأيقونة الشعار، وبيمسح أي اختصار قديم بيشاور على نفس START.bat.
# الاسم بيتقري من app\core.py (APP_NAME) عشان يفضل في مكان واحد. أي فشل بيتجاهل ومش بيأثر على تشغيل البرنامج.
try {
  $Root = [System.IO.Path]::GetFullPath($Root)
  $name = 'برنامج حضور والانصراف'
  $core = Join-Path $Root 'app\core.py'
  if (Test-Path $core) {
    $txt = Get-Content -Raw -Encoding UTF8 $core
    $m = [regex]::Match($txt, 'APP_NAME\s*=\s*"([^"]+)"')
    if ($m.Success) { $name = $m.Groups[1].Value }
  }
  $desk = [Environment]::GetFolderPath('Desktop')
  if (-not $desk -or -not (Test-Path $desk)) { exit 1 }
  $bat = Join-Path $Root 'START.bat'
  $ico = Join-Path $Root 'app\logo.ico'
  # لو فيه لانشر بيفتح من غير شاشة سودا، الاختصار يشاور عليه بدل START.bat
  $vbs = Join-Path $Root 'Attendance.vbs'
  if (-not (Test-Path $bat)) { exit 1 }
  $sh = New-Object -ComObject WScript.Shell
  # امسح أي اختصار على سطح المكتب بيشاور على نسخة تانية من البرنامج (مجلد قديم) أو على START.bat بقى مكسور.
  # ده اللي بيمنع إنه يفتح النسخة القديمة بالغلط بعد ما يفك نسخة جديدة في فولدر جديد.
  $links = @(Get-ChildItem -Path $desk -Filter '*.lnk' -ErrorAction SilentlyContinue)
  foreach ($f in $links) {
    if ($f.BaseName -ne $name) {
      try {
        $o = $sh.CreateShortcut($f.FullName)
        $t = $o.TargetPath
        if ($t) {
          $dead = ($t -like '*\START.bat') -and -not (Test-Path $t)
          $oldcopy = ($t -like '*\START.bat') -and ($t -ine $bat) -and (Test-Path (Join-Path (Split-Path $t) 'app\main.py'))
          if (($t -ieq $bat) -or $dead -or $oldcopy) {
            Remove-Item $f.FullName -Force -ErrorAction SilentlyContinue
            Write-Output ("shortcut removed: " + $f.FullName + " -> " + $t)
          }
        }
      } catch {}
    }
  }
  $lnk = Join-Path $desk ($name + '.lnk')
  $s = $sh.CreateShortcut($lnk)
  if (Test-Path $vbs) {
    $s.TargetPath = (Join-Path $env:SystemRoot 'System32\wscript.exe')
    $s.Arguments = '"' + $vbs + '"'
  } else {
    $s.TargetPath = $bat
  }
  $s.WorkingDirectory = $Root
  $s.IconLocation = $ico + ',0'
  $s.WindowStyle = 7
  $s.Description = $name
  $s.Save()
  Write-Output ("shortcut -> " + $bat)
  $mark = Join-Path $Root 'app\data\shortcut2.ok'
  New-Item -ItemType Directory -Force -Path (Split-Path $mark) | Out-Null
  Set-Content -Path $mark -Value $Root -Encoding UTF8
  Remove-Item (Join-Path $Root 'app\data\shortcut.ok') -Force -ErrorAction SilentlyContinue
  exit 0
} catch { exit 1 }
