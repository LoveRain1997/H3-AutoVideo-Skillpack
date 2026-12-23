# 声音导演（对白 / 旁白 / 画外音 / 音效 / 环境声 / 音乐 / 跨 Job 连续性）

> 适用：`drama-director` 的整集、场景与 Job 设计阶段。本文件是方法层，写进 `drama-plan.json` 的结构以 `schemas/drama-plan-v2.schema.json` 为准。
>
> **Voice Identity First（声音身份优先）**：声音选角发生在正式剧本、分镜与视频生产之前。先分析角色年龄感、性格、身份、语言与表演特点，再确定声线（pitch/timbre/accent/cadence）、试音验证、建立唯一 Voice Profile 并冻结，之后所有 Scene/Shot/Job 继承同一角色声音身份。声音描述不等于声音锚定：`voice_description` 是文字特征，`voice_sample` 是真实参考音频，`voice_profile` 是角色声音身份，`voice_realization` 是实际生成结果。
>
> **六条不可退让原则**
> 1. **不默认 `native_av`**：没有声音设计就不能把默认值当成导演决定；未声明时 `audio direct` / `produce` / build 返回 `NEEDS_AUDIO_DESIGN` 或阻断。
> 2. **不默认 TTS**：不需要固定音色的即时表演不必强行外部合成。
> 3. **角色声音独立于 Job**：一个角色只有一个稳定基础 Voice Profile，跨 Job 复用，不在每段重新发明。
> 4. **声音事件独立决策**：同一作品/同一 Scene 允许多种音频生产路线混合，不再让整部作品只有一个全局 `audio_strategy`。
> 5. **真实时长决定表演**：外部对白先测量真实音频时长，再安排口型、停顿、听者反应与切点；不能先随意切 Job 再强迫对白适应。
> 6. **能力证据优先于模型想象**：没有实测证据的能力必须标记 `UNVERIFIED`，不能写成 `SUPPORTED`，也不能静默降级。
>
> **声音导演总决策树**
> ```
> 读取剧本、角色、Scene、Shot 与声音事件
>   ├─ 无对白/无声场需求 → audio_production_plan.mode = "none"（AUDIO_NONE）
>   └─ 有声音 → 分类：角色对白 / 旁白独白 / 歌唱 / 呼吸笑声哭泣 / 环境 / 动作音效 / 配乐
>        └─ 每个声音事件独立判断：
>             ├─ 是否要求固定角色声音？ strict → 先定 Voice Profile；flexible → 可按表演自由处理
>             ├─ 是否要求逐字准确？ 是 → 独立 TTS 或已验证音频锁定；否 → 可考虑 H3 原生
>             ├─ 是否跨 Job 一致？ 是 → 统一 Voice Profile / 全片对白时间轴
>             └─ 检查实际引擎能力：SUPPORTED → 执行；UNVERIFIED → 最小化实测；不支持 → 替代路线
>        └─ 统一时间轴、混音、口型、跨 Job 连续性检查与交付
> ```
>
> **Tela 音频能力不是只有 `native_av`**。官方支持 `--audio generate`（H3 原生对白/环境/音效/音乐）、`--audio none`（后期独立混音）、`--audio forced`（锁定输入音频）、`--audio voice.wav`（音频输入）、`--ref voice.wav`（音色参考）、多路独立音频参考及指定对白时间范围锁定。**音色参考不等于逐字逐时间锁定**：`--ref` 只提供声音身份参考；逐字对白由独立 TTS 或验证过的音频锁定路线负责。Skill 当前把 `h3_voice_reference`、`audio_lock` 默认记为 `UNVERIFIED`，只有在 `audio_production_plan.capabilities` 写入真实最小化实测证据后才允许执行。
>
> **试音与复用**。按发声角色的 `voice_id` 复用已确认样本。缺样本时先设计单人试音（符合人物、自然语速、干净背景、无音乐和其他人声，建议 5–10 秒）。记录模型、种子、模板、参数及原始片段来源；试听清晰度、自然度、角色匹配和串音后才登记绑定。表演变化只写 `delivery`，不自动换声。
>
> **对白反馈**。外部台词经确认绑定后，在 Job 定稿前运行 `audio timing --project P`。按 `measured_end` 安排发声结束、换气、听者反应与镜头切点。允许并发和跨镜。超时可调整事件及关联动作或重录，留白可用于静默和反应。复测后再 compose。脚本不替导演改时长、剪词或变速。
>
> **跨场混音**。先确定听音视角和声音进出点。同场跨 Job 的事件只排一次。雨声、音乐或动作尾音需要越过场界时，上一场排到场尾，下场同层同一资产从零秒标 `continue_from_previous`。声桥可先于画面进入或后于切镜退出，不重复触发。按需设 `fade_in_seconds`、`fade_out_seconds`。画外配乐默认随外部对白避让，画内音乐默认保持，用 `duck_under_dialogue` 调整。终混后核对短素材警告、对白清晰度、余音、接缝和峰值，详见 USAGE.md「短剧自动混音与跨场续播」。
>
> **声音戏剧性先判断**：声音桥的来源/方向/进出、听音视角、静默设计先按 `references/film-directing-knowledge/CAMERA-EDIT-SOUND.md` 的声音部分定；本文件负责把它落成 `audio_production_plan` / `audio_direction` / `overall_soundscape` / `non_diegetic_music` 的可执行字段。

