# Product layout (proposal, phase 0)

> **归档状态：历史设计/规划记录，不参与现行创作或运行时合同；现行权威以根 `SKILL.md` 与 `core/quality/` 等运行文档为准。**

The existing repository root remains the authoritative Skillpack until migration is verified. Do not duplicate the director, contracts, capability registry or Runner. External agents and a future desktop host use the same core.

## Target source layout
- skillpack/: runtime closure including SKILL.md, AGENT_START_HERE.md, VERSION.json, skills, core, references, scripts, runner, tools, templates, schemas and required operational documents.
- apps/studio/: reuse the existing Rust/Slint desktop host; no duplicate app source tree.
- packaging/: dependency lock, launcher, release builder and portable configuration templates.
- development/: tests, experiments, historical plans and promotional production sources, only after checking runtime dependencies.
- docs/: public navigation and developer documentation not required by runtime.

## Portable runtime
At product root: H3-AutoVideo.exe, skillpack/, ComfyUI/, Tela/, models/, runtime/. The packaged desktop application, Python, FFmpeg, local config, userdata, cache and system logs live under runtime/ (app/, python/, ffmpeg/, config/, userdata/, cache/, logs/). Projects are user-owned directories at arbitrary user-selected locations, outside the product installation by default. No mandatory projects/ directory. The desktop host stores only recent-project paths and an optional user-selected default workspace in userdata; it must support relocation, never copy or delete projects implicitly, and preserve them during updates/uninstall. Project inputs and outputs remain inside each existing project contract; no global input/ or output/. Engine-native directories remain intact. Source apps/studio/ and packaging/ are development inputs, not extra top-level release folders. Runtime and user data are ignored by Git. Ignore rules do not untrack existing files; audit tracked paths before migration. No credentials or private assets in release artifacts.

Use root models/ with ComfyUI extra_model_paths.yaml; preserve native model categories. Tela resolves compatible weights via its existing adapter; incompatible formats remain separate. Existing external installations remain supported. Resolve explicit user paths before portable defaults; never silently change engine locks. H3_PRIVATE_ROOT may default to the resolved LoRA directory in portable mode, preserving explicit overrides and private-data authorization. Installed mode retains existing user-space behavior.

## Desktop MVP
Chat with configurable authorized AI provider; project selection, asset import, task next/inspect, review and approval, generation progress, stop/resume/rerun, segment and final video preview. Use existing CLI contracts via a structured adapter; do not infer state from chat text. Keep G1/G2/G3 and Galgame review, DICI, engine lock and execution authorization intact. Store credentials using OS credential storage. No automatic downloads or engine switching without approval.

## Migration sequence
1. Inventory tracked files and classify by actual runtime dependency, including dynamic paths, host installers, manifests, knowledge indexes and examples. Record ambiguous files; no blind moves.
2. Move only verified development-only assets; update all links, CI and build references atomically.
3. Centralize root resolution and portable path discovery; retain existing external agent entrypoints during migration.
4. Move core only after standalone install, CLI, manifest, reading pagination, project creation and runner preflight regression checks pass. Release allowlist must be based on runtime closure, not gitignore alone.
5. Add dependency manifest with versions, hashes, licenses, hardware requirements and installation status; implement launcher and desktop host separately.

## Status
Phase 0 design only. No runtime migration, executable, engine installation, model download or real-machine validation is claimed. Do not merge until inventory and regression checks are available.

## Public compatibility contract
The standalone Skill distribution retains SKILL.md with standard front matter at its own root, existing relative CLI and knowledge paths, and host entrypoints. Hosts that only discover standard Skill cards can install them with `python scripts/h3av.py install --target <skills dir>`: root and sub-skills are installed as plain SKILL.md cards with a SKILLPACK_ROOT marker and local references, with no host-specific plugin or separate installer. Desktop and portable layouts are optional hosts, not prerequisites for design-only tasks. Keep repository root entrypoints functional until standalone distribution and standard card installation have been validated. Existing Rust/Slint Studio and Python launcher are the implementation baseline; no new GUI framework selected.
