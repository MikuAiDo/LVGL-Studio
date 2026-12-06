<#
.SYNOPSIS
    Incremental development loop: build, run, watch UI sources, rebuild and
    restart the simulator when a .c/.h file changes.

.EXAMPLE
    .\dev.ps1
    .\dev.ps1 -UserDir D:\my_project\ui -Entry my_ui_init -NoSample
#>
[CmdletBinding()]
param(
    [string]$UserDir = "",
    [string]$Entry = "",
    [string]$LvConfDir = "",
    [string]$LvglDir = "",
    [switch]$NoSample,
    [switch]$NoHalStubs,
    [int]$PollMs = 400
)

$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
if (-not $root) { $root = (Get-Location).Path }

if ($UserDir) { $UserDir = (Resolve-Path -LiteralPath $UserDir).Path }
if ($LvConfDir) { $LvConfDir = (Resolve-Path -LiteralPath $LvConfDir).Path }
if ($LvglDir) { $LvglDir = (Resolve-Path -LiteralPath $LvglDir).Path }

$buildScript = Join-Path $root 'build.ps1'
$exe = Join-Path $root 'build\bin\LVGL_Simulator.exe'

$buildParams = @{}
if ($UserDir) { $buildParams.UserDir = $UserDir }
if ($Entry) { $buildParams.Entry = $Entry }
if ($LvConfDir) { $buildParams.LvConfDir = $LvConfDir }
if ($LvglDir) { $buildParams.LvglDir = $LvglDir }
if ($NoSample) { $buildParams.NoSample = $true }
if ($NoHalStubs) { $buildParams.NoHalStubs = $true }

$watchDirs = @(
    (Join-Path $root 'src'),
    (Join-Path $root 'user_app')
)
if ($UserDir) { $watchDirs += $UserDir }
$watchDirs = $watchDirs | Select-Object -Unique | Where-Object { Test-Path -LiteralPath $_ }
$watchFiles = @(
    (Join-Path $root 'sim_config.h'),
    (Join-Path $root 'lv_conf.h'),
    (Join-Path $root 'CMakeLists.txt')
)

function Get-NewestWriteTime {
    $items = @()
    foreach ($dir in $watchDirs) {
        $items += Get-ChildItem -LiteralPath $dir -Recurse -File -ErrorAction SilentlyContinue |
            Where-Object { $_.Extension -in @('.c', '.h', '.cmake') }
    }
    foreach ($file in $watchFiles) {
        if (Test-Path -LiteralPath $file) {
            $items += Get-Item -LiteralPath $file
        }
    }
    if ($items.Count -eq 0) { return [datetime]::MinValue }
    return ($items | Measure-Object -Property LastWriteTime -Maximum).Maximum
}

function Build-Simulator {
    Write-Host ""
    Write-Host "==> Rebuilding..." -ForegroundColor Cyan
    try {
        & $buildScript @buildParams | Out-Host
        $exitCode = $LASTEXITCODE
        return $exitCode
    }
    catch {
        Write-Host "Build failed: $($_.Exception.Message)" -ForegroundColor Red
        return 1
    }
}

function Start-Simulator {
    if (-not (Test-Path -LiteralPath $exe)) { return $null }
    return Start-Process -FilePath $exe -WorkingDirectory $root -PassThru
}

Write-Host "Watching:"
foreach ($dir in $watchDirs) { Write-Host "  $dir" }
foreach ($file in $watchFiles) { Write-Host "  $file" }
Write-Host "Press Ctrl+C to stop the dev loop."

$code = Build-Simulator
Write-Host "Initial build exit code: $code"
$lastWrite = Get-NewestWriteTime
$process = $null
if ($code -eq 0) {
    $process = Start-Simulator
    if ($process) {
        Write-Host "Simulator started, PID $($process.Id)"
    }
    else {
        Write-Host "Simulator executable was not found: $exe" -ForegroundColor Red
    }
}

try {
    while ($true) {
        Start-Sleep -Milliseconds $PollMs
        $newWrite = Get-NewestWriteTime
        if ($newWrite -le $lastWrite) {
            continue
        }

        $lastWrite = $newWrite
        if ($process -and -not $process.HasExited) {
            Write-Host "Change detected; stopping simulator..." -ForegroundColor Yellow
            Stop-Process -Id $process.Id -Force -ErrorAction SilentlyContinue
            $process.WaitForExit(2000) | Out-Null
        }
        $process = $null

        $code = Build-Simulator
        $lastWrite = Get-NewestWriteTime
        if ($code -eq 0) {
            $process = Start-Simulator
        }
        else {
            Write-Host "Build failed; waiting for the next change." -ForegroundColor Red
        }
    }
}
finally {
    if ($process -and -not $process.HasExited) {
        Stop-Process -Id $process.Id -Force -ErrorAction SilentlyContinue
    }
}
