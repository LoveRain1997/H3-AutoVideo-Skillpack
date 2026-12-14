# 提示词与音频合同（本 skill 唯一来源）

这十一条是仓库文档里没有、但每次出片都要过的合同。每条都写明真实错法和执行者；执行者不在，规则就不算存在。

1. **参考图是默认风格基线，不是白名单。** 图给的是"这一夜"：色、光、材质、衣料语汇、机位语感。正文写动作与关节顺序、重心、材质接触、机位与运镜、时间码、情绪视线；世界以此为基线，天气、雪、风、袖摆、光落点可以在基线内自然动，庭院可以自然延伸（更深的台阶、更暗的远处、更密的雪），这些都不算重绘。错法：把"图里没有"当成"不许出现"，于是列一张禁物清单——模型对否定语义弱，清单里的词反而会被请进画面。执行者：`check_face_lock`（只管脸）。
2. **脸和服装是身份，不是风格。** 身份永远照图，除非用户显式写 `USER-OVERRIDE — user requested: …`。错法：`pale skin, red lips, almond eyes` 这类重写把红点挤掉；`slouchy white mini dress`、`white off-shoulder sweater and pink wide pants`、`gold-heel sandal` 把整段换了装。执行者：`check_face_lock` + `check_invention` 的身份桶。
3. **音轨直驱，三处同源。** `VRGDG_MiniMaxH3AudioDrive.source_audio`、`136.ref_audios.ref_audio_0`、`CreateVideo/VHS_VideoCombine.audio` 必须是同一条真实音轨；模板里没有驱动节点时跑 `inject_audio_drive.py`（幂等）。错法：ref 接人声、成片另接一条，模型自己重唱一遍，口型乱且音色漂。执行者：`inject_audio_drive.py` + `check_audio_graph`。
4. **口型策略要写明。** 直驱段写 `VOCAL AND LIP PERFORMANCE:`（默认全程对口型）；确需闭嘴的段写 `MOUTH LOCK` 且 `Selected climax lyric: NONE`。两者不能同时出现。执行者：`check_lip_sync`。
5. **`<Picture N>` 数量 = 工作流 `ref_images.ref_image_*` 槽位数。** 少声明会被当无来源素材。执行者：`check_picture_slots`。
6. **授权模式只有一个主人：`task/style-contract.json`。** `style-locked`（外观逐项照图、正文不许出现图外元素）/ `style-guided`（默认；风格内可自由延伸，只锁身份）/ `free`（用户明确允许自由发挥，不做任何内容拦截，只留接线与哈希类事实检查）。`free_play: true` 视同 `free`。规矩是"用户放权，门禁就退场"，不是"永远按最严的来"。
7. **动作与镜头正文不许改写身份；其余按模式判。** 换装、改发型、遮脸：除 `free` 外一律 ERROR。道具、人群、特效、补光、持机、切机：`style-locked` 下 ERROR，`style-guided` 下只 WARN（风格内的雪、风、光影本来就可以动）。执行者：`check_invention`。
8. **段落声明画面不变量，不列名词。** 推荐 `THE FRAME KEEPS ITS LOOK:`（石、色、光方向照图，雪与布料可以在里面动）或 `WHAT IS ALREADY IN THE FRAME:`。`WHAT MUST NOT BE INVENTED:` 是 A/B 对照组专用形态，不作为默认：模型对否定语义弱，清单里的词反而会被请进画面（S05 的 `fallen toy` 就是这么来的）。名词清单（玩具、灯笼、人群、LED 墙…）留在 lint 的 `INVENTION_TOKENS` 里当复查探针。执行者：`check_ban_block`（仅 `style-locked` 要求）。
9. **改完提示词只走一条路。** 人写 `prompts/segNN.md`，然后跑工程的 `task/sync_prompts.py`：它把正文写进 `project.json` 的 `scenes[].prompt` 并刷新 `task/prompt-audit.md` 的“审计对象 SHA256”，跑两次结果一致。不要再手改 `scenes[].prompt`，也不要让任何生成器直接写 `prompts/`。执行者：`sync_prompts.py` + `check_digest`。
10. **每段 `inherit_from` 显式声明。** 不写就默认继承上一段，会把上一段参考灌进本段首帧。执行者：`check_ref_map`。
11. **首帧参考画幅与输出差 ≤3%。** 16:9 源图不得硬裁成 9:16 当首帧。执行者：`check_first_frame`。

另两条不是合同而是创作纪律，交给对应 skill：一镜一个主运镜、机位与运镜分离、禁 cm/degree 写进正文 → `skills/h3-camera-director`；同一动作链不得跨段重复 → `check_chains`。