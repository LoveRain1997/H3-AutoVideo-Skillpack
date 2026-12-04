# One-click stop: interrupt current job, clear the queue, stop server + runner.
$ErrorActionPreference = 'Continue'
foreach ($v in 'HTTP_PROXY','HTTPS_PROXY','http_proxy','https_proxy','ALL_PROXY','all_proxy') {
  Remove-Item "Env:$v" -ErrorAction SilentlyContinue
}
$base = 'http://127.0.0.1:8188'

# 1) interrupt + clear queue (stop contract: POST /interrupt then POST /queue {"clear":true})
try {
  Invoke-RestMethod -Method Post -Uri "$base/interrupt" -TimeoutSec 5 | Out-Null
  Write-Host '[1/3] interrupt sent.'
} catch { Write-Host '[1/3] server not reachable (already stopped?).' }
try {
  Invoke-RestMethod -Method Post -Uri "$base/queue" -Body '{"clear":true}' `
    -ContentType 'application/json' -TimeoutSec 5 | Out-Null
  Write-Host '[2/3] queue cleared.'
} catch { Write-Host '[2/3] queue clear skipped.' }

# 2) stop only OUR python processes (ComfyUI main.py / runner run_all.py), never all python.exe
$killed = 0
Get-CimInstance Win32_Process -Filter "Name like 'python%'" | ForEach-Object {
  $cl = $_.CommandLine
  if ($cl -and ($cl -match 'main\.py' -or $cl -match 'run_all\.py')) {
    Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue
    $killed++
  }
}
Write-Host "[3/3] stopped $killed python process(es) (server/runner only)."
