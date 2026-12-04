# One-click launcher: ensure ComfyUI server is online, then run the H3 pipeline.
# - Clears broken proxy env vars (HTTP_PROXY -> 127.0.0.1:7890 is dead)
# - Starts ComfyUI as a hidden windowless process if offline (log: cf-server.log)
# - Runs the pipeline runner; already-completed segments are skipped automatically
$ErrorActionPreference = 'Continue'
foreach ($v in 'HTTP_PROXY','HTTPS_PROXY','http_proxy','https_proxy','ALL_PROXY','all_proxy') {
  Remove-Item "Env:$v" -ErrorAction SilentlyContinue
}

$root  = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root
$base  = 'http://127.0.0.1:8188'
$cfDir = 'E:\comfycache\ComfyUI\ComfyUI'
$cfPy  = Join-Path $cfDir '.venv\Scripts\python.exe'
$cfLog = Join-Path $root 'cf-server.log'
$inDir = 'E:/Comfy-Desktop/ComfyUI-Shared/input'
$outDir = 'E:/Comfy-Desktop/ComfyUI-Shared/output'

function Test-Server {
  try {
    Invoke-WebRequest -Uri "$base/system_stats" -UseBasicParsing -TimeoutSec 3 | Out-Null
    return $true
  } catch { return $false }
}

if (-not (Test-Server)) {
  Write-Host '[1/2] ComfyUI offline -> starting hidden server (log: cf-server.log) ...'
  $cmd = "/c cd /d `"$cfDir`" && `"$cfPy`" main.py --disable-auto-launch --port 8188 " +
         "--input-directory $inDir --output-directory $outDir > `"$cfLog`" 2>&1"
  Start-Process -FilePath 'cmd.exe' -ArgumentList $cmd -WindowStyle Hidden
  $ready = $false
  for ($i = 0; $i -lt 120; $i++) {
    if (Test-Server) { $ready = $true; break }
    Start-Sleep -Seconds 2
  }
  if (-not $ready) {
    Write-Host 'SERVER FAILED to start within 240s. Check cf-server.log'
    exit 1
  }
  Write-Host '[1/2] Server READY.'
} else {
  Write-Host '[1/2] Server already online, reuse it.'
}

Write-Host '[2/2] Submitting pipeline (completed segments auto-skipped). Ctrl+C here stops the runner only.'
& python run_all.py --silent --base-url $base
$rc = $LASTEXITCODE
Write-Host "runner exit=$rc"
exit $rc
