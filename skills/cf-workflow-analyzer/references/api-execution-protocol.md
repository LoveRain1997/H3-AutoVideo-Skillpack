# ComfyUI 原生 API 执行协议

ComfyUI HTTP 服务器（默认 `http://127.0.0.1:8188`）——工作流执行完全由它负责，
我们只调这些端点。**协议固定，所有 ComfyUI 通用，与具体工作流无关。**

## 端点

| 动作 | 方法/路径 | 说明 |
|---|---|---|
| 上传素材 | `POST /upload/image` | multipart；字段名 `image`（音频也用它）；`overwrite=true`；返回 `{name, subfolder, type}` |
| 提交 | `POST /prompt` | body=`{"prompt": <API图>, "client_id": <uuid>}`；返回 `{prompt_id}`；**参数非法时返回 `node_errors`（HTTP 400）** |
| 查状态/结果 | `GET /history/{prompt_id}` | 空 `{}`=还在跑；完成 → `status.completed=true`，`outputs={节点id:{videos/gifs/images:[…]}}` |
| 下载 | `GET /view?filename&subfolder&type` | 产物字节流 |
| 类清单 | `GET /object_info` | 全部可用节点类及 combo 可选值（**双层嵌套** `v=["COMBO",[...]]`） |
| 中断 | `POST /interrupt` | 停当前执行 |

## 调用纪律（简化定案）

1. **提交后等结果**：submit → 轮询 /history（2s 间隔，默认上限 1h）→ 产物下载。
   CF 端保证工作流执行；不需要本地预校验、不需要处理中间推送。
2. 参数错会从 `/prompt` 响应的 `node_errors` 诚实报出——原样透出，不要包装隐藏。
3. `client_id` 用 uuid 一次生成全程复用。
4. 提交同一图多次会产生多个任务——幂等由本地 state + fingerprint 管（见
   python-script-generator），不以 CF 去重为依赖。
5. 服务器未启动时连接拒绝——明确报"ComfyUI 未运行"，不要重试风暴。

## 错误透出（诚实失败）

| 现象 | 含义 | 处理 |
|---|---|---|
| `/prompt` 400 + node_errors | 图非法（缺输入/类缺失/combo 越界） | 原样展示 node_errors，修 analysis/映射，不硬投 |
| history `status_str=error` | 执行期异常 | 取 `status.messages` 尾部原始错误上报 |
| 执行完成但 outputs 空 | 输出节点没产文件 | 按输出缺失处理（见 output-node-identification.md） |
