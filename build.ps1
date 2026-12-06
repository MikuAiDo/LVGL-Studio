<#
.SYNOPSIS
    Build, run, screenshot and package the LVGL 9.2 desktop simulator.

.EXAMPLES
    .\build.ps1 -Clean
    .\build.ps1 -Run
    .\build.ps1 -Screenshot
    .\build.ps1 -SelfTest
    .\build.ps1 -UserDir D:\my_project\ui -Entry my_ui_init -NoSample
    .\build.ps1 -NoSample -NoHalStubs
    .\build.ps1 -Package
#>
[CmdletBinding()]
param(
    [switch]$Clean,
    [switch]$Run,
    [switch]$Screenshot,
    [switch]$SelfTest,
    [switch]$Package,
    [string]$UserDir = "",
    [string]$Entry = "",
    [string]$LvConfDir = "",
    [string]$LvglDir = "",
    [switch]$NoSample,
    [switch]$NoHalStubs,
    [switch]$DebugBuild
)

$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
if (-not $root) { $root = (Get-Location).Path }

function Write-Step([string]$text) {
    Write-Host ""
    Write-Host "==> $text" -ForegroundColor Cyan
}

function Find-Executable([string]$name, [string[]]$candidates) {
    $cmd = Get-Command $name -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    foreach ($candidate in $candidates) {
        if ($candidate -and (Test-Path -LiteralPath $candidate)) {
            return (Resolve-Path -LiteralPath $candidate).Path
        }
    }
    return $null
}

Write-Step "Locating toolchain"

$gccCandidates = @(
    $env:CC,
    "D:\CLion 2026.1.4\bin\mingw\bin\gcc.exe",
    "C:\msys64\mingw64\bin\gcc.exe",
    "D:\msys64\mingw64\bin\gcc.exe",
    "C:\MinGW\bin\gcc.exe"
)
$gcc = Find-Executable "gcc" $gccCandidates
if (-not $gcc) {
    throw "gcc.exe not found. Install MinGW-w64 or set the CC environment variable to gcc.exe; tested with CLion's MinGW GCC 13.1."
}
$gccDir = Split-Path -Parent $gcc
$gxx = Join-Path $gccDir "g++.exe"
if (-not (Test-Path -LiteralPath $gxx)) {
    throw "g++.exe not found next to gcc: $gxx"
}

$cmake = Find-Executable "cmake" @(
    "D:\STM32CubeCLT_1.22.0\CMake\bin\cmake.exe",
    "C:\Program Files\CMake\bin\cmake.exe"
)
if (-not $cmake) {
    throw "cmake.exe not found. Add CMake to PATH or install CMake 3.20+."
}

$ninja = Find-Executable "ninja" @(
    "D:\STM32CubeCLT_1.22.0\Ninja\bin\ninja.exe",
    "C:\Program Files\Ninja\ninja.exe"
)
if (-not $ninja) {
    throw "ninja.exe not found. Add Ninja to PATH or install Ninja."
}
$ninjaDir = Split-Path -Parent $ninja
$env:PATH = "$gccDir;$ninjaDir;" + $env:PATH

Write-Host "GCC   : $gcc"
Write-Host "CMake : $cmake"
Write-Host "Ninja : $ninja"

if ($UserDir) {
    $UserDir = (Resolve-Path -LiteralPath $UserDir).Path
}
if ($LvConfDir) {
    $LvConfDir = (Resolve-Path -LiteralPath $LvConfDir).Path
}
if ($LvglDir) {
    $LvglDir = (Resolve-Path -LiteralPath $LvglDir).Path
}

if ($Clean) {
    Write-Step "Cleaning build directories"
    foreach ($dir in @("build", "build-debug", "build-selftest")) {
        $path = Join-Path $root $dir
        if (Test-Path -LiteralPath $path) {
            Remove-Item -Recurse -Force -LiteralPath $path
            Write-Host "removed $path"
        }
    }
}

$buildType = if ($DebugBuild) { "Debug" } else { "Release" }
$buildDirName = if ($SelfTest) { "build-selftest" } elseif ($DebugBuild) { "build-debug" } else { "build" }
$buildDir = Join-Path $root $buildDirName

$cmakeArgs = @(
    "-S", $root,
    "-B", $buildDir,
    "-G", "Ninja",
    "-DCMAKE_BUILD_TYPE=$buildType",
    "-DCMAKE_C_COMPILER=$gcc",
    "-DCMAKE_CXX_COMPILER=$gxx"
)

# Always pass these values: CMake cache entries survive between configure
# runs, so relying on defaults would keep a previous -UserDir/-Entry/-NoSample.
$userDirArg = if ($UserDir) { $UserDir } else { Join-Path $root "user_app" }
$entryArg = if ($Entry) { $Entry } else { "app_ui_init" }
$lvglDirArg = if ($LvglDir) { $LvglDir } else { Join-Path $root "third_party\lvgl" }
$lvConfArg = if ($LvConfDir) { $LvConfDir } else { "" }
$sampleOn = -not ($NoSample -or $SelfTest)
$halStubsOn = -not $NoHalStubs

