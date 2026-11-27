<#
.SYNOPSIS
    Captures Android logcat errors and crashes for the ACIS app into a file.

.DESCRIPTION
    Writes to <repo>/logs/logcat.txt by default so the captured errors can be
    inspected later. In snapshot mode it grabs the most recent lines from the
    app's PID plus the app's own crash blocks. In -Follow mode it streams
    continuously until Ctrl+C.

.PARAMETER Follow
    Keep streaming instead of taking a one-shot snapshot (Ctrl+C to stop).

.PARAMETER Clear
    Clear the device log buffers before a snapshot capture.

.PARAMETER Lines
    Number of recent lines to keep per section in snapshot mode (default 2000).

.PARAMETER All
    Include every app's crash blocks and global error logs, not just this app.

.PARAMETER OutFile
    Destination file. Default: <repo>/logs/logcat.txt

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File scripts/capture-logcat.ps1

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File scripts/capture-logcat.ps1 -Clear -Follow
#>
param(
    [switch]$Follow,
    [switch]$Clear,
    [switch]$All,
    [int]$Lines = 2000,
    [string]$OutFile,
    [string]$Package = 'com.example.myapplication'
)

$ErrorActionPreference = 'Stop'

$repoRoot = Split-Path -Parent $PSScriptRoot
if (-not $OutFile) {
    $OutFile = Join-Path $repoRoot 'logs\logcat.txt'
}
$logDir = Split-Path -Parent $OutFile
if (-not (Test-Path -LiteralPath $logDir)) {
    New-Item -ItemType Directory -Path $logDir -Force | Out-Null
}

function Resolve-Adb {
    $candidates = @()
    if ($env:ANDROID_HOME) { $candidates += Join-Path $env:ANDROID_HOME 'platform-tools\adb.exe' }
    if ($env:ANDROID_SDK_ROOT) { $candidates += Join-Path $env:ANDROID_SDK_ROOT 'platform-tools\adb.exe' }
    $candidates += Join-Path $env:LOCALAPPDATA 'Android\Sdk\platform-tools\adb.exe'
    $candidates += Join-Path $env:USERPROFILE 'AppData\Local\Android\Sdk\platform-tools\adb.exe'
    $candidates += 'C:\Android\Sdk\platform-tools\adb.exe'

    $localProps = Join-Path $repoRoot 'local.properties'
    if (Test-Path -LiteralPath $localProps) {
        $line = Get-Content -LiteralPath $localProps | Where-Object { $_ -match '^\s*sdk\.dir\s*=' } | Select-Object -First 1
        if ($line) {
            $sdk = ($line -replace '^\s*sdk\.dir\s*=', '') -replace '\\\\', '\' -replace '\\:', ':' -replace '\\ ', ' '
            $candidates += Join-Path $sdk 'platform-tools\adb.exe'
        }
    }

    foreach ($candidate in $candidates) {
        if ($candidate -and (Test-Path -LiteralPath $candidate)) { return $candidate }
    }
    $onPath = Get-Command adb -ErrorAction SilentlyContinue
    if ($onPath) { return $onPath.Source }
    throw 'adb not found. Set ANDROID_HOME or install Android platform-tools.'
}

$adb = Resolve-Adb
Write-Host "Using adb: $adb"

$deviceLine = (& $adb devices) | Select-Object -Skip 1 | Where-Object { $_ -match '\sdevice$' } | Select-Object -First 1
if (-not $deviceLine) {
    throw 'No Android device/emulator connected. Connect the phone with USB debugging enabled.'
}

$appPid = ''
try {
    $rawPid = (& $adb shell pidof $Package 2>$null) -join ''
    $appPid = ($rawPid -split '\s+')[0].Trim()
} catch {
    $appPid = ''
}

$stamp = Get-Date -Format 'yyyy-MM-dd HH:mm:ss'
$header = @(
    "===== logcat capture $stamp =====",
    "package : $Package",
    "pid     : $(if ($appPid) { $appPid } else { '(not running)' })",
    "mode    : $(if ($Follow) { 'follow' } else { 'snapshot' })"
)

function Select-PackageCrashBlocks {
    param([string[]]$Lines, [string]$PackageName)
    $blocks = New-Object System.Collections.Generic.List[object]
    $current = New-Object System.Collections.Generic.List[string]
    $pattern = [regex]::Escape($PackageName)

    foreach ($line in $Lines) {
        if ($line -match 'FATAL EXCEPTION|Fatal signal|\*\*\* \*\*\* \*\*\*|F DEBUG') {
            if ($current.Count -gt 0) { $blocks.Add($current.ToArray()); $current.Clear() }
        }
        if ($line.Trim().Length -gt 0) { $current.Add($line) }
    }
    if ($current.Count -gt 0) { $blocks.Add($current.ToArray()) }

    $matched = $blocks | Where-Object { ($_ -join "`n") -match $pattern }
    return @($matched | ForEach-Object { $_ })
}

if ($Follow) {
    $header | Out-File -FilePath $OutFile -Append -Encoding utf8
    $filter = if ($appPid) { @("--pid=$appPid") } else { @('*:E', 'AndroidRuntime:V') }
    Write-Host "Streaming logcat to $OutFile (Ctrl+C to stop)..."
    & $adb logcat -v threadtime -b main -b system -b crash @filter | Tee-Object -FilePath $OutFile -Append
    exit
}

if ($Clear) {
    & $adb logcat -c | Out-Null
}

$crashLines = @(& $adb logcat -d -v threadtime -t $Lines -b crash)
if (-not $All) {
    $crashLines = Select-PackageCrashBlocks -Lines $crashLines -PackageName $Package
}

$mainLines = if ($appPid) {
    @(& $adb logcat -d -v threadtime -t $Lines --pid=$appPid)
} elseif ($All) {
    @(& $adb logcat -d -v threadtime -t $Lines '*:E' 'AndroidRuntime:V')
} else {
    @("(app not running; no live logs captured - showing crash blocks only)")
}

$out = @()
$out += $header
$out += ''
$out += '----- app logs / errors -----'
$out += $mainLines
$out += ''
$out += '----- app crash blocks -----'
if (@($crashLines).Count -gt 0) {
    $out += $crashLines
} else {
    $out += "(no crashes for $Package in the device crash buffer)"
}

$out | Out-File -FilePath $OutFile -Encoding utf8
Write-Host "Saved $(@($mainLines).Count) log lines and $(@($crashLines).Count) crash lines to $OutFile"
