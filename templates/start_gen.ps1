# One-click launcher: ComfyUI server + H3 runner bound to THIS console window.
# - Clears broken proxy env vars (HTTP_PROXY -> 127.0.0.1:7890 is dead)
# - Server runs attached to this window (log -> cf-server.log): closing the
#   window or pressing Ctrl+C stops BOTH the server and the runner.
# - Runner prints live progress; already-completed segments are auto-skipped.
$ErrorActionPreference = 'Continue'
foreach ($v in 'HTTP_PROXY','HTTPS_PROXY','http_proxy','https_proxy','ALL_PROXY','all_proxy') {
  Remove-Item "Env:$v" -ErrorAction SilentlyContinue
}
$env:PYTHONUNBUFFERED = '1'

$root  = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root
$base  = 'http://127.0.0.1:8188'
$cfDir = 'E:\comfycache\ComfyUI\ComfyUI'
$cfPy  = Join-Path $cfDir '.venv\Scripts\python.exe'
$cfLog = Join-Path $root 'cf-server.log'
$inDir  = 'E:/Comfy-Desktop/ComfyUI-Shared/input'
$outDir = 'E:/Comfy-Desktop/ComfyUI-Shared/output'

function Test-Server {
  try {
    Invoke-WebRequest -Uri "$base/system_stats" -UseBasicParsing -TimeoutSec 3 | Out-Null
    return $true
  } catch { return $false }
}

$serverProc = $null
try {
  if (Test-Server) {
    Write-Host '[1/2] Server already online, reuse it. (It is NOT bound to this window.)'
  } else {
    Write-Host '[1/2] ComfyUI offline -> starting server attached to this window...'
    $cmd = "/c cd /d `"$cfDir`" && `"$cfPy`" main.py --disable-auto-launch --port 8188 " +
           "--input-directory $inDir --output-directory $outDir > `"$cfLog`" 2>&1"
    # -NoNewWindow: shares this console -> closing window / Ctrl+C kills it too
    $serverProc = Start-Process -FilePath 'cmd.exe' -ArgumentList $cmd -NoNewWindow -PassThru
    Write-Host "      server pid=$($serverProc.Id), log: cf-server.log"
    $ready = $false
    for ($i = 0; $i -lt 120; $i++) {
      if ($serverProc.HasExited) { break }
      if (Test-Server) { $ready = $true; break }
      Write-Host ("      waiting for server... {0,3:s}" -f ([TimeSpan]::FromSeconds((120 - $i) * 2)))
      Start-Sleep -Seconds 2
    }
    if (-not $ready) {
      Write-Host 'SERVER FAILED to start within 240s. Check cf-server.log'
      exit 1
    }
    Write-Host '[1/2] Server READY.'
  }

  Write-Host '[2/2] Pipeline starts. Live progress below; Ctrl+C or close this window = stop everything.'
  & python run_all.py --silent --base-url $base
  $rc = $LASTEXITCODE
  Write-Host "runner exit=$rc"
}
finally {
  if ($serverProc -and -not $serverProc.HasExited) {
    Write-Host 'Stopping server bound to this window...'
    cmd /c "taskkill /T /F /PID $($serverProc.Id)" 2>$null | Out-Null
  }
}
