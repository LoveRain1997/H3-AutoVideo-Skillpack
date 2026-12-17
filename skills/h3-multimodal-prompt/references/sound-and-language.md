# H3 prompt reference — sound-and-language

> 原文按原章节号保留；跨章节引用查 [核心入口的章节表](../SKILL.md)。未加链接的仓库相对路径以 Skillpack 根目录为准。
## 7. Sound field separation

Three fields, three sources:

- Action-synchronous physical sound sits on the main timeline next to the action that makes it. A sound that happens on a visible contact (foot landing, door hinge, glass hitting the floor) is written at that moment, not only in the summary.
- Environmental ambience and physical sound fill `overall_soundscape`, 1–4 English sentences, one paragraph. Use `N/A` only when the user explicitly asked for complete silence.
- Audience-only score fills `non_diegetic_music`, 1–3 sentences, instrumentation + tempo + dynamic development, no abstract mood words. Use `N/A` when there is no audience score.
- Sound a character can hear (phone, speaker, TV, stage playback, radio) stays on the diegetic timeline in the main body. Only the audience hears the score.
- Every sound has a source: a user request, the location, or a contact that physically produces it — which is why the design writes the source, not just the sound.
- Dialogue stays foreground; ambience and score must not bury the line.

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

## 8. Prompt language

H3 prompt body is English by default. The user's language is used for analysis and the Chinese production document. Original lyrics/dialogue keep their original wording inside `<d>` only when requested. The body holds directly executable English description; planning IDs and explanations stay in the production document.

