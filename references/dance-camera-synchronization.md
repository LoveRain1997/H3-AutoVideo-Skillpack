# Dance × Camera Real-Time Synchronization

## Highest-priority principle

The camera and dancer move in the same real time. The prompt must use one absolute segment-local timeline, two coordinated trajectories (body and camera), and the same event/peak structure.

## Six principles

1. **Co-start**: camera response begins at the defined movement trigger (or the dancer's release/preparation beat when the camera must arrive on the later accent).
2. **Synchronized travel**: when the dancer travels, extends, turns, jumps or changes level, camera motion responds during that same interval.
3. **Peak sync**: camera framing reaches its intended composition as the body's visible peak occurs.
4. **Recovery sync**: as the dancer brakes, returns or reverses, the camera decelerates, holds or changes direction coherently.
5. **Continuous transition**: recovery from one chain creates the next chain's entry; no irrelevant camera pause or delayed move.
6. **Absolute timecodes**: the dancer action and camera response share precise timecodes.

## Implementation rule

Every camera movement block must quote the exact movement event/timecode that triggers it. Do not write a separate camera timeline with unrelated timestamps. If the camera anticipates an accent, show the anticipation start and the accent-arrival time; do not claim that camera motion starts at the same time as the peak.

## Audit questions

- Does the camera start after the dancer has already completed the action? If yes, fix it.
- Does the camera arrive at the composition before or after the body peak? If not intentional, fix it.
- Does the camera continue drifting after a locked pose? If a lock is declared, stop it.
- Does the camera movement consume time that the dancer also needs for the movement? Co-design the two paths.
- Does a camera side-change have a physical route?
