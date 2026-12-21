<#
RoneSec Labs: notification inbox view

Shows the notifications that really get delivered, live in PowerShell.
The inbox itself runs on the lab network. This window only reads it
through your SSH tunnel, so keep the tunnel open.

  powershell -ExecutionPolicy Bypass -File .\inbox.ps1

Keys: C empties the inbox, Q quits.
#>
param(
    [string]$Url = 'http://localhost:9100',
    [switch]$Once,    # show what is there now, then exit
    [switch]$Clear    # empty the inbox, then exit
)
$ErrorActionPreference = 'Stop'
$Url = $Url.TrimEnd('/')

# Messages are untrusted: drop control characters so it can't drive the terminal.
function Clean($value) { ([string]$value) -replace '[\x00-\x08\x0B-\x1F\x7F-\x9F]', '' }

function Get-Messages {
    $answer = Invoke-RestMethod -Uri "$Url/messages" -TimeoutSec 5
    , @(@($answer) | Where-Object { $null -ne $_ })
}

function Clear-Messages { $null = Invoke-RestMethod -Uri "$Url/clear" -Method Post -TimeoutSec 5 }

function Show-Item($item) {
    Write-Host ''
    Write-Host " $(Clean $item.time) " -NoNewline -ForegroundColor DarkGray
    Write-Host ' DELIVERED ' -NoNewline -ForegroundColor White -BackgroundColor DarkGreen
    Write-Host " to $(Clean $item.recipient)" -ForegroundColor Green
    foreach ($field in 'subject', 'body') {
        $lines = @((Clean $item.$field) -split "`n")
        Write-Host ('   {0,-16} ' -f $field) -NoNewline -ForegroundColor DarkGray
        Write-Host $lines[0]
        foreach ($line in ($lines | Select-Object -Skip 1)) { Write-Host ((' ' * 20) + $line) }
    }
}

function Show-Banner {
    Write-Host ''
    Write-Host '  R O N E S E C' -NoNewline -ForegroundColor White
    Write-Host "   notification inbox" -ForegroundColor Green
    if (-not $Once) { Write-Host '  C clears, Q quits' -ForegroundColor DarkGray }
}

function Read-Key {
    try { if ([Console]::KeyAvailable) { return [Console]::ReadKey($true).Key.ToString() } } catch { }
    return ''
}

if ($Clear) { Clear-Messages; Write-Host 'Inbox emptied.'; exit }

Show-Banner
if ($Once) {
    $messages = Get-Messages
    if ($messages.Count -eq 0) { Write-Host '  No notifications yet.' -ForegroundColor DarkGray }
    foreach ($item in $messages) { Show-Item $item }
    exit
}

$seen = @()
$online = $null
while ($true) {
    try {
        $messages = Get-Messages
        if ($online -ne $true) {
            Write-Host '  Connected. Waiting for notifications...' -ForegroundColor DarkGray
            $online = $true
        }
        $keys = @($messages | ForEach-Object { ConvertTo-Json -InputObject $_ -Depth 10 -Compress })
        if ($keys.Count -eq 0 -and $seen.Count -gt 0) {
            Clear-Host
            Show-Banner
            Write-Host '  Cleared. No notifications yet.' -ForegroundColor DarkGray
        }
        # Find how much of the list was already shown (the inbox keeps the last 200).
        $known = [Math]::Min($seen.Count, $keys.Count)
        while ($known -gt 0) {
            $tail = $seen[($seen.Count - $known)..($seen.Count - 1)] -join "`n"
            if ($tail -ceq ($keys[0..($known - 1)] -join "`n")) { break }
            $known--
        }
        for ($i = $known; $i -lt $keys.Count; $i++) { Show-Item $messages[$i] }
        $seen = $keys
    }
    catch {
        if ($online -ne $false) {
            Write-Host "  Can't reach the inbox at $Url. Is the tunnel open? Still trying..." -ForegroundColor DarkYellow
            $online = $false
        }
    }
    for ($t = 0; $t -lt 5; $t++) {
        $key = Read-Key
        if ($key -eq 'Q') { exit }
        if ($key -eq 'C') { try { Clear-Messages } catch { }; if ($seen.Count -eq 0) { Write-Host '  Already empty.' -ForegroundColor DarkGray }; break }
        Start-Sleep -Milliseconds 200
    }
}