## 0. 声音导演计划（audio_production_plan）

在 `task/drama/drama-plan.json` 顶层声明 `audio_production_plan`，把导演决策变成可核验的生产路线；不再只写一个全局 `audio_strategy`。

```json
{
  "audio_production_plan": {
    "schema_version": "audio-production-plan/v1",
    "voice_profiles": [
      {
        "character_id": "CHAR-001",
        "voice_id": "VOICE-001",
        "production_route": "index_tts",
        "identity_requirement": "strict",
        "status": "VOICE_FROZEN",
        "provider": "IndexTTS",
        "model_version": "verified-version",
        "reference_audio_id": "VOICE-SAMPLE-001",
        "delivery_capabilities": ["calm", "angry", "whisper", "crying"]
      },
      {
        "character_id": "CHAR-002",
        "voice_id": "VOICE-002",
        "production_route": "h3_native",
        "identity_requirement": "flexible",
        "status": "VOICE_CANDIDATE"
      }
    ],
    "dialogue_events": [
      {
        "line_id": "LINE-001",
        "character_id": "CHAR-001",
        "production_route": "index_tts",
        "timing_policy": "measured_audio",
        "continuity_scope": "scene"
      },
      {
        "line_id": "LINE-002",
        "character_id": "CHAR-002",
        "production_route": "h3_native",
        "timing_policy": "performance_driven",
        "continuity_scope": "job"
      }
    ],
    "sound_events": [],
    "music_events": [],
    "capabilities": {
      "h3_voice_reference": {"status": "UNVERIFIED", "evidence": ""},
      "audio_lock": {"status": "UNVERIFIED", "evidence": ""}
    }
  }
}
```

- `production_route`：`index_tts`（独立 TTS + 后期混音，固定角色声音/逐字/跨 Job 优先）、`h3_native`（H3 原生现场声，适合呼吸/笑声/即时身体声音与不要求严格声纹的临时角色）、`h3_voice_reference`（H3 音色参考，必须实测跨 Job 稳定后才可用）、`audio_lock`（锁定指定音频与时间范围，必须实测）。
- `identity_requirement`：`strict` 表示固定声纹是交付条件；`flexible` 允许自然表演。`strict` 选 `h3_native` 必须提供 `native_voice_evidence`（跨 Job 同声实测），否则阻断。
- `timing_policy`：外部音轨路线（`index_tts` / `audio_lock`）用 `measured_audio`；H3 原生表演用 `performance_driven`。
- `continuity_scope`：`job` / `scene` / `whole_work`；一句台词跨多个 Job 时不得使用 `job`。
- `mode: "none"`：整部作品没有声音需求时显式声明；存在对白或声音事件时冲突。
- 能力证据集中在 `capabilities`：`SUPPORTED` 必须有真实 `evidence`；没有证据或未实测一律 `UNVERIFIED`。

## 0.1 声音能力的执行层边界

| 能力 | H3 原生 | Tela 音色参考 | IndexTTS |
|---|---|---|---|
| 自然对白 | 支持 | 需实测 | 支持 |
| 固定角色声音 | 不保证（需跨 Job 证据） | 需实测 | 需参考音频验证 |
| 逐字台词 | 提示词约束 | 需实测（音色参考不等于锁定） | 可控制文本 |
| 跨 Job 声音一致 | 不保证 | 需实测 | 通过统一 Profile 管理 |
| 精确时间轴 | 不保证 | 需实测 | 通过后期编排与实测时长 |
| 呼吸/笑声/即时反应 | 适合原生表演 | 需实测 | 不宜默认替代 |
| 音色参考 | 有相应机制 | 需验证实际调用 | 有参考音频路线 |

**Voice Profile 状态机**：`VOICE_CANDIDATE`（试音比较）→ `VOICE_VALIDATED`（跨句/情绪/模型一致性通过）→ `LOCKED` / `VOICE_FROZEN`（正式生产不可静默修改）→ `VOICE_MIGRATION`（明确批准换声：新建版本、对比、找出所有受影响对白、统一重生成、复查跨 Job 连续性，不覆盖旧 Profile）。`character_id` 与 `voice_id` 永久绑定；情绪改变基础音色不改变；每句 TTS 记录实际声音身份与模型版本。用户提供的真人声音参考必须确认授权。