if ($SelfTest) {
    $userDirArg = Join-Path $root "tests"
    $entryArg = "minimal_ui_init"
}

$cmakeArgs += "-DSIM_USER_DIR=$userDirArg"
$cmakeArgs += "-DSIM_APP_ENTRY=$entryArg"
$cmakeArgs += "-DSIM_LVGL_DIR=$lvglDirArg"
$cmakeArgs += "-DSIM_LV_CONF_DIR=$lvConfArg"
$cmakeArgs += "-DSIM_BUILD_SAMPLE=" + $(if ($sampleOn) { "ON" } else { "OFF" })
$cmakeArgs += "-DSIM_HAL_STUBS=" + $(if ($halStubsOn) { "ON" } else { "OFF" })

Write-Step "Configuring ($buildType, $buildDirName)"
& $cmake @cmakeArgs
if ($LASTEXITCODE -ne 0) { throw "CMake configure failed with exit code $LASTEXITCODE" }

Write-Step "Building"
$sw = [System.Diagnostics.Stopwatch]::StartNew()
& $cmake --build $buildDir --parallel
if ($LASTEXITCODE -ne 0) { throw "Build failed with exit code $LASTEXITCODE" }
$sw.Stop()
Write-Host ("Build time: {0:N1} s" -f $sw.Elapsed.TotalSeconds) -ForegroundColor Green

$exe = Join-Path $buildDir "bin\LVGL_Simulator.exe"
if (-not (Test-Path -LiteralPath $exe)) {
    throw "Expected executable not found: $exe"
}

if ($SelfTest) {
    Write-Step "Self-test: external entry + screenshot"
    $bmp = Join-Path $buildDir "self-test.bmp"
    if (Test-Path -LiteralPath $bmp) { Remove-Item -Force -LiteralPath $bmp }
    & $exe --screenshot $bmp --delay 1200
    if ($LASTEXITCODE -ne 0) { throw "Self-test simulator exited with $LASTEXITCODE" }
    if (-not (Test-Path -LiteralPath $bmp)) { throw "Self-test screenshot was not created: $bmp" }
    $size = (Get-Item -LiteralPath $bmp).Length
    if ($size -le 54) { throw "Self-test screenshot looks empty ($size bytes)" }
    Write-Host "Self-test passed: $bmp ($size bytes)" -ForegroundColor Green
}

if ($Screenshot) {
    Write-Step "Capturing sample screenshot"
    $shotDir = Join-Path $root "docs\screenshots"
    New-Item -ItemType Directory -Force -Path $shotDir | Out-Null
    $bmp = Join-Path $shotDir "sample.bmp"
    $png = Join-Path $shotDir "sample.png"
    if (Test-Path -LiteralPath $bmp) { Remove-Item -Force -LiteralPath $bmp }
    & $exe --screenshot $bmp --delay 2000
    if ($LASTEXITCODE -ne 0) { throw "Screenshot run failed with $LASTEXITCODE" }
    if (-not (Test-Path -LiteralPath $bmp)) { throw "Screenshot was not created: $bmp" }
    $python = Get-Command python -ErrorAction SilentlyContinue
    if ($python) {
        & $python.Source (Join-Path $root "tools\bmp_to_png.py") $bmp $png --force
        if ($LASTEXITCODE -eq 0) {
            Write-Host "PNG written: $png" -ForegroundColor Green
            Remove-Item -Force -LiteralPath $bmp
        }
        else {
            Write-Warning "BMP to PNG conversion failed; BMP is still available: $bmp"
        }
    }
    else {
        Write-Warning "python not found; BMP is available: $bmp"
    }
}

if ($Package) {
    Write-Step "Packaging dist\LVGL_Simulator"
    $dist = Join-Path $root "dist\LVGL_Simulator"
    if (Test-Path -LiteralPath $dist) { Remove-Item -Recurse -Force -LiteralPath $dist }
    New-Item -ItemType Directory -Force -Path $dist | Out-Null
    Copy-Item -LiteralPath $exe -Destination $dist
    Copy-Item -LiteralPath (Join-Path $buildDir "bin\SDL2.dll") -Destination $dist
    $readme = @"
LVGL 9.2 Simulator - quick start
================================
Double-click LVGL_Simulator.exe.

Hotkeys:
  F12  save screenshot_YYYYMMDD_HHMMSS.bmp in the current directory
  Close the window to exit

Command line:
  LVGL_Simulator.exe --screenshot out.bmp --delay 2000
  LVGL_Simulator.exe --zoom 2
  LVGL_Simulator.exe --help

This package is built with the sample UI. To use your own UI, edit the
source-tree user_app/ directory (or point build.ps1 at your UI sources) and
rebuild. See the project README.md.
"@
    Set-Content -LiteralPath (Join-Path $dist "README.txt") -Value $readme -Encoding UTF8
    Write-Host "Package ready: $dist" -ForegroundColor Green
}

if ($Run) {
    Write-Step "Starting simulator"
    & $exe
    if ($LASTEXITCODE -ne 0) { throw "Simulator exited with code $LASTEXITCODE" }
}

Write-Step "Done"
Write-Host "Executable: $exe" -ForegroundColor Green

