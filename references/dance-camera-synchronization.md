# Dance × Camera Real-Time Synchronization

## Principle

When the director chooses coordinated camera timing, camera and dancer share one segment-local timeline: two coordinated trajectories (body and camera) and the same event structure. Camera timing is a directing choice, not a fixed law: it may prepare early, respond in sync, follow late, or deliberately lock through a body action. The prompt should state whichever relation the director designed.

## Coordination modes (use those the director declared)

1. **Co-start**: camera response begins at the defined movement trigger, or earlier when the camera must arrive on a later accent.
2. **Synchronized travel**: when the dancer travels, extends, turns, jumps or changes level, camera motion may respond during that same interval.
3. **Peak sync**: if a body peak is designed and the director wants the composition there, camera framing reaches it as that peak occurs.
4. **Recovery sync**: as the dancer brakes, returns or reverses, the camera may decelerate, hold or change direction coherently.
5. **Continuous transition**: recovery from one phrase may create the next entry; an intentional pause or early/late move is also valid when declared.
6. **Absolute timecodes**: the dancer action and camera response share precise timecodes whenever both are timed.

## Implementation rule

Every camera movement block quotes the exact movement event/timecode that triggers it. Do not write a separate camera timeline with unrelated timestamps. If the camera anticipates an accent, show the anticipation start and the accent-arrival time; if it deliberately trails or holds, show that intended timing rather than claiming it starts with the peak.

## Audit questions (only where the project declares coordination)

- If the director declared synchronized timing, does the camera start after the dancer has already completed the action without that delay being intended? If yes, fix it or declare the intended trailing.
- Does the camera arrive at the composition before or after the body peak? Early, synchronized, delayed and locked observation are all valid when intentional.
- Does the camera continue drifting after a locked pose? If a lock is declared, stop it.
- Does the camera movement consume time that the dancer also needs for the movement? Co-design the two paths when both are timed.
- Does a camera side-change have a physical route?