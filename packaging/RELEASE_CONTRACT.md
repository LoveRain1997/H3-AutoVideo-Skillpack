# Skill release contract

> **归档状态：历史设计/规划记录，不参与现行创作或运行时合同；现行权威以根 `SKILL.md` 与 `core/quality/` 等运行文档为准。**

Status: proposed, not release-approved.

Keep the source repository root as a standard Skill, including SKILL.md and existing DSH installation entrypoints. Do not duplicate the runtime source.

## Integrity vs distribution
The existing PACKAGE_MANIFEST.json and h3av manifest command currently cover tracked repository files. Preserve this behavior in the source checkout. A standalone distribution must instead contain a PACKAGE_MANIFEST.json generated from the exact staged release files using the existing manifest_hash normalization and VERSION.json version. Exclude the manifest itself from its hashes. Do not copy the source manifest unchanged.

The classifier is an inventory, not an allowlist. Before staging a release, review runtime references, dynamic paths, knowledge indexes, DSH install sources, host instructions, templates, and optional engine capabilities. Record an explicit reviewed list of files; unknown files must not be silently omitted. Never stage untracked files, user projects, private libraries, credentials or local model/runtime resources.

## Release acceptance
- Every staged file is covered by the staged manifest (except itself); every manifest entry exists and matches its normalized hash.
- Standard SKILL.md front matter and relative paths are preserved.
- In an isolated directory without the source checkout or .git, run init, doctor, CLI smoke, stage-context and project creation with temporary user/private homes.
- Exercise both DSH installers in isolated host environments; preserve existing conflict and source-marker behavior.
- Validate design-only use without generation engines; engine-dependent checks must report not run when dependencies are absent.
- Desktop distribution embeds the same staged Skill, not a fork.
- No release or main merge until evidence is recorded.

## Migration
Move development-only files only after references and CI paths are audited. Keep runtime validators in the Skill even if their names resemble tests. Source repository and portable product paths are separate concepts. Projects remain user-owned outside the installation by default.
