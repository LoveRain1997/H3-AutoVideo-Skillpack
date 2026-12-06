#!/usr/bin/env bash
# Install ALL H3-AutoVideo skills into DeepSeek Harness (~/.dsh/skills/<name>/SKILL.md).
# Auto-discovers every skills/*/SKILL.md - no hardcoded list to drift out of sync.
# NOTE: skill docs only; runner/tools/schemas stay in this repo and are resolved
# via the SKILLPACK_ROOT marker written below.
set -e
SRC="$(cd "$(dirname "$0")" && pwd)"
DST="${HOME}/.dsh/skills"
mkdir -p "$DST"
CONFLICTS=0

# Install one skill file without destroying user edits: if the destination
# exists AND differs from the source, keep it and report a conflict.
install_skill() {
  src="$1"; dst="$2"; label="$3"
  mkdir -p "$(dirname "$dst")"
  if [ -f "$dst" ] && ! cmp -s "$src" "$dst"; then
    echo "  [CONFLICT] $label - 已安装的 Skill 与官方版本不同；保留你的版本，未覆盖。"
    echo "     对照: diff \"$dst\" \"$src\"；确认后自行决定是否替换。"
    CONFLICTS=$((CONFLICTS + 1))
  else
    cp "$src" "$dst"
    echo "  [OK] $label"
  fi
}

ROOT_FM="h3-autovideo-skillpack"
install_skill "$SRC/SKILL.md" "$DST/$ROOT_FM/SKILL.md" "$ROOT_FM (root)"

count=0
for skill_md in "$SRC"/skills/*/SKILL.md; do
  [ -f "$skill_md" ] || continue
  d="$(basename "$(dirname "$skill_md")")"
  install_skill "$skill_md" "$DST/$d/SKILL.md" "$d"
  count=$((count + 1))
done

# Install tools/ audio splitter as a first-class skill (has scripts + refs).
if [ -f "$SRC/tools/audio-lyric-splitter/SKILL.md" ]; then
  install_skill "$SRC/tools/audio-lyric-splitter/SKILL.md" "$DST/audio-lyric-splitter/SKILL.md" "audio-lyric-splitter (tools/)"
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
if [ "$CONFLICTS" -gt 0 ]; then echo "Conflicts kept: $CONFLICTS (user edits never overwritten)."; fi
echo "Done: $count sub-skills installed (auto-discovered). Restart DSH to load."
echo "Repo root recorded in $DST/$ROOT_FM/SKILLPACK_ROOT"
echo "NOTE: skill docs only; Python runner / tools / schemas stay in this repo."
