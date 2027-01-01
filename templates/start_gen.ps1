# One-click launcher: engine server + runner bound to THIS console window.
# Engine: project-locked ComfyUI or Tela (project.json.engine is the only authority).
#   --engine is compatibility only and must match project.json.engine; no prompt, no default, no fallback.
#   ComfyUI -> pure SERVER mode: main.py --disable-auto-launch --port 8188 --disable-fast-disk (no UI)
#   Tela    -> tela serve on the resolved address (or no resident server when tela_transport = cli)
# The launcher hands the locked engine to the Runner; it never re-selects or switches it, and never edits
# project.json / execution-policy.json on port fallback (port/base-url changes apply to this run only).
#
# Four distinct modes (mutually exclusive intent; launcher flags are never forwarded to the Runner):
#   1. Start service ONLY (no generation task submitted):
#        powershell -File start_gen.ps1 --serve-only      (aliases: --service-only, --no-generate)
#      Starts ComfyUI (or tela serve when transport=server), writes server.pid, prints stop command and exits 0.
#      For Tela tela_transport=cli (no resident server), prints status and exits 0 without submitting generation.
#   2. Submit generation (default / continue unfinished work):
#        powershell -File start_gen.ps1                   (aliases: --submit, --resume)
#      Default behavior = continue/resume: completed valid segments are skipped, unfinished/failed ones run.
#      To force regeneration of selected/all segments, pass --regenerate (adds Runner --force-rerun; pair with
#      --segments S01,S03 to scope it). Starts its own server unless an existing healthy Tela serve is reused;
#      server lifetime in this mode is bound to this window / process.
#   3. Stop managed processes:
#        powershell -File start_gen.ps1 --stop
#      Stops PIDs recorded in run.pid / server.pid (process trees), removes stale pid files, exits without
#      reading engine menus, starting any service or submitting any generation.
#   4. Preview configuration only (no service started, no generation):
#        powershell -File start_gen.ps1 --preview        (alias: --dry-run)
# ComfyUI dir / python exe / model paths / tela binary are DISCOVERED, never hardcoded.
# Close window / Ctrl+C in default submit mode = stop bound server and runner.
# Extra arguments are passed through to the Runner, e.g.:
#   powershell -File start_gen.ps1 --config project_s01_preview.json
#   start.bat --silent        (silent mode is for an agent running it; never the default for a double-click)
$ErrorActionPreference = 'Continue'
foreach ($v in 'HTTP_PROXY','HTTPS_PROXY','http_proxy','https_proxy','ALL_PROXY','all_proxy') {
  Remove-Item "Env:$v" -ErrorAction SilentlyContinue
}
$env:PYTHONIOENCODING = 'utf-8'   # avoid GBK UnicodeEncodeError on emoji in cf-server.log
$env:PYTHONUTF8 = '1'
$env:PYTHONUNBUFFERED = '1'
# All generation entrypoints use the shared runtime preparation; no bypass marker.
# 被管道/文件接走时（agent、测试、日志）固定 UTF-8：否则本机 936 代码页会写 GBK 字节，
# 调用方按 UTF-8 解码就是乱码。交互窗口不改，保持控制台自己的编码。
if ([Console]::IsOutputRedirected) {
  try { [Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false) } catch { }
}

$repo = Split-Path -Parent $PSScriptRoot
$env:H3_SKILLPACK_ROOT = $repo
$projectRootArg = $null
for ($i = 0; $i -lt $args.Count; $i++) {
  $argItem = [string]$args[$i]
  if ($argItem -eq '--project-root' -and ($i + 1) -lt $args.Count) {
    $projectRootArg = [string]$args[$i + 1]
  } elseif ($argItem -like '--project-root=*') {
    $projectRootArg = $argItem.Substring('--project-root='.Length)
  }
}
$root = if ($env:H3AV_PROJECT_ROOT) {
  (Resolve-Path -LiteralPath $env:H3AV_PROJECT_ROOT).Path
} elseif ($projectRootArg) {
  (Resolve-Path -LiteralPath $projectRootArg).Path
} else {
  (Get-Location).Path
}
Set-Location $root

# ---- early --stop: never touches engine config, menus, service startup or generation ----
if ($args -contains '--stop') {
  $stoppedAny = $false
  foreach ($pidName in @('run.pid', 'server.pid')) {
    $pidFile = Join-Path $root $pidName
    if (Test-Path -LiteralPath $pidFile) {
      $rawPid = ''
      try { $rawPid = ([string](Get-Content -Raw -LiteralPath $pidFile -ErrorAction Stop)).Trim() } catch { }
      $targetPid = 0
      if ([int]::TryParse($rawPid, [ref]$targetPid) -and $targetPid -gt 0 -and $targetPid -ne $PID) {
        $p = Get-Process -Id $targetPid -ErrorAction SilentlyContinue
        if ($p) {
          Write-Host "停止 $pidName 记录的进程树 PID=$targetPid ($($p.ProcessName))…"
          cmd /c "taskkill /PID $targetPid /T /F" 2>$null | Out-Null
          $stoppedAny = $true
        } else {
          Write-Host "$pidName 中的 PID=$targetPid 已不在运行，清理残留 pid 文件。"
        }
      }
      Remove-Item -LiteralPath $pidFile -Force -ErrorAction SilentlyContinue
    }
  }
  if (-not $stoppedAny) { Write-Host '没有找到正在运行的受管启动器/服务进程。' }
  Write-Host '已处理停止请求；未启动任何服务，也未提交任何生成任务。'
  exit 0
}

$h3ControlPython = $env:H3AV_PYTHON
if (-not $h3ControlPython) { $h3ControlPython = (Get-Command python -ErrorAction SilentlyContinue).Source }
if (-not $h3ControlPython) { Write-Host '未找到控制层 Python。请设置 H3AV_PYTHON。'; exit 3 }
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

