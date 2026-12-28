---
name: storyboard-lineart
description: Produce on-demand cinematic whitebox storyboard keyframes (neutral anatomical proxies) only when the director explicitly selects a lineart_keyframes entry. Never draw every Shot by default, never generate costume/fashion plates, and never let lineart auto-enter H3 without an explicit reference-map binding; lineart is a framing, staging and body-pose soft reference only, never an identity, costume, footwear or style authority.
---

# 影视空间与动作白盒关键帧

## 定位

本 Skill 是**按需**服务的白盒关键帧转译层，不是每个 Shot 的作业，也不是角色设计、服装设计或普通分镜流水线。

**默认不生成任何线稿。** 普通镜头、连续长镜头、普通舞蹈动作、纯文字已能表达的表演、已经有权威角色/场景参考的镜头，都直接交给导演文字设计与 H3 提示词完成，不生成图片。

只有同时满足以下条件才允许生成线稿：

1. 导演在导演计划的 `lineart_keyframes` 中显式登记了一个关键帧；
2. 该条目写明具体 `id`、`shot_id`、`time_position`、`purpose`、`subject`、`scene`；
3. 它能回答“这张图解决哪一个具体的视觉控制问题，为什么文字不足以表达”；
4. 没有可复用的现成图片资产；
5. 使用已获授权、已配置的本地图片引擎（例如本机 ComfyUI + Qwen2.1，或用户确认可用的本机 Tela 路线）。

不满足就不生成。不允许为了“证明做过视觉规划”、补数量或让工程看起来完整而生成图片。

**线稿的位置是影视空间与动作白盒（whitebox），不是服装设计稿、角色立绘、时装展示或装饰性插画。**

正式绘制提示词见 [references/prompt.md](references/prompt.md)。图片生成总则、权限与引擎规则见 [IMAGE_GEN.md](../../IMAGE_GEN.md)。

## 唯一触发入口：`lineart_keyframes`

线稿选择写在现有导演计划根级字段，不新增平行系统：

- 舞蹈/MV：`task/storyboard.json` → `lineart_keyframes`
- 短剧：`task/drama/drama-plan.json` → `lineart_keyframes`
- 动作迁移/Galgame 等路线使用同一根级字段与其计划文件。

条目格式：

```json
{
  "id": "LK07A",
  "shot_id": "SEG07-SH01",
  "time_position": "00:07.500",
  "purpose": "锁住双人交叠手臂与三角站位的唯一清晰画面，避免模型自主生成时遮挡错位",
  "subject": "美琴在左、黑子在右，双人全身",
  "scene": "暖金圣诞大厅满幅，仅留一线地面"
}
```

- `id` 只允许 `[A-Za-z0-9_-]{1,48}`；资产 id 固定为 `LINEART-<id>`，同一镜头可以有多个真正不同的关键帧。
- `shot_id` 必须是计划里的真实镜头 id；`time_position` 用所属 Shot 本地时间轴的秒数（0..Shot 时长）或时间码 `MM:SS[.mmm]` / `HH:MM:SS[.mmm]`，必须落在该 Shot 的有效范围内。它只作图片时间标注（`entry` / `mid` / `exit`），不承诺 H3 会在该时刻精确复现姿势或动作；不得脱离镜头写“通用服装展示”。`purpose` 必须是可验证的单一具体视觉控制问题（例如“锁住双人交叠手臂与三角站位，避免模型遮挡错位”），不能写“更好看/参考一下”这类空泛目的。
- 没有 `lineart_keyframes`、空数组或字段省略 = 不需要线稿，运行 `preview --source auto` 返回 `NO_IMAGES_REQUIRED`，不报缺稿。
- 需要线稿但条目缺字段、重复 id、引用不存在的镜头、`time_position` 超出该 Shot 范围或 `purpose` 空泛，直接视为设计错误，先修导演计划；不要私自生成。

## 白盒视觉规范

### 必须保留

- 人体基本比例与关节结构（中性、简化解剖代理，不画人物美术）。
- 人物之间的空间关系、左右站位、前后层次。
- 身体朝向、重心、支撑脚与动作接触／遮挡关系。
- 摄影机位置、高度、距离、景别、镜头透视。
- 前景、中景、背景的空间层次与必要场景几何轮廓。
- 与该关键帧控制目的直接相关的动作、道具位置关系和视线方向。

### 必须排除

- 服装款式、裙摆、袖口、褶皱、布料纹理与服装变体。
- 鞋履设计、发型设计、面部美术、角色立绘、角色服装概念图。
- 装饰性插画、时装展示、成片级材质、灯光与色彩渲染。
- 没有镜头 id、时间点或设计目的的任意多格与“看起来更完整”的附加画格。

人物一律用中性人体代理；画面服务于空间、构图与动作控制，而不是把预算花在画衣服上。白盒不降低导演设计精度，而是剥离无关美术信息，让视觉控制信息突出。

## 规格

