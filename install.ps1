[CmdletBinding()]
param(
    [switch]$Recreate
)

$ErrorActionPreference = "Stop"
$projectRoot = $PSScriptRoot
$venvPath = Join-Path $projectRoot ".venv"
$venvPython = Join-Path $venvPath "Scripts\python.exe"
$requirementsPath = Join-Path $projectRoot "requirements.txt"
$pycharmSetup = Join-Path $projectRoot "scripts\configure_pycharm.py"
$requiredVersion = "3.13"
$pythonProbe = "import struct, sys; valid = sys.version_info[:2] == (3, 13) and struct.calcsize('P') * 8 == 64"

function Assert-Succeeded([string]$Step) {
    if ($LASTEXITCODE -ne 0) {
        throw "$Step failed. See the error above."
    }
}

function Find-CompatiblePython([string]$PythonPath, [string[]]$PythonArguments = @(), [switch]$VirtualEnvironment) {
    if (-not (Test-Path -LiteralPath $PythonPath -PathType Leaf)) { return }
    $probe = $pythonProbe
    if ($VirtualEnvironment) {
        $probe += "; valid = valid and sys.prefix != sys.base_prefix"
    }
    $ErrorActionPreference = "Continue"
    $result = & $PythonPath @PythonArguments -I -c "$probe; sys.exit(1) if not valid else print(sys.executable)" 2>$null
    if ($LASTEXITCODE -eq 0 -and $result) { return $result.Trim() }
}

function Find-BasePython {
    $launcher = Get-Command py.exe -CommandType Application -ErrorAction SilentlyContinue
    if ($launcher) {
        $allowInstall = $env:PYLAUNCHER_ALLOW_INSTALL
        $env:PYLAUNCHER_ALLOW_INSTALL = $null
        try {
            foreach ($selector in @("-$requiredVersion-64", "-3.13")) {
                $candidate = Find-CompatiblePython -PythonPath $launcher.Source -PythonArguments @($selector)
                if ($candidate) { return $candidate }
            }
        }
        finally {
            $env:PYLAUNCHER_ALLOW_INSTALL = $allowInstall
        }
    }
    foreach ($command in Get-Command python.exe -All -CommandType Application -ErrorAction SilentlyContinue) {
        if ($command.Source -notlike "*\Microsoft\WindowsApps\*") {
            $candidate = Find-CompatiblePython -PythonPath $command.Source
            if ($candidate) { return $candidate }
        }
    }
}

foreach ($path in @($requirementsPath, $pycharmSetup, (Join-Path $projectRoot "main.py"))) {
    if (-not (Test-Path -LiteralPath $path -PathType Leaf)) {
        throw "Setup needs the full project. Extract or clone the project, then run Setup Windows.cmd from that folder."
    }
}

$venvItem = Get-Item -LiteralPath $venvPath -Force -ErrorAction SilentlyContinue
if ($null -ne $venvItem -and (
    -not $venvItem.PSIsContainer -or ($venvItem.Attributes -band [IO.FileAttributes]::ReparsePoint)
)) {
    throw "The project's .venv must be a regular folder inside the checkout. Move the existing item aside, then rerun setup."
}

$existingPython = Find-CompatiblePython -PythonPath $venvPython -VirtualEnvironment
if ($null -ne $venvItem -and -not $existingPython -and -not $Recreate) {
    throw "This project's .venv is incomplete or uses a different Python. Run '.\install.ps1 -Recreate' from the project folder to rebuild it."
}
if ($Recreate -or -not $existingPython) {
    $basePython = Find-BasePython
    if (-not $basePython) {
        throw "64-bit Python $requiredVersion was not found. Install it from python.org, then rerun Setup Windows.cmd."
    }

    $venvArguments = @("-I", "-m", "venv")
    if ($Recreate -and $null -ne $venvItem) {
        $expected = [IO.Path]::GetFullPath((Join-Path (Get-Item -LiteralPath $projectRoot).FullName ".venv"))
        if ($venvItem.FullName -ne $expected) { throw "The environment path does not match $expected." }
        $venvArguments += "--clear"
    }
    Write-Host "Creating the project environment with 64-bit Python $requiredVersion..."
    & $basePython @venvArguments $venvPath
    Assert-Succeeded "Creating the Python environment"
}

if (-not (Find-CompatiblePython -PythonPath $venvPython -VirtualEnvironment)) {
    throw "The project environment was not created with 64-bit Python $requiredVersion."
}

& $venvPython -I -m pip --require-virtualenv install -r $requirementsPath
Assert-Succeeded "Installing requirements.txt"
& $venvPython -I -m pip check
Assert-Succeeded "Checking installed dependencies"

& $venvPython -I -c "import PySide6, serial; from PySide6.QtOpenGL import QOpenGLWindow; assert PySide6.__version__ == '6.9.1'; assert serial.__version__ == '3.5'; assert hasattr(QOpenGLWindow, 'frameSwapped'); print(f'PySide6 {PySide6.__version__} and pyserial {serial.__version__} are ready.')"
Assert-Succeeded "Checking participant-task libraries"

$pycharmArguments = @()
if (Get-Process -Name "pycharm*" -ErrorAction SilentlyContinue) {
    $pycharmArguments += "--project-only"
}
& $venvPython -I $pycharmSetup @pycharmArguments
Assert-Succeeded "Preparing the PyCharm run configuration"

Write-Host "Python setup complete. Open this folder in PyCharm and select the SSSEP run configuration."
