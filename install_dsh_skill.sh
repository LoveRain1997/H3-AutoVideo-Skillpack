#!/usr/bin/env bash
# Install H3-AutoVideo skills into DeepSeek Harness (~/.dsh/skills/<name>/SKILL.md).
# DSH auto-discovers skills there; no TS plugin / npm package / cordis patch needed.
set -e
SRC="$(cd "$(dirname "$0")" && pwd)"
DST="${HOME}/.dsh/skills"
mkdir -p "$DST"

ROOT_FM="h3-autovideo-skillpack"
mkdir -p "$DST/$ROOT_FM"
cp "$SRC/SKILL.md" "$DST/$ROOT_FM/SKILL.md"
echo "  [OK] $ROOT_FM"

for d in cf-workflow-analyzer dance-choreography dance-director h3-camera-director \
         h3-multimodal-prompt intent-router music-analysis novel-to-assets \
         python-script-generator video-segment-planner workflow-adapter; do
  mkdir -p "$DST/$d"
  cp "$SRC/skills/$d/SKILL.md" "$DST/$d/SKILL.md"
  echo "  [OK] $d"
done

echo
echo "Done. Restart DeepSeek Harness to load the skills."
echo "NOTE: skill docs only; the Python runner / tools / schemas stay in this repo."
