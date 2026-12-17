# 导演首帧准备合同（dance / drama）

**先建立第一张可见画面的可执行状态，再设计如何进入后续动作；首帧决策必做，额外生图按需。** 共享导演合同，不新建导演 Skill 或平行计划。全片先设计，再细化各生成起点。

## 1. 决策位置与条件

舞蹈 task/storyboard.json 的 segments[].entry_preparation；短剧 task/drama/drama-plan.json 的 scenes[].jobs[].entry_preparation。使用已有 start_state、handoff_in、Shot/Scene 时间轴；内部 Shot 需设计开场状态，但不逐 Shot 强制出图。新项目 manifest.entry_preparation_required=true；旧工程无此标记兼容，显式登记的决策仍检查。image_analysis_only、系列容器不要求视频 Job 决策；各实际子项目按自己的合同。

四种 method：
- reuse_reference：原图适配、无需重构，或无图而可直接建立目标；明确依据和局限。已知 mismatch 不得直接复用。
- inherit_state：连续动作/同一镜头/上一段状态，承接姿态、动量、视线、道具、世界状态。换机位承接世界状态但重新设计构图；普通 runtime_refs 仍是软参考，不自动硬锁或强制识图。
- inline_recomposition：普通 Ref2VA 软参考下，在时间轴开头声明第一张可见画面已经重建机位、距离、透视、姿态，不显示原图到新构图的形变过渡。原生首帧或钉帧不适用。
- derived_keyframe：多项摄影几何、身体支撑、多人遮挡/接触、道具/镜面、剧情状态耦合，目标角度信息不足或反复重构失败时，比较原图直接参考、时间轴重构及正式图生图。复杂度是导演判断，不设固定分数/关键词/动作数量阈值。当前闭环先支持派生首图+原图普通 Ref2VA；原生首尾帧仍走已有能力路径，不假设可混普通参考。

每个决策写 method、source_fit (compatible/mismatch/unknown/not_applicable)、reason、target_state；可写 source_basis 与 alternatives。target_state 摘要或引用已有状态，明确人物姿态、重心、视线、摄影高度/相对位置/距离/朝向/透视/构图、前中后景、运动空间、剧情/道具/光线和后续动作起点。简单镜头精简，复杂镜头比较可行候选。用户说明、已有计划、生成意图、实际观察分开；不强制视觉模型，不凭生成提示词声称图片已达到目标。

## 2. 时间轴内重构

图1锁人物身份、脸、发型、服装、比例、完整原环境与原光线；只允许按导演设计改变摄影几何、距离、姿态、表情。普通 Ref2VA 可以实验性写在真实 Job 首个 [Shot] 的 0.00–0.01s：

    FIRST-FRAME SPATIAL RECOMPOSITION.
    Recompose <Picture 1> into the required opening camera position,
    physical distance, perspective, framing and initial pose.
    The very first visible frame already contains this spatial arrangement.
    Preserve original identity, costume, environment and lighting.
    Do not display the original reference composition first.
    Do not animate a visible transformation from reference to opening frame.

随后写具体连续动作；不得把 0.01 秒当作官方原生指令或独立图生图阶段。帧率下通常没有独立 0.01 秒帧；若无效，可比较短保持窗口或正式派生图。已绑定的硬首帧不会被文字覆盖。空间不只写景别：距离、可穿越空间、运动路径、相对位移、视差、焦点和最终构图是导演设计。

## 3. 正式派生首图（复用 IMAGE_GEN）

设计阶段在 derived 中登记 original_file、prompt_file、image_file（项目内三条独立路径），image_recipe（真实图像路线/配方选择及简短依据）。纯设计不需生图；提示词交付需原图和主窗口 AI 编写的完整高级静态图像提示词，但不要求生成。生图需用户既有授权、现有引擎/能力及环境检查，保持锁定引擎政策。用 IMAGE_GEN.md 的 Qwen2.1 图生图或实际支持的 H3-Image；不把未验证能力声称已验证。大幅改变构图比较参考 latent 与参考条件+空 latent；用实际工具支持的参数，例：

    python tools/gen_image.py --image ORIGINAL --prompt-file PROMPT --canvas-empty --out-dir OUTPUT_DIR --workflow-out WORKFLOW_JSON

按实际模型和授权选择参数；产物落盘至 image_file。用原图权威、目标机位距离、静态焦点、姿态、表情、支撑、构图、遮挡和场景状态编写静态提示词；不要 H3 时间轴、歌词或运动动词。预演图不能自动转正式资产。生成后按已有资产登记及 IMAGE_GEN 的 engine/provenance 记录；视觉验收按原有用户授权/评审，未观察标未验证。

记录真实文件指纹（只证明文件存在及新鲜度，不证明画面质量、生成过程或授权）：

    python tools/entry_preparation.py record --project P --route dance --job SEG01

短剧用 --route drama 和实际 job_id。此命令只更新权威母稿中的 materialization；随后重派生受影响的计划、审核及 DICI 回执。正式图、原图、静态提示词、目标状态任一改变，须复核并重新记录；不得用刷新哈希冒充图像修复。

通过现有 reference-map 按实际段级顺序登记：派生图第一普通参考槽，原图也必须进入同一 Job 的普通参考槽且各仅一次。派生图只控制开场姿态/构图/机位/透视；原图控制其授权的身份、服装、环境、光照。同一角色不重复定义。以真实 Picture 标签编写完整 H3 提示词，禁止图间变形过渡。若用户原图槽编号是硬要求，先解决冲突，不默默换权威。若实际工作流不兼容，按 DICI 重新选择，不能静默降级或换引擎。

## 4. 技术与语义边界

现有 h3av check design/prompts/build/preflight 检查决策覆盖、条件产物和实际哈希；build 解析后及 Runner 提交前核对真实引用顺序、硬首帧/钉帧冲突。缺正式图不能构建视频；不在纯设计/提示词阶段启动引擎。脚本不评分、不查创作关键词、不自动写创意。既有 DICI、参考解析、实际输出链、授权、G1/G2/G3、成片评审保持有效；本合同不声称实现自动图像生成、自动视觉确认或新原生引擎能力。

实证案例：[高位迎镜递手·逼近回撤](source-library/hero-actions/high-angle-pov-reach-overshoot-settle.md)。