# ---- engine: project-locked, never re-selected here ----
# project.json.engine is the only runtime authority. A CLI --engine is a compatibility
# argument and must match it; there is no prompt, no default, and no runtime fallback.
$cfgFile = 'project.json'
$cliEngine = ''
$silent = $false
$detach = $false
$verbose = $false
for ($i = 0; $i -lt $args.Count; $i++) {
  if ($args[$i] -eq '--config' -and $i + 1 -lt $args.Count) { $cfgFile = $args[$i + 1] }
  if ($args[$i] -like '--config=*') { $cfgFile = $args[$i].Substring(9) }
  if ($args[$i] -eq '--engine' -and $i + 1 -lt $args.Count) { $cliEngine = $args[$i + 1] }
  if ($args[$i] -like '--engine=*') { $cliEngine = $args[$i].Substring(9) }
  if ($args[$i] -eq '--silent' -or $args[$i] -eq '--no-interactive') { $silent = $true }
  if ($args[$i] -eq '--detach') { $detach = $true }
  if ($args[$i] -eq '--verbose' -or $args[$i] -eq '-v') { $verbose = $true }
}
$serveOnly = ($args -contains '--serve-only') -or ($args -contains '--service-only') -or ($args -contains '--no-generate')
if ($serveOnly) { $silent = $true }
# Agent 代跑跨轮次长任务：--detach 让启动器自己拉起系统级 detached 进程并立即返回。
# 进程不挂在本轮工具会话上，工具轮次结束/超时都不会回收；日志写入任务根 run.log。
# 用户双击入口不带 --detach，仍保持“服务与 Runner 绑定当前窗口”。
if ($detach) {
  $log = Join-Path $root 'run.log'
  $child = @()
  for ($i = 0; $i -lt $args.Count; $i++) {
    if ($args[$i] -eq '--detach') { continue }
    $a = [string]$args[$i]
    if ($a -match '[\s"]') { $a = '"' + ($a -replace '"', '\"') + '"' }
    $child += $a
  }
  if (-not ($child -contains '--silent') -and -not ($child -contains '--no-interactive')) { $child += '--silent' }
  $cmd = 'powershell -NoProfile -ExecutionPolicy Bypass -File "' + $PSCommandPath + '" ' + ($child -join ' ') + ' > "' + $log + '" 2>&1'
  $proc = Start-Process -FilePath 'cmd.exe' -ArgumentList '/c', $cmd -WindowStyle Hidden -PassThru
  try { Set-Content -LiteralPath (Join-Path $root 'run.pid') -Value ([string]$proc.Id) -Encoding ASCII } catch { }
  Write-Host ("已后台启动 pid={0}；日志：{1}" -f $proc.Id, $log)
  exit 0
}
$proj = $null
$menuArgs = @()
# One answer, asked once: a console is asked with Read-Host; redirected stdin is polled
# with a short timeout so automation can never hang here (no input -> default).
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
  for ($i = 0; $i -lt $list.Count; $i++) { if ($list[$i] -eq $name -or $list[$i] -like "$name=*") { return $true } }
  return $false
}

# ---- project file: choose before engine validation ----
# The old order validated project.json first and only then offered the file menu:
# a stale default could exit before the user ever saw a valid project.tela.json.
# Also exclude project.manifest.json (it is a manifest, not a runnable project)
# and any config whose engine is empty/auto, so every listed choice is runnable.
if (-not (Test-Flag $args '--config')) {
  $allCfgs = @(Get-ChildItem -Path $root -Filter 'project*.json' -File -ErrorAction SilentlyContinue |
               Sort-Object Name)
  $runnable = @()
  foreach ($f in $allCfgs) {
    if ($f.Name -eq 'project.manifest.json') { continue }
    try {
      $o = Get-Content -Raw -Encoding UTF8 -LiteralPath $f.FullName | ConvertFrom-Json
      $e = ([string]$o.engine).Trim().ToLower()
      if ($e -eq 'comfyui' -or $e -eq 'tela') { $runnable += $f.Name }
    } catch { }
  }
  if ($runnable.Count -eq 0) {
    Write-Host "引擎前置确认缺失：$root 下没有可运行的工程配置（需要 project*.json 且 engine=comfyui|tela）。"
    Write-Host 'project.manifest.json 是包清单，不是工程配置；请先完成引擎锁定 / 能力确认（见 SKILL.md 与 project.json engine_lock）并生成 project.json。'
    exit 2
  }
  if ($runnable.Count -gt 1) {
    $defIdx = [array]::IndexOf($runnable, 'project.json')
    if ($defIdx -lt 0) { $defIdx = 0 }
    if ($runnable -contains 'project.tela.json' -and $runnable -contains 'project.json') {
      $primary = Get-Content -Raw -Encoding UTF8 'project.json' | ConvertFrom-Json
      if ($primary.engine -eq 'tela') { $defIdx = [array]::IndexOf($runnable, 'project.tela.json') }
    }
    $cfgFile = $runnable[$defIdx]
    if (-not $silent -and -not (Test-Flag $args '--preview') -and -not (Test-Flag $args '--dry-run')) {
      Write-Host '工程文件：'
      for ($i = 0; $i -lt $runnable.Count; $i++) { Write-Host ("  [{0}] {1}" -f ($i + 1), $runnable[$i]) }
      Write-Host ("默认：{0}（{1}）" -f ($defIdx + 1), $cfgFile)
      Write-Host '回车 = 默认，或输入编号：'
      $c = Read-Answer
      if ($c -match '^\d+$' -and [int]$c -ge 1 -and [int]$c -le $runnable.Count) {
        $cfgFile = $runnable[[int]$c - 1]
      }
    }
  } else {
    $cfgFile = $runnable[0]
  }
  $menuArgs += @('--config', $cfgFile)
}
$cfgPath = Join-Path $root $cfgFile
$rawCfg = ''
if (Test-Path $cfgPath) {
  try {
    $rawCfg = Get-Content -Raw -Encoding UTF8 $cfgPath
    $proj = $rawCfg | ConvertFrom-Json
  } catch { }
}
if (-not $proj) {
  Write-Host "引擎前置确认缺失：读不到 $cfgFile。先完成引擎锁定 / 能力确认（见 SKILL.md 与 project.json engine_lock）并生成工程配置，启动器不猜引擎。"
  exit 2
}
$projEngine = ([string]$proj.engine).Trim().ToLower()
if (-not $projEngine -or $projEngine -eq 'auto') {
  Write-Host "引擎前置确认缺失：$cfgFile 的 engine 为空或 auto。请先依据能力事实确认具体引擎并写入 engine_lock（见 SKILL.md 与 project.json engine_lock）；构建/运行阶段不接受 auto。"
  exit 2
}
if ($projEngine -ne 'comfyui' -and $projEngine -ne 'tela') {
  Write-Host "未知引擎 '$projEngine'。可用引擎：comfyui、tela。"
  exit 2
}
if ($proj.engine_lock -and $proj.engine_lock.locked -ne $true) {
  Write-Host "引擎尚未锁定（status=$($proj.engine_lock.status)）。先确认一次并写 engine_lock，再启动。"
  exit 2
}
if ($cliEngine) {
  $cliEngine = ([string]$cliEngine).Trim().ToLower()
  if ($cliEngine -ne $projEngine) {
    Write-Host "引擎不一致：命令行 --engine $cliEngine，但 $cfgFile 已锁定 engine=$projEngine。"
    Write-Host '项目生命周期内不得切换引擎；要换引擎请新建项目并重做能力确认与导演设计。'
    exit 2
  }
}
$engine = $projEngine
$engineSource = 'project-lock'
$lock = $proj.engine_lock
$lockBy = ([string]$lock.selected_by).Trim().ToLower()
$lockLabel = switch ($lockBy) {
  'explicit' { '用户显式指定' }
  'user' { '用户显式指定' }
  'user_explicit' { '用户显式指定' }
  'cli:--yes' { '用户命令确认' }
  'explicit_user_lock' { '用户显式指定' }
  'config_explicit' { '配置显式指定' }
  'capability_route_accepted' { '能力路由确认' }
  'capability_route_confirmed' { '能力路由确认' }
  default { if ($lockBy) { $lockBy } else { '工程锁' } }
}
# This is a state, not a second menu: show a human sentence, put raw fields behind --verbose.
Write-Host "引擎：$engine（已锁定｜$lockLabel）"
if ($verbose -and $lock) {
  $selectedAtRaw = if ($rawCfg -match '"selected_at"\s*:\s*"([^"]*)"') { $Matches[1] } else { [string]$lock.selected_at }
  Write-Host "  锁来源：selected_by=$($lock.selected_by) selected_at=$selectedAtRaw"
}
$routeSource = ([string]$proj.engine_route.source).Trim().ToLower()
if ($lockBy -eq 'explicit' -and $routeSource -and $routeSource -notin @('explicit', 'user', 'user_explicit')) {
  Write-Host "  ! engine_lock.selected_by=explicit，但 engine_route.source=$routeSource；锁来源语义不一致，请检查 project create 写锁路径。"
}

