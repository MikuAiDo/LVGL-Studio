param(
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$StudioArgs
)

$ErrorActionPreference = 'Stop'
& (Join-Path $PSScriptRoot 'run_studio.ps1') @StudioArgs
exit $LASTEXITCODE
