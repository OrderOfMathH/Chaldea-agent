$ErrorActionPreference = 'Stop'
$runtimeRoot = Join-Path $PSScriptRoot 'runtime\BBchannel'
$runtimeExe = Join-Path $runtimeRoot 'dist\BBchannel64\BBchannel.exe'
if (-not (Test-Path -LiteralPath $runtimeExe)) { throw 'Isolated BBC runtime missing. See README.md.' }
$expectedHash = '28d5834a90a47a5d884af46204df241195d8d43485f5175e0f6d31a7169076bf'
if ((Get-FileHash -LiteralPath $runtimeExe -Algorithm SHA256).Hash -ne $expectedHash) {
    throw 'BBC version changed. Verify the file recognition adapter before loading.'
}
$existingHost = Get-CimInstance Win32_Process -Filter "Name='BBchannel.exe'" |
    Where-Object { $_.ExecutablePath -eq $runtimeExe }
if (-not $existingHost) {
    Start-Process -FilePath $runtimeExe -WorkingDirectory $runtimeRoot -WindowStyle Hidden
}
Write-Output 'BBC: File -> Run test code -> load the following file (no device connection):'
Write-Output (Join-Path $PSScriptRoot 'load_support_bbc.txt')
