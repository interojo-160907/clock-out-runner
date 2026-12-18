$ClockOutRunnerUrl = 'https://github.com/interojo-160907/clock-out-runner/releases/latest/download/ClockOutRunner.exe'
$ClockOutRunnerDownload = Join-Path ([IO.Path]::GetTempPath()) ("ClockOutRunner-setup-{0}.exe" -f [guid]::NewGuid())

try {
    Invoke-WebRequest -Uri $ClockOutRunnerUrl -OutFile $ClockOutRunnerDownload -UseBasicParsing -ErrorAction Stop
    if ((Get-Item -LiteralPath $ClockOutRunnerDownload -ErrorAction Stop).Length -eq 0) {
        throw 'The release download was empty.'
    }
    $ClockOutRunnerProcess = Start-Process -FilePath $ClockOutRunnerDownload -PassThru -ErrorAction Stop
    $ClockOutRunnerProcess.WaitForExit()
    if ($ClockOutRunnerProcess.ExitCode -ne 0) {
        throw 'ClockOutRunner setup did not finish.'
    }
} finally {
    if (Test-Path -LiteralPath $ClockOutRunnerDownload -PathType Leaf) {
        Remove-Item -LiteralPath $ClockOutRunnerDownload -Force
    }
}
