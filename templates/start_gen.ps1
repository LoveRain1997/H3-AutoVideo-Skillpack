# One-click launcher: engine server + runner bound to THIS console window.
# Engine: ComfyUI (default) or Tela.
#   source order: --engine (CLI) > project.json engine > one interactive choice (Enter = default).
#   ComfyUI -> pure SERVER mode: main.py --disable-auto-launch --port 8188 (no UI)
#   Tela    -> tela serve on the address the Runner would use (or no server when tela_transport = cli)
# The chosen engine is handed to the Runner with --engine: the launcher is the single source of truth.
# The launcher always starts its OWN server (never reuses one found online): server lifetime is bound to this window.
# ComfyUI dir / python exe / model paths / tela binary are DISCOVERED, never hardcoded.
# Close window / Ctrl+C = stop both server and runner.
# Extra arguments are passed through to run_all.py, e.g.
#   powershell -File start_gen.ps1 --config project_s01_preview.json
#   powershell -File start_gen.ps1 --engine tela        (skip the engine question)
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
    $policy = Get-Content -Raw -Encoding UTF8 $policyPath | ConvertFrom-Json
    if (-not $inDir -and $policy.comfy_input_dir)  { $inDir  = $policy.comfy_input_dir }
    if (-not $outDir -and $policy.comfy_output_dir) { $outDir = $policy.comfy_output_dir }
  } catch { Write-Host "警告：无法解析 execution-policy.json：$_" }
}
if (-not $inDir)  { $inDir  = Join-Path $root 'input' }
if (-not $outDir) { $outDir = Join-Path $root 'output' }
Write-Host "输入目录：$inDir"

# ---- engine: ComfyUI (default) or Tela ----
# Source order: --engine (CLI) > project.json engine > interactive choice (default ComfyUI).
# --silent / --no-interactive never asks: project.json engine, else ComfyUI.
$cfgFile = 'project.json'
$engine = ''
$silent = $false
for ($i = 0; $i -lt $args.Count; $i++) {
  if ($args[$i] -eq '--config' -and $i + 1 -lt $args.Count) { $cfgFile = $args[$i + 1] }
  if ($args[$i] -like '--config=*') { $cfgFile = $args[$i].Substring(9) }
  if ($args[$i] -eq '--engine' -and $i + 1 -lt $args.Count) { $engine = $args[$i + 1] }
  if ($args[$i] -like '--engine=*') { $engine = $args[$i].Substring(9) }
  if ($args[$i] -eq '--silent' -or $args[$i] -eq '--no-interactive') { $silent = $true }
}
$proj = $null
$cfgPath = Join-Path $root $cfgFile
if (Test-Path $cfgPath) { try { $proj = Get-Content -Raw -Encoding UTF8 $cfgPath | ConvertFrom-Json } catch { } }
$projEngine = ''
if ($proj -and $proj.engine) { $projEngine = ([string]$proj.engine).Trim().ToLower() }

# One answer, asked once: a console is asked with Read-Host; redirected stdin is polled
# with a short timeout so automation can never hang here (no input -> default).
function Read-EngineChoice {
  $line = ''
  if ([Console]::IsInputRedirected) {
    try {
      $reader = New-Object System.IO.StreamReader([Console]::OpenStandardInput())
      $task = $reader.ReadLineAsync()
      if ($task.Wait(1500)) { $line = [string]$task.Result }
    } catch { $line = '' }
  } else {
    $line = [string](Read-Host)
  }
  return $line.Trim()
}

if ($engine) {
  $engine = ([string]$engine).Trim().ToLower()
  $engineSource = 'cli'
} else {
  $default = if ($projEngine) { $projEngine } else { 'comfyui' }
  $engine = $default
  $engineSource = if ($projEngine) { 'project' } else { 'default' }
  if (-not $silent) {
    $nDefault = if ($default -eq 'tela') { '2' } else { '1' }
    $defaultName = if ($default -eq 'tela') { 'Tela' } else { 'ComfyUI' }
    Write-Host '引擎：[1] ComfyUI   [2] Tela'
    if ($projEngine) {
      Write-Host "默认：$nDefault（$defaultName）——由 $cfgFile 声明"
    } else {
      Write-Host "默认：$nDefault（$defaultName）"
    }
    Write-Host '回车 = 默认，或输入 1 / 2：'
    $choice = ([string](Read-EngineChoice)).ToLower()
    if ($choice -eq '1' -or $choice -eq 'c' -or $choice -eq 'cf' -or $choice -eq 'comfyui') { $engine = 'comfyui' }
    elseif ($choice -eq '2' -or $choice -eq 't' -or $choice -eq 'tela') { $engine = 'tela' }
    elseif ($choice -eq '') { $engine = $default }
    else { Write-Host "未知选项 '$choice'，改用默认：$default。"; $engine = $default }
    $engineSource = 'prompt'
  }
}
if ($engine -ne 'comfyui' -and $engine -ne 'tela') {
  Write-Host "未知引擎 '$engine'。可用引擎：comfyui、tela。"
  exit 1
}
if ($projEngine -and $projEngine -ne $engine) {
  Write-Host "警告：$cfgFile 声明 engine=$projEngine，本次运行使用 $engine。"
}
$sourceLabel = switch ($engineSource) {
  'cli'     { '命令行参数' }
  'project' { '工程声明' }
  'default' { '缺省' }
  'prompt'  { '交互选择' }
  default   { $engineSource }
}
Write-Host "引擎：$engine（来源：$sourceLabel）"

