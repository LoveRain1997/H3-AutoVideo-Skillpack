# H3 prompt reference — sound-and-language

> 原文按原章节号保留；跨章节引用查 [核心入口的章节表](../SKILL.md)。未加链接的仓库相对路径以 Skillpack 根目录为准。
## 7. Sound field separation

所有 H3 路线先分发声、听点与嘴部，再按当前模式写词。Ref2VA 的说话人标记 (S1)/(S2) 绑定已定义主体，实际开口的台词放在对应镜时位的 `<d>` 中。画外回应写声源和画内倾听者的呼吸、视线或动作变化；独白不借画内嘴型。唱句按实唱时钟，背景歌曲不分配给画内人。其他模式只用该模式支持的字段。音乐停顿、恢复和声音桥随动作落点描述，未授权的配乐提案不当作既定声音。

舞蹈与动作迁移仅在需要独立定位声音时写一次定时声音层：舞蹈写在 `task/reference-map.json` 的 `creative_direction.performance_events[]`，动作迁移写在 `master/transfer-plan.json` 的 `director_intent.performance_events[]`；字段为全片秒数 [start,end)、event_id、kind、source、production、lip_sync，按需加 character_id、text、delivery、listener、reaction。事件跨 Job 时查上下文里的 local 与续接标记，不重复起句。唱词沿用 singing_cues。短剧照用 scene_timeline，Galgame 沿用 Ren'Py 台词与语音绑定。

- native 交 H3 发声，必须保证原生音轨被保留。embedded 表示已在锁定音轨里，核对实物与绑定后才使用。需要看见同步发声时保留表演时间窗，另看成片确认。
- post 只向全片合并结果添加已确认的独立层，按 audio_asset_id、gain_db 对齐。后期层不让 H3 重说或重做音效，不提供可见口型同步。用干净底轨，不用叠录修正旧声。配音以 event_id 作 --line，用 character_id、voice_profile_id、reference_audio_id、language、text 与 delivery 对接既有 audio render 和 register；生成试听和确认登记仍分开。原声和音乐未实听时不得宣称对齐。

Three fields, three sources:

- Action-synchronous physical sound sits on the main timeline next to the action that makes it. A sound that happens on a visible contact (foot landing, door hinge, glass hitting the floor) is written at that moment, not only in the summary.
- Environmental ambience and physical sound fill `overall_soundscape`, 1–4 English sentences, one paragraph. Use `N/A` only when the user explicitly asked for complete silence.
- Audience-only score fills `non_diegetic_music`, 1–3 sentences, instrumentation + tempo + dynamic development, no abstract mood words. Use `N/A` when there is no audience score.
- Sound a character can hear (phone, speaker, TV, stage playback, radio) stays on the diegetic timeline in the main body. Only the audience hears the score.
- Every sound has a source: a user request, the location, or a contact that physically produces it — which is why the design writes the source, not just the sound.
- Dialogue stays foreground; ambience and score must not bury the line.
- When a Job ends on a hard cut or delivery trim inside music, write the fade into the score line itself: e.g. "from 03.800 to 04.400 the music fades down and is completely gone before the hard cut, leaving only wind and fence hum." A loud score tail running into the cut point can be misread as active speech by delivery-audio guards and can also mask the last line; resolve the score before the cut rather than padding a post-hoc fade.
- A voiceover the model already performs cleanly is kept as generated: do not lay an external voice track over H3 native voiceover by merely lowering the original vocal — the residual voice doubles the new line. To change only the words, either regenerate the prompt/Job or separate the original vocal cleanly before inserting the new take; the replacement track must not contain a second voice layer under it.

**Vocal modes decide the picture.** The director plan's `dialogue_lines[].vocal_mode` is authoritative:

| Mode | Body must say | Picture consequence |
|---|---|---|
| on-screen dialogue | `The woman (S1) says …: <d>[Chinese] …</d>` | face readable, mouth moves with the words |
| off-screen dialogue | `A man (S2) calls from the corridor beyond the door, his voice approaching from outside the frame: …` | speaker not in frame; voice direction stated |
| voiceover | `says in an off-screen voiceover: <d>…</d> while her lips remain completely closed` | the on-screen character's lips stay closed; never write it as lip-sync |
| device playback | `The phone speaker (S1) crackles with a filtered voice: …` | device named; no mouth movement caused by the device |
| singing | speaker ID + `<d>[Language] lyric</d>` + singing delivery | performance and mouth shape agree with the song |
| group vocal | `(S1,S2)` with `simultaneous` or overlapping delivery stated | each mouth has a visible source |

Official wording is fixed for voiceover (`says in an off-screen voiceover`) and for dialogue crossing a cut (`<scenetrans>` plus "continues seamlessly across the cut"); speech truncated by the video end uses `<cutoff>`. A `<scenetrans>` binds one prompt's shots; it never binds two independently generated Jobs.

### 7.1 Internal monologue without visible speech

A private thought is not an in-room whisper. Preserve the director's intended speech mode. Use the existing voiceover phrase and the actual Job speaker ID. Establish the visible performance before and during the line, and its residual state afterwards. Example excerpt for one Ref2VA Shot's detailed_description (not a complete prompt; substitute the actual subject and fixed voice_description from the plan, not a new invented voice):

```text
<Subject 1> remains supported in his established seated posture.
His eyes settle on the other character, then lower. His lips rest naturally closed.
In his established voice, <Subject 1> (S1) says in an off-screen voiceover:
<d>[Chinese] 张无忌……这一局，才刚刚开始。</d>
while his lips remain completely closed.
The internal voice is audible only to the audience, not spoken into the room.
His mouth and jaw do not articulate the words.
The other character cannot hear the thought and responds only to his visible behavior.
After the voice ends, his gaze steadies; his position and support remain unchanged.
```

At the first sounding line in each Job, copy the exact effective Voice Profile voice_description into the speech description; the example's “established voice” is an explanatory shorthand, not sufficient for final compilation. Keep delivery outside the <d> tag. H3 Native Performance First: copy only the stable acoustic identity into the fixed voice line (do not bake always calm/gentle/cheerful into it); write the current line's emotion, emotional shift, subtext, emphasis, pauses, breathing, volume/pace changes and visible facial/body reaction as a director-authored performance direction outside `<d>`, then let H3 perform it. `<d>` contains only the language tag and the actual spoken words. The same character may speak aloud before or after the thought: assign distinct actual time intervals and the appropriate vocal_mode, with ordinary visible articulation only during spoken dialogue. Do not impose a whole-Job mouth lock in a mixed scene.

Put the actual line once on the main description timeline, never again in overall_soundscape or non_diegetic_music. The soundscape may state the mix relationship and grounded ambience; score must not obscure speech. No actual audio input means no <Audio N> tag. For a narrator who is not the visible character, name the declared speaker without creating a visual Subject or forcing all visible mouths closed if other authorized dialogue occurs. If the thought is unvoiced, omit the <d> line and describe only the designed behavior and actual sounds. For T2VA/I2VA/FL2VA/L2VA the same semantic treatment goes in integrated_multimodal_description, not new fields. Use the actual timing and camera design; no compulsory push-in, echo, sound effect, or fixed action/word count. A directorial voiceover instruction does not guarantee generated lip closure.

## 8. Prompt language

H3 prompt body is English by default. The user's language is used for analysis and the Chinese production document. Original lyrics/dialogue keep their original wording inside `<d>` only when requested. The body holds directly executable English description; planning IDs and explanations stay in the production document.

