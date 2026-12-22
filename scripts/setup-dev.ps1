<#
.SYNOPSIS
    Install the host-side deterministic gate dependency.

.DESCRIPTION
    Resolves an interpreter, installs config/requirements-gate.txt, then prints
    the interpreter path and installed jsonschema version.

    It does not touch version-controlled files.

.PARAMETER Python
    Interpreter to use. Defaults to runner/.venv, then .build-venv, then
    whatever `python` is on PATH.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File scripts/setup-dev.ps1
#>
[CmdletBinding()]
param(
    [string]$Python = ''
)

$ErrorActionPreference = 'Stop'

$repo = Split-Path -Parent $PSScriptRoot

if (-not $Python) {
    $candidates = @(
        (Join-Path $repo 'runner\.venv\Scripts\python.exe'),
        (Join-Path $repo '.build-venv\Scripts\python.exe')
    )
    foreach ($candidate in $candidates) {
        if (Test-Path -LiteralPath $candidate) { $Python = $candidate; break }
    }
}
if (-not $Python) {
    $onPath = Get-Command python -ErrorAction SilentlyContinue
    if ($onPath) { $Python = $onPath.Source }
}
if (-not $Python) {
    throw 'No interpreter found. Create runner/.venv first, or pass -Python <path>.'
}

$gate = Join-Path $repo 'config\requirements-gate.txt'
$testReqs = Join-Path $repo 'config\requirements-test.txt'
if (-not (Test-Path -LiteralPath $gate)) {
    throw "Missing dependency list: $gate"
}
$reqFiles = @($gate)
if (Test-Path -LiteralPath $testReqs) { $reqFiles += $testReqs }

Write-Host "interpreter: $Python"
Write-Host "installing: $($reqFiles -join ', ')"

& $Python -m pip install --disable-pip-version-check --quiet --upgrade pip
$pipArgs = @('install', '--disable-pip-version-check', '--quiet')
foreach ($req in $reqFiles) { $pipArgs += @('-r', $req) }
& $Python -m pip @pipArgs
if ($LASTEXITCODE -ne 0) {
    throw "pip install failed with exit code $LASTEXITCODE"
}

$probe = & $Python -c "import jsonschema, yaml, PIL, cryptography, numpy, scipy; print('test dependencies ready')"
if ($LASTEXITCODE -ne 0) {
    throw "Dependency probe failed: $probe"
}

Write-Host $probe
Write-Host "ready. use this interpreter for the gate and h3av test:"
Write-Host "  $Python"