**混合路线**：不同角色可采用不同路线；同一 Scene 也可以混合。`audio direct` 输出 `strategy: "mixed"` 与逐角色/逐事件路线。当前 `compose` 只能编译整片外部对白；同一 Job 同时含 `h3_native` 与外部对白时明确阻断，要求按 Scene/Job 拆分后再编译，不把原生对白混入强制音轨。生成/音效/配乐层独立：`sound_events` / `music_events` 分别决定使用 H3 原生、MOSS、ACE 或外部资产，不与对白绑定同一全局策略。

## 0. H3 原生音画的三处落点

| 声音 | 写在哪里 | 官方约束 |
|---|---|---|
| 对白、旁白、画外对白、设备播放、歌唱、与动作严格同步的音效、画内音乐 | 主描述（`integrated_multimodal_description` / Ref2VA 的 `detailed_description`）的动作发生位置 | 说话人用 `(S1)(S2)`，实际台词只写在 `<d>[Language] …</d>` 内；说话人身份、声线、演绎写在 `<d>` 外 |
| 持续环境声、物理动作声、非语言人声（呼吸、笑、喘） | `overall_soundscape` | 1–4 句，一段连续文字；不重复对白、唱词与画内音乐；只有用户明确要求全片静音才可写 `N/A` |
| 角色听不到、只有观众听到的配乐 | `non_diegetic_music` | 1–3 句；写乐器、速度、节奏、强弱变化，不写抽象情绪词；无配乐写 `N/A` |

官方声音规则（Ref2VA 同样适用）：
`https://github.com/MiniMax-AI/MiniMax-H3/blob/main/.agents/skills/h3-prompt-writing/references/base-en.txt`
`https://github.com/MiniMax-AI/MiniMax-H3/blob/main/.agents/skills/h3-prompt-writing/references/ref-en.txt`

**一条硬原则**：声音发生在哪个画面事件上，就写在那件事旁边；持续存在的声床才归 `overall_soundscape`。玻璃落地才响的破碎声，不能只在整个视频末尾写一句“有玻璃破碎声”。

## 1. 全片声线注册（voice_profiles）

每个会发声的角色，在第一次发声前建立一份声线档案，整集沿用，不因分段重新发明。

| 字段 | 写什么 | 为什么 |
|---|---|---|
| `voice_id` | `VOICE-001` | 跨 Job 的声线身份 |
| `character_id` | `CHAR-A` | 绑定人物 |
| `language` | `Chinese` / `English` | 与 `<d>[Language]` 一致 |
| `voice_description` | 年龄感、音区、音色、语速、口音，一句英文 | H3 据此稳定音色 |
| `pitch` / `timbre` / `accent` | 低/中低/中/中高/高；清亮、沙哑、气声；普通话、带口音 | 防止同一角色每段换声 |
| `speaking_rate` | slow / measured / fast / variable | 与对白时间预算互相校验 |
| `delivery_range` | restrained、angry、whispering、shouting… | 本集允许的演绎范围 |
| `reference_audio_id` | 用户确认过的音色参考，或 null | 有参考才引用，不凭空声称克隆 |

**`VOICE-*` 与 `(S1)` 不是一回事。** `VOICE-*` 是跨 Job 的角色声线；`(S1)` 是某一条 H3 提示词内部“第几个真正发声的声音”，按该 Job 内实际发声顺序编号，不跨 Job 保持。交付说明里写清这条约定，避免读者误以为同一角色必须永远是 S1。

### 1.1 一个角色一份基础声线，变体必须有范围

- 同一 `character_id` + 同一 `language` 只能有一个 `voice_kind=base`；出现两个基础 Profile 是错误，不是“两个都可以试试”。
- 一个角色说中文和英文，可以各有一份 base，但应共享同一个 `voice_family_id`，保留可识别的声音特征。
- 年龄跳跃、伪装、变声、电话/面具处理，用 `voice_kind=variant` + `variant_of` + `scope`；不能覆盖基础 Profile。
- 多集项目从 `series_context_ref` 指向的系列权威读取同一 Voice Family；每集只引用/快照，不自由重写一份“相似但不同”的英文描述。
- `profile_version` 记录有意变更；`description_hash` 由 `tools/voice_profile_hash.py` 生成，不让 AI 手算。

### 1.2 固定声线描述逐字复用

跨段同一角色包括设备播报、画外和独白。原生声画只继承描述，不能承诺音色一致。若固定声音是交付条件，在分镜定稿前用 `audio direct` 核对引擎与对白路线。确认支持且获授权后才用 `index_tts` 或已验证的音色参考路线，绑定同一批准来源的逐句对白，复查实际分段音轨与最终混音。条件不足时说明缺口，不改引擎、不把原生试片当作已锁声音。

成片按角色跨段对听，逐句比较说话人、清晰度、起止和画外归属，另听首句前空白、指定提示音与禁用配乐。保留带提示和无提示转写的区别。容器、响度、基频、文本哈希均不能单独证明角色身份。

