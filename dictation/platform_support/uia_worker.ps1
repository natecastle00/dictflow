# Worker persistente do aprendizado automático: lê o campo em foco via Windows UI Automation.
# Protocolo: uma linha no stdin ("read" ou "quit"), uma linha JSON ASCII (\uXXXX) no stdout.
# O texto lido só sai pelo stdout para o DictFlow; nada é gravado em disco nem logado aqui.
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes

function ConvertTo-AsciiJson($obj) {
    $json = $obj | ConvertTo-Json -Compress
    return [regex]::Replace($json, '[^\x00-\x7F]', { param($m) '\u{0:x4}' -f [int][char]$m.Value })
}

function Read-Focus {
    try {
        $e = [System.Windows.Automation.AutomationElement]::FocusedElement
        if ($null -eq $e) { return @{ ok = $false; err = 'nofocus' } }
        $c = $e.Current
        $pw = $false
        try { $pw = [bool]$e.GetCurrentPropertyValue([System.Windows.Automation.AutomationElement]::IsPasswordProperty) } catch {}
        $text = $null; $how = $null; $o = $null
        if (-not $pw) {
            if ($e.TryGetCurrentPattern([System.Windows.Automation.TextPattern]::Pattern, [ref]$o)) {
                $text = $o.DocumentRange.GetText(20000); $how = 'text'
            } elseif ($e.TryGetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern, [ref]$o)) {
                $text = $o.Current.Value; $how = 'value'
            }
        }
        return @{ ok = $true; pw = $pw; ctl = $c.ControlType.ProgrammaticName; cls = $c.ClassName; pid = $c.ProcessId; how = $how; text = $text }
    } catch {
        return @{ ok = $false; err = 'exception' }
    }
}

[Console]::Out.WriteLine('{"ready":true}')
[Console]::Out.Flush()
while ($true) {
    $line = [Console]::In.ReadLine()
    if ($null -eq $line -or $line.Trim() -eq 'quit') { break }
    $r = Read-Focus
    [Console]::Out.WriteLine((ConvertTo-AsciiJson $r))
    [Console]::Out.Flush()
}
