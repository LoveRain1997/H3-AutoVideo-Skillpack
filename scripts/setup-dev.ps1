<#
.SYNOPSIS
    Install everything needed to run the test suite and the deterministic gate.

.DESCRIPTION
    Resolves an interpreter, installs config/requirements-gate.txt (which now
    includes pytest), then prints the interpreter path and the installed
    versions. Idempotent: running it twice is a no-op the second time.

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
if (-not (Test-Path -LiteralPath $gate)) {
    throw "Missing dependency list: $gate"
}

Write-Host "interpreter: $Python"
Write-Host "installing: $gate"

& $Python -m pip install --disable-pip-version-check --quiet --upgrade pip
& $Python -m pip install --disable-pip-version-check --quiet -r $gate
if ($LASTEXITCODE -ne 0) {
    throw "pip install failed with exit code $LASTEXITCODE"
}

$probe = & $Python -c "import pytest, jsonschema; print('pytest ' + pytest.__version__ + ' jsonschema ' + __import__('importlib.metadata', fromlist=['version']).version('jsonschema'))"
if ($LASTEXITCODE -ne 0) {
    throw "Dependency probe failed: $probe"
}

Write-Host $probe
Write-Host "ready. use this interpreter for the gate and for pytest:"
Write-Host "  $Python"