`voice_description` 只写稳定识别特征，推荐结构：

```text
[perceived vocal age/register] + [pitch range] + [timbre/resonance] +
[natural speaking cadence] + [accent/pronunciation] + [distinctive stable texture]
```

例如：

```text
An adult woman with a medium-low register, warm chest resonance,
a naturally soft and slightly husky timbre, clear Mandarin articulation,
a measured natural cadence, and a subtle northern Mandarin accent.
```

- 这段文字在每一个需要她发声的独立 Job 中**逐字相同**；不要为了英语更顺口改同义句。
- 固定描述不写“always quiet and gentle”这类情绪/音量；情绪写在 `delivery`。
- 同一 Job 首次发声给稳定识别短语 + `(Sx)`，后续 Shot 继续同一个 `(Sx)`，不再重新发明声线形容词。
- 每个 Job 是独立生成，不能假设模型记得上一个 Job 的声线；每个 Job 首次发声处都要重新给出固定描述。
- 没有真实参考音频时，只能说“用固定文字提高一致性”，不能声称已经克隆/锁定真实声纹。

### 1.3 `<Audio N>`：音色参考不是整段音频复制

下述规则仅适用于已验证的音色参考槽。Tela 支持 `--ref voice.wav` 的音色参考，但当前 Skill 自动构建默认将 `h3_voice_reference` 标记为 `UNVERIFIED`；只有在 `audio_production_plan.capabilities.h3_voice_reference` 写入真实最小化实测证据后才允许执行。IndexTTS 的试音样本供合成台词使用；除非经过能力验证并有明确路线，不能把样本填进 Tela 强制音频，也不要给对白驱动虚构参考编号。

H3 Ref2VA 可以用 `<Audio N>` 参考说话人的 voice timbre 与 delivery，但它必须绑定目标 speaker，关系写 `reference`：

1. 只有用户提供、已确认、且当前工作流真实支持音频槽位时，才创建 `<Audio N>`。
2. `subject_definitions` 说明该 Audio 是哪个 `<Subject N>` / `(Sx)` 的音色参考。
3. `retention_analysis` 写 `reference`：只参考音色/演绎，不复制参考音频中的原台词与声音信号。
4. 角色发声仍使用同一个 `(Sx)`；音频定义里不另起新编号。
5. 参考音频的原台词不得自动进入新剧本；要复用原台词必须用户明确要求。
6. 模板/工作流没有音频输入时，不得只在文字里写 `<Audio N>` 假装已注入。
7. 如果 `<Audio N>` 是音乐/声床/完整音轨，不能把它误用为人物 voice reference；整段音频复用才是 `fully_copy`。

### 1.4 文学人物声音与声学声线分开

`dialogue_voice` 是文学/语言习惯：词汇、句式、口头禅、回避方式、潜台词。`voice_identity` 是声学身份：音区、音色、口音、语速、共鸣。两者可以互相解释，但不能互相替代：

- 上游 `story-developer` 写人物“怎么说话”，可以提出声线 casting 方向，但标为 `creative_proposal`；
- 下游 `drama-director` 才把它落成正式 `voice_profiles`；
- 不要求用户填写 pitch/timbre 参数表；AI 先提案，只在参考音频归属不清、多个方向会显著改变作品、或伪装/变声逻辑不明时问一个关键问题。

### 1.5 系列声线族：扩展系列上下文，不另建人物系统

`series_context_ref` 指向的现有系列上下文文件可以增加一段可选的声线族索引，供多集项目共享：

```json
{
  "voice_families": [
    {
      "voice_family_id": "VF-CHAR-001",
      "character_id": "CHAR-001",
      "base_voice_ids": {"Chinese": "VOICE-001", "English": "VOICE-002"},
      "note": "same perceived age/register/timbre across languages"
    }
  ]
}
```

- 这是**声线身份索引**，不是第二套 Character/Canon；人物欲望、关系、弧光仍以故事/系列上下文为准。
- 0.14.0 **不为 `voice_families` 新增 JSON Schema 或构建器读取逻辑**：它是系列上下文文件里的可选项目级索引，由导演/评审手工核对。缺它不阻断构建，也不能被当成“已校验”。若将来要升级为硬合同，另立 schema 与测试，不让构建器悄悄读一个未声明的文件。
- 每集 `voice_profiles` 从族里的 base 派生；若本集需要年龄/伪装/设备变体，写 `variant_of` + `scope`，不改 base。
- 系列上下文只提供稳定身份，不替本集决定每条台词的 `delivery`；本集情绪仍由导演设计。
- 没有系列上下文时，单集内仍必须遵守“一角色一语言一 base”；不能因为项目只有一集就允许两个基础声线。

## 2. 对白的六种发声方式

