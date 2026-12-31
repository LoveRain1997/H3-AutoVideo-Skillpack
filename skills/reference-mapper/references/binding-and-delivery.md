# 参考图权责映射 — binding-and-delivery

> 原章节号保留，跨章节查 [核心入口](../SKILL.md)。原文内未加链接的相对路径按原 SKILL.md 所在目录或仓库根解释。v2 先读核心入口及适用条款；旧版全文覆盖仅适用 v1。

## 2. 强制流程

1. **清点并核验可见内容**：脚本提取尺寸等技术事实；主窗口有视觉能力时先实际看图，核对每张图里究竟有几个人、是谁、什么场景、带不带水印/界面/旁白角色，再决定权责。无法读图时把不确定项交给用户确认，不凭文件名或抽取时间点猜测。观察到的下列属性写入素材记录——
   - **人物与数量**：单人 / 双人同框 / 群像；画面里是否有其他角色或旁白角色；
   - **脸是否可见**：完整正脸 / 侧脸 / 背对 / **裁掉脸（画面从脖子或锁骨以下开始，只有身体与服装）** / 面部被遮挡或虚化；
   - **发型发色是否可见**：可见（则可作为外观锚定）/ 不可见；
   - **服装是否可见**：可见（则可作服装参考）/ 不可见；
   - **背景是否可见**：完整环境 / 局部 / 无；是否含平台水印、字幕条、聊天气泡等干扰元素；
   - **画幅与用途**：实际宽高比；是否只是源视频的一帧证据（源帧先作重建证据，不自动成为身份/空间/构图权威；合影或带干扰元素的源帧先裁出干净参考卡，原图另存）。
   **裁脸图（服装写真/半身无头图）只能当"纯服装参考"**：脸、头饰、身份必须由有脸的权威图提供，禁止把它当完整人物图去做身份匹配或推断"换脸冲突"。用户说"图2/图3 变装"时，按用户提供的素材描述确认是否含脸：无脸 ⇒ 需求=只换服装，脸与背景锁权威图。
   > 教训（2026-12-04）：用户给了"薰衣草卧室里的双马尾少女4.png"作刻晴变装目标，AI 未看图、凭文件名判定"脸型不同→身份冲突"，实际该图从脖子以下开始、根本没有脸。正确需求是"图1 的脸+背景不变，跳舞过程中脱掉外套后露出图2 的服装"。据此写出的 `identity/faces permanent authority` 与变装指令冲突，导致刻晴整段没变装。
   > 结论：素材进入映射前必须核实实际可见内容；不能读图时改问用户，而不是用文件名或上下文补猜测。
   > 教训（2026-12-27）：写实翻拍把“红色机甲对半肖像”和“漫画风对半肖像”直接当机甲/画风参考，未先核对像素内容——两张图都含同一角色半脸甚至完整人脸，结果在多个段与 `<Picture 1>` 争身份。正确做法是继续裁到无脸区域（机甲图只留无脸红色面具/头盔与肩甲板片，漫画图只留无脸红黑橙墨线/碎片纹理带），以新 `asset_id` 登记派生图并同步 manifest、reference-map、build-config 与提示词；原图移入 `originals/` 只作证据。裁掉文字或水印不等于无脸。

1. **变装（costume reveal）≠ 换装（costume swap）**：用户说"变装"时，默认指**在跳舞的动作过程中服装发生可见的物理变化**（如举臂时拉开外套、转身时甩脱外套、外套滑落后露出里面的服装），不是遮脸瞬间切换、不是剪辑、不是淡入淡出。图1 = 穿外套的起始状态，图2/图3 = 脱掉外套后露出的服装（"里面那套"）。提示词必须写出**脱衣动作本身**（open/unbutton → slide off shoulders → cast aside/settle，外套有真实重力与去处），并让该动作与舞蹈动作同一条运动链；禁止只写 `at the moment of occlusion, transition appearance`（那是换装不是变装）。
2. **建议**：为每张图给出角色建议 + 依据（用户声明、文件技术事实或已有明确素材信息）。
3. **确认**：有歧义时问用户；用户明确说"图1是最终画面"时，图1 = `world_master`。
4. **落盘**：写入 `task/reference-map.json`，每条含 `file`、`role`、`can_constrain`、`must_not_override`、`reason`；并为每张素材写一条 `assets[]`（§1.5 职责表：`label`、`source`、`controls[]`、`preserve[]`、`forbid[]`、`scope`）。职责表与角色表必须一致，冲突按 §5 矛盾诊断处理。
5. **逐段分配**：每段声明使用哪些图，各图的槽位顺序（`<Picture 1>`、`<Picture 2>`…）。

## 3. 硬规则

