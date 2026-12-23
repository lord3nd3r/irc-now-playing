<#
.SYNOPSIS
    Windows 10/11 GSMTC Now Playing bridge for thelounge-plugin-mpris-np.

.DESCRIPTION
    Polls Windows GlobalSystemMediaTransportControlsSessionManager (GSMTC) for all
    active media sessions (Spotify, VLC, Winamp, MusicBee, foobar2000, Windows Media
    Player, Apple Music, Chrome, Edge, Firefox, etc.) and pushes snapshots over HTTPS
    to The Lounge's /_np/update endpoint. Zero external modules required.

.NOTES
    1. Create %APPDATA%\mpris-np\config.json:
       {
         "url": "https://lounge.example.com/_np/update",
         "token": "YOUR_SECRET_TOKEN",
         "device": "windows-pc",
         "poll_interval": 3,
         "heartbeat_interval": 15
       }
    2. Test in PowerShell:
       powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\windows_np_bridge.ps1
    3. Auto-start on logon via Task Scheduler (hidden window):
       Program:   powershell.exe
       Arguments: -NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File "C:\path\to\windows_np_bridge.ps1"
       Trigger:   At log on
#>

param(
    [string]$ConfigPath = (Join-Path $env:APPDATA "mpris-np\config.json")
)

$ErrorActionPreference = "Stop"

if (-not (Test-Path $ConfigPath)) {
    Write-Error "Config file not found: $ConfigPath"
    exit 1
}

$cfg = Get-Content -Raw -Path $ConfigPath | ConvertFrom-Json
if (-not $cfg.url -or -not $cfg.token) {
    Write-Error "Config must define non-empty 'url' and 'token'."
    exit 1
}

$Device = if ($cfg.device) { [string]$cfg.device } else { $env:COMPUTERNAME.ToLower() }
$PollSec = if ($cfg.poll_interval) { [Math]::Max(1, [int]$cfg.poll_interval) } else { 3 }
$HeartbeatSec = if ($cfg.heartbeat_interval) { [Math]::Max($PollSec, [int]$cfg.heartbeat_interval) } else { 15 }
$IdleHeartbeatSec = if ($cfg.idle_heartbeat_interval) { [Math]::Max($HeartbeatSec, [int]$cfg.idle_heartbeat_interval) } else { 30 }

# Load WinRT runtime types for GSMTC (built into Windows 10/11)
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager, Windows.Media.Control, ContentType = WindowsRuntime]
$null = [Windows.Media.Control.GlobalSystemMediaTransportControlsSessionPlaybackStatus, Windows.Media.Control, ContentType = WindowsRuntime]

$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq "AsTask" -and
    $_.GetParameters().Count -eq 1 -and
    $_.GetParameters()[0].ParameterType.Name -eq "IAsyncOperation`1"
})[0]

function Await-WinRT($WinRtTask, [Type]$ResultType) {
    $netTask = $asTaskGeneric.MakeGenericMethod($ResultType).Invoke($null, @($WinRtTask))
    $netTask.Wait(3000) | Out-Null
    return $netTask.Result
}

function Map-AppLabel([string]$AppId) {
    if (-not $AppId) { return "Windows Media" }
    $low = $AppId.ToLowerInvariant()
    if ($low -like "*winamp*") { return "Winamp" }
    if ($low -like "*spotify*") { return "Spotify" }
    if ($low -like "*vlc*") { return "VLC" }
    if ($low -like "*musicbee*") { return "MusicBee" }
    if ($low -like "*foobar2000*") { return "foobar2000" }
    if ($low -like "*applemusic*") { return "Apple Music" }
    if ($low -like "*zunemusic*" -or $low -like "*mediaplayer*") { return "Windows Media Player" }
    if ($low -like "*firefox*") { return "Firefox" }
    if ($low -like "*msedge*" -or $low -like "*edge*") { return "Edge" }
    if ($low -like "*chrome*") { return "Chrome" }
    if ($low -like "*brave*") { return "Brave" }
    if ($low -like "*vivaldi*") { return "Vivaldi" }
    if ($low -like "*opera*") { return "Opera" }
    if ($low -like "*tidal*") { return "TIDAL" }
    if ($low -like "*mpv*") { return "mpv" }
    if ($low -like "*aimp*") { return "AIMP" }
    if ($low -like "*itunes*") { return "iTunes" }
    $base = ($AppId -split '[\\/!]')[-1] -replace '\.exe$', ''
    if ($base) { return $base }
    return "Windows Media"
}

