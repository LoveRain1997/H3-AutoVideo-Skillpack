# H3 prompt reference — timeline

> 原文按原章节号保留；跨章节引用查 [核心入口的章节表](../SKILL.md)。未加链接的仓库相对路径以 Skillpack 根目录为准。
## 5. Shot and time syntax

**Performance detail must survive compilation.** When the director has chosen a micro-expression or emotional beat (from `references/human-performance-expression-library.md` or the director plan), the H3 body writes the visible facial/bodily process relevant to that beat in `detailed_description` — for example brow, eyelid, gaze, breath, lip line, jaw or muscle tension changing over the segment clock as the chosen performance requires. Never collapse a designed beat into an abstract label (`sad`, `happy`, `emotional`). Face and mouth may carry different emotions at the same time; keep that difference visible. Body mechanics and camera still share the same clock.

A label-only line such as `The woman looks sad and smiles gently` is not a compiled performance. It becomes, for example:

`Her smile gradually fades as her outer eyebrows lower and her gaze drifts away. Her lower eyelids become slightly red and swollen, while moisture gathers across her eyes without falling. She gently draws her lips inward and takes a restrained breath before raising her eyes again. A faint smile returns to her lips, although the sadness remains visible in her gaze.`

Use the director's chosen material to decide which details belong here; the example shows the level of specificity, not a fixed phrase to reuse. Reference-image authority is unchanged: never re-describe the person's face, identity or costume to manufacture an expression.

The segment has one clock. Cuts and camera moves both live on it.

**Before writing the body, build the segment clock table.** Copy the actual local times from the storyboard / action plan and measured beat manifest: `local time → body action / sustained state → camera response → cut (if any) → handoff state`. Every timed event with a specific onset uses a concrete time from that table; sustained, repeating or static states may be described across their actual range or the whole shot. Placeholder phrases such as `at the counted beat`, `on the next beat`, or `at the peak` never reach the final prompt. If a beat has no measured time, choose an explicit artistic time and state the action at that time—do not leave the timing to the model to infer. Do not invent a peak or new timed event to fill the table when the director chose continuity, repetition, stillness or a long take.

- `[Shot 1]` has no timestamp.
- Later `[Shot N]` entries begin with a strictly increasing cut timestamp inside the Job duration: `[Shot 2] At 00:03.500, the camera cuts to...`.
- **Official cut-time format is `MM:SS.mmm`** (`00:03.500`). New prompts use it everywhere. Older `MM:SS.hh` (`00:03.50`) and `N.NNs` (`3.50s`) bodies still parse, but one prompt batch may not mix families. `tools/final_format.py` reports `E_TIMECODE` / `E_SHOT_SYNTAX`; the rule is about the model being able to place the cut, not style.
- `[Shot 1]` never carries a timestamp, and the shot count must equal the Job's `shot_refs`. A Job is one H3 generation, not necessarily one shot.
- **Local coverage must carry the dance, not replace it.** When a shot cuts to a hand, foot, waist, torso or face, the body states the visible action or the intentionally held state and its time process — what the wrist/fingers/foot/waist/eyes are actually doing; if the design includes a start, peak or recovery, write that process; sustained, repetitive or still states are equally valid. Do not write only "the camera cuts to a close-up" or "the camera moves closer" and lose the designed content. When the director intends continuity, a local shot preserves action direction, speed, support and body state; an intentional jump, reset or new phrase can also be designed and declared.
- Local timestamps use the segment's own clock; global source timestamps stay out of the segment body (the exact `<Audio 1>` source window is declared in §4, not in the action timeline).
- The action and its camera response share one timeline and, where the design allows, one Shot description.
- A cut can be motivated by new visual information (subject, space, state, viewpoint, time), or by an intentional contrast: counterpoint, match cut, rhythmic repetition, jump cut, stillness or anti-climax. When a new shot is meant to read as changed, make the change visible in its own terms—different scale, angle, subject relationship, foreground, or newly revealed space; when the director wants an identical-scale/angle repetition, jump cut or matching cut, that too is valid. A framing change inside the same setup can read as camera movement, or as an intentional cut, according to the director's choice. When continuity is intended, preserve body direction, support foot and screen-side ownership across the cut; an intentional reset is also valid when designed.
- How a segment enters, and whether its boundary needs a camera change, is designed once in §6.1 and not restated per Shot.

高密度动作/特效/机甲/特摄镜头的逐镜写法（全局 Look Block、`Start state` / `Lens chain` / `Camera` / `VFX & impact` / `Hit / damage` / `Environment` / `Handoff` 标签块，仍按本节 `[Shot 1]` 与 `[Shot N] At MM:SS.mmm` 语法）见 [blockbuster-density.md](blockbuster-density.md)。

