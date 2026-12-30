# 【模板占位：唯一视觉小说的 Ren'Py 剧情脚本】
# 结构纪律：label start 入口；每个分支可走到 return（结局）；scene/show 只引用 game/images 已登记图像
# 或 assets.json 资产（文件名=图像名，下划线=空格）；文本全部替换为来自 story-master.json 的真实内容。
# 校验：h3av galgame check --project examples/galgame  /  h3av galgame lint --project examples/galgame

label start:
    scene bg placeholder
    "【模板占位：开场叙述，来自原文事实账本 source_canon；一句一句推进】"
    show char placeholder calm at center
    "【模板占位：角色对白，保留原文有辨识度的表达】"
    menu:
        "【模板占位：选项 A 的具体意图，不用「选 A/选 B」】":
            jump route_a_001
        "【模板占位：选项 B 的具体意图】":
            jump route_b_001

label route_a_001:
    "【模板占位：路线 A 剧情；原创分支须标 adaptation_proposal】"
    jump ending_a

label route_b_001:
    "【模板占位：路线 B 剧情】"
    jump ending_b

label ending_a:
    "【模板占位：路线 A 结局，忠于原文关键事件结果】"
    return

label ending_b:
    "【模板占位：路线 B 结局】"
    return
