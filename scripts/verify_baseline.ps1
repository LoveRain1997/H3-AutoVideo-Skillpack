<#
.SYNOPSIS
    Produce one machine-readable baseline for this repo.

.DESCRIPTION
    Runs four things and writes both a JSON summary and the raw output:
      1. the full pytest suite (junit xml + stdout log)
      2. h3av doctor
      3. h3av check on an empty directory
      4. h3av check on a freshly created minimal project

    Exit code is 0 only when pytest reports zero failures and doctor is OK.

    Artifacts land under .h3-baseline/ which .gitignore excludes.

.PARAMETER Python
    Interpreter. Defaults to runner/.venv, then .build-venv, then python on PATH.

.PARAMETER PytestArgs
    Extra pytest arguments. Debug only, e.g. -PytestArgs 'tests/test_compat.py'.

.PARAMETER KeepScratch
    Keep the temporary directories used for the two check runs.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File scripts/verify_baseline.ps1
#>
[CmdletBinding()]
param(
    [string]$Python = '',
    [string]$PytestArgs = '',
    [switch]$KeepScratch
)

$ErrorActionPreference = 'Stop'

$repo = Split-Path -Parent $PSScriptRoot

if (-not $Python) {
    foreach ($candidate in @(
        (Join-Path $repo 'runner\.venv\Scripts\python.exe'),
        (Join-Path $repo '.build-venv\Scripts\python.exe')
    )) {
        if (Test-Path -LiteralPath $candidate) { $Python = $candidate; break }
    }
}
if (-not $Python) {
    $onPath = Get-Command python -ErrorAction SilentlyContinue
    if ($onPath) { $Python = $onPath.Source }
}
if (-not $Python) { throw 'No interpreter found. Run scripts/setup-dev.ps1 first.' }

$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$outRoot = Join-Path $repo '.h3-baseline'
$runDir = Join-Path $outRoot $stamp
New-Item -ItemType Directory -Path $runDir -Force | Out-Null

$h3av = Join-Path $repo 'scripts\h3av.py'
$projectCli = Join-Path $repo 'tools\project_cli.py'

$scratchRoot = Join-Path ([System.IO.Path]::GetTempPath()) ("h3-baseline-" + $stamp)
New-Item -ItemType Directory -Path $scratchRoot -Force | Out-Null

function Invoke-Capture {
    param([string]$Exe, [string[]]$Arguments, [string]$LogPath, [string]$WorkingDirectory)
    $previous = Get-Location
    try {
        if ($WorkingDirectory) { Set-Location -LiteralPath $WorkingDirectory }
        $lines = & $Exe @Arguments 2>&1
        $code = $LASTEXITCODE
    } finally {
        Set-Location -LiteralPath $previous
    }
    $text = ($lines | Out-String)
    if ($LogPath) { Set-Content -LiteralPath $LogPath -Value $text -Encoding utf8 }
    return [pscustomobject]@{ ExitCode = $code; Text = $text }
}

# 1. pytest
$junit = Join-Path $runDir 'junit.xml'
$pytestLog = Join-Path $runDir 'pytest.log'
$pytestFullArgs = @('-m', 'pytest', '-q', '--tb=no', "--junitxml=$junit")
if ($PytestArgs) { $pytestFullArgs += ($PytestArgs -split ' ') }
$pytestRun = Invoke-Capture -Exe $Python -Arguments $pytestFullArgs -LogPath $pytestLog -WorkingDirectory $repo

$tests = 0; $passed = 0; $skipped = 0; $failed = 0; $errors = 0; $duration = 0.0
if (Test-Path -LiteralPath $junit) {
    [xml]$doc = Get-Content -LiteralPath $junit
    $suites = @($doc.SelectNodes('//testsuite'))
    foreach ($suite in $suites) {
        $tests += [int]$suite.GetAttribute('tests')
        $failed += [int]$suite.GetAttribute('failures')
        $errors += [int]$suite.GetAttribute('errors')
        $skipped += [int]$suite.GetAttribute('skipped')
        $duration += [double]$suite.GetAttribute('time')
    }
    $passed = $tests - $failed - $errors - $skipped
}

