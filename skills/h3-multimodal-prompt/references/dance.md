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
- **Carry the phrase through the edit.** Read `motion_windows` in the Job design. Use any authored `music_cues` on the Job clock. Write the action visible in `job_s`; `elapsed_motion_s` measures progress since the authored movement began. On `continues_in`, pick up its supporting foot, momentum, facing and partner response. On `continues_out`, leave the next phase to the next shot. Use `chain_timing` to understand the source, never as a second cue sheet. Let a deliberate reprise show what changes. Resolve turns from the actual starting pose and camera. Keep these planning fields out of H3 prose.
- **Time-aligned body events, not energy adjectives**: compile the already-designed `dance-composition` motions and storyboard `performance_events` into concrete body events at their intended times — whatever the director designed: accent hit, sustained movement, repeated motif, deliberate hold, slow phrase, or static presence. Use the real segment clock (e.g. `0:01.200`) and measured beats where they are the design source; write distinct body states only where the director designed changes, and do not add density, peaks, or actions to fill a beat. Words like “energetic”, “fast”, “dynamic” do not replace timed actions, and camera motion must not stand in for body movement. This is compilation only — do not invent new choreography, change phrase order, or patch missing choreography with extra adjectives.
- **Preserve designed contrast and momentum when the director chose them**: carry a designed sudden hold, rebound, anti-beat accent, direction/speed switch or isolation as visible physical behavior; an outgoing brake or recoil can become the next action's preparation. If the director chose a flowing, even, static, repetitive or anti-climactic phrase, preserve that instead. Do not smooth away stops, rebounds, or changes of direction unless the director designed a continuous flow, and do not impose contrast or rebound where none was designed.
- **Identity comes from references; dance style gets its own block when declared.** `<Picture N>` declares the visual source and its role; `<Subject N>` declares the subject and its preservation relation. Tempo, genre, dynamics and gesture character belong in a separate choreography block scoped to movement (`This style governs choreography and movement only.`) only when the director declared a movement style; otherwise omit the style block and let the timed body description carry the movement. Camera language stays in the camera block. Do not fuse movement-style labels into the Picture/Subject identity sentence, where they can be read as costume, makeup, hairstyle or era direction. Whether a particular style term is actually leaking into appearance is a render-based review judgment, not a fixed banned-word list: when it does, move it into the movement block or rewrite it as an observable movement quality. The style block sets tendency; the timed body description still carries the executable choreography.

  Canonical separation (place the named blocks inside the active description field — `detailed_description` for Ref2VA, the integrated body otherwise — or use the workflow template's supported block names):

  ```text
  reference_authority:
  <Picture 1> — the sole visual reference for <Subject 1> and the complete scene. It defines the subject's identity (including the face shown in the picture), hairstyle, body proportions, clothing, accessories, and the original environment. Never describe facial features or expression in words; reference the face as shown in <Picture 1>.

  subject_definitions:
  <Subject 1>
  The exact subject shown in <Picture 1>. Preserve the complete visual identity and appearance established by the reference.

  CHOREOGRAPHY STYLE (optional, only when declared by the director):
  <the director's chosen tempo feel, movement quality and gesture character>. This style governs choreography and movement only.
  ```

  Do not make the identity reference the performer clause of a fused style sentence (`<tempo/genre labels> performed by the woman shown in <Picture N>`).
- **Do not turn dancing into travel**: timed [Shot] body prose must preserve the designed movement phrase — its initiation, weight/support, articulation and any peak, hold, recovery or deliberately carried state. Static, sustained or repetitive phrases state the held body state and its intended change (including zero change); do not add movement just to satisfy a template. Travel is a connective function, not a replacement for choreography when the director wants dancing. Cut on an intended event; repeated reset to a readable face is not required. Describe camera/body relative motion; a matched-speed track is deliberate, not default. Keep identity and environment locked without suppressing intended body inclination or natural follow-through. Authorized effects only: use visible source, geometry, relative scale, trajectory, trigger, decay and subject/lighting interaction; do not add unrelated effects.
- **One clock**: body movement and camera trajectory share one absolute local timeline, so a camera change lands on the beat or event that caused it. Build the segment clock table from the storyboard and measured beats before writing; every designed action event, hold boundary, cut and camera response that the prompt declares uses an actual local time, never a placeholder such as `at the counted beat`. If the director designed a static or sustained passage with no timed events, state its start and end as one continuous state instead of inventing beats. When storyboard `music_interval` / `performance_events` are present, use their times and descriptions as the primary evidence for the clock table and verify they match `motion_refs` in the composition; if they conflict, stop and send the defect back to the director rather than inventing a third timeline.
- **Design the frame around what must be read**: when footwork, a landing, a jump, a crouch or full-body displacement carries the phrase, write a full-body frame with the ground contact line and room below the feet; use a medium or close shot when the information is genuinely in the upper body, or when the director intentionally chooses a partial view. State positive framing anchors instead of relying on “do not crop” instructions.
- **Keep multi-performer lanes readable**: write each performer's lane and foreground/background layer, keep screen-side ownership continuous where the director wants continuity, and stage close crossings one pair at a time (sequential pass or one passing behind) unless an intentional overlap is designed. A deliberate side swap includes its visible crossing path, not an instant inversion after a cut.
- **Peak, hold and recovery are design events**: if the director designed a peak, hold or recovery, name it explicitly; if the segment has no peak, do not add one for compliance. A window that ends mid-action ends there because that is the intended hand-off state, and a deliberate hold or static frame is a complete choice.
- **Density and activity follow the director's strategy**: performance density is an optional artistic choice, not a fixed quota. Pure dance, motif repetition, slow passages, static or held frames, long takes, anti-climax and simple movement can all be valid. Do not require every segment to have a readable peak, direction/level change or camera response, and do not rewrite a reference-assisted passage merely because its rhythm is slow or sparse. Reference fidelity may intentionally preserve the reference's pace, composition and motif; re-choreograph only where `director_intent.reference_inputs` and the director's decision authorize it. After generation, review against the declared intent and what the image actually achieves, not against a whole-film activity threshold.
- **Shot action load must stay executable**: check each timed shot against its actual duration before writing. If one short shot stacks several complete movement sequences (multiple full turns, jump/land/recover plus a secondary gesture plus repeated direction changes) or several separate camera reversals, trim, merge or split the beats and keep one readable dominant action with a clear entry and exit state. Simplify over-packed prose instead of adding adjectives, and do not compensate with repeated verbs or extra effects. This is a read-through check, not a fixed action-count or word-count gate.
- **Outgoing state**: close with the exact outgoing physical state, except for the final segment.
- **Audio use**: when the segment has an `audio_file`, `<Audio 1>` is that complete pre-cut file, bound to `ref_audio_0`, used in full with no re-cut. When no `audio_file` is supplied, no `<Audio 1>` tag is emitted.
- **Vocal performance**: ordinary dance keeps mouth and voice out of the performance; `(S1)` and `<d>[Language]...` appear only for a requested vocal performance with verified lyric timing.
- **Lyrics as structure**: lyrics supply emotion and phrase structure; objects, scenery and props come from the reference authority.
- **Review boundary**: Independent text review is optional. Judge timing and motion from the rendered clip.

### 6.3 Opening stance, real opening frame and storyboard lineart are different inputs

Do not collapse the ways a dance segment starts into "generate a lineart":

- **Text opening / direct prompt**: when ordinary wording and existing references already define the starting pose, write the entry stance and its first action directly in the segment timeline (for example, `The dancers begin in a low lunge at center floor, then rise into the first step on the downbeat.`). No image is required.
- **Opening Hero Keyframe / real first frame**: when the piece needs a real designed opening picture (identity, costume, real appearance and exact special opening pose), bind that real asset explicitly as `opening_hero_keyframe`; only use native `first_frame` when the selected workflow truly accepts a first-frame slot, otherwise use an explicitly declared soft reference. Do not generate a whitebox storyboard for the same opening problem.
- **Cinematic Storyboard Lineart (`lineart_keyframes`)**: a multi-panel neutral-proxy planning sheet for complex staging/camera/blocking, only when the director explicitly selected it. If explicitly bound into this Job as `camera_composition`, declare the actual `<Picture N>` with the fixed block `cinematic multi-panel storyboard and camera-blocking reference only`, scoped to the relevant `[Shot N]`: use its panels in reading order only for panel-to-panel spatial relationships, shot order and composition changes, camera position and camera-movement direction/intent, blocking, and action/position continuity across panels. It is not a first frame, not identity/costume authority and not a hard frame-by-frame timeline. Compile every actual shot boundary, time, camera move, body action and cut into the timed text from the director's `panels[]` and Shot timeline; never duplicate a conflicting camera or blocking design, and never assume H3 will reproduce panel timecodes or cut in sync with the sheet. Exclude the sheet's paper, panel borders, numbers, arrows, annotations and annotation colors unless the user explicitly requests a lineart-style final video.
- **Action Previsualization**: complex contact/joint/weight-state sequences stay with the action-previsualization mechanism; do not duplicate them as another lineart sheet unless a separate staging/camera planning need exists and the director explicitly declares both.

