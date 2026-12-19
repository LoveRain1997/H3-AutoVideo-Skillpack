# 电影导演知识层（Film Directing Knowledge）

> 这是 H3 AutoVideo 的**判断层**，不是第二套工作流，也不是新的数据源。
>
> 它只回答：这场戏/这支舞该往哪里想、为什么这样选择、什么情况下这个选择不成立。最终设计仍写进现有产物：短剧 `task/drama/drama-plan.json`、舞蹈 `task/art-direction.json` + `task/dance-composition.json` + `task/storyboard.json`、执行仍以 H3 多模态提示词为唯一权威。

## 1. 权威链（从上到下，不能倒置）

```text
用户意图与约束
  → 业务线导演 Skill（drama-director / dance-director / h3-camera-director）
  → 本知识层：提供术语、判断、例外与反例
  → 现有 Schema 产物：drama-plan / art-direction / dance-composition / storyboard
  → H3 多模态提示词：执行权威
  → Runner / 引擎
```

本知识层**不产出** JSON、不新增 Gate、不改写提示词、不替代导演。导演读完它之后，仍要在自己的业务产物里作出选择，并留下理由。

## 2. 四层结构

| 层 | 文件 | 管什么 | 不管什么 |
|---|---|---|---|
| A 术语与概念 | `GLOSSARY.md` | 统一词义、英文原名、适用边界 | 不提供万能公式 |
| B 导演判断 | `DIRECTING.md` | Spine、戏剧块、支点、类型合同、视点、形式、全片声明 | 不替导演做最终选择 |
| C 场景、表演与镜头设计 | `BLOCKING.md`、`ACTING.md`、`CAMERA-EDIT-SOUND.md`、`DANCE-SPACE.md`、`COMBAT-CHOREOGRAPHY.md`、`VFX-DIRECTING.md` | 空间、走位、表演、摄影、剪辑、声音、舞蹈空间、武打动作链与特效因果 | 不写 H3 正文 |
| D 资产与 H3 实现映射 | `ASSET-STATES.md` + 各卡片「H3 落点」 | 身份/状态/运行时参考帧、字段映射、兵器/机甲战损状态继承 | 不新增 H3 字段族或资产系统 |
| E 开场视觉入口 | `OPENING-HERO-KEYFRAME.md` | 导演式英雄特写开场的判断、两条创作路径、双角色接线与审查 | 不做封面图生成，不新增项目/资产系统 |
| F 武打、特效与特摄 | `COMBAT-CHOREOGRAPHY.md`、`VFX-DIRECTING.md` + `references/style-packs/` 三套风格包 | 六阶段攻防链、八类动作、兵器/机甲实体与战损、六层特效、世界规则、冲击帧边界 | 不建独立动作/特效母稿或机甲资产库，不写 H3 正文 |

## 3. 业务线怎么调用

| 阶段 | 短剧 | 舞蹈 | 只读本层哪一部分 |
|---|---|---|---|
| P0 意图与分类 | 判定为叙事型短剧 | 判定为音乐驱动舞蹈 | 不需要读；由 `intent-router` 决定 |
| P0A 主题判断 | Spine、戏剧块、Narrative Beat、Fulcrum、人物目标 | 视觉命题、音乐戏剧结构、舞蹈发展、记忆点 | `DIRECTING.md` + `GLOSSARY.md` |
| P1 风格基准 | 类型合同、视点、封闭/开放形式、摄影机家族 | 视觉语法、镜头与身体关系、声音策略 | `DIRECTING.md` + `CAMERA-EDIT-SOUND.md` |
| P2 人物与资产 | 身份、服装状态、表演状态、道具、声音 | 舞者身份、服装状态、身体能力 | `ASSET-STATES.md` + 现有 `reference-mapper` |
| P3 空间调度 | 场景基线、关系线、位置、支撑、遮挡、路径 | 舞者空间变化、支撑、搭档关系、镜头协同 | `BLOCKING.md`（短剧）/ `DANCE-SPACE.md`（舞蹈） |
| P4 分镜与表演 | 观看目的、表演拍、可见信息、焦点、剪辑理由；可选开场英雄特写；武打/特效/特摄场次写攻防链与特效事件 | 舞句、动作路径、镜头揭示、段间交接；可选开场英雄特写 | `ACTING.md` + `CAMERA-EDIT-SOUND.md` + `OPENING-HERO-KEYFRAME.md` + 按需 `COMBAT-CHOREOGRAPHY.md` / `VFX-DIRECTING.md` |
| P5 提示词 | 编译进 Ref2VA 六段式 | 编译进现有舞蹈提示词字段 | 各卡片的 H3 落点 |
| G1/G2/G3 | 设计完整性、逐批一致性、全片一致性 | 同上 | 仍用现有 `core/quality/*`，本层不新增审核器 |

