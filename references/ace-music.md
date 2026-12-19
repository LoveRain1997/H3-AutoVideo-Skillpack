# ACE Music V1 Flash 音乐制作

依据 [官方提示词指南](https://github.com/ACE-Music/ACE-Music-V1-Flash/blob/main/docs/PROMPTING.md) 和本地 acemusic 0.3.2 CLI。以下示例均为原创，按任务挑选。用户已有母带且只要编舞时直接进入 music-analysis。

## 从需求到声音

只要歌词时交付歌词即止。只要提示词时交付 caption 与可选 lyrics。要生成歌曲时确定演唱语言、叙事人称、记忆点和时长。只要纯音乐时描述中明确 instrumental，省略歌词参数。用户没指定的编曲由导演作出选择并简述依据。不要让用户填写底层参数。

caption 优先用具体英文听觉描述。写明流派、声音质感、主导乐器、鼓组与律动、能量转折、空间和收尾。用可听见的演奏与制作方式表达情绪，不靠艺术家名字或一串否定句。歌词按实际演唱语言，一行一个能唱完的短句。方括号标段落，可在短横线后写编曲动作。和声可用圆括号，重复副歌要重写歌词。控制描述与歌词合计在 4096 字符内。速度、拍号、乐句切点只是目标，需核对实际结果。

## 正向示例

**舞曲或舞蹈 MV**。Mandarin electro pop, 124 BPM in 4/4. Clear female lead, steady four-on-the-floor kick and elastic synth bass. A restrained verse opens into a bright chorus with handclaps on beats two and four. Finish on a clean downbeat.

```text
[Verse 1 - Close vocal]
天台的风 吹乱了发梢
我把昨天 折成一只鸟

[Chorus - Wide synth chords]
向着光 跳到天亮
让心跳 点燃整座广场
向着光 跳到天亮
我就是 自己的方向
```

**高燃战斗**。Instrumental cinematic drum and bass. Low cellos pulse under tight breakbeats. Brass answers in short rising phrases, then full taiko accents land on the final charge. End with a single dry hit.

**煽情告别**。Instrumental chamber score. A felt piano leaves long spaces between notes. Solo cello takes up the melody after the farewell, strings swell once and settle into a quiet suspended chord. Keep the centre open for dialogue.

**游戏探索**。Instrumental nocturnal fantasy exploration, gentle 6/8 pulse. Muted harp and bamboo flute exchange a four-bar motif over a soft drone. Return to the opening harmony and texture at the end. 试听循环接缝，必要时先剪接处理，浏览器 loop 只保证重复播放。

**看图配乐与歌曲封面**。把画面中可见的空间、材质、运动、人物关系转成音色、混响与速度。例如雨夜空站可用稀疏电钢琴和远处金属打击。ACE 接收文字，不把图片路径当音频输入。反向制作封面时从已选歌词和段落取一个主体、一个动作、一处环境，按 IMAGE_GEN.md 的现有绘图流程另行生成。只要封面时不启动 ACE。

## 执行与交接

P 是工作目录。使用 USAGE.md 的 ACE 命令。默认预览，用户授权后生成。先确认音频可解码、时长、实际演唱、歌词遗漏、重音、结尾与使用范围。候选不自动批准。正式使用时登记 music 并保留原始音频、歌词与输入。候选版更换 seed，避免覆盖。

- 舞蹈：用户要求一条龙时，在同一工程使用选定母带与实测分析结果继续 music-analysis → dance-director → 编舞与镜头 → 构建。逐句对齐，确认真实鼓点，不直接拿标称 BPM 切段。视频生成需在授权范围内。
- 短剧：明确要配乐才设置 production_prompt，主题曲或画内演唱可加 production_lyrics。确认后绑定 audio_asset_id。画外配乐可避让对白；不把歌当角色试音。
- 游戏：按场景状态复用 bgm_file，过场音效使用 sfx_file。切换时复核循环点、读档和音量。仅指 Web Launcher。
