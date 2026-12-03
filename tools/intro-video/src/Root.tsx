import { registerRoot, Composition } from "remotion";
import { Intro } from "./Intro";

registerRoot(() => (
  <Composition
    id="Intro"
    component={Intro}
    durationInFrames={1350}
    fps={30}
    width={1280}
    height={720}
  />
));
