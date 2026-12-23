# H3 prompt reference — dance

> 原文按原章节号保留；跨章节引用查 [核心入口的章节表](../SKILL.md)。未加链接的仓库相对路径以 Skillpack 根目录为准。
## 6. Dance-specific prompt content

### 6.1 Boundary decisions: intent first, tool second

A boundary is a **director's decision about what the audience should see**, not a signal-processing result. Decide in this order; the tool follows the intent:

1. **Should the image be continuous?** Does the audience need to watch the same body state carry across the cut? Music continuity alone does not answer this — a line may still be singing while the director deliberately cuts to a low-angle close-up of a sleeve crossing the lens, revealing a new pose.
2. **What exactly continues?** Full-body weight/support/momentum, or only a local detail (wrist, sleeve edge, gaze)? State the carried element concretely.
3. **Which technique realizes it?** Default is an independent generation with ordinary early-frame references and an editorial transition. Only a genuinely uninterrupted shot beyond the locked engine's single-pass window uses that engine's real continuation path — ComfyUI **AddGuide** (the workflow's `MiniMaxH3AddGuide` receiving the previous segment's video), Tela **`windowed_long_video`** in the same Job. A local detail → Match Cut. A deliberate change of framing, viewpoint or mood → independent generation.
4. **Is it actually wired?** AddGuide is usable only when the real workflow exposes the guide input, the node is not bypassed, its `CONDITIONING` output reaches the active `BasicGuider`, and `project.json` `video_ref` feeds the previous segment's video into that chain. A prompt saying `continue directly` cannot replace that connection. `tools/final_format.py` blocks the decision/wiring mismatch.

**Music continuity is a reference signal, never a use condition.** A continuing lyric or phrase is material for the *artistic* choice; it does not by itself select AddGuide. **Choreographic theme continuity is not body-state continuity either** — a recurring figure-eight may legitimately return from a fresh setup.

AddGuide is a generation-control technique, not a transition design. Its single authoritative contract is `references/creative-decisions.md` §A/§B and `tools/final_format.py`; this section merely says how the decision reaches the prompt. Do not duplicate that contract here, and do not treat its budget as a quota: consecutive-use limits record a continuity pattern, not a target to fill.

**Workflow capability:** when the supplied workflow has no guide-frame input, every boundary is an independent generation and the opening Shot carries the transition through camera design (new observation side, lateral slide, short arc, level change or occlusion). Record it as `unsupported` in the decision file, not as a wordy prompt workaround.

**Entry mode by decision:**

| AddGuide | Entry mode | Opening Shot camera |
|---|---|---|
| yes | `CONTINUOUS HANDOFF` | hold or drift slightly; the carried pose bridges the boundary |
| yes, with identity/outfit reaffirmation | `VISUAL RE-ANCHOR + BODY HANDOFF` | gentle reposition that supports the re-anchor |
| no, opening segment | `INITIAL REFERENCE` | establish the world and both performers from `<Picture 1>` |
| no, new phrase | `REFERENCE RESET` | deliberate camera change |

**Writing the entry** — the first line of `detailed_description` states the chosen mode plus the concrete body state, before reference authority:

`CONTINUOUS HANDOFF: continue directly inside the same uninterrupted shot carried by S01's AddGuide video — both performers hold hands at chest height and are still leaning toward each other.`

`REFERENCE RESET: both performers start from the composition in <Picture 1>, facing forward in separate lanes.`

### 6.2 Other dance rules

Read the segment as a design, section by section:

