# Tworzy skrot "Lenslie Select" na Pulpicie (z ikona programu)
$lnk = Join-Path ([Environment]::GetFolderPath("Desktop")) "Lenslie Select.lnk"
$s = (New-Object -ComObject WScript.Shell).CreateShortcut($lnk)
$s.TargetPath = $env:SELF
$s.WorkingDirectory = Split-Path $env:SELF
$s.WindowStyle = 7
$s.IconLocation = (Join-Path $env:DIR "AppIcon.ico")
$s.Save()