`dialogue_lines[].vocal_mode` 必须逐条声明。它们决定画面该不该有口型，以及提示词用哪种句式。

| `vocal_mode` | 含义 | H3 写法 | 画面要求 |
|---|---|---|---|
| `on_screen_dialogue` | 画面内人物直接说话 | `The woman (S1) says in a low, restrained voice: <d>[Chinese] …</d>` | 脸部可读，嘴部与台词同步 |
| `off_screen_dialogue` | 当前空间里的人物在画外说话 | `A man (S2) calls from the corridor beyond the closed door, his voice approaching from outside the frame: <d>[Chinese] …</d>` | 写明声源方向；说话人不进画面，不给 `<Subject>`（除非有资产定义） |
| `voiceover` | 旁白 / 内心独白 | `The woman (S1) says in an off-screen voiceover: <d>[Chinese] …</d> while her lips remain completely closed.` | 对应画面人物必须闭嘴；**不得**写成口型对白 |
| `device_playback` | 电话、喇叭、录音、电视、对讲 | `The phone speaker (S1) crackles with a filtered voice: <d>[Chinese] …</d>` | 写明设备与滤波质感；画面人物不因此张嘴 |
| `singing` | 人物歌唱 | 说话人 ID + `<d>[Language] 歌词</d>`，写明演唱方式 | 与表演、口型一致；歌词逐字保留 |
| `group_vocal` | 多人同时发声 | `(S1,S2)` 复合 ID，写明是同步还是重叠 | 每个人的口型都要有依据 |

**画外对白 ≠ 旁白。** 前者是剧中人物在当下空间说话、只是没进画面；后者是独立的叙述声音。两者混用会让 H3 给不该张嘴的人加口型，或让旁白变成现场台词。

### 2.1 心理活动、私人独白与叙事旁白

先由导演判断观众需要知道什么、剧中谁知道什么。原著心理活动不自动转为现场对白；只有明确的改编决策才能改变其表达方式及信息释放对象。无声心理戏不建台词事件；有声内心独白与叙事旁白均使用现有 `voiceover`，无需新增 vocal_mode。

- **私人内心独白**：声音属于思考者，通常复用该角色的基础 Voice Profile；音色不因进入内心而另造，情绪与节奏走 delivery。只有观众听见，当前场景其他人物没有收到这句话，不能因此知悉秘密、回答独白或抢口型。对手仍可观察思考者真实可见的行为。
- **回忆性自述、第三人称叙述**：同属 voiceover，但叙述者由母稿明定，使用真实声明的 speaker/voice_profile；不凭画面出现的人推定声音归属，不为画外叙述者虚构 Subject 或画内声源。叙述时间与当前画面时间可不同。回忆场景里真实发生的对白仍按当时的画内/画外声处理。
- **自言自语、低语、梦话等真实发声**：按实际画内或画外对白设计，不以低音量或无人回应冒充 voiceover。若剧情确有读心等特殊听觉机制，必须在母稿明定谁能感知及如何反应，不得由模型自行增加。
- **可见表演与声音共钟、不同轨**：沿用 Scene 的 dialogue_events（line_id、character_id、start/end）与 performance_events、reaction_events、sound_events、camera_events。台词唯一正文在 dialogue_lines.text，声效/声床不重复生成这句台词；自然鼻息、吞咽、凝视、手部与呼吸变化由表演轨设计。私人独白期间思考者在画面内时嘴唇自然闭合，无与文字同步的唇舌/下颌发音；其他人物也不得无依据地承担这句口型。不能把“闭嘴”扩张成全身冻结或禁止正常生理动作。真实对白与独白先后出现时，只在相应时间窗分别约束口型，不能全段无条件闭嘴。
- **摄影与连续性**：选择让观众获得新信息的构图，可见表情、手部动作、对手观察或有依据的画外覆盖均可；不强制推进或正脸。独白停止后保留实际表演残留、身体支撑及空间位置；切镜不重置知情状态。使用既有 handoff 与声音交接，独立 Job 在自然句界安排，跨 Shot 依现行 H3 语法，不声称跨 Job 声音自动延续。时长依据可读语速、停顿和表演所需时间，不按词数或固定秒数填充。

H3 正文写法及音色绑定示例见 `skills/h3-multimodal-prompt/references/sound-and-language.md`。闭嘴等为模型可执行描述，非已验证的硬口型开关；实际效果由 film-review 核查。G2/G3 比较母稿与提示词的声音归属、听觉权责及时间窗，不用固定词表代替判断。

### 2.2 演绎（delivery）

每条台词另写 `delivery`：`emotion` / `intensity`（low/medium/high）/ `pace`（slow/measured/fast）/ `breath`（controlled/audible/labored/held），需要时加 `volume`（whisper/low/conversational/raised/shout）与 `articulation`。

同一句“我知道你一直在骗我”，四种导法必须是四条不同设计：

