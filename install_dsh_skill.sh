#!/usr/bin/env bash
# Install ALL H3-AutoVideo skills into DeepSeek Harness (~/.dsh/skills/<name>/SKILL.md).
# Auto-discovers every skills/*/SKILL.md - no hardcoded list to drift out of sync.
# NOTE: skill docs only; runner/tools/schemas stay in this repo and are resolved
# via the SKILLPACK_ROOT marker written below.
set -e
SRC="$(cd "$(dirname "$0")" && pwd)"
DST="${HOME}/.dsh/skills"
mkdir -p "$DST"

ROOT_FM="h3-autovideo-skillpack"
mkdir -p "$DST/$ROOT_FM"
cp "$SRC/SKILL.md" "$DST/$ROOT_FM/SKILL.md"
echo "  [OK] $ROOT_FM (root)"

count=0
for skill_md in "$SRC"/skills/*/SKILL.md; do
  [ -f "$skill_md" ] || continue
  d="$(basename "$(dirname "$skill_md")")"
  mkdir -p "$DST/$d"
  cp "$skill_md" "$DST/$d/SKILL.md"
  echo "  [OK] $d"
  count=$((count + 1))
done

# Install tools/ audio splitter as a first-class skill (has scripts + refs).
if [ -f "$SRC/tools/audio-lyric-splitter/SKILL.md" ]; then
  mkdir -p "$DST/audio-lyric-splitter"
  cp "$SRC/tools/audio-lyric-splitter/SKILL.md" "$DST/audio-lyric-splitter/SKILL.md"
  echo "  [OK] audio-lyric-splitter (tools/)"
  count=$((count + 1))
fi

# Record repo root so installed skills can resolve references/schemas/tools.
printf '%s\n' "$SRC" > "$DST/$ROOT_FM/SKILLPACK_ROOT"

# Integrity check: every source skill must have an installed SKILL.md.
missing=0
for skill_md in "$SRC"/skills/*/SKILL.md "$SRC"/tools/audio-lyric-splitter/SKILL.md; do
  [ -f "$skill_md" ] || continue
  d="$(basename "$(dirname "$skill_md")")"
  if [ ! -f "$DST/$d/SKILL.md" ]; then echo "  [FAIL] missing $d"; missing=1; fi
done
if [ ! -f "$DST/$ROOT_FM/SKILL.md" ]; then echo "  [FAIL] missing root SKILL.md"; missing=1; fi
if [ "$missing" -ne 0 ]; then echo "INSTALL INCOMPLETE"; exit 1; fi

echo
echo "Done: $count sub-skills installed (auto-discovered). Restart DSH to load."
echo "Repo root recorded in $DST/$ROOT_FM/SKILLPACK_ROOT"
echo "NOTE: skill docs only; Python runner / tools / schemas stay in this repo."