- **Authority first**: open with reference authority and the target visual mode.
- **Engine and in-state**: state the persistent dance engine and the segment's in-state.
- **Body before labels**: write the segment's movement as executable, continuous body mechanics — where the weight is, what the hands do, how the spine travels, how one motion hands over to the next — fusing library mechanics, adaptations and original movement into the dance this segment performs. Library chain IDs stay in the composition for traceability; the body never needs one.
- **Beat-level action chain, not energy adjectives**: compile the already-designed `dance-composition` motions and storyboard `performance_events` into concrete timed body events: preparation → accent hit (which body part, direction, level) → rebound/recoil or deliberate hold → next action. Use the real segment clock (e.g. `0:01.200`) and measured beats; write a sequence of distinct body states when the music changes density. Words like “energetic”, “fast”, “dynamic” do not replace beat-aligned actions, and camera motion must not stand in for body movement. This is compilation only — do not invent new choreography, change phrase order, or patch missing choreography with extra adjectives.
- **Preserve contrast and momentum**: carry the designed contrast (sudden hold → rebound, anti-beat accent, direction/speed switch, partial-body isolation) as visible physical behavior; an outgoing brake or recoil can become the next action's preparation. Do not smooth away stops, rebounds, or changes of direction into one continuous flowing phrase unless the director designed it that way.
- **Identity comes from references; dance style gets its own block.** `<Picture N>` declares the visual source and its role; `<Subject N>` declares the subject and its preservation relation. Tempo, genre, dynamics and gesture character belong in a separate choreography block scoped to movement (`This style governs choreography and movement only.`); camera language stays in the camera block. Do not fuse movement-style labels into the Picture/Subject identity sentence, where they can be read as costume, makeup, hairstyle or era direction. Whether a particular style term is actually leaking into appearance is a render-based review judgment, not a fixed banned-word list: when it does, move it into the movement block or rewrite it as an observable movement quality. The style block sets tendency; the beat-level action chain still carries the executable choreography.

  Canonical separation (place the named blocks inside the active description field — `detailed_description` for Ref2VA, the integrated body otherwise — or use the workflow template's supported block names):

  ```text
  reference_authority:
  <Picture 1> — the sole visual reference for <Subject 1> and the complete scene. It defines the subject's identity, facial features, hairstyle, body proportions, clothing, accessories, and the original environment.

  subject_definitions:
  <Subject 1>
  The exact subject shown in <Picture 1>. Preserve the complete visual identity and appearance established by the reference.

  CHOREOGRAPHY STYLE:
  Real-time, genuinely fast cute K-pop fusion choreography. Use sharp, playful idol-style movements, crisp rhythmic accents, and clean, energetic transitions. This style governs choreography and movement only.
  ```

  Do not make the identity reference the performer clause of a fused style sentence (`<tempo/genre labels> performed by the woman shown in <Picture N>`).
- **Do not turn dancing into travel**: timed [Shot] body prose must preserve the actual movement phrase: initiation, weight/support, articulation, peak, recovery or deliberately carried state. Travel is a connective function, not a replacement for choreography. Cut on an intended event rather than repeatedly reset to a readable face. Describe camera/body relative motion; a matched-speed track is deliberate, not default. Keep identity and environment locked without suppressing intended body inclination or natural follow-through. Authorized effects only: use visible source, geometry, relative scale, trajectory, trigger, decay and subject/lighting interaction; do not add unrelated effects.
- **One clock**: body movement and camera trajectory share one absolute local timeline, so a camera change lands on the beat that caused it. Build the segment clock table from the storyboard and measured beats before writing; every action peak, cut and camera response uses an actual local time, never a placeholder such as `at the counted beat`. When storyboard `music_interval` / `performance_events` are present, use their times and descriptions as the primary evidence for the clock table and verify they match `motion_refs` in the composition; if they conflict, stop and send the defect back to the director rather than inventing a third timeline.
- **Design the frame around what must be read**: when footwork, a landing, a jump, a crouch or full-body displacement carries the phrase, write a full-body frame with the ground contact line and room below the feet; use a medium or close shot when the information is genuinely in the upper body. State positive framing anchors instead of relying on “do not crop” instructions.
- **Keep multi-performer lanes readable**: write each performer's lane and foreground/background layer, keep screen-side ownership continuous across the phrase and the cut, and stage close crossings one pair at a time (sequential pass or one passing behind). A deliberate side swap includes its visible crossing path, not an instant inversion after a cut.
- **Peak and recovery**: name the segment's main peak and its recovery explicitly; a window that ends mid-action ends there because that is the intended hand-off state.
- **Sustained density across the whole film**: the beat-level action chain must hold through middle sections, not only the opening and finale. Every segment needs its own readable peak, direction/level changes and camera response; do not let a middle segment settle into a fixed wide shot, simple arm swaying, standing recovery or long hold when the music is still driving. When a reference-assisted segment is built from reference evidence whose rhythm is weak or slow, keep its composition or motif but re-choreograph the body events to the measured beats instead of inheriting the slow pacing. A preserved wide or long shot still carries continuous weight shift/bounce and camera movement; reference fidelity is not a reason to keep the frame static. After the film is generated, check whole-film and per-segment activity; rewrite only the collapsed segment while keeping the reference shot structure of segments that already pass. A deliberate closing or emotional hold may sit below the whole-film activity level, but a middle segment must not collapse while the music still drives.
- **Outgoing state**: close with the exact outgoing physical state, except for the final segment.
- **Audio use**: when the segment has an `audio_file`, `<Audio 1>` is that complete pre-cut file, bound to `ref_audio_0`, used in full with no re-cut. When no `audio_file` is supplied, no `<Audio 1>` tag is emitted.
- **Vocal performance**: ordinary dance keeps mouth and voice out of the performance; `(S1)` and `<d>[Language]...` appear only for a requested vocal performance with verified lyric timing.
- **Lyrics as structure**: lyrics supply emotion and phrase structure; objects, scenery and props come from the reference authority.
- **Final check**: G1 (design readiness), G2 (per-batch independent audit) and G3 (whole-work consistency) remain mandatory and must be written to `task/prompt-audit.md`. `DANCE_PROMPT_COMPLIANCE_AUDIT.md` is an optional non-blocking craft aid when available; it is not a parallel approval gate and cannot replace G1/G2/G3. Write library chains as concrete visible behavior; keep camera moves on the body's timeline; claim audio/frame alignment only where the H3 17k+5 frame grid supports it. If the Rev.1.14 action library is unavailable in this environment, mark the audit as downgraded rather than claiming library-level choreography.

