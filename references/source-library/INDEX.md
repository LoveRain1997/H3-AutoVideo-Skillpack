# 来源库索引（Source Library Index）

> 索引与正文分离：本文件只给能力、适用条件、排除条件、证据等级与文件入口。先判断需要哪一层，再按问题读原文。
> L1 为本路线导演知识；L3 为特殊风格/案例层，**默认隔离**，须项目 `knowledge_policy.select` 显式选择后才可检索/引用。

| 文件 | 层级 / 条目 ID | 能力与适用 | 加载条件 | 排除条件 | 证据等级 |
|---|---|---|---|---|---|
| `dance-motion-chain-h3-Rev1.14.md` | L1 · `L1.dance_motion_library` | Rev.1.14 主动作库：跨族身体机制、完整动作链、摄影范本与视角几何 | 舞蹈/动作迁移按乐句与身体任务检索并回读完整条目 | 不要求全文预读；非舞蹈路线默认不加载 | 原始动作库随包 |
| `video-reverse-t2va-13.md` | L3 · `L3.video_reverse_t2va_13` | 13 支视频、17 块历史 T2VA 提示词与后续反推对照；历史反推证据，不是现行模板 | 视频反推/案例探索且项目已显式选择 | L3 默认隔离；不得复制身份、场景、声轨与旧参数 | historical_prompt_reconstruction_unverified |
| `action-vfx-reference-patterns.md` | L3 · `L3.action_vfx_reference_patterns` | 水墨武侠双人兵器战、重型机甲特摄、魔导战斗复盘；历史参考写法与需改写对照 | 需对照原始参考写法且项目已显式选择 | L3 默认隔离；不得复制角色/场景/数值参数 | user_provided_reference_prompt_unverified |
| `jushen-gaoda-case-index.md` | L3 · `L3.jushen_gaoda_case` | 巨神高达 63 条 Ref2VA 的机制索引与目标水平参照；不含原文与角色场景 | 需目标水平参照机制且项目已显式选择 | L3 默认隔离；不整表搬运 | user_provided_epic_prompt_corpus_unverified |
| `hero-actions/G6-blade-skirt-one-hand-720.md` | L3 · `L3.hero_action_cases` | 旋裙单手 720° 一镜到底 Hero 动作案例 | 明确借鉴该 Hero 动作机制且项目已显式选择 | L3 默认隔离；不照搬初始姿势与场景 | user_reported_iterative_improvement_not_controlled_render |
| `hero-actions/high-angle-pov-reach-overshoot-settle.md` | L3 · `L3.hero_action_cases` | 俯拍伸手—回撤—落定：人物与摄影机相向运动、首帧空间、手部结构与最近点表演 | 明确借鉴该开场/动作机制且项目已显式选择 | L3 默认隔离；不照搬初始姿势与场景 | user_reported_iterative_improvement_not_controlled_render |

## 使用规则

- 共享案例保留历史提示词、证据限制与失败复盘；**可用 ≠ 默认读取**，不进入默认导航或阅读计划 `on_demand`。
- 通用技法已提炼到 `references/film-directing-knowledge/`（L1/L2）与 `references/KNOWLEDGE_INDEX.md`；使用通用技法不需要加载对应 L3 案例。
- L3 案例的专属美术元素（如月轮/法阵/墓园/魔女/巨兽/非欧几何）只属于 `L3.hit_and_run_case` 等 L3 条目，未随包或未授权时不得借用。
- 检索：`python scripts/h3av.py knowledge search --library all "术语" --project P`（已排除条目会被跳过并在 `excluded_skipped` 列出）；镜头级授权见 `knowledge context --project P`。