$WshShell = New-Object -ComObject WScript.Shell
$StartupFolder = [System.Environment]::GetFolderPath('Startup')
$ShortcutPath = Join-Path $StartupFolder "DictFlow.lnk"
foreach ($old in "Deepgram Dictation.lnk","Deepgram Flow.lnk") { Remove-Item (Join-Path $StartupFolder $old) -Force -ErrorAction SilentlyContinue }  # nomes antigos
$WorkingDir = $PSScriptRoot
$TargetVBS = Join-Path $WorkingDir "start_silent.vbs"

$Shortcut = $WshShell.CreateShortcut($ShortcutPath)
$Shortcut.TargetPath = "wscript.exe"
$Shortcut.Arguments = "`"$TargetVBS`""
$Shortcut.WorkingDirectory = $WorkingDir
$Shortcut.Description = "DictFlow - ditado por voz"
$Shortcut.Save()

Write-Host "Atalho adicionado na inicializacao do Windows:"
Write-Host $ShortcutPath
