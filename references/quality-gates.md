# H3 Dance Quality Gates

A segment should not be compiled into a final H3 prompt until all relevant gates pass.

## A. Input/reference gate

- [ ] Every image/audio/video has an explicit role.
- [ ] User-assigned reference authority is respected.
- [ ] No conflicting identity, outfit, background or lighting description is introduced.
- [ ] No nonexistent Picture/Video/Audio/Subject label is used.

## B. Music-evidence gate (only when audio exists)

- [ ] BPM has an evidence/confidence status; half/double-time ambiguity checked.
- [ ] First-downbeat phase checked.
- [ ] Rubato is not forced into a regular grid.
- [ ] Onset and RMS are used for their different purposes.
- [ ] Lyrics/SRT are verified before song cuts.
- [ ] Drum events come from actual detection and have confidence; no beat-grid fabrication.
- [ ] Global, local and relative-beat time values are not mixed.

## C. Choreography gate

- [ ] A persistent style engine is identified.
- [ ] Motion chains are sourced from the current library where possible.
- [ ] Every chain has entry/exit states and the ten required elements.
- [ ] Each time window contains a complete achievable action result.
- [ ] Support, weight transfer, force direction, peak, inertia and recovery are physically credible.
- [ ] Rotation/Hero budget and repeated-movement check pass.
- [ ] Props, costumes, footwear and floor-contact constraints are respected.
- [ ] Dance continues where requested; no idle walking/standing filler.

## D. Camera gate

- [ ] Every view has physical placement, height, distance, side and optical target.
- [ ] Every move has physical path, trigger and end framing.
- [ ] No degree-label shortcut is used.
- [ ] Camera movement shares the dancer's absolute timeline.
- [ ] Camera arrives at the action peak and recovers with the dancer.
- [ ] Static means genuinely locked; no decorative movement.
- [ ] No repetitive orbit, push-pull, random shake or camera bob.

## D2. Creative-decision gate (mandatory consideration, optional execution)

- [ ] `task/creative_decisions.json` exists and passes `tools/check_creative_decisions.py`.
- [ ] Every segment boundary has both a transition decision and an AddGuide decision, each with a real reason.
- [ ] All five families are present: boundaries / reference_frames / visual_effects / lora / workflow_capability.
- [ ] Declined options (`not_use`) state why, not just "not needed".
- [ ] Full-body continuation, local-detail relay, visual consistency and AddGuide guide frames are recorded as different purposes.
- [ ] Effects marked `use` have an implementation path; unsupported effects are recorded as `unsupported`, not mimed in prose.
- [ ] LoRA `use` is user-confirmed and points at `lora_decision.json`; strength never lives in this record.
- [ ] No boundary chain exceeds 3 consecutive AddGuide segments.
- [ ] Every `needs_user_confirmation` item is resolved before G6 sign-off.

## E. Segment gate

- [ ] Segment duration is within the applicable limit.
- [ ] Song cuts do not cut lyrics.
- [ ] Each segment has correct source-global range and local clock.
- [ ] Music does not restart; beat phase does not reset.
- [ ] In-state matches previous out-state; no neutral reset.
- [ ] Segment prompt is self-contained.
- [ ] Segment ending and next opening are explicitly linked.

## F. H3 syntax gate

- [ ] Correct mode: T2VA / I2VA / FL2VA / L2VA / Ref2VA.
- [ ] Exact field names and order; no unofficial hybrid.
- [ ] Exact tag case and spacing.
- [ ] `[Shot 1]` has no timestamp; later times strictly increase.
- [ ] `fully_copy` vs `reference` audio relationship is correct.
- [ ] English executable prompt body; original lyrics/dialogue only where requested.
- [ ] No lip-sync for ordinary dance unless explicitly requested.
- [ ] No unresolved placeholders, chain IDs or Chinese planning notes in the H3 prompt body.

## G. Final creative check

- [ ] One clear primary choreographic idea per segment.
- [ ] Segment variation matrix avoids repeated signature moves.
- [ ] Face/body readability is appropriate to the chosen framing.
- [ ] No clone/double, extra dancer, unintended props or background drift.
- [ ] The output is physically readable and can be judged against explicit action completion criteria.
