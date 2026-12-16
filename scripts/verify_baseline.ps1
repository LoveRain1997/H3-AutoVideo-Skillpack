# Offline smoke entry for Windows; no test-framework or engine dependencies.
[CmdletBinding()]
param([string]$Python = '')
$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
if (-not $Python) {
    foreach ($candidate in @((Join-Path $repo 'runner\.venv\Scripts\python.exe'), (Join-Path $repo '.build-venv\Scripts\python.exe'))) {
        if (Test-Path -LiteralPath $candidate) { $Python = $candidate; break }
    }
}
if (-not $Python) { $Python = (Get-Command python -ErrorAction Stop).Source }
& $Python (Join-Path $repo 'scripts\h3av.py') test
exit $LASTEXITCODE
