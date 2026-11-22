$ErrorActionPreference = "Stop"
$Root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location $Root
python (Join-Path $PSScriptRoot "run_local.py") @args
exit $LASTEXITCODE