| 设计 | vocal_mode | delivery | 画面 |
|---|---|---|---|
| 正面压低声线 | on_screen_dialogue | restrained anger / low / slow / controlled | 近景，嘴部同步 |
| 背对镜头说 | on_screen_dialogue | 同上，但脸只给侧后方 | 肩部与侧脸可读，口型不完全可见也要写清 |
| 她不说，由内心旁白说 | voiceover | 疲惫 / low / slow / held | 她闭嘴 |
| 电话里传来她的录音 | device_playback | 电话滤波 / low / measured | 本人不在场或不发声 |

### 2.3 人物—对白—视线—空间五维关系

每句对白在 `dialogue_lines[]` 中按五个维度声明，不得由脚本自动推断：

| 维度 | 字段 | 含义 |
|---|---|---|
| Speaker | `character_id` | 谁在说话，必须对应角色资产 ID；对白事件 `character_id` 必须与之一致 |
| Addressee | `addressee_character_id` | 对谁说话；单人对话写明确目标角色，群体发言写主要受众，旁白/内心独白为 `null` |
| Listener | `listener_character_ids` | 实际听见这句话的角色；不含仅同场但不知情的人 |
| Gaze Target | `gaze_target_character_id` | 说话者实际看向谁；不自动等同于 Addressee，不同必须有 `gaze_exception_reason` |
| Blocking | Scene `blocking.initial_positions` / `state_timeline` | 每人世界位置、朝向、距离、支撑、镜头左右关系；跨 Shot/Job 继承 |

- **旁白/内心独白（voiceover）**：不设画内受话者、不设画内听者、不产生错误视线目标；不知道秘密的角色不能因此成为受话人或反应主体。信息差必须保留，除非剧情明确让某人听见或发现。
- **Dialogue-Blocking Reconciliation**：每个 Scene 使用统一对话账本，CLI 校验台词角色存在、受话者存在、听者不越界、视线有依据、左右/正反打/占位与 Scene 状态继承一致；`drama_timeline.scene_dialogue_ledger()` 按 Scene 时钟输出每个事件的五维关系和继承到的 Blocking 快照，未变化的状态不逐镜重复。
- **听者反应**：听者反应必须由实际听见者触发；不参与对话的人只观察，不无依据地承担口型或情绪反应。
- **跨 Job 交接**：切镜/切 Job 不能重置人物关系、左右站位或知情状态；需要变化时在 `blocking.state_timeline` 与导演事件中写明变化依据。
- **剧本前置审读**：导演拿到剧本先分析人物身份关系、每句真实说话人、受话人、谁知道/不知道、谁主导/谁旁听、谁应有/不应有反应、空间关系如何服务剧情；不能等到分镜阶段才发现人物关系错位。

## 3. 声音事件（sound_events）

`scene_timeline.sound_events` 记录“某一刻发生了什么声音、由什么触发、从哪儿来”。它不是 `shot.sound_relation` 那句自由文本的替代品，而是可追踪的事件。

| 字段 | 作用 |
|---|---|
| `event_id` | `SND-*`，可被表演、机位、反应事件引用 |
| `start` / `end` | Scene 时钟秒；Job 内由编译自动换算 |
| `category` | footstep / prop_foley / impact / environment_event / human_nonverbal / diegetic_music / device_sound / transition_sound |
| `source` | 物理发声体：鞋底、门轴、玻璃、手机扬声器、喉部 |
| `trigger_ref` | 与哪个动作 / Beat / 道具事件同步（`ACT-*`、`SC01-BEAT-01`、`BLK-*`） |
| `spatial_position` | 画内、画外左/右/后、头顶、设备 |
| `distance` | near / mid / far / off_screen |
| `acoustic_character` | 干声、室内混响、隔门闷响、电话滤波 |
| `sync_requirement` | action_sync（必须与动作同一刻）/ event_sync / ambient_only / continuity_only |
| `continuity` | one_shot / sustained / fade_in / fade_out / carries_across_cut |
| `level` / `purpose` | 前景/中景/背景；这条声音为什么存在 |

判断标准：**没有触发源的声音不写。** 脚步声要对应脚掌落地，门轴声要对应门开始转动，玻璃破碎要对应撞击瞬间。声音可以先于画面出现（预示），但必须在计划里写明它对应哪个即将发生的事件，不能只是“加点气氛”。

### 3.1 战斗与特效的声音派生（可选）

有 `combat_events` 或 `vfx_events` 的 Scene，声音由事件派生，`trigger_ref` 直接指向 `CBT-*` / `VFX-*` 或对应七轨事件：