**调用纪律**：先判断，再落 Schema，最后写提示词。不要在写提示词时临时翻术语，把“概念”直接塞进正文；正文只写当前镜头真正需要看到和听到的东西。

## 4. 与 OmniAiLab 的关系

- 术语名称、概念分类与部分方法线索来自 **OmniAiLab AI Director v2.4.0**（作者 OmniAiLab，开发者 Mochiball，仓库 `https://github.com/tomatoparkdao/omniailab-ai-director`，源提交 `5b75e76a9cf5ddb450be41153b1ebb09d90108b0`）。
- 本目录中的解释、适用条件、例外和 H3 映射，是 **H3 AutoVideo 自己的操作化改写**，不是 OmniAiLab 原文的逐段复制。
- OmniAiLab 仓库根有 MIT `LICENSE`，但 `VERSION` 与部分文件末尾另有“未经授权禁止复制、传播或二次分发”的声明。为避免两种声明冲突，本目录**只保留术语名、概念指向与来源链接，不整表、整章搬运原文**；需要读原文时回到源仓库。
- 如果未来要引入大段原文，必须先单独确认授权范围，并在文件头保留完整版权与许可声明；在此之前不做全文镜像。

## 5. 明确不引入

以下内容不属于本知识层，也不得借“融合”之名进入现有流程：

1. OmniAiLab 的 CINEDANCE 16 段提示词结构；
2. Seedance 的固定提示词规定；
3. 米制三维坐标、固定间距、固定朝向角作为全业务线硬规则；
4. 生成后用 AI 审查实际视频；
5. 第二套导演 JSON、第二套分镜格式、第二套审核总分；
6. 无署名批量复制整个知识库。

## 6. 使用顺序

1. 先用 `GLOSSARY.md` 把词义对齐，避免“戏剧块”“表演拍”“支点”各说各话。
2. 用 `DIRECTING.md` 定 Spine / 类型合同 / 视点 / 形式 / 全片声明；这是 P0A–P1 的判断。
3. 短剧进入 `BLOCKING.md` 建空间基线，再进入 `ACTING.md` 设计表演；舞蹈进入 `DANCE-SPACE.md`，只用空间关系，不套静态站位锁定。
4. 用 `CAMERA-EDIT-SOUND.md` 把空间、表演接到机位、切点、光线与声音；用 `ASSET-STATES.md` 判断身份/服装/道具/参考帧的版本关系；需要设计开场视觉入口时读 `OPENING-HERO-KEYFRAME.md`，再决定是否启用 `opening_hero_keyframe`。有武打、群战、机甲或特摄场面时读 `COMBAT-CHOREOGRAPHY.md` 与 `VFX-DIRECTING.md`，按需参照 `references/style-packs/` 的风格包，写入 `combat_events` / `vfx_events` / `blocking.prop_states`。
5. 把判断写进现有 Schema 字段，写不进去的说明现有 Schema 缺字段，先改 Schema，不另起一份 JSON。
6. 最后才写 H3 提示词；提示词里不出现术语名，只出现观众能看到、听到的事实。

---

来源：OmniAiLab AI Director v2.4.0 · MIT + 文件尾声明（以源仓库为准）· 本目录为操作化改写，非原文镜像。
`COMBAT-CHOREOGRAPHY.md` 与 `VFX-DIRECTING.md` 不属于 OmniAiLab 改写，来自 H3 AutoVideo 武打/特效/特摄实战材料整理（用户提供的参考提示词与复盘，见 `references/source-library/action-vfx-reference-patterns.md`）；同样只做判断层，不新增母稿、门禁或资产库。
