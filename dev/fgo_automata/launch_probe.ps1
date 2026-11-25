$ErrorActionPreference = 'Stop'
$runtimeRoot = Join-Path $PSScriptRoot 'runtime\BBchannel'
$runtimeExe = Join-Path $runtimeRoot 'dist\BBchannel64\BBchannel.exe'
if (-not (Test-Path -LiteralPath $runtimeExe)) {
    throw 'Isolated BBC runtime missing. See README.md; do not run the original installation.'
}
Start-Process -FilePath $runtimeExe -WorkingDirectory $runtimeRoot -WindowStyle Hidden
Write-Output 'BBC: 文件 -> 运行测试代码 -> select the following file:'
Write-Output (Join-Path $PSScriptRoot 'load_probe.txt')
