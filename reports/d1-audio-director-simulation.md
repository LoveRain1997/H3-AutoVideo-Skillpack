# D1 声音导演决策树模拟测试

日期：2026-12-23  
范围：只验证导演决策，不启动 TTS、H3 或 Tela，不修改当前短剧项目。

## 测试方法

按 `skills/drama-director/references/audio-direction.md` 的声音导演决策树，对三个剧本先做角色声线选角，再逐声音事件决定路线，最后用 `tools/audio_decision.py` 校验是否显式、可执行、无静默默认。每个案例都检查：

1. 是否主动为需要固定声纹的角色选择 `index_tts`（或经验证音色参考），而不是滑向 `native_av`；
2. 是否把可控语言内容与即时身体声音分开；
3. 是否识别跨 Job 台词并拒绝 `continuity_scope=job`；
4. 是否把未验证的 `h3_voice_reference` / `audio_lock` 留在 `UNVERIFIED`，不伪装成 `SUPPORTED`。

## 案例一：30 秒单人爽文短剧

**设定**：主角一人贯穿 3 个 Job；有 2 句逐字关键台词（分别落在 JOB-01、JOB-02）；大量冷笑、呼吸、放下文件的动作声；无配乐。主角是贯穿全片的核心身份，声纹稳定是交付条件。

**导演决策**

| 声音事件 | 决策 | 理由 |
|---|---|---|
| 主角台词 LINE-001 / LINE-002 | `index_tts`，`strict`，`measured_audio` | 逐字台词、固定角色声纹；先试音冻结 Voice Profile |
| 呼吸、冷笑、衣料与文件声 | `h3_native` / 外部 SFX 独立决策 | 非语言即时身体声适合 H3 原生；文件触地可独立 SFX |
| 环境底噪 | `h3_native` | 单人空间连续，不要求跨 Job 锁声 |

**预期结果**：`strategy=mixed`；不存在静默 `native_av`；主角 Voice Profile 为 `VOICE_FROZEN`；台词跨 Job 时使用 `continuity_scope=scene` 或 `whole_work`，使用 `job` 会被 `E_AUDIO_CONTINUITY_JOB_SPLIT` 阻断。

## 案例二：多角色办公室冲突短剧

**设定**：林辰（主角）、苏总（主要对手）、王经理（旁听者，仅 1 句惊呼）；3 人同场，林辰与苏总各有多句对白，存在抢话；林辰与苏总的台词跨 JOB-01/02；王经理只在 JOB-02 有一句短反应。

**导演决策**

| 角色/事件 | 决策 | 理由 |
|---|---|---|
| 林辰、苏总对白 | `index_tts`，`strict`，`measured_audio`，`continuity_scope=scene/whole_work` | 主角与重要对手跨 Job 保持同一声音身份；逐字可控；抢话按实测时长编排 |
| 王经理短惊呼 | `h3_native`，`flexible`，`performance_driven` | 单句次要角色，不要求严格声纹，保留即时反应 |
| 林辰的压抑呼吸/苏总的冷笑 | `h3_native` | 身体表演声，不让 TTS 包办全部声音 |
| 环境空调与桌面碰撞 | 独立 `moss_sfx` / `h3_native` | 与对白路线解耦，按触发点安排 |

**预期结果**：`strategy=mixed`；同一 Scene 混合外部 TTS 与 H3 原生；当前 compose 若同一 Job 同时混用两类对白会明确阻断，要求按 Scene/Job 拆分，而不是静默把原生对白塞进强制音轨。

## 案例三：2 分钟多角色情感剧情

**设定**：母亲与女儿两个主要角色，跨越 6 个 Job；女儿有私人内心独白（voiceover）；母亲在 JOB-04 哭泣、喘息；贯穿配乐需要精确进点与结构控制；两人对白均有跨 Job 延续。

**导演决策**

| 声音事件 | 决策 | 理由 |
|---|---|---|
| 母亲、女儿对白 | `index_tts`，`strict`，`measured_audio`，`continuity_scope=whole_work` | 2 分钟多 Job，跨 Job 声纹与逐字台词优先；全片对白时间轴只制作一次 |
| 女儿内心独白（voiceover） | `index_tts`，`strict`，不设画内受话者/听者/视线 | 旁白/独白不依赖口型，不向剧中人物泄露 |
| 母亲哭泣、喘息、拥抱时的呼吸 | `h3_native` | 即时身体声音保留原生表演；与 TTS 台词分工 |
| 配乐 | `ace_music` 独立音乐事件 | 需要精确进点、长度和结构控制，不交给 H3 自由决定 |
| 环境雨声 | 独立 `moss_sfx` / 素材 | 跨场连续由声床与 continue_from_previous 管理 |

**预期结果**：`strategy=mixed`；角色声音身份独立于 Job；跨 Job 台词不使用 `job` scope；配乐与环境声不跟对白绑定同一策略；未验证的音色参考与音频锁定不会被采用。

## 结论

三个案例都通过了“先选角、后逐事件决策”的检查：导演会为需要固定声纹的角色主动选择 `index_tts` 并冻结 Voice Profile，为呼吸/哭泣/即时反应保留 `h3_native`，并能识别跨 Job 台词。决策验证已固化为 `tests/test_audio_decision_and_dialogue_relations.py` 中的自动测试；实际 IndexTTS 与 Tela 能力仍需真实最小化实测后再把对应能力从 `UNVERIFIED` 更新为 `SUPPORTED`。