# Show the selected view before any service lookup, even for --silent.
$preview = (Test-Flag $args '--preview') -or (Test-Flag $args '--dry-run')
$describeTool = Join-Path $repo 'tools\describe_generation.py'
Write-Host "工程配置：$cfgFile ｜ 分支：$engine"
if (Test-Path $describeTool) {
  $previewOptions = @($args | Where-Object { $_ -notin @('--preview','--dry-run','--verbose','-v','--serve-only','--service-only','--no-generate','--submit','--resume','--regenerate','--stop') })
  & $h3ControlPython $describeTool $root --config $cfgFile --preview '--' @previewOptions
  if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
} else {
  Write-Host "工程输出：$($proj.output | ConvertTo-Json -Compress)"
  Write-Host "段数：$($proj.scenes.Count) ｜ 工作流：$($proj.video_workflow)"
  Write-Host '本次可调：段范围、画幅、清晰度、段间休息、完成后关机'
}
if ($preview) {
  Write-Host '仅预览工程配置，未启动服务。'
  exit 0
}
# Port state: free / busy / excluded (Windows Hyper-V reserved range, bind -> WSA 10013).
function Get-TelaPortState([int]$port) {
  $busy = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
  if ($busy) {
    $owner = ''
    try { $owner = (Get-Process -Id $busy.OwningProcess -ErrorAction Stop).ProcessName } catch { }
    return @{ state = 'busy'; pid = $busy.OwningProcess; owner = $owner }
  }
  try {
    foreach ($ln in (& netsh interface ipv4 show excludedportrange protocol=tcp 2>$null)) {
      if ($ln -match '^\s*(\d+)\s+(\d+)\s*\*?\s*$') {
        $a = [int]$Matches[1]; $b = [int]$Matches[2]
        if ($port -ge $a -and $port -le $b) { return @{ state = 'excluded'; range = "$a-$b" } }
      }
    }
  } catch { }
  return @{ state = 'free' }
}

function Test-TelaServeReady([string]$baseUrl) {
  try {
    $r = Invoke-WebRequest -Uri "$baseUrl/health" -UseBasicParsing -TimeoutSec 3
    return ($r.StatusCode -ge 200 -and $r.StatusCode -lt 400)
  } catch { return $false }
}

# ---- 运行参数菜单：交互选择 = 启动参数最高优先级；全部回车 = 跟随工程配置/包默认 ----
# AI 引导阶段只负责把默认值写进 project.json / execution-policy.json；
# 这里把用户选择转成 Runner 的 CLI 旗标（优先级：启动参数 > project.json runtime > 包默认）。
# 已在命令行显式给出的参数不再询问。--silent / --no-interactive 跳过全部询问。
if (-not $silent) {
  # 工程文件已在引擎校验前选定；这里只问运行参数。
  # 段范围
  if (-not (Test-Flag $args '--from-seg') -and -not (Test-Flag $args '--segments')) {
    Write-Host '[0] 只查看工程方案并退出（不启动引擎）'
    if ($proj.runtime.segments) {
      Write-Host '段范围：[1] 跟随工程配置   [2] 从指定段跑到末尾   [3] 只跑指定段'
    } else {
      Write-Host '段范围：[1] 全部   [2] 从指定段跑到末尾   [3] 只跑指定段'
    }
    Write-Host '回车采用默认，或输入 0 / 1 / 2 / 3：'
    $c = Read-Answer
    if ($c -eq '0') { exit 0 }
    if ($c -eq '2') {
      Write-Host '从哪段开始（段 ID，如 S03）：'
      $seg = Read-Answer
      if ($seg -ne '') { $menuArgs += @('--from-seg', $seg) }
    } elseif ($c -eq '3') {
      Write-Host '要跑的段（逗号分隔，如 S01,S03）：'
      $seg = Read-Answer
      if ($seg -ne '') { $menuArgs += @('--segments', $seg) }
    }
  }
  # 段间休息：包默认关闭。回车/1 都不休息，只有显式选 2 才跟随工程配置。
  if (-not (Test-Flag $args '--rest-every') -and -not (Test-Flag $args '--no-rest')) {
    if ($proj.runtime.rest) {
      Write-Host '段间休息：[1] 不歇   [2] 跟随工程配置（默认）   [3] 自定义'
    } else {
      Write-Host '段间休息：[1] 不歇（默认）   [2] 跟随工程配置   [3] 自定义'
    }
    Write-Host '回车采用默认，或输入 1 / 2 / 3：'
    $c = Read-Answer
    if ($c -eq '2' -or ($c -eq '' -and $proj.runtime.rest)) {
      # 不追加旗标，交给 project.json 的 runtime.rest
    } elseif ($c -eq '3') {
      Write-Host '每几段歇一次（数字）：'
      $e = Read-Answer
      Write-Host '每次歇几分钟（数字）：'
      $m = Read-Answer
      if ($e -ne '' -and $m -ne '') { $menuArgs += @('--rest-every', $e, '--rest-minutes', $m) }
    } else {
      $menuArgs += '--no-rest'
    }
  }
  # 完成后
  if (-not (Test-Flag $args '--shutdown') -and -not (Test-Flag $args '--no-shutdown')) {
    Write-Host '完成后：[1] 不关机（默认）   [2] 跑完关机'
    Write-Host '回车 = 默认，或输入 1 / 2：'
    if ((Read-Answer) -eq '2') { $menuArgs += '--shutdown' }
    elseif ($proj.runtime.shutdown.enabled) { $menuArgs += '--no-shutdown' }
  }
  # 官方超分（默认不执行；只在合并完成后调用 Tela --upscaler）
  if ($engine -eq 'tela' -and -not (Test-Flag $args '--upscale')) {
    Write-Host '官方超分：[1] 不超分   [2] RelayVSR x2   [3] SeedVR2 7B x2   [4] SeedVR2 x2'
    Write-Host '回车跟随工程策略，未配置时不超分（默认）。输入 1-4 可覆盖本次选择。'
    $c = Read-Answer
    if ($c -eq '1') { $menuArgs += @('--upscale', 'off') }
    elseif ($c -eq '2') { $menuArgs += @('--upscale', 'relayvsr') }
    elseif ($c -eq '3') { $menuArgs += @('--upscale', 'seedvr2-7b') }
    elseif ($c -eq '4') { $menuArgs += @('--upscale', 'seedvr2') }
  }
  # 画幅（只改比例，清晰度单独选；改动会改变段指纹并触发重跑）
  if (-not (Test-Flag $args '--aspect-ratio')) {
    Write-Host '画幅：[1] 跟随工程配置（默认）   [2] 9:16（竖屏）   [3] 16:9（横屏）   [4] 自定义'
    Write-Host '回车跟随工程策略，或输入 1-4：'
    $c = Read-Answer
    if ($c -eq '2') {
      $menuArgs += @('--aspect-ratio', '9:16')
    } elseif ($c -eq '3') {
      $menuArgs += @('--aspect-ratio', '16:9')
    } elseif ($c -eq '4') {
      Write-Host '画幅比例（如 9:16）：'
      $r = Read-Answer
      if ($r -ne '') { $menuArgs += @('--aspect-ratio', $r) }
    }
  }
  # 清晰度（MP）。默认智能清晰度：由 Python 按引擎策略 + 硬件档位 + 每个实际生成任务时长自动计算；
  # 启动器只传用户选择，不自行计算 MP。固定值与测试模式均不会自动降档。
  if (-not (Test-Flag $args '--megapixels') -and -not (Test-Flag $args '--test-mode') -and -not (Test-Flag $args '--segment-mp')) {
    $projectMP = $proj.output.megapixels
    if (-not $projectMP) { $projectMP = $proj.defaults.megapixels }
    $followLabel = if ($projectMP) { "跟随工程配置（当前 $projectMP）" } else { '跟随工程配置' }
    Write-Host '清晰度：[1] 智能清晰度（默认，按各段时长自动）  [2] 跟随工程配置'
    Write-Host '[3] 0.8  [4] 1.0  [5] 1.2  [6] 1.5  [7] 2.0  [8] 测试模式 0.4MP  [9] 自定义'
    Write-Host "回车 = 智能清晰度；选 2 = $followLabel；单段覆盖请用 --segment-mp S03=1.5"
    $c = Read-Answer
    $mpMap = @{ '3' = '0.8'; '4' = '1.0'; '5' = '1.2'; '6' = '1.5'; '7' = '2.0' }
    if ($c -eq '2') {
      # 跟随工程配置：不加旗标
    } elseif ($c -eq '8') {
      $menuArgs += @('--test-mode')
    } elseif ($mpMap.ContainsKey($c)) {
      $menuArgs += @('--megapixels', $mpMap[$c])
    } elseif ($c -eq '9') {
      Write-Host '固定清晰度 MP（如 1.0；auto=智能清晰度）：'
      $mp = Read-Answer
      if ($mp -ne '') { $menuArgs += @('--megapixels', $mp) }
    }
    # 回车 / 1：智能清晰度（不加 --megapixels，由 Runner 的 Python 解析器计算）
  }
}

