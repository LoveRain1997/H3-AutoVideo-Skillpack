# cf-server-bootstrap three-step, pure SERVER mode (no UI):
#   main.py --disable-auto-launch --port 8188
# Step 1 clean proxy -> Step 2 start server attached to this window ->
# Step 3 poll /system_stats, then run the pipeline. Close window / Ctrl+C = all stop.
$ErrorActionPreference = 'Continue'
foreach ($v in 'HTTP_PROXY','HTTPS_PROXY','http_proxy','https_proxy','ALL_PROXY','all_proxy') {
  Remove-Item "Env:$v" -ErrorAction SilentlyContinue
}
$env:PYTHONUNBUFFERED = '1'
$env:PYTHONIOENCODING = 'utf-8'   # avoid GBK UnicodeEncodeError on emoji in cf-server.log
$env:PYTHONUTF8 = '1'
$env:H3AV_BOOTSTRAP_DONE = '1'

$root   = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root
$base   = 'http://127.0.0.1:8188'
$cfDir  = 'E:\comfycache\ComfyUI\ComfyUI'
$cfPy   = Join-Path $cfDir '.venv\Scripts\python.exe'
$cfLog  = Join-Path $root 'cf-server.log'
$inDir  = 'E:/Comfy-Desktop/ComfyUI-Shared/input'
$outDir = 'E:/Comfy-Desktop/ComfyUI-Shared/output'

# Step 2: start ComfyUI server (pure server, attached to this console)
$modelCfg = Join-Path $root 'extra_model_paths.yaml'
$cmd = "/c cd /d `"$cfDir`" && `"$cfPy`" main.py --disable-auto-launch --port 8188 " +
       "--input-directory $inDir --output-directory $outDir " +
       "--extra-model-paths-config `"$modelCfg`" > `"$cfLog`" 2>&1"
$serverProc = Start-Process -FilePath 'cmd.exe' -ArgumentList $cmd -NoNewWindow -PassThru
Write-Host "ComfyUI pid=$($serverProc.Id)"

# Step 3: wait for server, then run the pipeline (completed segments auto-skipped)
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

& python run_all.py --silent --base-url $base
$rc = $LASTEXITCODE
Write-Host "runner exit=$rc"

# stop the server we started (window close / Ctrl+C does the same)
if (-not $serverProc.HasExited) {
  cmd /c "taskkill /T /F /PID $($serverProc.Id)" 2>$null | Out-Null
}
exit $rc
