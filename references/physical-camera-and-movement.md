# Physical Camera and Movement Discipline

## Physical camera description

A complete viewpoint defines:
1. camera's physical placement in the shared environment;
2. height above floor and relative to performer anatomy;
3. distance to the performer;
4. front/side/rear/three-quarter relationship;
5. optical axis and target;
6. visible perspective and foreground results;
7. movement trigger and path;
8. end camera position / final framing.

**H3 is insensitive to numbers (2026-12-06 user rule).** Items 2–3 are described with spatially meaningful natural language — close to the floor / knee height / waist height / eye-line / directly above; extreme close / close / medium / full-body wide. Never write "1.5m above the floor", "2.6m away", "moved 3 metres", or degree labels. Only time codes (audio, Segment, `[Shot N]` cuts) remain precise numbers.

Two viewpoint methods, both valid:
- **Real-camera placement**: a gimbal / slider / handheld camera physically located in the shared space.
- **Imagined camera placement (虚构机位法)**: define the view by imagining a device placed somewhere — a phone lying flat on the floor looking up, an action-cam at the dancer's feet, a camera behind the shoulder, one hugging the skirt edge, one directly above, one passing under a raised arm. Phrase as a viewpoint, not a prop; the device is NEVER visible. Keep the face recognisable even at extreme low viewpoints; avoid perspective distortion.

The camera and rig are never visible unless the user explicitly requests a behind-the-scenes shot. The perceived angle must result from real physical placement, not digital rotation, crop or warp.

## Physical view families

The source 25-view library includes: natural eye-level; slightly low; waist-level; knee-level; floor-level extreme low; worm's-eye; elevated high; extreme high; true top-down; diagonal overhead; true side profile; front three-quarter; direct rear; rear three-quarter; physically close extreme close-up; ground-level side; close rear tracking; human handheld; Dutch roll; tilt-up; tilt-down; and further physical-viewpoint response/shot-structure rules.

Use the canonical physical-position source for full prompt blocks; this summary is only a map.

## Movement discipline laws

- POSITION: know where the camera physically is.
- NO DEGREE: express real geometry rather than angle labels.
- OPTICAL AXIS: name what the lens is actually aimed at.
- DISTANCE: distance changes only if the camera travels or focal length changes.
- HEIGHT: height changes only if the camera rises/lowers.
- SIDE CHANGE: moving from front to side or rear requires a physical path.
- SUBJECT TRIGGER: movement responds to a dancer action or spatial reveal.
- DANCE: camera supports readable choreography; do not use walking as filler.
- POSITION CHANGE: dancer relocation should be purposeful and limited; camera does most reframing where appropriate.
- HERO LOCK: important movement/line/face payoff can require a stable camera.

## Five-part camera block

`CAMERA POSITION → CAMERA GEOMETRY → CAMERA MOVEMENT → MOVEMENT TRIGGER → END CAMERA POSITION`

For a fixed camera, explicitly state movement none and trigger none.

## Primary camera vocabulary

PUSH-IN / PULL-BACK, TRACK, PASS, WRAP, RISE, DROP, FLOOR SLIDE, OCCLUSION, REVEAL, WHIP PAN, RECOIL, HERO LOCK.

Each vocabulary item must be expanded into a physical path with start and end. Avoid camera “catalogue” prompts that stack many motion names without a motivated path.

## Camera-motion combinations

The advanced source contains ten tested path combinations (e.g. front-follow→side-travel→shoulder-pass→front-reacquire; side-follow→overtake→physical turn→reverse-follow; upper-body-follow→camera drop→footwork→rise→face). They are reusable planning recipes, not required moves. Choose only when choreography and spatial layout justify them.

## Distinguish apparent reframing from physical movement

A fixed viewpoint with constant focal length differs from optical zoom (focal length changes without translating the camera), a dolly (distance and parallax change), a rise/drop (height and viewing relationship change), tilt (optical axis changes without translation), and a subject moving toward the camera. A handheld camera is not necessarily moving. Check foreground/background geometry and subject support across the event before naming the mechanism; use uncertainty if frames are insufficient. A hard cut changes shot, not necessarily generation Job. A continuous change of viewpoint is not a cut. Cases V1–V3/B02/B03 and the later comparison in `source-library/video-reverse-t2va-13.md` illustrate both useful patterns and historical misclassification; never resolve conflicting source accounts by keyword. Lighting is anchored in the world, not to a camera: changed view may alter apparent highlights, reflections and shadows while the actual source and exposure policy stay consistent.