| 事件/阶段 | 常见 `category` | `source` 写物理发声体 |
|---|---|---|
| 蓄力/聚能（`preparation`） | `prop_foley` / `device_sound` | 兵刃嗡鸣、能量充能、机械伺服 |
| 位移/冲刺（`drive`） | `footstep` / `prop_foley` / `environment_event` | 蹬地脚步、衣料猎猎、风压、推进器 |
| 接触/格挡（`contact`） | `impact` | 金属碰撞、护甲受击、地面受击 |
| 机甲挥击/炮击 | `device_sound` / `impact` | 液压关节、金属刮擦、炮口爆响与后坐 |
| 环境破坏（`impact`/`recovery`） | `environment_event` | 墙体碎裂、玻璃雨、碎石落地 |
| 战斗结束余声（`recovery`） | `environment_event` / `prop_foley` | 余烬、滴水、尘土落定、兵器入鞘 |

- **对白优先**：`audio_direction.mix_hierarchy` 默认对白清晰优先，战斗音效与配乐不得随意盖过正在说的话；若导演要让爆炸/打击打断台词，写成明确的时间点决定。
- **音频路线按事件能力选**：H3 原生（`audio_production_plan` 中逐事件 `h3_native`，对白与拟音同出）与外部拟音/音效分轨（`moss_sfx` / `external_asset` / `audio_lock` 等已声明且验证的路线）都是合法路径；不强制统一音频引擎，也不假设前一 Job 自动继承声音。`audio_strategy` 仅保留为旧计划显式接口，不再提供静默默认值。
- **克制形容词**：写发声体、远近、持续时间与物理结果，不用 `deafening` / `blistering` / `explosive` 等夸张词代替。

## 4. 场景声景（audio_direction）

声音事件管瞬间，`audio_direction` 管整场结构。

| 字段 | 内容 |
|---|---|
| `ambience_beds` | 持续声床：空调低频、雨声、室内底噪、街道远景；写起止与连续性 |
| `diegetic_music` | 人物听得见的音乐：收音机、舞台、手机外放；写声源 |
| `non_diegetic_score` | 观众配乐：进入点、退出点、发展弧（渐强、留白、骤停） |
| `acoustic_space` | 空间声学：混响多少、门外的声音从哪个方向来 |
| `mix_hierarchy` | 谁在最前：默认对白清晰优先，音乐与环境声不得盖过台词 |
| `silence_policy` | 什么时候允许静下来，为什么 |

一场地下室审讯可以这样定：空调低频持续、房间轻微混响、人声靠前清晰、道具碰撞短促、配乐缓慢推进、关键台词前后短暂降低配乐、门外声音始终来自人物背后。这些在场景阶段决定，不能等写提示词时临时发明。

**画内音乐与观众配乐不能混写。** 收音机在响，属于 `diegetic_music`，写在主描述；只有观众听到的配乐才进 `non_diegetic_music`。把剧中音乐写进 `non_diegetic_music` 会让它从画面里消失。

## 5. 与时间轴的关系

声音事件写在 `scene_timeline.sound_events`（Scene 权威时钟），与 actor/performance/dialogue/reaction/camera/composition 六轨共用同一套秒数。Job 内的时间由代码换算：`t_Job = t_Scene − t_JobStart`，超出窗口的事件被裁掉，跨窗口的事件在两侧各保留一段并标 `carries_across_cut`。

到 H3 正文时：

- 切镜点、关键的音画同步点写 `MM:SS.mmm`（`[Shot 2] At 00:03.500, …`）。
- 连续动作与声音用自然语言按顺序写，不必给每个音效都标时间码。
- 声音的先后关系必须可读：先脚步停、再门后出声、再屏息；不能把三个声音并列成一句没有先后的清单。

## 6. 跨 Job 的声音连续性

**尾帧续接只续画面，不续声音。** 上一段真实生成的音频不会自动进入下一段；下一段是重新生成的。因此：

1. 一句台词原则上不跨独立 Job 拆开；连续对白尽量安排在同一次生成内。
2. 必须跨 Job 时，在自然停顿处切（句号、换气、反应结束），不让下一段接着猜上一段没说完的句子。
3. 同一提示词内部跨镜头的对白用 `<scenetrans>`；视频结束截断对白用 `<cutoff>`。两者都不适用于两个独立 Job 之间。
4. 有声场延续时，相邻 Job 的 `handoff_out.audio` 与下一个 Job 的 `handoff_in.audio` 写同一份状态，记录：谁还在说话/说完了、环境声床是否延续、音乐处于什么状态、画外声源方向、音量与音色层次。**没有延续就不写 `audio`（留空）**——不要为了凑字段编一段“延续”，也不要只在一侧写。
5. 需要沿用前一段音色时，用经过确认的音频参考（`<Audio N>` + `reference` 关系），不要假设画面连续会带来声音连续。

机检只做一件事：前一个 Job 声明了 audio、后一个 Job 的 audio 却对不上时，记一条不阻断的提示 `N_AUDIO_HANDOFF`。字段是可选的；某段确实没有环境声，就不要编造空调声、风声或房间底噪来填 `ambience_beds`。
6. 一句台词只交给它“开始”的那个 Job。编译器把完整台词文本发给台词起点的 Job，跨越切点进入下一 Job 时只给 `line_id` 并标注不要重说；需要跨段就回导演层重切停顿，而不是让两段都念完整句。

