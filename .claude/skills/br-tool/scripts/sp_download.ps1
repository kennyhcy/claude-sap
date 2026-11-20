# Download a SharePoint file by driving a real (windowed) Edge with the shared profile.
# The profile already holds the SSO session; download.aspx triggers a normal browser
# download, then we move the fresh file to OutFile and CLOSE the Edge window.
#
# Lessons baked in (2026-10 field experience):
# - Filter must accept .docx/.doc/.pdf/.txt (WB files are not always .docx; BR2064 was .doc).
# - Preferences edit only sticks when no profile Edge is running -> kill stale instances
#   at start (profile is automation-dedicated; do NOT run this while a manual SSO login
#   on the same profile is in progress).
# - Close the whole profile Edge tree at the end (found or timeout) - a minimized window
#   must not be left behind, and a stale instance breaks the next run's prefs edit.
# - Delete the downloaded copy after moving it, so no "(n)" duplicates accumulate.
# - Parallel invocations share one profile -> run serially only (enforced via global lock file).
param(
    [Parameter(Mandatory=$true)][string]$Url,
    [Parameter(Mandatory=$true)][string]$OutFile,
    [int]$TimeoutMinutes = 3
)
$ErrorActionPreference = 'Stop'
$edge = @(
    "${env:ProgramFiles(x86)}\Microsoft\Edge\Application\msedge.exe",
    "$env:ProgramFiles\Microsoft\Edge\Application\msedge.exe"
) | Where-Object { Test-Path $_ } | Select-Object -First 1
$ProfileDir = Join-Path $env:LOCALAPPDATA "ClaudeSharePointProfile"
$downloads = Join-Path $ProfileDir "Downloads"
if (-not (Test-Path $downloads)) { New-Item -ItemType Directory -Path $downloads | Out-Null }

function Close-ProfileEdge {
    Get-CimInstance Win32_Process -Filter "Name='msedge.exe'" -ErrorAction SilentlyContinue |
        Where-Object { $_.CommandLine -like '*ClaudeSharePointProfile*' } |
        ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
}

# serial execution lock: parallel runs conflict over the single profile
$lock = Join-Path $env:TEMP "sp_download.lock"
$deadlineLock = (Get-Date).AddSeconds(90)
while ((Test-Path $lock) -and (Get-Date) -lt $deadlineLock) {
    $age = (Get-Date) - (Get-Item $lock).LastWriteTime
    if ($age.TotalMinutes -gt 10) { Remove-Item $lock -Force -ErrorAction SilentlyContinue; break }  # stale lock
    Start-Sleep -Seconds 2
}
if (Test-Path $lock) { Write-Output "LOCKED: another sp_download run is active"; exit 1 }
New-Item -ItemType File -Path $lock | Out-Null
try {
    # stale instance must die before the prefs edit, otherwise Edge overwrites Preferences on exit
    Close-ProfileEdge
    Start-Sleep -Seconds 1

    # set download dir via Preferences file (assignment style; Add-Member on nested
    # PSCustomObject threw "argument name is not valid" in the field)
    # PS5.1 ConvertFrom-Json chokes on empty-string keys (dual_engine.shared_cookie_data
    # has many, e.g. "") -> rename them to a placeholder before parsing
    $prefsPath = Join-Path $ProfileDir "Default\Preferences"
    if (Test-Path $prefsPath) {
        try {
            $raw = (Get-Content $prefsPath -Raw) -replace '""\s*:', '"_blank_":'
            $prefs = $raw | ConvertFrom-Json
            if ($null -ne $prefs) {
                $prefs.download = [pscustomobject]@{
                    default_directory  = $downloads
                    directory_upgrade  = $true
                    prompt_for_download = $false
                }
                # UTF8 without BOM (Set-Content -Encoding UTF8 writes a BOM; Chromium tolerates it, but don't rely on it)
                [System.IO.File]::WriteAllText($prefsPath, ($prefs | ConvertTo-Json -Depth 30), (New-Object System.Text.UTF8Encoding($false)))
            }
        } catch { Write-Output "prefs edit skipped: $($_.Exception.Message)" }
    }

    $proc = Start-Process -FilePath $edge -ArgumentList @(
        "--user-data-dir=`"$ProfileDir`"",
        "--no-first-run",
        $Url
    ) -PassThru -WindowStyle Minimized

    $name = ([uri]::UnescapeDataString(($Url -split 'SourceUrl=')[1])) -replace '%2F','/' -split '/' | Select-Object -Last 1
    $deadline = (Get-Date).AddMinutes($TimeoutMinutes)
    $found = $null
    $userDownloads = Join-Path $env:USERPROFILE "Downloads"
    while ((Get-Date) -lt $deadline) {
        Start-Sleep -Milliseconds 2000
        foreach ($d in @($downloads, $userDownloads)) {
            if (-not (Test-Path $d)) { continue }
            $done = Get-ChildItem $d -Include "*.docx","*.doc","*.pdf","*.txt" -File -Recurse -Depth 0 -ErrorAction SilentlyContinue |
                Where-Object { $_.LastWriteTime -gt (Get-Date).AddMinutes(-4) -and $_.Name -notlike "~*" }
            if ($done) {
                # prefer a file matching the requested name, else newest
                $want = $done | Where-Object { $_.Name -like "*$name*" }
                $found = @($want) + @($done) | Sort-Object LastWriteTime -Descending | Select-Object -First 1
                break
            }
        }
        if ($found) { break }
    }
    if ($found) {
        Copy-Item $found.FullName $OutFile -Force
        Write-Output "saved=$OutFile"
        Write-Output "size=$((Get-Item $OutFile).Length)"
        Write-Output "from=$($found.FullName)"
        Remove-Item $found.FullName -Force -ErrorAction SilentlyContinue  # no "(n)" duplicates
    } else {
        Write-Output "TIMEOUT: file did not appear in $downloads or $userDownloads"
    }
} finally {
    # always close the browser window (main complaint: minimized Edge left open after run)
    Close-ProfileEdge
    Remove-Item $lock -Force -ErrorAction SilentlyContinue
}
