param(
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$StudioArgs
)

$ErrorActionPreference = "Stop"
$root = $PSScriptRoot
Push-Location $root
try {
    python -c "import PySide6" 2>$null
    if ($LASTEXITCODE -ne 0) {
        throw "PySide6 is not installed. Run: python -m pip install -r requirements.txt"
    }
    & python -m studio.app @StudioArgs
    exit $LASTEXITCODE
}
finally {
    Pop-Location
}