$runOptions = @($menuArgs) + @($args | Where-Object { $_ -notin @('--verbose','-v','--serve-only','--service-only','--no-generate','--submit','--resume','--regenerate','--stop') })
# 一键启动每次都自动恢复：给 Runner 注入 --retry-failed（不依赖用户记住恢复参数）。
# 已完成且有效的段仍按断点续跑跳过；失败 / 中断的段在本次启动后自动重试。
# 因此默认 / --submit / --resume 均为“继续生成（断点续跑）”；--regenerate 追加 --force-rerun 强制重跑所选段。
$runnerOptions = @($runOptions)
if ($runnerOptions -notcontains '--retry-failed') { $runnerOptions += '--retry-failed' }
if ((Test-Flag $args '--regenerate') -and $runnerOptions -notcontains '--force-rerun') { $runnerOptions += '--force-rerun' }
if ((Test-Path $describeTool) -and -not $serveOnly) {
  Write-Host '本次执行方案（含菜单与命令行覆盖）'
  & $h3ControlPython $describeTool $root --config $cfgFile --summary '--' @runOptions
  if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}
if (-not $serveOnly -and ((Test-Path 'project.manifest.json') -or (Test-Path 'task/reading-receipt.json') -or
    (Test-Path 'task/capability-requests.json'))) {
  $skillEntry = Join-Path $repo 'scripts\h3av.py'
  & $h3ControlPython $skillEntry run --project $root --prepare-only '--' @runOptions
  if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}

# A Tela project must have a usable binary; absence is a hard failure, never a silent
# switch to ComfyUI. Weights and templates are checked by the Runner.
if ($engine -eq 'tela') {
  $telaBinHint = $env:TELA_BIN
  if (-not $telaBinHint -and $policy -and $policy.tela_bin) { $telaBinHint = [string]$policy.tela_bin }
  if (-not $telaBinHint) { $telaBinHint = (Get-Command tela -ErrorAction SilentlyContinue).Source }
  if (-not $telaBinHint) {
    Write-Host '找不到 Tela 可执行文件；本项目已锁定 Tela，不会自动回退 ComfyUI。'
    Write-Host '设置 TELA_BIN 或在 execution-policy.json 写 tela_bin 后重试（详见 TELA_SETUP_GUIDE.md）。'
    exit 1
  }
}

