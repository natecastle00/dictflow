$StartupFolder = [System.Environment]::GetFolderPath('Startup')
foreach ($old in "Deepgram Dictation.lnk","Deepgram Flow.lnk") { Remove-Item (Join-Path $StartupFolder $old) -Force -ErrorAction SilentlyContinue }
$ShortcutPath = Join-Path $StartupFolder "DictFlow.lnk"

if (Test-Path $ShortcutPath) {
    Remove-Item $ShortcutPath -Force
    Write-Host "Atalho removido da inicializacao do Windows com sucesso."
} else {
    Write-Host "Atalho nao encontrado na pasta de inicializacao."
}