- 默认 960×540（16:9），按项目画幅等比例适配；复杂多人或精确接触关键帧才单帧升到 1280×720。
- 不超分，不输出 2K/4K 线稿。
- 一张图只解决一个明确关键帧问题；确有必要的连续动作状态才用多格，并明确每格时间点与用途。
- 翻拍模式保留原始分辨率源帧与时间码，只把**被选中的关键帧**转换成白盒线稿；未选中的源帧不自动转线稿。

## 工作流程

1. 导演先完成全片音乐/剧情/表演/摄影/剪辑与 Shot Timeline 设计。
2. 导演只挑出真正需要视觉锚点的时刻，把条目写进 `lineart_keyframes`；普通镜头不写条目。
3. 按条目读取对应 Shot、时间点、人物、场景与设计目的，按 [references/prompt.md](references/prompt.md) 为每个选中条目写一份提示词到 `previews/storyboard/lineart-prompts/<keyframe_id>.txt`。
4. 只有用户明确授权时，才运行 `h3av image --project P lineart-render --prompt-dir previews/storyboard/lineart-prompts --authorized`。它先强制解析并校验本地引擎；未授权返回 `AWAIT_IMAGE_AUTHORIZATION`，本地引擎不可用返回 `BLOCKED_LOCAL_IMAGE`，两种情况都直接停止且不调用任何图片模型。禁止调用宿主云端生图、远程生图 API、子代理绕过或本地不可用时的云端回退。执行成功后资产自动按关键帧 id 登记为 `LINEART-<id>`，无需手写 `assets add`（手写也必须保持同一 id 规则）。
5. `h3av image --project P preview --source lineart --execute` 只校验已选关键帧、自动拼纯图总览、机器检查、登记 `task/storyboard-preview.json` 并生成只读画布；不调用任何生图模型。
6. 缺失的已选关键帧返回 `REPAIR_LINEART`，只补选中条目；普通未选镜头永远不算缺稿。回执保留真实 `time_position_seconds` 与 `entry/mid/exit` 时间标注，移动关键帧时间会令旧图失效并要求重做。
7. 看片只作为反馈，不构成“必须人工点确认”；发现设计问题先改导演计划并只重做受影响关键帧。无意义图片直接删除，不用补图掩盖设计空洞。

## H3 输入：显式选择才绑定

- 只有导演明确需要、且已登记的白盒关键帧才允许写入 `task/reference-map.json`，角色为 `camera_composition`、`authority_dimensions: [camera_composition, staging_blocking]`，限定到对应 Job；禁止自动把线稿绑定到所有 Shot，禁止为每个 Shot 预留 Picture 槽。
- 只在 `lineart_keyframes` 中被选中且被显式写入 `reference-map` 的关键帧进入 H3；未绑定的线稿只用于审阅，不进入模型。
- 线稿只提供空间、构图、机位、调度和单帧身体姿势，不覆盖人物身份/脸部/发型、服装/鞋履、场景材质、灯光、道具外观或成片画风，也不作首尾帧、`pose_structure` 或 `pose_reference_shots`。
- 固定声明沿用 **`storyboard and body-pose reference only`**；提示词逐个受影响 Shot 引用实际 `<Picture N>`，并声明只取分镜构图、调度与单帧姿势，禁止继承黑白线稿画风/纸张/分格/标注/箭头；鞋服/身份与权威参考冲突时逐镜写正向覆盖句。
- 参考槽不足时优先保留真正被绑定的关键帧图，在导演设计层合并或移除次要道具图并用文字补足；不得静默漏绑或因线稿占满槽位删掉身份/场景权威图。

## 禁止事项

- 不默认覆盖全部计划 Shot，不因为某镜存在 Shot ID 就生成线稿。
- 不画服装设计稿、裙装变体、角色立绘、时装展示或“服装概念图”。
- 不为凑图片数量、证明视觉规划或让预演目录完整而生成图片。
- 不调用宿主云端生图能力、远程图片生成 API、子代理绕过本地限制；不在本地引擎不可用时自动切换线上模型。
- 不把不同时间的动作合并成一个画面，不画同一人物多个分身，不用单张线稿冒充动作时间轴。
- 不将线稿登记为身份、服装、鞋履、场景、道具或画风权威。
- 不混用原创设计与翻拍真实帧；不超分、不输出 2K/4K。

## 当前接入状态

- `tools/storyboard_preview.py` 以 `lineart_keyframes` 为唯一线稿入口；默认 `--source auto` 在没有任何显式关键帧时返回 `NO_IMAGES_REQUIRED` / `NO_LINEART_SELECTED`，不要求图片、不调用生图。`lineart_render` 是内置的唯一线稿绘制执行入口，通过 `image_engine_adapter.require_authorized_local_image()` 把显式授权与本地引擎校验绑定在同一执行层；无授权或本地引擎不可用时在启动子进程前停止，不存在云端/远程回退。
- 线稿回执为 `asset_kind: storyboard_lineart`、`source: director_plan`，逐条记录 `keyframe_id/shot_id/asset_id/image/sha256/time_position/time_position_seconds/shot_duration/moment/content_fingerprint`；机器检查项为 `lineart_assets`、`lineart_keyframes`，并核对关键帧 id、镜头、时间与 `entry/mid/exit` 标注。