# Film-Type Triage and Camera State Machines

This reference is primarily for video reverse-engineering or when a supplied visual sample must be classified. Do not treat it as a mandatory style for every forward-created dance video.

Forward-design use: `skills/drama-director/SKILL.md` reuses exactly these three types (plus a `dialogue` grammar for shot/reverse-shot scenes) when it decides how a short-drama scene should be shot. The definitions below are the single source — do not redefine A/B/C elsewhere.

## Type A — Continuous take

Evidence: one continuous camera setup; composition changes smoothly through camera movement or performer movement; no true edit reset.

Prompt strategy: establish one camera baseline, then add motivated moves. State one unbroken take and no hard cuts when appropriate. A freeze gag or effect may occur within the take without being a new shot.

## Type B — Editorial snap / static-to-burst

Evidence: repeated short camera/composition bursts followed by completely still holds, often aligned to onsets.

Use two mutually exclusive states:
- HARD LOCK: absolute zero camera movement during the hold.
- INSTANT BURST: movement only in the named short interval; stop immediately at its end.

Never blend a burst into a slow drift or allow residual movement during a locked state. If there are three impacts, name each separately; camera impact does not deform the dancer.

## Type C — Multi-shot montage

Evidence: actual hard cuts between different camera setups, shot sizes or view directions.

Define named setups and use each setup only where planned. Do not apply the two-state LOCK/BURST rule across the whole montage; real cuts and per-shot camera positions are necessary.

## Verification rules

- Dense sample ambiguous intervals; a brief burst may be missed by sparse frames.
- A white flash, explosion or muzzle flash may fool scene-cut detection; verify actual camera/composition discontinuity.
- A tilted frame may be camera roll rather than dancer rotation; compare horizon and body orientation.
- BPM/onset alignment supports cut hypotheses but does not by itself prove a cut.