- 只有一张人物图且不含环境时：**不得**在提示词里用文字反复描述环境并声称"图片锁定"——这是文字重建，必须在 trace 里标 `environment_reconstructed_by_text: true`。
- 用户指定 Picture 1 为 WHO+WHERE+world 权威时：正文写一次 `Respect and preserve the original environment, background appearance, costume colors and visual character of <Picture 1>` 即可。**不要每段重新定义天气、光线颜色、天空明暗或背景亮度**——雨/冷光/残旗属于原图事实，反复文字重写会让模型重新生成世界而非保留它。是否发生文字重建由独立评审对照参考图判断，脚本不做环境词频或外观词检测；用户明确要求换景时按用户意图走（见本文件末尾创作放开条款）。
- 服装/道具因动作产生形变（袖摆、裙摆、流苏运动）不等于允许重新设计服装颜色或材质；这些动态维度在 `mutable_dimensions` 声明，身份/颜色/材质保持权威。
- **Segment Reference Manifest（多模态引用合同，P1）**：同一个 `<Picture N>` 标签在不同段可以绑定不同真实图片（SEG01 的 Picture2 是跪姿参考，SEG19 的 Picture2 是背部服饰细节），但必须在 `task/reference-manifest.json` 逐段记录 `picture_id → 真实资产路径 + 职责`，不能仅凭编号推断身份；绑定是否与真实资产一致由资产审计和独立评审核对，脚本不靠 Picture 句式或编号计数猜测。
- **Audio Design 三层分离**：`overall_soundscape` 只写全局环境底噪（雨、风）并声明持续继承；`non_diegetic_music` 只绑定 `<Audio 1>` 与上游切割清单确定的本段音频；局部动作音效（袖子拖地、脚步落地）只在该段确实发生该动作时写。全局声与局部声各归其位，不复制粘贴；某个音效是否有对应动作由评审对照画面判断，脚本不做音效动机词检测。
- 多图时：主参考图放 `<Picture 1>`，辅助图放 `<Picture 2>`；辅助图若只给比例，必须显式写"不得覆盖主参考的世界"。
- 同一段内不得让两张图同时声称 `world_master`。
- **无脸的服装参考图**：提示词必须写成"脸/头饰/身份由 `<Picture 1>` 唯一提供，`<Picture N>` ONLY supplies the clothing（明确列出服装：上衣/下装/袜子），do NOT adopt its face/hairstyle/background"；禁止用笼统的 `transition appearance to <Picture N>`（会被模型理解成连脸一起换，或与"脸锁图1"冲突后整体放弃变装）。
- **段间先定影视转场，再决定是否加软参考**：独立生成段默认按标准影视转场设计（硬切景别反差、局部特写开场、视线引导、动作匹配剪辑、前景遮挡、甩镜、声音桥等），下一段自足建立第一帧，不要求精确继承上一段支撑脚、重心、手位、重心、衣摆或发丝余势。只为外观/动作相位辅助时，才从前段选一帧或 `timeline_grid` 的1–9个本地秒数，由 Python/FFmpeg 自动合成单张普通 `<Picture N>` 软参考，也兼容单帧 `start/end/seconds`；写清用途，截图仅补充参考，不锁姿态、不决定目标镜头、不要求 AI 识图，不保证精确复现，不冒充首尾帧或原生时间码关键帧。只有真正一镜到底且引擎支持时才走 `MiniMaxH3AddGuide`（节点真实接通）、Tela 同一 Job `windowed_long_video` 或已验证 `extend_from`。

## 4. 交付

`task/reference-map.json`：

```json
{
  "references": [
    {"picture": 1, "file": "回眸照.png", "role": "world_master",
     "scopes": ["identity", "environment", "lighting", "visual_world"],
     "notes": "含完整矿洞+人物回眸姿势，WHO+WHERE 权威"},
    {"picture": 2, "file": "正面照.png", "role": "identity_costume",
     "scopes": ["identity", "costume"],
     "notes": "全身正面但无完整环境；SEG01 只提供身体比例，不覆盖回眸照世界"}
  ],
  "assets": [
    {"label": "<Picture 1>", "role": "world_master", "source": "回眸照.png",
     "controls": ["人物身份", "环境", "光线基准"],
     "preserve": ["WHO+WHERE 整片一致"],
     "forbid": ["不覆盖 <Picture 2> 指定的补充服装"],
     "scope": "全片"},
    {"label": "<Picture 2>", "role": "identity_costume", "source": "正面照.png",
     "controls": ["身体比例", "服装"],
     "preserve": ["脸/身份由 <Picture 1> 唯一锁"],
     "forbid": ["原图背景", "矿洞环境的重建权利"],
     "scope": "SEG01-SEG02"}
  ],
  "per_segment": {
    "SEG01": ["<Picture 1>=回眸照", "<Picture 2>=正面照(比例only)"],
    "SEG02": ["<Picture 1>=正面照(唯一参考)"]
  },
  "warnings": ["SEG02 正面照不含矿洞环境：矿洞空间由文字延续，非图片锁定"]
}
```