if ($engine -eq 'tela') {
  # ---- Tela engine: no ComfyUI needed. tela_bin: policy > TELA_BIN > PATH ----
  $transport = 'server'
  $autostart = $true
  $telaBin   = $env:TELA_BIN
  if ($policy) {
    if ($policy.tela_transport) { $transport = $policy.tela_transport }
    if ($policy.tela_bin)        { $telaBin   = $policy.tela_bin }
    if ($policy.tela_autostart -eq $false) { $autostart = $false }   # user runs / reaches tela serve elsewhere
  }
  if (-not $telaBin) { $telaBin = (Get-Command tela -ErrorAction SilentlyContinue).Source }
  if (-not $telaBin) {
    Write-Host '未找到 tela 可执行文件：请设置环境变量 TELA_BIN，或在 execution-policy.json 里写 tela_bin（详见 TELA_SETUP_GUIDE.md）。'
    exit 1
  }
  $serverProc = $null
  if ($transport -ne 'cli') {
    # Same address order the Runner applies on its own:
    # TELA_BASE_URL > project.json.server > execution-policy.json > default
    $base    = 'http://127.0.0.1:8765'
    if ($policy -and $policy.base_url) { $base = $policy.base_url }
    if ($proj -and $proj.server)       { $base = $proj.server }
    if ($env:TELA_BASE_URL)            { $base = $env:TELA_BASE_URL }
    $telaLog = Join-Path $root 'tela-server.log'
    $serveArgs = ''
    if ($policy -and $policy.tela_serve_args) { $serveArgs = $policy.tela_serve_args }
    if ($policy -and $policy.tela_models)     { $serveArgs = "$serveArgs --models `"$($policy.tela_models)`"" }
    # Auto checkpoint from project.json (recorded by build.py from the task's
    # Tela template). Never let tela serve fall back to its community preset.
    # Explicit user tela_serve_args --checkpoint always wins.
    if ($serveArgs -notmatch '--checkpoint' -and $proj -and $proj.tela_checkpoint) {
      $serveArgs = "$serveArgs --checkpoint `"$($proj.tela_checkpoint)`""
      Write-Host "Tela checkpoint（来自工程模板）：$($proj.tela_checkpoint)"
    }
    if ($autostart) {
      # pure server mode: no terminal HUD, log to the task directory.
      # cmd /s with the whole command wrapped in one extra quote pair: without it cmd strips the first
      # and last quote of a command that starts with a quote, and the log redirection target breaks.
      $cmd = "/s /c `"`"$telaBin`" serve --listen $($base -replace '^https?://', '') $serveArgs > `"$telaLog`" 2>&1`""
      $serverProc = Start-Process -FilePath 'cmd.exe' -ArgumentList $cmd -NoNewWindow -PassThru
      Write-Host "tela serve 进程 pid=$($serverProc.Id)"
    }
    $ready = $false
    for ($i = 1; $i -le 60; $i++) {
      if ($serverProc -and $serverProc.HasExited) { break }
      try {
        Invoke-WebRequest -Uri "$base/health" -UseBasicParsing -TimeoutSec 3 | Out-Null
        $ready = $true
        Write-Host "服务就绪（约 $($i * 2) 秒）"
        break
      } catch { Start-Sleep -Seconds 2 }
    }
    if (-not $ready) {
      Write-Host '服务启动失败。请查看 tela-server.log（端口是否被另一个 tela serve 占用？关掉它，或设 tela_autostart=false 只连接不拉起）'
      if ($serverProc -and -not $serverProc.HasExited) { cmd /c "taskkill /T /F /PID $($serverProc.Id)" 2>$null | Out-Null }
      exit 1
    }
    & python run_all.py --base-url $base @args --engine $engine
  } else {
    Write-Host 'tela 通道：cli（不起服务进程）'
    & python run_all.py @args --engine $engine
  }
  $rc = $LASTEXITCODE
  Write-Host "Runner 退出码=$rc"
  if ($serverProc -and -not $serverProc.HasExited) {
    cmd /c "taskkill /T /F /PID $($serverProc.Id)" 2>$null | Out-Null
  }
  exit $rc
}

