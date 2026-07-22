param(
    [switch]$SkipInstall
)

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$PyLauncher = Get-Command py -ErrorAction SilentlyContinue
$PythonCommand = $null
$PythonArguments = @()

if ($PyLauncher) {
    & $PyLauncher.Source -3 --version 2>$null
    if ($LASTEXITCODE -eq 0) {
        $PythonCommand = $PyLauncher.Source
        $PythonArguments = @("-3")
    }
}

if (-not $PythonCommand) {
    $PythonExecutable = Get-Command python -ErrorAction SilentlyContinue
    if (-not $PythonExecutable) {
        throw "Python 3.10 or later was not found."
    }
    $PythonCommand = $PythonExecutable.Source
    $PythonArguments = @()
}

Push-Location $ProjectRoot
try {
    if (-not $SkipInstall) {
        & $PythonCommand @PythonArguments -m pip install -r requirements.txt
    }
    & $PythonCommand @PythonArguments -m unittest discover -s tests -v
    & $PythonCommand @PythonArguments -m PyInstaller --noconfirm --clean DesktopOrganizer.spec
    if (-not (Test-Path -LiteralPath "dist\DesktopOrganizer.exe")) {
        throw "PyInstaller did not create dist\DesktopOrganizer.exe."
    }
    Write-Host "Build complete: $ProjectRoot\dist\DesktopOrganizer.exe"
}
finally {
    Pop-Location
}