function Map-Status($StatusEnum) {
    switch ([string]$StatusEnum) {
        "Playing" { return "Playing" }
        "Paused"  { return "Paused" }
        "Stopped" { return "Stopped" }
        "Closed"  { return "Stopped" }
        default   { return "Stopped" }
    }
}

function Get-GsmtcPlayers {
    $mgr = Await-WinRT ([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager]::RequestAsync()) ([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager])
    if (-not $mgr) { return @() }
    $sessions = $mgr.GetSessions()
    $out = @()
    foreach ($s in $sessions) {
        try {
            $appId = [string]$s.SourceAppUserModelId
            $pb = $s.GetPlaybackInfo()
            $status = Map-Status $pb.PlaybackStatus
            $media = Await-WinRT ($s.TryGetMediaPropertiesAsync()) ([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionMediaProperties])
            $tl = $s.GetTimelineProperties()

            $posUs = $null
            $lenUs = $null
            if ($tl) {
                $lenTicks = $tl.EndTime.Ticks - $tl.StartTime.Ticks
                if ($lenTicks -gt 0) {
                    $lenUs = [int64]($lenTicks / 10)
                }
                $posTicks = $tl.Position.Ticks - $tl.StartTime.Ticks
                if ($posTicks -ge 0) {
                    $posUs = [int64]($posTicks / 10)
                }
            }

            $out += [ordered]@{
                bus_name    = $appId
                identity    = $appId
                label       = (Map-AppLabel $appId)
                status      = $status
                artist      = if ($media -and $media.Artist) { [string]$media.Artist } else { "" }
                title       = if ($media -and $media.Title) { [string]$media.Title } else { "" }
                album       = if ($media -and $media.AlbumTitle) { [string]$media.AlbumTitle } else { "" }
                url         = ""
                position_us = $posUs
                length_us   = $lenUs
            }
        } catch {
            continue
        }
    }
    return ,$out
}

function Get-Signature($Players) {
    return ($Players | ForEach-Object {
        "$($_.bus_name)|$($_.status)|$($_.artist)|$($_.title)|$($_.length_us)"
    }) -join ";"
}

Write-Host "windows-np-bridge: started for device '$Device' -> $($cfg.url)"

$lastSig = $null
$lastPush = [DateTimeOffset]::MinValue
$headers = @{
    "Authorization" = "Bearer $($cfg.token)"
    "Content-Type"  = "application/json; charset=utf-8"
}

while ($true) {
    try {
        $players = Get-GsmtcPlayers
    } catch {
        $players = @()
    }

    $sig = Get-Signature $players
    $anyPlaying = ($players | Where-Object { $_.status -eq "Playing" }).Count -gt 0
    $hb = if ($anyPlaying) { $HeartbeatSec } else { $IdleHeartbeatSec }
    $now = [DateTimeOffset]::UtcNow
    $due = ($now - $lastPush).TotalSeconds -ge $hb

    if ($sig -ne $lastSig -or $due) {
        $payload = [ordered]@{
            device     = $Device
            updated_at = [double]$now.ToUnixTimeMilliseconds() / 1000.0
            players    = $players
        } | ConvertTo-Json -Depth 5 -Compress

        try {
            Invoke-RestMethod -Uri $cfg.url -Method Post -Headers $headers -Body ([System.Text.Encoding]::UTF8.GetBytes($payload)) -TimeoutSec 8 | Out-Null
            $lastSig = $sig
            $lastPush = $now
        } catch {
            Write-Warning "windows-np-bridge: push failed ($($_.Exception.Message))"
        }
    }

    Start-Sleep -Seconds $PollSec
}
