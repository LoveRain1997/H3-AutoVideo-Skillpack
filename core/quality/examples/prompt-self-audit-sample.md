# H3 PROMPT SELF-AUDIT — 样例实跑报告（G2 每批审计，本例为单批单段）

审计对象：自造样例 `prompt-self-audit-sample-input.md`（非任何真实工程提示词）
输入：§1 全片定义（样例内嵌）+ 当前段最终提示词 + 镜头计划
依据：`core/quality/prompt-self-audit.md` 完整指令（11 章 + 输出格式 A–E）

> 这是一份**教学样例**：演示独立审计 AI 应如何按 §10 分级、引原句举证、给最小修复与 Final Recheck。
> 它不是任何真实作品的审查结论；不要把样例中的问题清单当成通用检查表去套别的作品。

## A. Result

**BLOCK**

## B. Findings

### ISSUE-01 — BLOCK
- Shot / 时间：S01 / 0–6s
- 涉及主体：LIU（前景 OTS 主体）
- 冲突 A：`over-the-shoulder shot from behind LIU, who faces away from camera`
- 冲突 B：`LIU's frontal face and eyes are clearly visible in a frontal close-up`
- 不能共存的原因：LIU 同时被声明为背向摄影机的前景 OTS 主体和正脸特写对象。若要保留正脸，OTS 前景主体须是另一角色，或 LIU 位于桌对面面向摄影机——当前文本没有建立第二种几何关系。按 §2，判定依据是实际机位与主体身份，不是 OTS 与 frontal 两个词是否同现。
- 最小修复：把正脸特写对象改为 XIN（OTS 来自 LIU 身后看向前方），或明确改为"LIU 在桌对面面向摄影机，OTS 前景是 XIN"。

### ISSUE-02 — BLOCK
- Shot / 时间：S01 / 3s 交界处
- 涉及主体：LIU
- 冲突 A：`0-3s: LIU stands beside the desk`
- 冲突 B：`3-6s: LIU stands beside the suitcase`
- 不能共存的原因：3s 处位置从桌旁变为行李箱旁，时间轴没有任何移动过程（§3）。这不是禁止人物移动，而是同一角色未写移动路径就瞬间换位。
- 最小修复：在 3–4s 增加"LIU 从桌旁向行李箱走两步、保持朝向 XIN"，4–6s 再写停在行李箱旁。

### ISSUE-03 — BLOCK
- Shot / 时间：S01 / 6s 之后
- 涉及主体：document、LIU、XIN
- 冲突 A：`LIU ... holding the document in her right hand`（0–6s）
- 冲突 B：`The document is then in XIN's left hand from 6s without any handover shown`
- 不能共存的原因：道具从一人右手转移到另一人左手，中间没有放下/交接/拿起事件（§6），且 XIN 被声明在房间另一端不动。属不可能的同时持有与无过程瞬移。
- 最小修复：增加明确的交接事件（LIU 放到桌上 → XIN 走近拿起），或删除 6s 后 XIN 持有的描述。

### ISSUE-04 — FIX
- Shot / 时间：S01 / 全程
- 涉及主体：LIU（服装）
- 冲突 A：`<Picture 1> ... Her grey shirt is depicted as shown`（权威服装：灰衬衫）
- 冲突 B：正脸特写段落未重申服装；当前文本未直接写黑外套，但正脸特写的"clearly visible"范围未声明服装权威延续（§5）。
- 不能共存的原因：不构成直接冲突，属服装权威未明确延续到特写段落的欠指定状态，按 §10 归 FIX 而非 BLOCK。
- 最小修复：在特写描述处补"wearing the same grey shirt as <Picture 1>"。

### ISSUE-05 — REVIEW
- Shot / 时间：S01 / 全程
- 涉及主体：摄影机
- 冲突 A：`camera remains locked on a tripod`
- 冲突 B：无相反机位移动描述。
- 判定：锁定机位与人物移动并不冲突（§2/§3 明确）；此项仅因样例未声明人物移动而机位是否需跟随不明，交导演判断，不自动改。

## C. Unverified Assumptions

- 样例未提供 XIN 的身份参考图和服装权威，无法验证 XIN 在同一空间的位置是否与其他锚点冲突。
- 样例未提供 desk 与 suitcase 的空间距离，无法判断 3–4s 增加两步是否物理可达。
- 样例未提供前一段结束状态，无法验证 0s 的起始姿态/持物状态是否承接。

## D. Minimal Repair Instructions

1. ISSUE-01：将正脸特写改挂 XIN，或改写 LIU 的空间关系使 OTS 与正脸成立。
2. ISSUE-02：在 3–4s 补一条从桌旁到行李箱的移动路径描述，上身朝向保持 XIN。
3. ISSUE-03：补一个显式道具交接事件（放下→拿起），并说明 XIN 走近；否则删除 XIN 持有句。
4. ISSUE-04：特写段落补一句服装延续声明。
5. ISSUE-05：导演确认机位是否维持锁定（若维持，不与人物移动冲突，无需改）。

只改上述四处，不重写镜头构图、不改动 dancing/drama 意图。

## E. Final Recheck

作者应用 D 项修复后，需重新审计受影响的 §2（可见性）、§3（空间）、§6（道具）、§5（服装）四组指令，确认：正脸对象与 OTS 前景不再同一人；3s 处有移动路径；道具交接有事件链；特写服装权威延续。修复后若引入新的空间或时间矛盾，继续修至无 BLOCK/FIX。

---
结论：审计指令的 11 章覆盖、BLOCK/FIX/REVIEW 分级、A–E 输出格式、引原句为证、Unverified Assumptions 单列、最小修复与 Final Recheck 均可用。样例中的五类矛盾被全部定位，无误判风格偏好为 BLOCK。
