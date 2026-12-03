# 脚本写法规范（借鉴本仓已验证脚本）

生成/修改 Python 脚本时遵守（与 runner/cf_client.py 同风格）：

## 结构
- 顶部中文 docstring 写**架构边界**（谁负责什么、不负责什么）——防止后人把执行
  逻辑误塞进分析层。
- 仅标准库优先；HTTP 用 `urllib.request`（POST json 加 Content-Type 头；multipart
  手写 boundary）。
- 常量/启发式表放模块顶部并写注释说明来源。

## 错误处理（诚实失败）
- 失败返回 `(None, 错误串)` 或抛异常，**禁止静默用兜底值顶替**；
- 错误信息带原始上下文（类型名 + 摘要截断），不吞 traceback；
- HTTP 异常区分连接失败（服务未启动）与协议错误（node_errors），原样透出。

## 幂等与状态
- 状态落盘 JSON（`indent=1, ensure_ascii=False, encoding="utf-8"`）；
- 指纹 = 内容 sha256 组合；done+指纹一致+文件存在 → skip；
- 提交过的任务先查权威源（/history）再决定重投。

## 中文与路径
- 文件读写显式 `encoding="utf-8"`；
- 音频/视频路径可能含中文——上传时用 UTF-8 filename，下载产物命名用段 id（ASCII）。

## CLI 风格
- argparse 子命令（analyze/gen/run）；每个子命令一行用途说明；
- `--plan`/`--dry` 类预检模式绝不发提交请求。

## 输出
- 进度打印带 `[DONE]/[SKIP]/[MERGED]` 前缀，flush=True；
- 结构化结果用 json.dumps(ensure_ascii=False) 输出。
