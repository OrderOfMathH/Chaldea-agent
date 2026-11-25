param([switch]$CoreOnly, [switch]$Models, [string]$WheelDirectory)
$ErrorActionPreference = 'Stop'
$project = $PSScriptRoot
$pipOptions = @()
if ($WheelDirectory) {
    $wheelPath = (Resolve-Path -LiteralPath $WheelDirectory).Path
    $pipOptions = @('--no-index', '--find-links', $wheelPath)
}
$environmentSpecs = @(@{ Folder = 'dev/fgo_automata/.venv-vision'; Requirements = 'requirements-vision.txt' })
if (-not $CoreOnly) {
    $environmentSpecs += @{ Folder = 'dev/codex_bridge/.venv'; Requirements = 'dev/codex_bridge/requirements.lock.txt' }
}
foreach ($environmentSpec in $environmentSpecs) {
    $folder = Join-Path $project $environmentSpec.Folder
    $python = Join-Path $folder 'Scripts/python.exe'
    if (-not (Test-Path -LiteralPath $python)) {
        & py -3.10 -m venv $folder
        if ($LASTEXITCODE -ne 0) { throw "Python environment creation failed: $folder" }
    }
    & $python -m pip install @pipOptions -r (Join-Path $project $environmentSpec.Requirements)
    if ($LASTEXITCODE -ne 0) { throw "Dependency installation failed: $($environmentSpec.Requirements)" }
    if ($Models -and $environmentSpec.Requirements -eq 'requirements-vision.txt') {
        & $python -m pip install @pipOptions -r (Join-Path $project 'requirements-models.txt')
        if ($LASTEXITCODE -ne 0) { throw 'Optional model dependencies could not be installed.' }
    }
    & $python -m pip check
    if ($LASTEXITCODE -ne 0) { throw "Dependency check failed: $folder" }
}

