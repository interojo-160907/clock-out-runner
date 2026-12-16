$ClockOutRunnerRepository = 'interojo-160907/clock-out-runner'

$ClockOutRunnerTarget = Join-Path $env:LOCALAPPDATA 'ClockOutRunner'
$ClockOutRunnerExe = Join-Path $ClockOutRunnerTarget 'ClockOutRunner.exe'
$ClockOutRunnerRunning = Get-Process -Name ClockOutRunner -ErrorAction SilentlyContinue |
    Where-Object { $_.Path -eq $ClockOutRunnerExe }
if ($ClockOutRunnerRunning) {
    throw 'Exit ClockOutRunner from the system tray before updating.'
}

New-Item -Path $ClockOutRunnerTarget -ItemType Directory -Force -ErrorAction Stop | Out-Null
$ClockOutRunnerDownload = Join-Path $ClockOutRunnerTarget ("download-{0}.tmp" -f [guid]::NewGuid())
$ClockOutRunnerUrl = "https://github.com/$ClockOutRunnerRepository/releases/latest/download/ClockOutRunner.exe"
try {
    Invoke-WebRequest -Uri $ClockOutRunnerUrl -OutFile $ClockOutRunnerDownload -UseBasicParsing -ErrorAction Stop
    if ((Get-Item -LiteralPath $ClockOutRunnerDownload -ErrorAction Stop).Length -eq 0) {
        throw 'The release download was empty.'
    }
    if (Test-Path -LiteralPath $ClockOutRunnerExe -PathType Leaf) {
        [System.IO.File]::Replace($ClockOutRunnerDownload, $ClockOutRunnerExe, [NullString]::Value)
    } else {
        Move-Item -LiteralPath $ClockOutRunnerDownload -Destination $ClockOutRunnerExe -ErrorAction Stop
    }
} finally {
    if (Test-Path -LiteralPath $ClockOutRunnerDownload -PathType Leaf) {
        Remove-Item -LiteralPath $ClockOutRunnerDownload -Force
    }
}

Start-Process -FilePath $ClockOutRunnerExe -ErrorAction Stop
