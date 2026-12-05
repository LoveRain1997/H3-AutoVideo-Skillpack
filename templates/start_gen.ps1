# One-click launcher: ComfyUI server + runner bound to THIS console window.
# Pure SERVER mode: main.py --disable-auto-launch --port 8188 (no UI).
# ComfyUI dir / python exe / model paths are DISCOVERED, never hardcoded.
# Close window / Ctrl+C = stop both server and runner.
# Extra arguments are passed through to run_all.py, e.g.
#   powershell -File start_gen.ps1 --config project_s01_preview.json
#   start.bat --silent        (silent mode is for an agent running it; never the default for a double-click)
$ErrorActionPreference = 'Continue'
foreach ($v in 'HTTP_PROXY','HTTPS_PROXY','http_proxy','https_proxy','ALL_PROXY','all_proxy') {
  Remove-Item "Env:$v" -ErrorAction SilentlyContinue
}
$env:PYTHONIOENCODING = 'utf-8'   # avoid GBK UnicodeEncodeError on emoji in cf-server.log
$env:PYTHONUTF8 = '1'
$env:PYTHONUNBUFFERED = '1'
$env:H3AV_BOOTSTRAP_DONE = '1'

$root   = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root
$base   = 'http://127.0.0.1:8188'
$cfLog  = Join-Path $root 'cf-server.log'
# input/output from execution-policy.json (build.py product), env override allowed
$inDir = $env:COMFY_INPUT_DIR
$outDir = $env:COMFY_OUTPUT_DIR
$policyPath = Join-Path $root 'execution-policy.json'
if (Test-Path $policyPath) {
  try {
    $policy = Get-Content -Raw $policyPath | ConvertFrom-Json
    if (-not $inDir -and $policy.comfy_input_dir)  { $inDir  = $policy.comfy_input_dir }
    if (-not $outDir -and $policy.comfy_output_dir) { $outDir = $policy.comfy_output_dir }
  } catch { Write-Host "WARN: cannot parse execution-policy.json: $_" }
}
if (-not $inDir)  { $inDir  = Join-Path $root 'input' }
if (-not $outDir) { $outDir = Join-Path $root 'output' }
Write-Host "input dir: $inDir"

# ---- discover ComfyUI dir containing main.py (cf-server-bootstrap.md §3) ----
function Find-ComfyDir {
  $envDir = $env:COMFYUI_DIR
  if ($envDir -and (Test-Path (Join-Path $envDir 'main.py'))) { return $envDir }
  # ordered candidates: explicit env > common install roots on every drive
  $cands = @()
  foreach ($drv in @('C','D','E','F')) {
    $cands += @(
      "${drv}:\ComfyUI", "${drv}:\ComfyUI_windows_portable", "${drv}:\ComfyUI_windows_portable_nvidia",
      "${drv}:\ComfyExe\ComfyUI", "${drv}:\comfycache\ComfyUI\ComfyUI",
      "${drv}:\Comfy-Desktop\ComfyUI-Shared", "${drv}:\Users\Administrator\Documents\ComfyUI"
    )
  }
  foreach ($d in $cands) {
    if (Test-Path (Join-Path $d 'main.py')) { return $d }
  }
  # fallback: recursive scan of likely roots only (PS 5.1 has no -Depth param)
  foreach ($drv in @('C','D','E','F')) {
    foreach ($scanRoot in @("${drv}:\comfycache", "${drv}:\Comfy-Desktop", "${drv}:\Users")) {
      if (-not (Test-Path $scanRoot)) { continue }
      $hit = Get-ChildItem -LiteralPath $scanRoot -Filter main.py -Recurse -File -ErrorAction SilentlyContinue |
             Where-Object { $_.FullName -match 'ComfyUI' } | Select-Object -First 1
      if ($hit) { return $hit.DirectoryName }
    }
  }
  return $null
}

$cfDir = Find-ComfyDir
if (-not $cfDir) {
  Write-Host 'ComfyUI not found. Set COMFYUI_DIR env var to the folder containing main.py.'
  exit 1
}
Write-Host "ComfyUI dir: $cfDir"

# ---- discover python exe (portable embedded > venv > system) ----
$cfPy = $null
foreach ($cand in @(
  (Join-Path (Split-Path $cfDir -Parent) 'python_embeded\python.exe'),
  (Join-Path $cfDir 'python_embeded\python.exe'),
  (Join-Path $cfDir '..\.venv\Scripts\python.exe'),
  (Join-Path $cfDir '.venv\Scripts\python.exe'),
  (Join-Path $cfDir 'venv\Scripts\python.exe')
)) {
  if (Test-Path $cand) { $cfPy = (Resolve-Path $cand).Path; break }
}
if (-not $cfPy) { $cfPy = (Get-Command python -ErrorAction SilentlyContinue).Source }
if (-not $cfPy) { Write-Host 'Python not found.'; exit 1 }
Write-Host "Python: $cfPy"

# ---- task-local model paths config (never rely on stale global yaml) ----
$modelCfg = Join-Path $root 'extra_model_paths.yaml'
$modelArg = if (Test-Path $modelCfg) { "--extra-model-paths-config `"$modelCfg`"" } else { '' }

# Step 2: start server attached to this console (proxy cleaned in step 1 above).
$cmd = "/c cd /d `"$cfDir`" && `"$cfPy`" main.py --disable-auto-launch --port 8188 " +
       "--input-directory $inDir --output-directory $outDir $modelArg > `"$cfLog`" 2>&1"
$serverProc = Start-Process -FilePath 'cmd.exe' -ArgumentList $cmd -NoNewWindow -PassThru
Write-Host "ComfyUI pid=$($serverProc.Id)"

# Step 3: wait for server, then run the pipeline (completed segments auto-skipped).
$ready = $false
for ($i = 1; $i -le 120; $i++) {
  if ($serverProc.HasExited) { break }
  try {
    Invoke-WebRequest -Uri "$base/system_stats" -UseBasicParsing -TimeoutSec 3 | Out-Null
    $ready = $true
    Write-Host "SERVER READY after ~$($i * 2)s"
    break
  } catch { Start-Sleep -Seconds 2 }
}
if (-not $ready) {
  Write-Host 'SERVER FAILED. Check cf-server.log'
  exit 1
}

# Arguments given after -File (e.g. --config <file>, --silent) arrive in $args and go straight to the Runner.
& python run_all.py --base-url $base @args
$rc = $LASTEXITCODE
Write-Host "runner exit=$rc"

if (-not $serverProc.HasExited) {
  cmd /c "taskkill /T /F /PID $($serverProc.Id)" 2>$null | Out-Null
}
exit $rc