# ---- discover ComfyUI dir containing main.py (cf-server-bootstrap.md §3) ----
# Standard order (shipped to other users; NEVER user/machine-specific paths):
#   explicit env > ComfyUI Desktop config basePath > Desktop install dirs >
#   generic drive-root conventions > bounded recursive scan > ask user.
function Find-ComfyDir {
  $envDir = $env:COMFYUI_DIR
  if ($envDir -and (Test-Path (Join-Path $envDir 'main.py'))) { return $envDir }
  # ComfyUI Desktop: install root recorded in %APPDATA%\ComfyUI\config.json (basePath)
  $deskCfg = Join-Path $env:APPDATA 'ComfyUI\config.json'
  if (Test-Path $deskCfg) {
    try {
      $bp = (Get-Content -Raw -Encoding UTF8 $deskCfg | ConvertFrom-Json).basePath
      foreach ($p in @($bp, (Join-Path $bp 'ComfyUI'))) {
        if ($p -and (Test-Path (Join-Path $p 'main.py'))) { return $p }
      }
    } catch { }
  }
  # Desktop build dirs (current + legacy location)
  $cands = @()
  foreach ($base in @((Join-Path $env:LOCALAPPDATA 'Comfy-Desktop\ComfyUI-Installs'),
                      (Join-Path $env:USERPROFILE 'ComfyUI-Installs'))) {
    if (Test-Path $base) {
      $cands += @(Get-ChildItem -LiteralPath $base -Directory -ErrorAction SilentlyContinue |
                  ForEach-Object { Join-Path $_.FullName 'ComfyUI' })
    }
  }
  # generic conventions on every drive (no usernames, no machine-specific names)
  foreach ($drv in @('C','D','E','F','G')) {
    $cands += @("${drv}:\ComfyUI", "${drv}:\ComfyUI_windows_portable", "${drv}:\ComfyUI_windows_portable_nvidia")
  }
  $cands += @(Join-Path $env:USERPROFILE 'ComfyUI')
  foreach ($d in $cands) {
    if ($d -and (Test-Path (Join-Path $d 'main.py'))) { return $d }
  }
  # fallback: bounded recursive scan (PS 5.1 has no -Depth param)
  foreach ($scanRoot in @((Join-Path $env:LOCALAPPDATA 'Comfy-Desktop'), $env:USERPROFILE)) {
    if (-not $scanRoot -or -not (Test-Path $scanRoot)) { continue }
    $hit = Get-ChildItem -LiteralPath $scanRoot -Filter main.py -Recurse -File -ErrorAction SilentlyContinue |
           Where-Object { $_.FullName -match 'ComfyUI' } | Select-Object -First 1
    if ($hit) { return $hit.DirectoryName }
  }
  return $null
}

$cfDir = Find-ComfyDir
if (-not $cfDir) {
  Write-Host '未找到 ComfyUI：请把环境变量 COMFYUI_DIR 设成含 main.py 的目录。'
  exit 1
}
Write-Host "ComfyUI 目录：$cfDir"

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
if (-not $cfPy) { Write-Host '未找到 Python。'; exit 1 }
Write-Host "Python：$cfPy"

# ---- task-local model paths config (never rely on stale global yaml) ----
$modelCfg = Join-Path $root 'extra_model_paths.yaml'
$modelArg = if (Test-Path $modelCfg) { "--extra-model-paths-config `"$modelCfg`"" } else { '' }

# Pre-start hard gate: validate the task YAML with the SAME Python that will
# launch ComfyUI (it owns PyYAML). Missing validator / missing PyYAML / bad
# syntax / bad paths all abort before any server process is created.
# Tela branch never reaches here - it does not use ComfyUI model paths.
$gate = Join-Path $root 'tools\validate_extra_model_paths.py'
if (-not (Test-Path $gate)) { Write-Host "模型路径门禁缺失：$gate（构建时由 build.py 复制）"; exit 1 }
if (-not (Test-Path $modelCfg)) { Write-Host "缺失模型路径配置：$modelCfg"; exit 1 }
& $cfPy $gate $modelCfg
if ($LASTEXITCODE -ne 0) { Write-Host '模型路径预检失败，未启动 ComfyUI。'; exit 1 }
Write-Host '模型路径预检通过。'

# Step 2: start server attached to this console (proxy cleaned in step 1 above).
$cmd = "/c cd /d `"$cfDir`" && `"$cfPy`" main.py --disable-auto-launch --port 8188 " +
       "--input-directory $inDir --output-directory $outDir $modelArg > `"$cfLog`" 2>&1"
$serverProc = Start-Process -FilePath 'cmd.exe' -ArgumentList $cmd -NoNewWindow -PassThru
Write-Host "ComfyUI 进程 pid=$($serverProc.Id)"

# Step 3: wait for server, then run the pipeline (completed segments auto-skipped).
$ready = $false
for ($i = 1; $i -le 120; $i++) {
  if ($serverProc.HasExited) { break }
  try {
    Invoke-WebRequest -Uri "$base/system_stats" -UseBasicParsing -TimeoutSec 3 | Out-Null
    $ready = $true
    Write-Host "服务就绪（约 $($i * 2) 秒）"
    break
  } catch { Start-Sleep -Seconds 2 }
}
if (-not $ready) {
  Write-Host '服务启动失败。请查看 cf-server.log'
  exit 1
}

# Arguments given after -File (e.g. --config <file>, --silent) arrive in $args and go straight to the Runner.
& python run_all.py --base-url $base @args --engine $engine
$rc = $LASTEXITCODE
Write-Host "Runner 退出码=$rc"

if (-not $serverProc.HasExited) {
  cmd /c "taskkill /T /F /PID $($serverProc.Id)" 2>$null | Out-Null
}
exit $rc
