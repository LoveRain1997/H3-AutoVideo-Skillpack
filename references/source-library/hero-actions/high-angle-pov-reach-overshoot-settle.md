# 高位迎镜递手·快速逼近回撤

Strategy: high_angle_pov_reach_overshoot_settle。类型：人物—摄影机耦合运动，约4秒动作片段，可嵌入合法时长的 Job；不修改各路线时长合同。

## 实证版本与教训（用户反馈，2026-12-17/18）

V1：原片高位俯拍，人物和摄影机相向接近；H3 动作大致正确但原地伸手、直立、慢推、脸偏远。只写 dolly-in 不够，需设计初始实际距离、路径、速度和最终构图。
V2：快速推进、前倾、双掌聚合、裁切。推进改善，但手/袖口融合。两个独立解剖结构先于画面形状；相邻不等于合并；自然裁切不等于消失。
V3：展开后立即下沉、低位递出、两掌独立、头肩迎镜、髋部后置、高位视轴、快速逼近、最近点眨眼、微回撤。用户确认明显改善。保留已奏效动作链，剩余摄影差距不推翻动作。
V4：正面站立图不适配；先在时间轴 0.00–0.01s 建立远距高位、交叉支撑、圆弧起势、真实运动空间，明确原图仅视觉权威。用户确认首帧处理有效。仅案例反馈、非同种子对照或官方能力证明；不同引擎/补帧/输入未隔离。正式图生图预构建+原图双参考待工程验证。

## 可复用基准（V3 动作+V4 首帧语义）

以下是完整动作时间轴核心，不覆盖原有六字段或参考映射；具体使用者写完整 H3 提示词。图1始终锁身份、脸、发型、服装、比例、原环境、光照。只有姿态、机位、距离、视角、构图可改。

    [Shot 1] 0.00–4.00s
    0.00–0.01s: FIRST-FRAME SPATIAL RECOMPOSITION.
    The first visible frame already shows the same woman from a distant
    elevated frontal camera well above her head, looking diagonally down.
    Full-body composition, visible ground and unobstructed physical space
    for later approach. Crossed-leg support, subtle lateral hip displacement,
    rounded arms overhead, face visible looking up with a playful smile.
    Preserve original identity, costume, environment and lighting.
    Do not display the original frontal composition or animate a morph.
    0.01–0.55s: Open rounded arms into a high V. Maintain initial distance.
    0.55–1.10s: Immediately open and sweep arms down beside waist without
    holding at shoulder level. Restrained camera approach.
    1.10–1.50s: Knees soften, crossed legs support, hips behind shoulders,
    head and shoulders incline toward elevated camera. Forearms rise from
    below chest; each rotates to its own bare open palm.
    1.50–1.95s: Decisive diagonal physical camera approach from above toward
    the face while she inclines toward the lens. Palms approach faster than
    face, remain distinct, wrists connected, original sleeve boundaries.
    Natural differential perspective and parallax, no digital scaling.
    1.95–2.30s: Closest face-dominant high-angle portrait, slightly off-center.
    Face above and behind independent palms at bottom edge, fingers naturally
    cropped, waist and legs out of frame. Brief playful wink at closest point.
    2.30–2.65s: Reopen eye, small physical withdrawal along approach path,
    retain elevated angle, natural head tilt, direct eye contact.
    2.65–4.00s: Intimate face-dominant high-angle close-up, palms independent
    beneath lens, subtle breathing and smile, slight natural drift.
    Face first. No fused hands, sleeve-covered palms, prolonged eye closure,
    eye-level ending, waist-up ending or redesign of person or environment.

This is an opening-motion example, not a mandatory intro for every generated segment. When used later, adapt the first visible pose, distance and movement phase to the preceding handoff; do not reset to the crossed-leg overhead pose unless an intentional cut justifies it. When a suitable first frame exists, reuse it instead of rebuilding; complex geometry can use the formal entry preparation route. For longer video, integrate the motion chain within the planned duration; do not stretch by uniformly slowing. See references/entry-preparation.md. 
