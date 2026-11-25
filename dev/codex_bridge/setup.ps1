$ErrorActionPreference = 'Stop'
$bridgeDirectory = $PSScriptRoot
$bridgePython = Join-Path $bridgeDirectory '.venv/Scripts/python.exe'
if (-not (Test-Path -LiteralPath $bridgePython)) {
    python -m venv (Join-Path $bridgeDirectory '.venv')
    if ($LASTEXITCODE -ne 0) { throw 'Could not create bridge environment' }
}
& $bridgePython -m pip install -r (Join-Path $bridgeDirectory 'requirements.lock.txt')
if ($LASTEXITCODE -ne 0) { throw 'Bridge dependencies failed' }
& $bridgePython (Join-Path $bridgeDirectory 'bridge.py') schemas
$bridgeDefaultSession = Join-Path $bridgeDirectory 'runs/default'
if (-not (Test-Path -LiteralPath (Join-Path $bridgeDefaultSession 'bridge.sqlite3'))) {
    & $bridgePython (Join-Path $bridgeDirectory 'bridge.py') --session $bridgeDefaultSession init
    if ($LASTEXITCODE -ne 0) { throw 'Bridge initialization failed' }
}
