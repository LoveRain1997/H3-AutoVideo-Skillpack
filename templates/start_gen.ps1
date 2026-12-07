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
# stdin reader 必须全程共享：新建 StreamReader 会把缓冲里未读的行 slurp 后丢弃，
# 后续问答将全部拿到 EOF（菜单只能收到第一个答案）。
$script:StdinReader = $null
function Read-Answer {
  $line = ''
  if ([Console]::IsInputRedirected) {
    try {
      if (-not $script:StdinReader) {
        $script:StdinReader = New-Object System.IO.StreamReader([Console]::OpenStandardInput())
      }
      $task = $script:StdinReader.ReadLineAsync()
      if ($task.Wait(1500)) { $line = [string]$task.Result }
    } catch { $line = '' }
  } else {
    $line = [string](Read-Host)
  }
  return $line.Trim()
}

function Test-Flag($list, $name) {
  for ($i = 0; $i -lt $list.Count; $i++) { if ($list[$i] -eq $name) { return $true } }
  return $false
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
    $choice = ([string](Read-Answer)).ToLower()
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

# ---- 运行参数菜单：交互选择 = 启动参数最高优先级；全部回车 = 跟随工程配置/包默认 ----
# AI 引导阶段只负责把默认值写进 project.json / execution-policy.json；
# 这里把用户选择转成 Runner 的 CLI 旗标（优先级：启动参数 > project.json runtime > 包默认）。
# 已在命令行显式给出的参数不再询问。--silent / --no-interactive 跳过全部询问。
$menuArgs = @()
if (-not $silent) {
  # 工程文件（存在多个 project*.json 时才问）
  if (-not (Test-Flag $args '--config')) {
    $cfgs = @(Get-ChildItem -Path $root -Filter 'project*.json' -File -ErrorAction SilentlyContinue |
              Sort-Object Name | Select-Object -ExpandProperty Name)
    if ($cfgs.Count -gt 1) {
      Write-Host '工程文件：'
      for ($i = 0; $i -lt $cfgs.Count; $i++) { Write-Host ("  [{0}] {1}" -f ($i + 1), $cfgs[$i]) }
      $defIdx = [array]::IndexOf($cfgs, $cfgFile); if ($defIdx -lt 0) { $defIdx = 0 }
      Write-Host ("默认：{0}（{1}）" -f ($defIdx + 1), $cfgs[$defIdx])
      Write-Host '回车 = 默认，或输入编号：'
      $c = Read-Answer
      if ($c -match '^\d+$' -and [int]$c -ge 1 -and [int]$c -le $cfgs.Count) {
        $menuArgs += @('--config', $cfgs[[int]$c - 1])
        $cfgFile = $cfgs[[int]$c - 1]
      }
    }
  }
  # 段范围
  if (-not (Test-Flag $args '--from-seg') -and -not (Test-Flag $args '--only')) {
    Write-Host '段范围：[1] 全部   [2] 从指定段跑到末尾   [3] 只跑指定段'
    Write-Host '默认：1（全部）。回车 = 默认，或输入 1 / 2 / 3：'
    $c = Read-Answer
    if ($c -eq '2') {
      Write-Host '从哪段开始（段 ID，如 S03）：'
      $seg = Read-Answer
      if ($seg -ne '') { $menuArgs += @('--from-seg', $seg) }
    } elseif ($c -eq '3') {
      Write-Host '要跑的段（逗号分隔，如 S01,S03）：'
      $seg = Read-Answer
      if ($seg -ne '') { $menuArgs += @('--only', $seg) }
    }
  }
  # 段间休息
  if (-not (Test-Flag $args '--rest-every') -and -not (Test-Flag $args '--no-rest')) {
    Write-Host '段间休息：[1] 跟随配置（默认）   [2] 不歇   [3] 自定义'
    Write-Host '回车 = 默认，或输入 1 / 2 / 3：'
    $c = Read-Answer
    if ($c -eq '2') {
      $menuArgs += '--no-rest'
    } elseif ($c -eq '3') {
      Write-Host '每几段歇一次（数字）：'
      $e = Read-Answer
      Write-Host '每次歇几分钟（数字）：'
      $m = Read-Answer
      if ($e -ne '' -and $m -ne '') { $menuArgs += @('--rest-every', $e, '--rest-minutes', $m) }
    }
  }
  # 完成后
  if (-not (Test-Flag $args '--shutdown') -and -not (Test-Flag $args '--no-shutdown')) {
    Write-Host '完成后：[1] 不关机（默认）   [2] 跑完关机'
    Write-Host '回车 = 默认，或输入 1 / 2：'
    if ((Read-Answer) -eq '2') { $menuArgs += '--shutdown' }
  }
  # 画幅 / 清晰度（改动会改变段指纹并触发重跑）
  if (-not (Test-Flag $args '--aspect-ratio') -and -not (Test-Flag $args '--megapixels')) {
    Write-Host '画幅：[1] 跟随工程配置（默认）   [2] 9:16 / 0.8MP（竖屏推荐）   [3] 16:9 / 1.0MP（横屏）   [4] 自定义'
    Write-Host '回车 = 默认，或输入 1-4：'
    $c = Read-Answer
    if ($c -eq '2') {
      $menuArgs += @('--aspect-ratio', '9:16', '--megapixels', '0.8')
    } elseif ($c -eq '3') {
      $menuArgs += @('--aspect-ratio', '16:9', '--megapixels', '1.0')
    } elseif ($c -eq '4') {
      Write-Host '画幅比例（如 9:16）：'
      $r = Read-Answer
      Write-Host '清晰度 MP（如 0.8）：'
      $mp = Read-Answer
      if ($r -ne '') { $menuArgs += @('--aspect-ratio', $r) }
      if ($mp -ne '') { $menuArgs += @('--megapixels', $mp) }
    }
  }
}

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
    & python run_all.py --base-url $base @menuArgs @args --engine $engine
  } else {
    Write-Host 'tela 通道：cli（不起服务进程）'
    & python run_all.py @menuArgs @args --engine $engine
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
& python run_all.py --base-url $base @menuArgs @args --engine $engine
$rc = $LASTEXITCODE
Write-Host "Runner 退出码=$rc"

if (-not $serverProc.HasExited) {
  cmd /c "taskkill /T /F /PID $($serverProc.Id)" 2>$null | Out-Null
}
exit $rc
