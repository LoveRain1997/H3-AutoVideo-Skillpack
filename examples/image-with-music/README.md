# image-with-music 示例（音乐+可选歌词）

- `cuts_manifest.example.json`：audio-lyric-splitter 产出（meta 节奏网格 + 每段
  beats 节奏点 + lyric_events 字位）；歌词可选——无歌词时 lyric_events 为空，
  按 BPM/间奏结构分段。
- `segment-plan.example.json`：段计划（beats/字位 → 编舞卡点；handoff 三件套衔接）。
- 下游：h3-multimodal-prompt 写每段提示词（`<Audio 1>` 标签 + 字位/节奏点入文），
  python-script-generator 生成 project.json 并用 runner/run_all.py 执行（段 audio_file 即上传音频）。