## 7. 写作顺序（与画面同一条时间轴）

1. 先读剧本做戏剧关系审读：标出每一处发声，以及每句的 Speaker / Addressee / Listener / Gaze Target / Blocking；谁知情、谁不知情、谁应有反应。
2. 做声音选角（Voice Casting）：为每个发声角色建立唯一 `voice_profiles`（base/variant），确认身份状态、试音样本、provider/model 版本与试音验证；完成 `audio_production_plan.voice_profiles` 逐角色路线。
3. 逐条补 `vocal_mode`、`delivery` 与五维对白关系；把“说什么”“对谁说”“怎么看”“怎么站位”和“怎么说”分开。
4. 在 `scene_timeline` 上排对白与声音事件，标触发源；同步排表演、听者反应与 Blocking 状态变化；为每个声音事件写 `audio_production_plan.dialogue_events` / `sound_events` / `music_events` 的路线与时间策略。
5. 定 `audio_direction`：声床、画内音乐、配乐、空间、层次、静默策略；环境/音效/音乐独立决定制作路线。
6. 分 Job 时检查：一句台词不得被切在不自然位置；跨 Job 台词 `continuity_scope` 不能是 `job`；声音事件落在窗口内；音频交接写成同一份状态；Blocking 与知情状态跨 Job 继承。
7. 写提示词前运行 `audio direct --project P` 与 `drama_timeline.dialogue_relation_errors(plan)`；确认无 `NEEDS_AUDIO_DESIGN`、未验证能力阻断、路线冲突和五维关系错误。写完提示词再自查：每个声音都有来源，每个画外音都说明了方位，旁白没有口型，配乐没有替剧中音乐说话。

## 8. 常见错误

| 错误 | 后果 | 正确做法 |
|---|---|---|
| 未写声音设计就默认 `native_av` | 导演没有做声音规划，固定声线无法交付 | 显式写 `audio_production_plan` 逐角色/逐事件路线；无声需求写 `mode: none` |
| 只靠一句“角色不要搞错”防止错配 | 台词可能分配给错误角色、面对错误人物或站到错误位置 | 五维声明 Speaker/Addressee/Listener/Gaze/Blocking + Scene 账本 + CLI 对账 |
| 只写“紧张的音乐”“沉重的脚步声” | 无来源、无触发、无空间，H3 只能自由发挥 | 写发声体、触发动作、方位与质感 |
| 旁白写成普通对白 | 画面人物被加上口型 | `says in an off-screen voiceover` + 嘴唇闭合；五维中不设画内受话者/听者/视线 |
| 电话台词不写设备 | 声音变成画内人声 | 写明 phone speaker / filtered |
| 对白、音乐、环境声三层混在一起 | 台词被盖住 | 对白在主描述最前；声景与配乐分字段 |
| 跨 Job 假设声音自动延续 | 剪辑后音乐换调、环境声重置 | 写 `audio_handoff`，必要时用音频参考 |
| 同一角色每个 Job 重写一份“差不多”的英文声线 | 声线漂移，听起来不是同一个人 | 固定 `voice_description` 逐字复用，`description_hash` 校验 |
| 把 `<Audio N>` 当整段音频复制 | 参考音频原台词被带进新剧本 | 音色参考写 `reference`；整段复用才写 `fully_copy` |
| 把音色参考当成逐字锁定 | 台词内容/时间不受控 | 固定台词用独立 TTS 或实测验证的音频锁定 |
| 给同一角色建两个基础 Profile | 模型/执行层不知道用哪个声线 | 一个 base；语言/年龄/伪装用有 scope 的 variant |
| 整段静音却没有设计 | 观众读到的是空白 | 要么写明静默的戏剧作用，要么给出真实声床 |

## 整集制作
整集制作先完成 `audio_production_plan`，再运行 `audio produce --project P` 预览。对白定时前先选 `--backend index`，定镜后复核每个事件的 production_prompt、时长和续播范围，再按需选 `moss`、`ace`。仅获授权后追加 `--execute`。失败时保留已完成候选，修复来源后重跑。试听确认并绑定后才能进入终混。详见 USAGE.md「整集声音调度」。

普通敲门、脚步、夜间底噪无需外部制作时可写声音设计，但必须显式选择 `h3_native`；仅需独立替换、精确对点或跨场连续时才写 `external`/`moss_sfx`/`ace_music` 路线与 `production_prompt`。选独立对白不等于委托模型制作其他声音。整轨替换前检查 `check_final_mix` 项，未绑定声音会丢失。

需原创主题曲或配乐时查根目录 references/ace-music.md，委托 production_prompt 和可选 production_lyrics。