# 2. doctor
$doctorLog = Join-Path $runDir 'doctor.log'
$doctorRun = Invoke-Capture -Exe $Python -Arguments @($h3av, 'doctor') -LogPath $doctorLog -WorkingDirectory $repo
$doctorOk = ($doctorRun.ExitCode -eq 0) -and ($doctorRun.Text -match 'DOCTOR OK')

# 3. check on an empty directory
$emptyDir = Join-Path $scratchRoot 'empty'
New-Item -ItemType Directory -Path $emptyDir -Force | Out-Null
$checkEmptyLog = Join-Path $runDir 'check-empty.log'
$checkEmpty = Invoke-Capture -Exe $Python -Arguments @($h3av, 'check', '--project', $emptyDir, '--json') -LogPath $checkEmptyLog -WorkingDirectory $repo

# 4. check on a minimal project
$projDir = Join-Path $scratchRoot 'minimal-project'
$createLog = Join-Path $runDir 'project-create.log'
$create = Invoke-Capture -Exe $Python -Arguments @($projectCli, 'project', 'create', $projDir, '--template', 'drama', '--engine', 'auto', '--no-register', '--json') -LogPath $createLog -WorkingDirectory $repo
$checkProjLog = Join-Path $runDir 'check-project.log'
$checkProj = if (Test-Path -LiteralPath (Join-Path $projDir 'project.json')) {
    Invoke-Capture -Exe $Python -Arguments @($h3av, 'check', '--project', $projDir, '--json') -LogPath $checkProjLog -WorkingDirectory $repo
} else {
    [pscustomobject]@{ ExitCode = -1; Text = '{"status":"PROJECT_CREATE_FAILED"}' }
}

function Convert-JsonOrNull {
    param([string]$Text)
    try { return ($Text | ConvertFrom-Json) } catch { return $null }
}

$summary = [ordered]@{
    generated_at        = (Get-Date).ToString('o')
    repo                = $repo
    interpreter         = $Python
    pytest              = [ordered]@{
        passed    = $passed
        skipped   = $skipped
        failed    = $failed
        errors    = $errors
        total     = $tests
        seconds   = [math]::Round($duration, 2)
        exit_code = $pytestRun.ExitCode
        junit     = (Join-Path $runDir 'junit.xml')
        log       = $pytestLog
    }
    doctor              = [ordered]@{
        ok        = $doctorOk
        exit_code = $doctorRun.ExitCode
        log       = $doctorLog
    }
    check_empty_dir     = [ordered]@{
        exit_code   = $checkEmpty.ExitCode
        status      = (Convert-JsonOrNull $checkEmpty.Text).status
        next_action = (Convert-JsonOrNull $checkEmpty.Text).next_action
        log         = $checkEmptyLog
    }
    check_minimal_project = [ordered]@{
        create_exit_code = $create.ExitCode
        exit_code        = $checkProj.ExitCode
        status           = (Convert-JsonOrNull $checkProj.Text).status
        next_action      = (Convert-JsonOrNull $checkProj.Text).next_action
        log              = $checkProjLog
    }
}

$json = $summary | ConvertTo-Json -Depth 6
Set-Content -LiteralPath (Join-Path $runDir 'baseline.json') -Value $json -Encoding utf8
Set-Content -LiteralPath (Join-Path $outRoot 'latest.json') -Value $json -Encoding utf8
Set-Content -LiteralPath (Join-Path $outRoot 'latest-run.txt') -Value $runDir -Encoding utf8

if (-not $KeepScratch) {
    Remove-Item -LiteralPath $scratchRoot -Recurse -Force -ErrorAction SilentlyContinue
}

Write-Host $json
Write-Host ''
Write-Host "artifacts: $runDir"

$ok = ($failed -eq 0) -and ($errors -eq 0) -and $doctorOk -and ($pytestRun.ExitCode -eq 0)
if (-not $ok) { exit 1 }
exit 0
