# Music Evidence, Tempo Confidence and Onset

## Distinguish measurements

| Signal | What it tells us | What it must not be used for |
|---|---|---|
| Spectrogram | music/voice/noise layers, tonal and transient evidence | by itself cannot determine all dance accents |
| RMS envelope | broad energy changes over time | precise individual beat/cut timing |
| Onset detector | transient/accent candidate timestamps | does not decide what movement should happen |
| BPM autocorrelation | tempo candidates and periodicity | not ground truth when sparse, rubato or half/double ambiguity exists |
| Drum-stem event detection | estimated kick/snare/hihat/other events with confidence | cannot be inferred from an ideal BPM grid |
| SRT / forced alignment | lyric sentence and word timing | does not determine choreography by itself |

## BPM validation

BPM is usable when onset intervals are near-regular, autocorrelation is stable, and a regular low-frequency kick/grid is present. Compare half-time and double-time candidates and verify the first-downbeat phase. When evidence conflicts, mark confidence low/ambiguous and use real onsets/lyric events instead of asserting a single exact BPM.

## Rubato / free tempo

Do not write BPM, time signature or a metronomic beat grid for free rubato if onset intervals are irregular and no stable kick grid exists. Use exact strong accents and lyric timing as phrase anchors.

## Onset/card points

Strong/hard onset quantiles can identify candidate major events; weaker onsets may support detail density. They do not require a cut or new action at every onset. A major movement peak, camera arrival, edit or freeze should be reconciled with the actual onset if the music provides one. If not, label it as a choreographic choice rather than fake measurement.

## Source examples are not defaults

The report library contains measured cases with different tempos, half-time/double-time interpretations and confidence levels. Never copy an earlier song's BPM, first downbeat or onset times to a new song.
