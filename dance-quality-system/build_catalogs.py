#!/usr/bin/env python3
"""Build the catalogs of the dance quality system from the Rev.1.14 motion library.

Every catalog row carries its provenance in `catalogs/provenance.json`: the exact
heading text of its source section in
references/source-library/dance-motion-chain-h3-Rev1.14.md plus a verbatim quote
from that section, so check_composition.py can prove an id is real. The .md
catalogs themselves stay slim (id / kind / name / note) and are grouped into
sections, because an agent reads them and the quote column only duplicated the
source text it has to read anyway. Two kinds of id exist:

  原编号    numbering the library itself uses: A1, B4, C35, K167, E1-E10, E6 附,
            I.0-I.25, G0-G5, HERO-01..08, J0-J10, L1-L3, D016-D077
  索引别名  assigned here for source items that have no id of their own
            (CAM-E1-01, SHOT-MACRO-HAND, TR-DB-CUT, ROUTINE-TPL-3,
            ROUTINE-DUAL-1, ...). An alias never pretends to be original
            numbering; check_composition.py rejects an id of the wrong kind.

Rows backed by library numbering are generated from headings and list items;
alias rows are declared in ALIASES below together with their anchor and quote.

Usage:
  python build_catalogs.py            # (re)write catalogs/*.md and catalogs/provenance.json
  python build_catalogs.py --check    # exit 1 if a catalog is stale or an alias no longer resolves
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent
LIBRARY = REPO_ROOT / "references" / "source-library" / "dance-motion-chain-h3-Rev1.14.md"
OUT = HERE / "catalogs"
PROVENANCE_NAME = "provenance.json"

Row = tuple  # (id, kind, name, anchor, quote, note)

HEADERS = {
    "motion-catalog.md": (
        "# 01 MOTION · 动作链库",
        "原始基础链 A 宅舞、B 抖舞、C 古风、D 多人，以及 N 跨舞种原创复合动作。编号用于来源，不限制风格；各族均可跨风格取用。"
        "K 章反推扩展链（{k_range}，已封账）单独一个文件：`motion-catalog.k.md`。"
        "本目录只是索引：使用前必须读原文条目"
        "（入态 / 分解 / H3 / 来源），并写清实际身体机制——禁止只写编号。",
    ),
    "motion-catalog.k.md": (
        "# 01 MOTION · 动作链库（K 章反推扩展链）",
        "K 章反推扩展链，编号为 Rev.1.14 的**原编号** {k_range}（已封账，存量照常取用）。"
        "基础动作与原创组合（A/B/C/D/N 族）在同目录 `motion-catalog.md`。本目录同样只是索引：使用前必须读原文条目"
        "（入态 / 分解 / H3 / 来源），并写清实际身体机制。",
    ),
    "hero-catalog.md": (
        "# 02 HERO · Hero 动作与高光组合库",
        "高光表演方案。G0–G5 与 HERO-01…08 是**原编号**；`HERO-G2-xx`（各舞种可用 Hero 清单）、"
        "`HERO-G3/G5-xx`（写法与纪律）、`HERO-CHAIN-xx`（标题自带高潮 / Hero / 招牌的动链）是**索引别名**。"
        "Hero 必须同时有音乐峰值与视觉目的，数量与位置遵守 G5。",
    ),
    "camera-catalog.md": (
        "# 03 CAMERA · 运镜组件库",
        "**参考不是法律。** E1–E10、E6 附、I.0–I.25 与 `CAM-Ex-nn` 编号都只是**速记参考**，不是硬规格；"
        "机位高度、距离、焦段、光轴方向、朝向等**物理字段才是权威**。手写机位合法：编号可改可省；"
        "编号与物理描述不一致时，一律以物理描述为准。每个组件落稿时要写全：机位高度、距离、"
        "运动路径、触发条件、画面终点、焦点变化（五段机位块）；不写度数，也不写笼统角度形容词，"
        "用机位方位、光轴朝向、取景关系说话。",
    ),
    "shot-catalog.md": (
        "# 04 SHOT · 分镜构图组件库",
        "景别与构图。库里没有独立的景别编号，所以本目录全部是**索引别名**，每条都指向支撑它的原文条目。"
        "每个镜头要写清：画面主体、构图目的、视觉信息。",
    ),
    "transition-catalog.md": (
        "# 05 TRANSITION · 转场与剪辑组件库",
        "切点与转场。全部是**索引别名**，取自 E3（17 镜切点实测）、E6（44 镜混剪实测）、E1、E4、E7、E9、E10 "
        "与拼舞模板。切点必须落在乐句收点 / 动作收点 / 换人点，从不切在动作半途。",
    ),
    "routine-catalog.md": (
        "# 06 ROUTINE · 完整舞蹈组合库",
        "完整作品级方案。`ROUTINE-TPL-1…7`（拼舞模板七步）与 `ROUTINE-DUAL-1…5`（同曲异构纪律五条）是**索引别名**"
        "（库内这两节只有 1–7 / 1–5 的条目序号，没有 F1 这类编号）；J0–J10、L1–L3 是**原编号**；"
        "`H-01…H-13` 是 13 支 I2VA 成品范本的**索引别名**；D016–D077 是 M 章整片档案的**原编号**（D076/D077 为双人舞合并卷）——"
        "本库只有档案索引，全文在源仓库 `reports/`，档案内动作号 `Dxxx-Ayy` 在包内不可检索，不得作为动作编号引用。",
    ),
}
COLUMNS = "| 编号 | 类型 | 名称 | 要点 |"
SEPARATOR = "|---|---|---|---|"

# 小节分组：渲染时按此顺序插入 `## ` 小节标题，agent 跨族检索后按需定位条目
# （先 `grep -n '^## '` 找行号，再按行区间读，不必整表吞）。
GROUPS: dict[str, list[tuple[str, object]]] = {
    "motion-catalog.md": [
        ("A 宅舞", lambda r: r[0].startswith("A")),
        ("B 抖舞", lambda r: r[0].startswith("B")),
        ("C 古风", lambda r: r[0].startswith("C")),
        ("D 多人", lambda r: r[0].startswith("D")),
        ("N 跨舞种原创复合动作", lambda r: r[0].startswith("N")),
    ],
    "motion-catalog.k.md": [
        (f"K{n:03d}–K{n + 99}", (lambda lo: (lambda r: r[0].startswith("K") and lo <= int(r[0][1:]) <= lo + 99))(n))
        for n in (0, 100, 200, 300)
    ],
}

# Exact heading texts used as anchors.
A_CAM = "E1 十一条运镜纪律(出自 9 人团舞一镜到底实测,角度已按画中画实证修正)"
A_E2 = "E2 动作→运镜映射表(10 对)"
A_E3 = "E3 切点与转场规律(双人宅舞 17 镜实测)"
A_E4 = "E4 单镜头长舞不无聊(5 条,古风 77-118s 实测)"
A_E5 = "E5 特殊机位写法:机位物理化(单机位,绝不分屏)"
A_E6 = "E6 混剪快切转场章(《绝世舞姬》82.9s/44镜实测)"
A_E7 = "E7 弧形运镜与变焦语法(双人舞 16.8s 实测,2026-10-03 并入)"
A_E9 = "E9 互动剧情镜头语法(壁咚 7.1s 单镜头实测,2026-10-04 并入)"
A_E10 = "E10 姿态锁定原位换装(三姿态模板·卡点跳切,《三种袜子》系列 3 段实测,2026-10-05 并入)"
A_G2 = "G2. 各舞种可用 Hero 精选(需要时扩展)"
A_G3 = "G3. Hero Lock 写法(秒级窗口,三种型)"
A_G4 = "G4. HERO 分镜模板(12.5s 段直接套用)"
A_G5 = "G5. Hero 价值公式与选型纪律"
A_J0 = "J0 写真母语言十律(运镜-姿势关系,反推实证)"
A_J1 = "J1 母模板(姿势表填空式,视角按 I 章物理式)"
A_H04 = "04_张心心小仙女_哒哒哒卡点(10.5s)"
A_H13 = "13_熙熙驾到啦_cos银月(10.9s)"
A_TPL = "拼舞模板(把链串成一支舞)"
A_F = "F. 同曲异构双版本纪律(宅舞 vs 抖舞,5 条)"
A_M = "M. 整片档案库(batch7 收官 57/57 · Rev.1.12 整片档案制 · 档案内动作编号 Dxxx-Ayy)"

# Curated index aliases: catalog -> [(id, name, anchor, quote, note)].
# `quote` must appear verbatim in the section under `anchor`.
ALIASES: dict[str, list[tuple[str, str, str, str, str]]] = {
    "shot-catalog.md": [
        ("SHOT-FULL-BODY", "固定全身景", A_H04, "单镜头固定全身景", "普通全身景的基准写法（H-04 卡点舞范本）：固定机位、全身始终在框；要运动时另配 CAM-E2 映射"),
        ("SHOT-FULL-TO-BUST-PUSH", "全身起幅缓推半身", A_H13, "7.0s 前固定全身景→之后缓推至半身", "前段固定全身、之后缓推至半身（H-13 范本）；即 CAM-E2-01「Static → 缓 Push In」的全身版"),
        ("SHOT-WIDE-HIT", "大定点极限大全景", A_E2, "提前 1.5-2s 跑位的极限大全景", "全员 V 臂大定点的落点景别；画框先于动作到位（E1 第 4 条）"),
        ("SHOT-MS-KNEE", "膝上中景", A_E2, "至前排中景(膝上)", "前排 feature 的落点景别，由 Static 缓 Push In 到位"),
        ("SHOT-FULL-BODY-LOCK", "固定正面全身（换装恒定机位）", A_E9, "固定正面全身、无运镜", "E9 右入换装的恒定项：机位固定正面全身、无运镜，每个服装状态一个独立镜头，只有变化项在镜头间切换"),
        ("SHOT-CU-BUST", "胸上特写", A_E9, "腰部中景→胸上特写", "互动戏从腰部中景推到胸上特写，推近速度与张力同步"),
        ("SHOT-FACE-ECU", "面部大特写", A_J0, "缓慢推到面部大特写", "结尾镜头缓慢推到面部大特写，浅笑直视镜头（J0 第 4 条）"),
        ("SHOT-MACRO-HAND", "手部 / 饰品微距", A_E6, "手部/头饰/饰品特写 0.5-1s 插在两段舞之间当节拍休止符", "细节插片：画面主体是手或饰品，信息是节拍休止"),
        ("SHOT-TWO-SAME-FRAME", "双人同画", A_E9, "双人始终同画", "单机位手持微晃起幅，互动视频不切镜，张力靠推近"),
        ("SHOT-SOLO-COLOR-BG", "纯色底单人", A_E3, "给 solo 者换纯色底", "solo 轮替的色标化：观众不看脸也知道镜头主角"),
        ("SHOT-FG-OCCLUSION", "前景遮挡构图", A_E6, "袖/伞/纱遮面→移开亮相", "遮挡→揭示家族：先藏后露，本身是节拍"),
        ("SHOT-FRAME-IN-FRAME", "框式构图", A_E6, "框式构图 reveal", "纱帘 / 窗格做画框，首镜黑场淡入后揭示"),
        ("SHOT-TILT-UP-OPEN", "细节上摇开场", A_J0, "细节上摇开场", "从身体局部低机位缓慢上摇到脸，摇到脸之前人物几乎不动"),
        ("SHOT-POSE-LOCK", "姿势锁定镜头", A_J1, "One settled pose per shot", "一镜一个定姿势：躯干四肢锁定，只有手指 / 头角度 / 眼神在动"),
        ("SHOT-SELFIE-FIXED", "固定自拍机位", A_J0, "固定自拍机位+手势序列", "镜头纹丝不动，人物做手势链，手势之间表情变化"),
        ("SHOT-SHADOW-WALL", "白墙影舞", A_E6, "影子分身", "白墙 + 侧光，人与墙影同舞；静态机位，影子是第二舞者"),
        ("SHOT-TOP-REFLECTION", "俯拍倒影 / 漂浮", A_E6, "俯拍只用于", "俯拍只给倒影 / 漂浮概念镜头，舞技镜头全部平视或仰拍"),
        ("SHOT-REAR-GLANCE", "背身回眸", A_J0, "背身回眸→低位平视", "机位高度 = 姿势语义：背身回眸配低位平视"),
        ("SHOT-FLOAT-END", "俯拍漂浮收尾", A_E6, "俯拍漂浮慢旋", "末镜俯拍漂浮慢旋收尾——首尾都是非舞镜头"),
    ],
    "transition-catalog.md": [
        ("TR-DB-CUT", "Downbeat Cut", A_E6, "硬切全部卡在音乐节拍上", "切点 = 节拍；与 E10 第 3 条「切点 = onset」互证"),
        ("TR-PHRASE-CUT", "乐句收点切", A_E3, "切点普遍吸附重拍 onset", "切点吸附乐句收点 / 动作收点 / 换人点，从不切在动作半途"),
        ("TR-MATCH-ACTION", "动作匹配切", A_TPL, "切点落乐句收点,match-on-action", "切在动作中必须 match-on-action（0 章规则 5 同源）"),
        ("TR-DETAIL-RELAY", "手部细节接力", A_E6, "特写细节插片", "0.5–1s 手部 / 头饰 / 饰品特写插在两段舞之间"),
        ("TR-FG-OCCLUSION", "前景遮挡转场", A_E6, "袖/伞/纱遮面→移开亮相", "遮挡→揭示：C36 同族，纱帘 / 窗格框式 reveal"),
        ("TR-WHIP-PAN", "Whip Pan", A_E6, "运动模糊 whip", "运动模糊 whip 用于情绪转折（群舞→独舞），模糊帧糊掉换装过程"),
        ("TR-SIZE-JUMP", "景别跳变当切", A_CAM, "中景↔极限大全景须 ≤2s 内完成", "一镜到底时把切翻译成景别跳变，用运动模糊当转场"),
        ("TR-SOFT-DISSOLVE", "叠化", A_E3, "软转场(叠化)只给亲密段", "叠化只给头靠头等接触动作，规则本身就是情绪信号"),
        ("TR-WHITE-FLASH", "白闪转场", A_E3, "白闪三连可用于段落转场", "白闪 / 白雾进新场景"),
        ("TR-FLASH-BURST", "快闪连切", A_E6, "快闪连切", "高潮点前 3–4 个 0.07–0.25s 定格闪切，落拍收在正拍"),
        ("TR-ROTATION-PHASE", "旋转相位匹配", A_E6, "旋转相位匹配剪辑", "在旋转中切镜，下一场景同向同速继续转，切点 = 相位对齐处"),
        ("TR-HAIR-WHIP", "甩发软切", A_E4, "甩发/转体当软切点", "甩发 / 转体当软切点，写在段落边界"),
        ("TR-WALK-AWAY", "背身渐行转场走位", A_E6, "转场走位用 **C47 背身渐行**", "C47 不回头收段落，下一镜从新场景新姿势直接进"),
        ("TR-FADE-IN-FRAME", "黑场淡入 + 框式揭示", A_E6, "黑场淡入+框式构图 reveal", "首镜的入场方式"),
        ("TR-STEP-IN-SWAP", "右入换装跳切", A_E9, "右入=新装", "每个服装状态一个独立镜头：右入迈步入画，落定后被硬切走"),
        ("TR-SNAP-LOCK", "原位换装跳切", A_E10, "原位换装", "姿势全程锁死，唯一变量在跳切间切换；H3 一镜一段独立生成"),
        ("TR-ENERGY-CONTINUITY", "能量跨切延续", A_E6, "切场景不切律动", "换装 / 换场切镜时舞蹈能量跨切延续"),
        ("TR-FINAL-FREEZE", "终段长镜头定格", A_E3, "终段长镜头+定格延至曲终", "终段不再切，延至曲终"),
        ("TR-PARTICLE-BRIDGE", "粒子铺陈", A_E6, "粒子铺陈", "花瓣 / 火花 / 金屑 / 雪在切点前后撒，粒子连续 = 场景连续"),
        ("TR-FG-BG-SWAP", "前后景换人", A_E7, "前景/后景换人", "跟拍者微后撤让另一人占前景；库内无独立「焦点转移」条目，这是最近的一条，用前读原文"),
        ("TR-SOLO-BREATH", "solo 轮替呼吸口", A_E3, "solo 轮替=快切呼吸口", "1–2s 的快切呼吸口并给 solo 者换纯色底"),
        ("TR-LEVEL-SCRIPT", "高度层代替切镜", A_E4, "高度层剧本", "地面段→起身链→站立段，一次起身 = 一次隐性切镜"),
        ("TR-WHIP-SUBJECT", "换主角 Whip Pan", A_CAM, "换主角用一次到位的 Whip Pan", "落点即新主角中心"),
    ],
    "hero-catalog.md": [
        ("HERO-G3-TECH", "Hero Lock 写法·技术型", A_G3, "技术型:", "平转末圈稳轴 → 最大斜向延展 → 重拍锁定 0.3s → 释放"),
        ("HERO-G3-POPPING", "Hero Lock 写法·Popping 型", A_G3, "Popping 型:", "wave → full-body hit → Dime Stop Lock → release into groove"),
        ("HERO-G3-BREAKING", "Hero Lock 写法·Breaking 型", A_G3, "Breaking 型:", "power sequence → exit → Freeze → release"),
        ("HERO-G5-VALUE", "Hero 价值公式", A_G5, "Hero 价值 = 技术含量 × 辨识度 × 音乐峰值 × 镜头可读性 × 生成稳定性", "五个因子相乘，缺一项 Hero 就不成立"),
        ("HERO-G5-DIST", "Hero 数量与分布纪律", A_G5, "每支舞 Hero 数量:2-4 处,分布 30%/50%/70%/90% 进度", "绝不为「更多」而加"),
    ],
}

# Chains whose own title marks them as highlight material: (alias, chain id, note).
HERO_CHAINS = [
    ("HERO-CHAIN-C8", "C8", "古风全片唯一高潮，放 70% 进度处"),
    ("HERO-CHAIN-C35", "C35", "C8 强化版；旋转用途、轴向与恢复写进项目合同，不设全片次数配额"),
    ("HERO-CHAIN-C48", "C48", "武侠 Hero"),
    ("HERO-CHAIN-A14", "A14", "宅舞全曲记忆点：辨识度 > 难度（见 G2）"),
    ("HERO-CHAIN-D5", "D5", "多人 BLESSING 招牌"),
]

# Sections whose numbered items or table rows get one auto alias each: (anchor, prefix, label).
AUTO_ITEMS = [
    (A_CAM, "CAM-E1", "运镜纪律"),
    (A_E2, "CAM-E2", "动作→运镜映射"),
    (A_E5, "CAM-E5", "机位物理化"),
    (A_E7, "CAM-E7", "弧形运镜与变焦"),
]


# ---------------------------------------------------------------- library parsing

def load_library() -> list[str]:
    text = LIBRARY.read_bytes().decode("utf-8")
    return text.replace("\r\n", "\n").replace("\r", "\n").split("\n")


def headings(lines: list[str]) -> list[tuple[int, int, str]]:
    """(level, line_index, text) for every markdown heading."""
    out = []
    for i, line in enumerate(lines):
        m = re.match(r"^(#{1,6}) (.+?)\s*$", line)
        if m:
            out.append((len(m.group(1)), i, m.group(2)))
    return out


def section_text(lines: list[str], anchor: str) -> str:
    """Body of the section under an exact heading, up to the next heading."""
    hits = [i for lvl, i, text in headings(lines) if text == anchor]
    if len(hits) != 1:
        raise ValueError(f"anchor {anchor!r} matches {len(hits)} headings")
    start = hits[0]
    nxt = [i for lvl, i, text in headings(lines) if i > start]
    end = nxt[0] if nxt else len(lines)
    return "\n".join(lines[start + 1:end])


def verbatim_quote(body: str, text: str, size: int = 22) -> str:
    """A prefix of `text` that occurs verbatim in `body`.

    Strict on purpose: the quote is the proof that an id is real, so nothing is
    normalised here (markdown `**` included). A text that is not in the body is
    an error, never silently repaired.
    """
    stripped = text.strip()
    if len(stripped) >= 2 and stripped[:size] in body:
        return stripped[:size]
    raise ValueError(f"no verbatim quote found for {text[:30]!r}")


def cell(value: str) -> str:
    return str(value).replace("|", "｜").replace("\n", " ").strip()


def title_parts(title: str) -> tuple[str, str]:
    """'A4 拼心歪头链(2拍|镜头pose)' -> ('A4', '拼心歪头链(2拍|镜头pose)')."""
    m = re.match(r"^(\S+)\s+(.*)$", title)
    return (m.group(1), m.group(2)) if m else (title, "")


def entry_quote_note(body: str, name: str) -> tuple[str, str]:
    """(quote, note) for a chain entry: its first line, source song and title tags."""
    first, source = "", ""
    for line in body.split("\n"):
        s = line.strip()
        if not s:
            continue
        if not first:
            first = s
        if s.startswith("- 来源:") or s.startswith("-来源:"):
            source = s.split(":", 1)[1].strip()
    tags = re.search(r"[（(]([^（）()]*)[）)]\s*$", name)
    note = "｜".join(x for x in (f"来源：{source[:46]}" if source else "", tags.group(1) if tags else "") if x)
    return first[:30], note


def chain_rows(lines: list[str], letters: str) -> list[Row]:
    rows: list[Row] = []
    for lvl, i, text in headings(lines):
        if lvl != 3:
            continue
        cid, name = title_parts(text)
        if not re.fullmatch(rf"[{letters}]\d+", cid):
            continue
        quote, note = entry_quote_note(section_text(lines, text), name)
        rows.append((cid, "原编号", name, text, quote, note))
    return rows


def item_rows(lines: list[str], anchor: str, prefix: str, label: str) -> list[Row]:
    """One alias per numbered item (or table row) inside a section."""
    body = section_text(lines, anchor)
    items: list[str] = []
    table_rows: list[tuple[str, str]] = []
    in_table = False
    for line in body.split("\n"):
        s = line.strip()
        if s.startswith("|"):
            cells = [c.strip() for c in s.strip("|").split("|")]
            if all(set(c) <= set("-: ") for c in cells):
                in_table = True
                continue
            if in_table and len(cells) >= 2:
                table_rows.append((cells[0], cells[1]))
            continue
        in_table = False
        m = re.match(r"^(\d+)\.\s+(.*)$", s)
        if m:
            items.append(m.group(2))
    out: list[Row] = []
    for n, (a, b) in enumerate(table_rows, start=1):
        out.append((f"{prefix}-{n:02d}", "索引别名", f"{label}·{a}", anchor, verbatim_quote(body, a),
                    f"{a.replace('**', '')} → {b.replace('**', '')}"))
    for n, text in enumerate(items, start=1):
        out.append((f"{prefix}-{n:02d}", "索引别名", f"{label}·第 {n} 条", anchor,
                    verbatim_quote(body, text), text.replace("**", "")[:80]))
    return out


# ---------------------------------------------------------------- catalog builders

def build_motion(lines: list[str]) -> list[Row]:
    return chain_rows(lines, "ABCDN")


def build_motion_k(lines: list[str]) -> list[Row]:
    return chain_rows(lines, "K")


def first_line_quote(lines: list[str], anchor: str) -> str:
    """A verbatim quote from the first content line of a section body (never the heading, a fence or a blank)."""
    body = section_text(lines, anchor)
    first = next((ln.strip().lstrip("> ").strip() for ln in body.split("\n")
                  if ln.strip() and not ln.strip().startswith("```") and ln.strip().lstrip("> ").strip()), "")
    if not first:
        raise ValueError(f"section {anchor!r} has no body to quote")
    return verbatim_quote(body, first, size=26)


def build_hero(lines: list[str]) -> list[Row]:
    rows: list[Row] = []
    for lvl, i, text in headings(lines):
        m = re.match(r"^(G\d)\.\s+(.*)$", text) if lvl == 3 else None
        if m:
            rows.append((m.group(1), "原编号", m.group(2), text, first_line_quote(lines, text), "见原文"))
    for line in section_text(lines, A_G4).split("\n"):
        m = re.match(r"^\s*-\s+(HERO-\d+)\s+(.*)$", line)
        if m:
            rows.append((m.group(1), "原编号", re.split(r"[:：]", m.group(2), maxsplit=1)[0], A_G4,
                         f"{m.group(1)} {m.group(2)}"[:28], m.group(2)))
    for n, line in enumerate([ln.strip() for ln in section_text(lines, A_G2).split("\n") if ln.strip()], start=1):
        rows.append((f"HERO-G2-{n:02d}", "索引别名", line.lstrip("- ").split(":")[0][:24], A_G2,
                     verbatim_quote(section_text(lines, A_G2), line), line.lstrip("- ").replace("**", "")[:90]))
    rows += [(a, "索引别名", b, c, d, e) for a, b, c, d, e in ALIASES["hero-catalog.md"]]
    for alias, cid, note in HERO_CHAINS:
        hit = [(t) for lvl, i, t in headings(lines) if lvl == 3 and title_parts(t)[0] == cid]
        if not hit:
            raise ValueError(f"hero chain {cid} not found")
        name = title_parts(hit[0])[1]
        quote, _ = entry_quote_note(section_text(lines, hit[0]), name)
        rows.append((alias, "索引别名", f"Hero 候选链·{name.split('(')[0]}", hit[0], quote, note))
    return rows


def build_camera(lines: list[str]) -> list[Row]:
    specs: list[tuple[str, str, str]] = []
    for lvl, i, t in headings(lines):
        if lvl != 3:
            continue
        head = t.split(" ")[0]
        if t.startswith("E6 附:"):
            specs.append(("E6 附", t, "原编号"))  # the library's own label, space included
        elif re.fullmatch(r"E\d+", head) or re.fullmatch(r"I\.\d+", head):
            specs.append((head, t, "原编号"))
    specs.sort(key=lambda s: (s[0][0], int(re.sub(r"\D", "", s[0]) or 0)))
    rows: list[Row] = []
    for sid, anchor, kind in specs:
        name = anchor[len(sid):].lstrip(" :：.") if anchor.startswith(sid) else anchor
        rows.append((sid, kind, name[:44], anchor, first_line_quote(lines, anchor),
                     "见原文（I 章条目含物理定义块）" if sid[0] == "I" else "见原文"))
    for anchor, prefix, label in AUTO_ITEMS:
        rows += item_rows(lines, anchor, prefix, label)
    return rows


def build_shot(lines: list[str]) -> list[Row]:
    return [(a, "索引别名", b, c, d, e) for a, b, c, d, e in ALIASES["shot-catalog.md"]]


def build_transition(lines: list[str]) -> list[Row]:
    return [(a, "索引别名", b, c, d, e) for a, b, c, d, e in ALIASES["transition-catalog.md"]]


def build_routine(lines: list[str]) -> list[Row]:
    rows: list[Row] = []
    tpl_body = section_text(lines, A_TPL)
    n = 0
    for line in tpl_body.split("\n"):
        m = re.match(r"^(\d+)\.\s+(.*)$", line.strip())
        if not m:
            continue
        n += 1
        text = m.group(2)
        plain = text.replace("**", "")
        rows.append((f"ROUTINE-TPL-{n}", "索引别名", f"拼舞模板·{re.split(r'[:：]', plain, maxsplit=1)[0]}",
                     A_TPL, verbatim_quote(tpl_body, text), plain[:90]))
    f_body = section_text(lines, A_F)
    n = 0
    for line in f_body.split("\n"):
        m = re.match(r"^(\d+)\.\s+(.*)$", line.strip())
        if not m:
            continue
        n += 1
        text = m.group(2)
        plain = text.replace("**", "")
        # The library numbers the F section's items 1-5 only; "F1" is not a library id, so this is an alias.
        rows.append((f"ROUTINE-DUAL-{n}", "索引别名", f"同曲异构纪律·{re.split(r'[:：]', plain, maxsplit=1)[0][:26]}", A_F,
                     verbatim_quote(f_body, text), plain[:90]))
    for lvl, i, t in headings(lines):
        if lvl != 3:
            continue
        jid, name = title_parts(t)
        if re.fullmatch(r"J\d+", jid):
            rows.append((jid, "原编号", name[:44], t, first_line_quote(lines, t), "写真式姿势-运镜章；成品范本自包含可粘贴"))
        elif re.fullmatch(r"L\d", jid):
            rows.append((jid, "原编号", name[:44], t, first_line_quote(lines, t), "成品 T2VA 范本全文（随包）；L2 为 L1 的密帧修订版"))
        elif re.match(r"^\d\d_", t):
            # Quote the one-line summary that follows the heading, not the heading itself.
            summary = next((ln.split("|", 1)[1] for ln in section_text(lines, t).split("\n")
                            if ln.startswith("首帧:") and "|" in ln), "")
            rows.append((f"H-{t[:2]}", "索引别名", t[3:], t, verbatim_quote(section_text(lines, t), summary, size=30)
                         if summary else first_line_quote(lines, t), "I2VA 成品范本（H 章）；全文随包"))
    m_body = section_text(lines, A_M)
    for line in m_body.split("\n"):
        m = re.match(r"^\|\s*(D\d{3})\s*\|", line)
        if not m:
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        rows.append((m.group(1), "原编号", cells[1], A_M, cells[1],
                     f"时长 {cells[3]}｜片型 {cells[4][:26]}｜BPM {cells[5][:20]}｜AIGC {cells[6][:16]}｜"
                     f"动作 {cells[7]} 条｜提示词 {cells[8]} 段｜仅档案索引，全文未随包"))
    return rows


BUILDERS = {
    "motion-catalog.md": build_motion,
    "motion-catalog.k.md": build_motion_k,
    "hero-catalog.md": build_hero,
    "camera-catalog.md": build_camera,
    "shot-catalog.md": build_shot,
    "transition-catalog.md": build_transition,
    "routine-catalog.md": build_routine,
}


def catalog_row(row: Row) -> str:
    """The published columns: id / kind / name / note (anchor and quote live in provenance.json)."""
    rid, kind, name, _anchor, _quote, note = row
    return "| " + " | ".join(cell(c) for c in (rid, kind, name, note)) + " |"


def render(name: str, rows: list[Row]) -> str:
    title, intro = HEADERS[name]
    ids = [r[0] for r in rows]
    # K-chain range is derived from the actual generated rows. Never hardcode
    # 324 or 518 in docs/tests/generator - the source library is authoritative.
    k_ids = [int(r[0][1:]) for r in rows if re.fullmatch(r"K\d+", r[0])]
    k_range = (f"K{min(k_ids)}–K{max(k_ids)}（共 {len(k_ids)} 条）" if k_ids else "K 章（无条目）")
    intro = intro.format(k_range=k_range)
    if len(ids) != len(set(ids)):
        raise ValueError(f"{name}: duplicate ids")
    out = [title, "",
           f"> GENERATED by `build_catalogs.py` from `{LIBRARY.relative_to(REPO_ROOT).as_posix()}` — do not hand-edit.",
           "> 重新生成：`python dance-quality-system/build_catalogs.py`；"
           "校验：`python dance-quality-system/check_composition.py catalogs`。",
           ">", f"> {intro}", ">",
           "> 列说明：**类型** = 原编号（库自身的编号）或 索引别名（本体系分配，不是原研究编号）；"
           "**要点** = 选型提示与该条目的「来源」行。",
           ">",
           "> 本表只是索引：使用前必须回原文读条目（入态 / 分解 / H3 / 来源）。"
           "机器校验用的锚点与逐字引句不在本表，见同目录 `provenance.json`。",
           "> 按小节定位，不按用户风格词锁族；先跨族检索不同身体机制，采用时回读完整条目。分类与编号不等于动作白名单。", ""]
    groups = GROUPS.get(name)
    if groups:
        for gtitle, pred in groups:
            sel = [r for r in rows if pred(r)]
            if not sel:
                continue
            out += [f"## {gtitle}", "", COLUMNS, SEPARATOR]
            out += [catalog_row(row) for row in sel]
            out.append("")
    else:
        out += [COLUMNS, SEPARATOR]
        out += [catalog_row(row) for row in rows]
        out.append("")
    out.append(f"共 {len(rows)} 条（原编号 {sum(1 for r in rows if r[1] == '原编号')}，"
               f"索引别名 {sum(1 for r in rows if r[1] == '索引别名')}）。")
    return "\n".join(out) + "\n"


def provenance_text(built: dict[str, list[Row]]) -> str:
    """Machine-only provenance: every id's anchor and verbatim quote.

    The .md catalogs stay slim because an agent reads them; the proof that an id
    is real lives here, and check_composition.py verifies it against the library.
    """
    data: dict[str, dict[str, dict[str, str]]] = {}
    for name, rows in built.items():
        # 用与 .md 相同的转义写法（竖线写作全角 ｜），校验器那边再还原
        data[name] = {r[0]: {"kind": r[1], "name": cell(r[2]), "note": cell(r[5]),
                             "anchor": cell(r[3]), "quote": cell(r[4])} for r in rows}
    return json.dumps(data, ensure_ascii=False, indent=1) + "\n"


def build_all() -> tuple[dict[str, tuple[str, int]], str]:
    lines = load_library()
    built = {name: builder(lines) for name, builder in BUILDERS.items()}
    catalogs = {name: (render(name, rows), len(rows)) for name, rows in built.items()}
    return catalogs, provenance_text(built)


def main() -> int:
    if not LIBRARY.exists():
        print(f"missing library: {LIBRARY}")
        return 1
    try:
        catalogs, provenance = build_all()
    except ValueError as ex:
        print(f"CATALOG BUILD FAILED: {ex}")
        return 1
    summary = ", ".join(f"{name.split('-')[0]}={count}" for name, (_text, count) in catalogs.items())
    prov_path = OUT / PROVENANCE_NAME
    if "--check" in sys.argv[1:]:
        stale = [n for n, (text, _c) in catalogs.items()
                 if not (OUT / n).exists() or (OUT / n).read_text(encoding="utf-8") != text]
        if not prov_path.exists() or prov_path.read_text(encoding="utf-8") != provenance:
            stale.append(PROVENANCE_NAME)
        if stale:
            print("CATALOGS STALE: " + ", ".join(stale))
            return 1
        print(f"CATALOGS OK ({summary})")
        return 0
    OUT.mkdir(parents=True, exist_ok=True)
    for name, (text, count) in catalogs.items():
        (OUT / name).write_text(text, encoding="utf-8")
    prov_path.write_text(provenance, encoding="utf-8")
    print(f"CATALOGS WRITTEN ({summary})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
