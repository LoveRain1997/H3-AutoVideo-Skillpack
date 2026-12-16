---
name: verify-h3av
description: Verify the current H3 AutoVideo CLI and factual contracts using real public commands, without running an engine or pretending static tests establish creative quality.
---

# 验证 H3 CLI

开发者执行 `python scripts/h3av.py test`，仅核对包清单、源码语法、实际能力目录入口、临时工程创建、阶段来源登记与交付范围拒绝。该命令使用隔离临时目录，不登记用户工程，不生成视频。Windows 可用 `scripts/verify_baseline.ps1` 调用同一入口。需要真实 schema 校验时安装 `config/requirements-gate.txt`。

对实际工程使用根 SKILL.md 的 task next、reading、check、build 与 preflight 等现有命令，记录真实退出码和结构化输出。NOT_RUN 不等于 PASS；不要用旧测试数量或固定文案证明功能。执行真实引擎、修改用户工程或生成必须遵守原有交付范围及授权。独立 AI 审核和样片验收另行执行，静态冒烟不代表最终验收。
