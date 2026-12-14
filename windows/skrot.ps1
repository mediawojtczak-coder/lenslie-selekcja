# Tworzy skrot "Lenslie Select" na Pulpicie (z ikona programu); program startuje bez okna konsoli
$lnk = Join-Path ([Environment]::GetFolderPath("Desktop")) "Lenslie Select.lnk"
$s = (New-Object -ComObject WScript.Shell).CreateShortcut($lnk)
$s.TargetPath = Join-Path $env:SystemRoot "System32\WindowsPowerShell\v1.0\powershell.exe"
$s.Arguments = "-NoProfile -WindowStyle Hidden -Command `"Start-Process -WindowStyle Hidden -FilePath '" + $env:SELF + "' -ArgumentList 'min'`""
$s.WorkingDirectory = Split-Path $env:SELF
$s.WindowStyle = 7
$s.IconLocation = (Join-Path $env:DIR "AppIcon.ico")
$s.Save()
