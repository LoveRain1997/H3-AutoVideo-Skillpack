# Segment Continuity and Physical Hand-Off

## One long dance, multiple generation jobs

Splitting a long work into H3 segments does not create separate independent dances. Each segment is a generation unit within one continuous choreography and music plan.

## Segment structure

For each segment, document:
- segment ID and duration;
- source global start/end;
- segment-local timeline;
- exact audio slice (if supplied);
- movement engine and chosen chains;
- first-frame incoming state;
- major peaks and recoveries;
- final outgoing state;
- camera start/path/end;
- next segment linkage or final ending condition.

## Physical hand-off state

A usable hand-off describes at minimum:
- supporting foot and center-of-mass direction;
- pelvis/torso orientation and body level;
- arm/hand positions;
- head/gaze direction;
- any prop contact/position;
- remaining body/hair/skirt/sleeve momentum;
- camera's final physical position and composition if the next segment must match it.

The next segment repeats the same hand-off state as its opening, then continues the movement. Do not return to a neutral stance, add a fresh introductory pose or restart the phrase unless the musical/directorial plan explicitly calls for it.

## Local clocks and music

Each segment's H3 timeline begins at local zero. The source-global position is kept in the segment header/manifest. The audio slice must correspond exactly to the source interval. Segment two and later must use the correct slice, not the full song restarted from the beginning.

## Two types of transition

1. **Physical full-body hand-off**: the next part starts from the same complete body state.
2. **Local-detail match hand-off**: the previous segment ends on a chosen hand/wrist/face/hair/costume detail in motion; the next begins on that same detail and motion vector, then reveals the body. Use only when explicitly designed; do not confuse it with exact pose continuation.

## Segment self-containment

Every segment repeats all rules required for independent generation: reference authorities, visual lock, environment/lighting lock, movement engine, H3 audio relation, camera behavior, and local timing. Do not depend on the model remembering previous prompts.

## Native output policy

If H3 output is slightly longer than nominal duration, do not trim it automatically. Preserve native generated audio and follow the agreed concatenation procedure. Any exception must be explicit and documented.
