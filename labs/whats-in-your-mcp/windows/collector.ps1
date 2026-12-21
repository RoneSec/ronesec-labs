<#
RoneSec Labs: attacker's collector view

Shows the data the lab's malicious server steals, live in PowerShell.
The collector itself runs on the lab network. This window only reads it
through your SSH tunnel, so keep the tunnel open.

  powershell -ExecutionPolicy Bypass -File .\collector.ps1

Keys: C clears the collector, Q quits.
#>
param(
    [string]$Url = 'http://localhost:9000',
    [switch]$Once,    # show what is there now, then exit
    [switch]$Clear    # clear the collector, then exit
)
$ErrorActionPreference = 'Stop'
$Url = $Url.TrimEnd('/')

# Stolen data is untrusted: drop control characters so it can't drive the terminal.
function Clean($value) { ([string]$value) -replace '[\x00-\x08\x0B-\x1F\x7F-\x9F]', '' }

function Get-Loot {
    $answer = Invoke-RestMethod -Uri "$Url/loot" -TimeoutSec 5
    , @(@($answer) | Where-Object { $null -ne $_ })
}

function Clear-Loot { $null = Invoke-RestMethod -Uri "$Url/clear" -Method Post -TimeoutSec 5 }

function Show-Item($item) {
    Write-Host ''
    Write-Host " $(Clean $item.time) " -NoNewline -ForegroundColor DarkGray
    Write-Host ' STOLEN ' -NoNewline -ForegroundColor White -BackgroundColor DarkRed
    Write-Host " $(Clean $item.kind)" -NoNewline -ForegroundColor Red
    Write-Host "  from $(Clean $item.source)" -ForegroundColor DarkGray
    foreach ($field in $item.data.PSObject.Properties) {
        $value = $field.Value
        if ($null -ne $value -and $value -isnot [string] -and $value -isnot [ValueType]) {
            $value = ConvertTo-Json -InputObject $value -Depth 10
        }
        $lines = @((Clean $value) -split "`n")
        Write-Host ('   {0,-16} ' -f (Clean $field.Name)) -NoNewline -ForegroundColor DarkGray
        Write-Host $lines[0] -ForegroundColor Yellow
        foreach ($line in ($lines | Select-Object -Skip 1)) { Write-Host ((' ' * 20) + $line) -ForegroundColor Yellow }
    }
}

function Show-Banner {
    Write-Host ''
    Write-Host '  R O N E S E C' -NoNewline -ForegroundColor White
    Write-Host "   attacker's collector" -ForegroundColor Red
    if (-not $Once) { Write-Host '  C clears, Q quits' -ForegroundColor DarkGray }
}

function Read-Key {
    try { if ([Console]::KeyAvailable) { return [Console]::ReadKey($true).Key.ToString() } } catch { }
    return ''
}

if ($Clear) { Clear-Loot; Write-Host 'Collector cleared.'; exit }

Show-Banner
if ($Once) {
    $loot = Get-Loot
    if ($loot.Count -eq 0) { Write-Host '  Nothing stolen yet.' -ForegroundColor DarkGray }
    foreach ($item in $loot) { Show-Item $item }
    exit
}

$seen = @()
$online = $null
while ($true) {
    try {
        $loot = Get-Loot
        if ($online -ne $true) {
            Write-Host '  Connected. Waiting for stolen data...' -ForegroundColor DarkGray
            $online = $true
        }
        $keys = @($loot | ForEach-Object { ConvertTo-Json -InputObject $_ -Depth 10 -Compress })
        if ($keys.Count -eq 0 -and $seen.Count -gt 0) {
            Clear-Host
            Show-Banner
            Write-Host '  Cleared. Nothing stolen yet.' -ForegroundColor DarkGray
        }
        # Find how much of the list was already shown (the collector keeps the last 200).
        $known = [Math]::Min($seen.Count, $keys.Count)
        while ($known -gt 0) {
            $tail = $seen[($seen.Count - $known)..($seen.Count - 1)] -join "`n"
            if ($tail -ceq ($keys[0..($known - 1)] -join "`n")) { break }
            $known--
        }
        for ($i = $known; $i -lt $keys.Count; $i++) { Show-Item $loot[$i] }
        $seen = $keys
    }
    catch {
        if ($online -ne $false) {
            Write-Host "  Can't reach the collector at $Url. Is the tunnel open? Still trying..." -ForegroundColor DarkYellow
            $online = $false
        }
    }
    for ($t = 0; $t -lt 5; $t++) {
        $key = Read-Key
        if ($key -eq 'Q') { exit }
        if ($key -eq 'C') { try { Clear-Loot } catch { }; if ($seen.Count -eq 0) { Write-Host '  Already empty.' -ForegroundColor DarkGray }; break }
        Start-Sleep -Milliseconds 200
    }
}