if ($engine -eq 'tela') {
  # ---- Tela engine: no ComfyUI needed. tela_bin: policy > TELA_BIN > PATH ----
  $transport = 'cli'
  $autostart = $true
  $telaBin   = $env:TELA_BIN
  $vramBudget = [string]$env:TELA_VRAM_BUDGET
  $textQuant  = [string]$env:TELA_TEXT_QUANT
  $textEncoder = [string]$env:TELA_TEXT_ENCODER
  if ($policy) {
    if ($policy.tela_transport) { $transport = $policy.tela_transport }
    if ($policy.tela_bin)        { $telaBin   = $policy.tela_bin }
    if ($policy.tela_vram_budget) { $vramBudget = [string]$policy.tela_vram_budget }
    if ($policy.tela_text_quant)  { $textQuant  = [string]$policy.tela_text_quant }
    if ($policy.tela_text_encoder) { $textEncoder = [string]$policy.tela_text_encoder }
    if ($policy.tela_autostart -eq $false) { $autostart = $false }   # user runs / reaches tela serve elsewhere
  }
  if ($serveOnly -and $transport -eq 'cli') {
    Write-Host 'tela_transport=cli：每次生成由 Runner 直接调用 tela render，无需常驻服务，本次未提交任何生成任务。'
    Write-Host '如需常驻 HTTP 服务，可将 execution-policy.json 的 tela_transport 设为 server 后再执行 --serve-only。'
    exit 0
  }
  if (-not $telaBin) { $telaBin = (Get-Command tela -ErrorAction SilentlyContinue).Source }
  if (-not $telaBin) {
    Write-Host '未找到 tela 可执行文件：请设置环境变量 TELA_BIN，或在 execution-policy.json 里写 tela_bin（详见 TELA_SETUP_GUIDE.md）。'
    exit 1
  }

  # The selected config supplies both the service settings and Runner inputs.
  $telaProj = $proj

  # ---- 模型目录与探针 ----
  $telaModels = ''
  if ($policy -and $policy.tela_models) { $telaModels = [string]$policy.tela_models }
  if (-not $telaModels -and $env:TELA_MODELS) { $telaModels = [string]$env:TELA_MODELS }
  # 默认文本编码器：skill 口径是 heretic INT8-ConvRot；没有显式指定时只在文件确实存在才用，
  # 否则交回 Tela 的 text=auto（它会自己选目录里能读的编码器，可能与 skill 默认不同，必须提示）。
  $defaultTextEncoder = 'qwen3vl_32b_minimax_h3_ultra_uncensored_heretic_int8_convrot.safetensors'
  if (-not $textEncoder) {
    $cand = ''
    if ($telaModels) { $cand = Join-Path (Join-Path $telaModels 'text_encoders') $defaultTextEncoder }
    if ($cand -and (Test-Path -LiteralPath $cand)) {
      $textEncoder = $defaultTextEncoder
    } else {
      Write-Host "note: 未找到默认文本编码器 $defaultTextEncoder，本次交给 Tela 的 text=auto 选择（可能与 skill 默认不同）。"
    }
  }
  $probe = Join-Path $repo 'tools\tela_env.py'

  # ---- 有效 checkpoint / quant：显式值必须与工程记录一致 ----
  $serveArgs = ''
  if ($policy -and $policy.tela_serve_args) { $serveArgs = [string]$policy.tela_serve_args }
  $effCkpt = ''
  $effQuant = ''
  $ckptSource = ''
  if ($serveArgs -match '--checkpoint\s+"?([^"\s]+)"?') { $effCkpt = $Matches[1]; $ckptSource = 'tela_serve_args' }
  if ($serveArgs -match '--quant\s+"?([^"\s]+)"?') { $effQuant = $Matches[1] }
  if ($telaProj -and $telaProj.tela_checkpoint) {
    $projCkpt = [string]$telaProj.tela_checkpoint
    if ($effCkpt -and $effCkpt -ne $projCkpt) {
      Write-Host "冲突：tela_serve_args 指定 --checkpoint $effCkpt，但工程记录的是 $projCkpt。"
      Write-Host '两者必须一致——server 加载 A、Runner 请求 B 是最难查的故障。改其中一个后重试。'
      exit 1
    }
    if (-not $effCkpt) { $effCkpt = $projCkpt; $ckptSource = 'project' }
    if (-not $effQuant -and $telaProj.tela_quant) { $effQuant = [string]$telaProj.tela_quant }
  }

  # 工程没记录就按磁盘实际权重解析；解析不出就停，绝不回退发行包 preset。
  # cli 通道同样先解析：缺权重时也要在起片前给用户清单，而不是等 tela render 才炸。
  # tela_autostart=false 表示连外部已起的服务：serve 不是我们拉起的，权重由它自己负责，
  # 因此不强制本地解析（但仍会校验下面能拿到的 quant/checkpoint 一致性）。
  if (-not $effCkpt -and $autostart) {
    if (-not (Test-Path $probe)) {
      Write-Host "找不到模型探针 $probe，无法确定 Tela 主干权重。"
      Write-Host '请重新构建工程（build.py 会写 tela_checkpoint），或改用完整 Skillpack。'
      exit 1
    }
    Write-Host 'Tela checkpoint：工程未记录，先按本机权重只读解析…'
    # 只读解析：缺权重时先列 plan，绝不因为解析失败就自动拉几十 GB。
    $probeArgs = @($probe, 'resolve-ref2va', '--json')
    if ($telaModels) { $probeArgs += @('--models', $telaModels) }
    $raw = & $h3ControlPython @probeArgs 2>&1 | Out-String
    $resolved = $null
    try {
      $s = $raw.IndexOf('{'); $e = $raw.LastIndexOf('}')
      if ($s -ge 0 -and $e -gt $s) { $resolved = $raw.Substring($s, $e - $s + 1) | ConvertFrom-Json }
    } catch { }

    if (-not $resolved -or -not $resolved.ok) {
      $toolsDir = Split-Path $probe -Parent
      $setupTela = Join-Path $toolsDir 'setup_tela.py'
      if (-not (Test-Path -LiteralPath $setupTela)) {
        Write-Host '官方底模不可用，且找不到 tools/setup_tela.py；停止启动。'
        exit 1
      }
      $planPath = Join-Path ([System.IO.Path]::GetTempPath()) ("h3av-tela-plan-{0}.json" -f $PID)
      $planArgs = @($setupTela, 'plan', '--tier', 'auto', '--preset', 'video', '--out', $planPath)
      if ($telaModels) { $planArgs += @('--models', $telaModels) }
      Write-Host '官方底模未就绪，先列出缺失清单（本步骤不下载）：'
      & $h3ControlPython @planArgs
      if ($LASTEXITCODE -ne 0) {
        Write-Host '列出缺失清单失败，停止启动。'
        exit 1
      }
      $missingCount = 0
      $planTotal = 0.0
      try {
        $planDoc = Get-Content -Raw -Encoding UTF8 $planPath | ConvertFrom-Json
        $missingCount = @($planDoc.missing).Count
        $planTotal = [double]$planDoc.total_gb
      } catch { }
      if ($missingCount -eq 0) {
        Write-Host '清单没有缺失项，但权重解析仍失败；按上面的拒绝原因处理，启动器不下载。'
        if ($resolved -and $resolved.rejected_checkpoints) {
          foreach ($r in $resolved.rejected_checkpoints) { Write-Host "  - 拒绝 $($r.name)：$($r.reason)" }
        }
        exit 1
      }
      Write-Host ("缺失 {0} 项，约 {1:N2} GB。" -f $missingCount, $planTotal)
      if ($silent) {
        Write-Host '静默模式不下载。确认后手动执行：'
        Write-Host ("  python `"{0}`" apply --plan `"{1}`" --confirmed" -f $setupTela, $planPath)
        exit 1
      }
      Write-Host '是否现在下载以上官方权重？输入 y 确认；直接回车 = 不下载：'
      $ans = Read-Answer
      if ($ans -notmatch '^(?i:y|yes|是)$') {
        Write-Host '已取消下载。权重装好后重试启动。'
        exit 1
      }
      & $h3ControlPython $setupTela apply --plan $planPath --confirmed
      if ($LASTEXITCODE -ne 0) {
        Write-Host '官方权重下载未完成，停止启动；重新运行会从断点继续。'
        exit 1
      }
      $raw = & $h3ControlPython @probeArgs 2>&1 | Out-String
      $resolved = $null
      try {
        $s = $raw.IndexOf('{'); $e = $raw.LastIndexOf('}')
        if ($s -ge 0 -and $e -gt $s) { $resolved = $raw.Substring($s, $e - $s + 1) | ConvertFrom-Json }
      } catch { }
      if (-not $resolved -or -not $resolved.ok) {
        Write-Host '下载完成但权重仍无法解析：'
        Write-Host ($raw.Trim())
        exit 1
      }
    }
    $effCkpt = [string]$resolved.checkpoint
    if (-not $effQuant) { $effQuant = [string]$resolved.quant }
    $ckptSource = 'resolved'
  }

  $serverProc = $null
  if ($transport -ne 'cli') {
    if (-not $effCkpt) {
      if ($autostart) {
        Write-Host '缺少 --checkpoint：拒绝启动 tela serve（不允许回退到发行包 preset）。'
        exit 1
      }
      Write-Host '未指定 checkpoint：连接外部 Tela 服务，本地不校验权重。'
    }

    # ---- 启动前预检：模型/GPU/目录/量化，失败就停（不带着坏配置起服）----
    if (Test-Path $probe) {
      $chkArgs = @($probe, 'check', '--json')
      if ($effCkpt)     { $chkArgs += @('--checkpoint', $effCkpt) }
      if ($effQuant)    { $chkArgs += @('--quant', $effQuant) }
      if ($telaModels)  { $chkArgs += @('--models', $telaModels) }
      # 只有真 Tela 视图能交给 templates_of()；ComfyUI 工程不传 --project。
      if ($projEngine -eq 'tela' -and (Test-Path $cfgPath)) {
        $chkArgs += @('--project', $cfgPath)
      }
      Write-Host 'Tela 启动预检…'
      # 探针 --json 输出固定 ASCII（ensure_ascii），这里再把控制台解码钉在 UTF-8，双保险：
      # 中文 Windows 的 cp936 控制台曾把 UTF-8 字节解成乱码，连 JSON 的闭合引号一起吞掉。
      $prevPyIo = $env:PYTHONIOENCODING
      $prevEnc = [Console]::OutputEncoding
      $env:PYTHONIOENCODING = 'utf-8'
      try { [Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false) } catch { }
      try {
        $chkOut = & $h3ControlPython @chkArgs 2>&1 | Out-String
      } finally {
        $env:PYTHONIOENCODING = $prevPyIo
        try { [Console]::OutputEncoding = $prevEnc } catch { }
      }
      $chk = $null
      try {
        $s2 = $chkOut.IndexOf('{'); $e2 = $chkOut.LastIndexOf('}')
        if ($s2 -ge 0 -and $e2 -gt $s2) { $chk = $chkOut.Substring($s2, $e2 - $s2 + 1) | ConvertFrom-Json }
      } catch { }
      # 兜底：输出被控制台编码损坏导致 JSON 不可解析时，只在语义明确（ok=true 且 READY、
      # issues/missing 都为空）才放行，避免把真失败当成通过。
      if (-not $chk -and $chkOut -match '"ok"\s*:\s*true' -and $chkOut -match '"state"\s*:\s*"READY"' `
          -and $chkOut -notmatch '"issues"\s*:\s*\[\s*[^\]\s]' -and $chkOut -notmatch '"missing"\s*:\s*\[\s*[^\]\s]') {
        Write-Host '预检通过（探针输出的中文被控制台编码损坏，已按 ok=true / state=READY 判定）。'
        $chk = [pscustomobject]@{ ok = $true; state = 'READY' }
      }
      if (-not $chk) {
        Write-Host "预检无法运行，已停止：`n$($chkOut.Trim())"
        Write-Host '提示：若上面是中文乱码，说明控制台编码与探针输出不一致；可设 PYTHONUTF8=1 后重试。'
        exit 1
      }
      if (-not $chk.ok) {
        Write-Host '预检未通过：'
        foreach ($it in @($chk.issues)) { Write-Host "  - $it" }
        if ($chk.probe_error) { Write-Host "  - $($chk.probe_error)" }
        exit 1
      }
      Write-Host '预检通过。'
    }

    # ---- 地址：Tela 专用，不继承 ComfyUI base_url ----
    # 优先级（低→高）：默认 < 旧原生 tela 的 base_url/server < policy.tela_base_url
    #                   < project.tela_server < TELA_BASE_URL < CLI --base-url
    $telaBase = 'http://127.0.0.1:8791'
    $telaBaseSource = 'default'
    if ($projEngine -eq 'tela') {
      if ($policy -and $policy.base_url) { $telaBase = [string]$policy.base_url; $telaBaseSource = 'policy.base_url' }
      if ($proj -and $proj.server)       { $telaBase = [string]$proj.server;    $telaBaseSource = 'project.server' }
    }
    if ($policy -and $policy.tela_base_url)  { $telaBase = [string]$policy.tela_base_url;  $telaBaseSource = 'policy.tela_base_url' }
    if ($telaProj -and $telaProj.tela_server) { $telaBase = [string]$telaProj.tela_server; $telaBaseSource = 'project.tela_server' }
    if ($env:TELA_BASE_URL) { $telaBase = [string]$env:TELA_BASE_URL; $telaBaseSource = 'env' }
    $cliBase = ''
    for ($i = 0; $i -lt $args.Count; $i++) {
      if ($args[$i] -eq '--base-url' -and $i + 1 -lt $args.Count) { $cliBase = $args[$i + 1] }
      if ($args[$i] -like '--base-url=*') { $cliBase = $args[$i].Substring(11) }
    }
    if ($cliBase) { $telaBase = [string]$cliBase; $telaBaseSource = 'cli' }
    if ($projEngine -ne 'tela' -and $telaBase -match ':8188$') {
      Write-Host '警告：Tela 解析到 ComfyUI 的 8188。ComfyUI 在跑时会端口冲突，建议 tela_base_url 用 8791。'
    }

    # ---- 端口预检 + 自动修复：被占用或落在 Windows 保留段，就换一个空闲端口（仅本次生效，不写回配置）----
    $hp = $telaBase -replace '^https?://', ''
    $lastColon = $hp.LastIndexOf(':')
    $tport = if ($lastColon -ge 0) { $hp.Substring($lastColon + 1) } else { '80' }
    $portNum = 0
    $reuseServe = $false
    if ([int]::TryParse($tport, [ref]$portNum)) {
      $st = Get-TelaPortState $portNum
      if ($st.state -eq 'busy' -and (Test-TelaServeReady $telaBase)) {
        # 已有可用实例（例如用户自己开着、或上一轮窗口没关）：直接连它，不再起第二个。
        Write-Host "Tela 端口 $portNum 上已有 tela serve 在跑（PID $($st.pid) $($st.owner)），直接复用，不重复起服。"
        Write-Host '  复用的是那个进程已装载的权重；若它的 checkpoint 与本次不同，先关掉它再启动。'
        $reuseServe = $true
      } elseif ($st.state -ne 'free') {
        $why = if ($st.state -eq 'busy') {
          "已被占用（PID $($st.pid) $($st.owner)，但 /health 无响应）"
        } else {
          "落在 Windows 保留段 $($st.range)（bind 会 WSA 10013）"
        }
        Write-Host "Tela 端口 $portNum $why。"
        if (-not $autostart) {
          Write-Host 'tela_autostart=false：只连接外部服务，不自动改端口。请核对 tela_base_url 与外部服务一致。'
          exit 1
        }
        $chosen = 0
        $limit = [Math]::Min($portNum + 40, 65535)
        if ($limit -gt $portNum) {
          foreach ($cand in ($portNum + 1)..$limit) {
            if ((Get-TelaPortState $cand).state -eq 'free') { $chosen = $cand; break }
          }
        }
        if ($chosen -eq 0) {
          Write-Host '附近 40 个端口都不可用：手改 execution-policy.json 的 tela_base_url 后再启动。'
          exit 1
        }
        $newBase = $telaBase -replace ":$portNum$", ":$chosen"
        # 端口回退只对本次启动与 Runner --base-url 生效，不改写 execution-policy.json / project.json。
        $telaBase = $newBase
        $portNum = $chosen
        Write-Host "已自动改用 $newBase（仅本次生效，不修改任何配置文件；地址来源原为 $telaBaseSource）"
      }
    }

    # 日志按端口区分：换端口后再起实例时，旧实例仍握着 tela-server.log，
    # 同一个文件被独占锁住，重定向会直接失败（表现为英文 "cannot access the file"）。
    $telaLog = if ($portNum -eq 8791) { Join-Path $root 'tela-server.log' } else { Join-Path $root "tela-server-$portNum.log" }
    if ($effCkpt -and $serveArgs -notmatch '--checkpoint') { $serveArgs = "$serveArgs --checkpoint `"$effCkpt`"" }
    # tela serve 的 --quant 是 repeatable：每次只接一个 <part>=<type>。
    # 逗号串（"dit=…,vae-video-dec=…"）是请求体/探针的写法，直接喂给 serve 会报
    # "wanted <part>=<type>"，所以这里必须拆开成多个 --quant。
    if ($effQuant -and $serveArgs -notmatch '--quant') {
      foreach ($q in ($effQuant -split ',')) {
        $q = $q.Trim()
        if ($q) { $serveArgs = "$serveArgs --quant `"$q`"" }
      }
    }
    if ($telaModels -and $serveArgs -notmatch '--models') { $serveArgs = "$serveArgs --models `"$telaModels`"" }

    # ---- TELA_LONG_VIDEO_POLICY: single_pass or windowed, never a fixed 384/15s rule ----
    # Build-time writes per-scene window_plan. For server transport only single_pass is
    # supported; serve gets the real max frame count. For cli transport the Runner adds
    # per-Job window args, so the launcher does not touch serve args.
    $maxFrames = 0
    $hasWindowed = $false
    if ($telaProj -and $telaProj.scenes) {
      foreach ($sc in @($telaProj.scenes)) {
        if (-not $sc) { continue }
        if ([string]$sc.render_strategy -eq 'windowed_long_video') { $hasWindowed = $true }
        $f = 0
        if ($sc.window_plan -and $sc.window_plan.frames) { $f = [int]$sc.window_plan.frames }
        elseif ($sc.seconds) {
          $n = [int][math]::Round(([double]$sc.seconds) * 24)
          $f = [int]([math]::Floor(($n - 5 + 16) / 17) * 17 + 5)
          if ($f -lt 39) { $f = 39 }
        }
        if ($f -gt $maxFrames) { $maxFrames = $f }
      }
    }
    if ($maxFrames -gt 651) {
      Write-Host "Tela 单段 $maxFrames 帧，超过 single_pass 上限 651 帧；请导演确认 windowed_long_video 策略与传输通道，启动器不改动镜头切分。"
      exit 1
    }
    if ($transport -eq 'server') {
      if ($hasWindowed) {
        Write-Host 'Tela server 通道不支持 windowed_long_video：请求级 window_* 会被 serve 忽略。'
        Write-Host '请导演确认 windowed_long_video 策略与传输通道（例如将 tela_transport 设为 cli 并核对 window_plan），启动器不改动镜头切分。'
        exit 1
      }
      if ($maxFrames -gt 0) {
        $wfMatch = [regex]::Match($serveArgs, '--window-frames(?:=|\s+)"?([^\s"]+)"?')
        $wrMatch = [regex]::Match($serveArgs, '--window-rope(?:=|\s+)"?([^\s"]+)"?')
        $wfVal = if ($wfMatch.Success) { $wfMatch.Groups[1].Value.Trim().ToLower() } else { $null }
        if ($wfVal -eq '0' -or $wfVal -eq 'auto') {
          Write-Host 'Tela serve：--window-frames 0 / auto 表示自动分窗，不是关闭分窗——拒绝启动。'
          Write-Host "改成 --window-frames $maxFrames --window-rope global（写 execution-policy.json 的 tela_serve_args）。"
          exit 1
        }
        if ($wfVal) {
          $wfNum = 0
          if (-not [int]::TryParse($wfVal, [ref]$wfNum) -or $wfNum -lt $maxFrames) {
            Write-Host "Tela serve：--window-frames=$wfVal 小于本工程最长段 $maxFrames 帧，会把整段切成多窗口。"
            Write-Host "改成 --window-frames $maxFrames --window-rope global 后重试。"
            exit 1
          }
        } else {
          $serveArgs = "$serveArgs --window-frames $maxFrames"
        }
        if ($wrMatch.Success) {
          if ($wrMatch.Groups[1].Value.Trim().ToLower() -ne 'global') {
            Write-Host "Tela serve：--window-rope=$($wrMatch.Groups[1].Value) 不允许；同一连续时间轴必须用 global。"
            exit 1
          }
        } else {
          $serveArgs = "$serveArgs --window-rope global"
        }
        $serveArgs = ($serveArgs -replace '\s+', ' ').Trim()
        Write-Host "Tela serve：本次使用 --window-frames $maxFrames / --window-rope global（本工程最长段，仅本次生效，不改写 execution-policy.json）"
      }
      if (-not $autostart) {
        Write-Host '  外接服务（tela_autostart=false）：窗口参数只写策略；Runner 会按日志 windows=N 对照 expected_windows。'
      }
    }
    Write-Host "Tela checkpoint：$effCkpt（来源：$ckptSource）"
    if ($effQuant) { Write-Host "Tela quant     ：$effQuant" }
    # 显存预算：只决定“用哪套工作流/权重档”，永远不作为切窗、缩时长、降分辨率的理由。
    if ($vramBudget) {
      $env:TELA_VRAM_BUDGET = $vramBudget
      Write-Host "Tela 显存预算：$vramBudget（TELA_VRAM_BUDGET；只选工作流/权重档，不触发切窗）"
    }
    # 文本编码器量化（Tela 0.6.1 合法值：auto/int8/int4/w4a8/w4a16/nvfp4/nvfp4a8/bf16）：
    # 低显存档可用 int4/w4a8/nvfp4 系列把 Qwen3-VL 压下来，缺省 auto 由 Tela 按已装权重自动选
    if ($textQuant -and $serveArgs -notmatch 'text=') {
      $textQuant = $textQuant.Trim().ToLower()
      if ($textQuant -notin @('auto', 'int8', 'int4', 'w4a8', 'w4a16', 'nvfp4', 'nvfp4a8', 'bf16')) {
        Write-Host "警告：tela_text_quant 只接受 auto/int8/int4/w4a8/w4a16/nvfp4/nvfp4a8/bf16，收到 '$textQuant'，忽略。"
      } else {
        $serveArgs = "$serveArgs --quant `"text=$textQuant`""
        if ($effQuant) { $effQuant = "$effQuant,text=$textQuant" }
        Write-Host "Tela 文本量化：text=$textQuant"
      }
    }
    if ($textEncoder -and $serveArgs -notmatch '--text-encoder') {
      $serveArgs = "$serveArgs --text-encoder `"$textEncoder`""
      Write-Host "Tela 文本编码器：$textEncoder"
    }

    if (-not $reuseServe) {
      try {
        if (Test-Path $telaLog) { Remove-Item -LiteralPath $telaLog -Force -ErrorAction Stop }
      } catch {
        $alt = Join-Path $root ("tela-server-{0}-{1}.log" -f $portNum, (Get-Date -Format 'HHmmss'))
        Write-Host "旧日志被其它进程占用，本次日志写到 $([System.IO.Path]::GetFileName($alt))"
        $telaLog = $alt
      }
    }
    if ($autostart -and -not $reuseServe) {
      # pure server mode: no terminal HUD, log to the task directory.
      # cmd /s with the whole command wrapped in one extra quote pair: without it cmd strips the first
      # and last quote of a command that starts with a quote, and the log redirection target breaks.
      $cmd = "/s /c `"`"$telaBin`" serve --listen $($telaBase -replace '^https?://', '') $serveArgs > `"$telaLog`" 2>&1`""
      $serverProc = Start-Process -FilePath 'cmd.exe' -ArgumentList $cmd -NoNewWindow -PassThru
      Write-Host "tela serve 进程 pid=$($serverProc.Id)"
    }
    $ready = $false
    if ($reuseServe) { $ready = $true }
    for ($i = 1; (-not $ready) -and $i -le 90; $i++) {
      if ($serverProc -and $serverProc.HasExited) { break }
      try {
        Invoke-WebRequest -Uri "$telaBase/health" -UseBasicParsing -TimeoutSec 3 | Out-Null
        $ready = $true
        Write-Host "服务就绪（约 $($i * 2) 秒）"
        break
      } catch { Start-Sleep -Seconds 2 }
    }
    if (-not $ready) {
      # 根因优先：日志里那一行 tela: 比“端口是否被占用”有用得多。
      Write-Host 'Tela 服务启动失败。'
      Write-Host "  日志：$telaLog"
      $reason = ''
      if (Test-Path $telaLog) {
        $lines = @(Get-Content -LiteralPath $telaLog -ErrorAction SilentlyContinue)
        $first = $lines | Where-Object { $_ -match '^(tela:|error|failed)' -or $_ -match 'not found' } | Select-Object -First 1
        if ($first) { $reason = [string]$first; Write-Host "  原因：$reason" }
        Write-Host '  日志末尾：'
        $lines | Select-Object -Last 8 | ForEach-Object { Write-Host "    $_" }
      } else {
        Write-Host "  没有生成 $telaLog（服务可能根本没起来）。"
      }
      if ($reason -match 'checkpoint.*not found') {
        Write-Host "  请求的 checkpoint：$effCkpt"
        Write-Host "  模型目录：$telaModels"
        Write-Host '  该文件应位于模型目录的 diffusion_models/ 下，文件名必须完全一致。'
      } elseif ($reason -match 'in use|bind|10048') {
        Write-Host "  目标地址 $telaBase 绑定失败：换 execution-policy.json 的 tela_base_url，或 tela_autostart=false。"
      } elseif ($reason -match 'quant|format') {
        Write-Host "  核对 checkpoint 与 quant 是否成对：当前 $effCkpt / $effQuant"
      }
      if ($serverProc -and -not $serverProc.HasExited) { cmd /c "taskkill /T /F /PID $($serverProc.Id)" 2>$null | Out-Null }
      exit 1
    }
    if ($serveOnly) {
      $serverPidFile = Join-Path $root 'server.pid'
      if ($serverProc -and -not $serverProc.HasExited) {
        try { Set-Content -LiteralPath $serverPidFile -Value ([string]$serverProc.Id) -Encoding ASCII } catch { }
        Write-Host "仅启动服务（未提交任何生成任务）：tela serve 保持运行，pid=$($serverProc.Id)，地址：$telaBase"
        Write-Host "server.pid 已写入 $serverPidFile"
      } elseif ($reuseServe) {
        Write-Host "仅启动服务（未提交任何生成任务）：复用已在运行的 tela serve，地址：$telaBase（非本启动器拉起，未写 server.pid）"
      }
      Write-Host "停止受管服务命令：powershell -NoProfile -ExecutionPolicy Bypass -File `"$PSCommandPath`" --stop --project-root `"$root`""
      exit 0
    }
    & $h3ControlPython (Join-Path $repo 'runner\run_all.py') --_h3av-preflighted --project-root $root --base-url $telaBase @runnerOptions --engine $engine
  } else {
    if ($serveOnly) {
      Write-Host 'tela_transport=cli：每次生成由 Runner 直接调用 tela render，无需常驻服务，本次未提交任何生成任务。'
      exit 0
    }
    Write-Host 'tela 通道：cli（不起服务进程）'
    if ((Test-Path $probe) -and $effCkpt) {
      $chkArgs = @($probe, 'check', '--json', '--checkpoint', $effCkpt)
      if ($effQuant)   { $chkArgs += @('--quant', $effQuant) }
      if ($telaModels) { $chkArgs += @('--models', $telaModels) }
      Write-Host 'Tela 启动预检（cli 通道）…'
      $chkOut = & $h3ControlPython @chkArgs 2>&1 | Out-String
      if ($LASTEXITCODE -ne 0) {
        Write-Host "预检未通过：`n$($chkOut.Trim())"
        exit 1
      }
    }
    & $h3ControlPython (Join-Path $repo 'runner\run_all.py') --_h3av-preflighted --project-root $root @runnerOptions --engine $engine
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
$gate = Join-Path $repo 'tools\validate_extra_model_paths.py'
if (-not (Test-Path $gate)) {
  Write-Host "模型路径门禁缺失：$gate"
  Write-Host '  Skillpack 安装不完整，请恢复 tools/validate_extra_model_paths.py。'
  exit 1
}
if (-not (Test-Path $modelCfg)) {
  Write-Host "缺失模型路径配置：$modelCfg"
  Write-Host '  将 Skillpack 的 templates/extra_model_paths.yaml 复制到工程根，按本机模型目录改 base_path；构建不会自动生成这份本机配置。'
  exit 1
}
& $cfPy $gate $modelCfg
if ($LASTEXITCODE -ne 0) { Write-Host '模型路径预检失败，未启动 ComfyUI。'; exit 1 }
Write-Host '模型路径预检通过。'

# Step 2: start server attached to this console (proxy cleaned in step 1 above).
$cmd = "/c cd /d `"$cfDir`" && `"$cfPy`" main.py --disable-auto-launch --port 8188 --disable-fast-disk " +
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

# Tela 预算与文本量化必须在 server / cli 两种通道下一致：Runner 会带着这些
# 环境变量调用 tela render。cli 分支不启动 tela serve，之前没同步这里。
if ($engine -eq 'tela') {
  if ($vramBudget) { $env:TELA_VRAM_BUDGET = $vramBudget }
  if ($textQuant)  { $env:TELA_TEXT_QUANT  = $textQuant }
  $shownBudget = if ($vramBudget) { $vramBudget } else { 'auto' }
  $shownText = if ($textQuant) { $textQuant } else { 'default' }
  Write-Host "Tela 生效配置：transport=$transport / budget=$shownBudget / text=$shownText"
}

if ($serveOnly) {
  $serverPidFile = Join-Path $root 'server.pid'
  if ($serverProc -and -not $serverProc.HasExited) {
    try { Set-Content -LiteralPath $serverPidFile -Value ([string]$serverProc.Id) -Encoding ASCII } catch { }
    Write-Host "仅启动服务（未提交任何生成任务）：ComfyUI 保持运行，pid=$($serverProc.Id)，地址：$base"
    Write-Host "server.pid 已写入 $serverPidFile"
  }
  Write-Host "停止受管服务命令：powershell -NoProfile -ExecutionPolicy Bypass -File `"$PSCommandPath`" --stop --project-root `"$root`""
  exit 0
}

# Arguments given after -File (e.g. --config <file>, --silent) arrive in $args and go straight to the Runner.
& $h3ControlPython (Join-Path $repo 'runner\run_all.py') --_h3av-preflighted --project-root $root --base-url $base @runnerOptions --engine $engine
$rc = $LASTEXITCODE
Write-Host "Runner 退出码=$rc"

if (-not $serverProc.HasExited) {
  cmd /c "taskkill /T /F /PID $($serverProc.Id)" 2>$null | Out-Null
}
exit $rc