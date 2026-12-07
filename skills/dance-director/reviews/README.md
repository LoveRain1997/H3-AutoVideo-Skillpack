# 舞蹈评审标准（Dance Review Rubric）

> 读 `core/quality/review-protocol.md` 先。这里只写舞蹈专业判断，不重复公共协议。

评审对象是 `dance-composition.json` + `storyboard.json` + 真实音频（若有）+ 参考图。**不得用动作条数、标签枚举、景别种数当结论**；这些只是事实，是否有效由评审说。

| 文件 | 判什么 | 主要 finding 维度 |
|---|---|---|
| [choreography-review.md](choreography-review.md) | 动作是否成立、是否忠实、身体机制 | `source_fidelity`、`body_mechanics`、`continuity` |
| [camera-review.md](camera-review.md) | 机位是否在物理上成立、是否有效呈现动作 | `camera_plausibility`、`camera_service`、`cut_logic` |
| [music-review.md](music-review.md) | 动作与音乐/歌词是否真的咬合 | `music_fit`、`phrase_structure`、`peak_alignment` |

音乐这一维**不设独立子评审、不重测音频**：拍点/切点/时长读 `task/time_contract.json` 与 `cuts_manifest.json`，评审只判数值对位与身体落点；重新解码音频属于重复测量，禁止。

八维打分见 `dance-quality-system/evaluation/scoring-rules.md`；交付线 80，见 `core/quality/quality-bar.json`。

## 评审必须回答的六个问题（逐镜/逐段）

1. 这个动作在原条目里是什么机制？现在还是不是同一个机制？
2. 重心与支撑脚说得通吗？换一个人/换一双鞋还做得出来吗？
3. 出态真的能接上入态吗（不是文字像，而是身体能接）？
4. 这个镜头在拍什么？它比上一个镜头多给了观众什么信息？
5. 切点为什么在这里？切在动作峰值还是动作中途，理由是什么？
6. 音乐这一拍的重音落在身体哪个部位？对不上时，是有意的对位还是没听见？
