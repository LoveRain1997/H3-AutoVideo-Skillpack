# 角色设定板（character_sheet）—— 身份参考加载的默认底图

> 适用：**角色缺图、需要一张能被参考槽完整加载的身份底图**时（短剧 / 舞蹈 / 图库选角 / 后续图生图底稿）。是 `asset-art-director` 与 `IMAGE_GEN.md` 角色用途的写法细则，不新增门禁，脚本只按 `asset_role` 给画布（`tools/asset_canvas.py`）。

## 0. 为什么默认出设定板，而不是单张头像

单张头像只锁住脸；全身比例、服装背面结构、配色与材质在跨机位生成时会漂移。**一张角色设定板 = 左侧大特写（锁脸/发型/头饰）+ 右侧正/侧/背全身（锁体型/服装结构/鞋）+ 可选底部信息条（锁配色/材质）**，参考槽一次加载就把身份锚点带全。参考图里的灰棚、分格、标签和文字**不进成片**——由 H3 提示词的清障句负责（见 §4）。

> **阶段边界**：设定板提示词里的脸型/五官/肤色/表情描写只用于图像生成；H3 视频提示词不得复述这些脸部描写，脸部只引用设定板这张参考图（如 `the face shown in <Picture 1>`），人物锚定只用非五官特征（发型发色、发饰耳饰、服装结构与配色、配饰、体型轮廓、道具/特效）。

## 1. 画布与角色

| 项 | 值 |
|---|---|
| `asset_role` | `character_sheet`（别名 `character_design`、`turnaround`） |
| 默认画布 | 2560×1440（16:9 横板），`tools/asset_canvas.py`；显式 `width/height/aspect_ratio` 可覆盖（3:2 宽的卡也可指定） |
| 何时改出干净单图 | 消费端需要单一干净视角时（Galgame 立绘/表情差分、派生首帧底稿、只要一张单帧参考）：`--asset-role character`（1440×1440）或 `face`，无排版、无边框、无多视图 |

## 2. 版式（可迁移，不绑定某个项目）

```
┌──────────────────────────────────────────────────────────────┐
│ 标题条（可选）：CHARACTER DESIGN ｜ 英文名 中文名              │
├──────────────────────────┬───────────────────────────────────┤
│                          │   FRONT      SIDE      BACK       │
│   左侧 ~40%：大特写半身    │   全身       全身       全身       │
│   （正面平视，脸/发型/     │   （同一地面线、同一比例、同一     │
│    头饰/领口结构可读）      │     服装、同一光照方向）           │
├──────────────────────────┴───────────────────────────────────┤
│ 底部信息条（可选）：AGE｜HEIGHT｜ARCHETYPE｜PERSONALITY｜      │
│                    COLOR PALETTE（色块）｜MATERIALS          │
└──────────────────────────────────────────────────────────────┘
背景：中性深灰棚，柔和均匀光，轻微地面接触影。
```

- **只有一套服装、一个角色**：三视图是同一角色同一状态；不在一张板上混搭多套服装/多个角色。
- **三视图同高同比例**：FRONT / SIDE / BACK 站在同一条地面线上，全身完整（不裁脚），背面必须把服装背部结构（发饰后视、披挂、系带、后摆）画全。
- **特写与全身必须同一张脸**：特写是身份主锚点，三视图的脸/发型按特写继承。
- **FRONT 可只展示服装**（无头/无手脚的人台式服装视图）或含头——按身份锚点决定；含头时三面都带头。
- **信息条可省略**：用户没给设定值时不编年龄/身高/性格；配色与材质从身份锚点写实的才写。文字只作参考元数据，**不得带进成片**。
- 画风沿用项目既定风格（写实电影 / 古风 / 动漫等），不因设定板改用别的画风。

## 3. 提示词骨架（静态图像提示词，不写 H3 时间轴/镜头运动）

分层写：身份 → 物理/服装 → 摄影/版式 → 风格 → 控制。

```text
Character design sheet, [3:2 / 16:9] landscape canvas, neutral dark-grey studio backdrop,
soft even key light with a faint ground shadow, no props, no extra people.

[Identity] <age/ethnicity/build, face shape and bone structure, hair style and color,
stable marks (mole/scar/brow shape/jawline), eye color>.
[Costume] <garment layers, structure and cut, closure and seams, fabric textures, color blocks,
accessories, jewelry, footwear>; colors: <palette>; materials: <materials>.

[Layout] Left 40%: a large head-and-shoulders portrait facing the camera, sharp facial detail,
the same lighting as below. Right 60%: three full-body views of the SAME character on the same
ground line at the same scale — FRONT, SIDE, BACK — each fully in frame, labeled above in clean
capital letters "FRONT", "SIDE", "BACK".
[Optional header] thin top bar reading "CHARACTER DESIGN | <English name> <Chinese name>".
[Optional bottom strip] dark info bar with fields <AGE / HEIGHT / ARCHETYPE / PERSONALITY /
COLOR PALETTE swatches / MATERIALS>.

[Style] <project style: photoreal cinematic / period drama / anime ...>, <lens/rendering notes>;
crisp panel dividers, consistent face across all views.
[Control] single character only; exactly one portrait and one set of three full-body views;
no duplicated figures, no extra limbs, no watermarks, no inconsistent costume across views.
```

**图生图（已有角色图/选角卡，要沿用或补全设定板）**：传 `--image`，提示词用「图1」指代，开头写「保持图1的角色身份、脸、发型、服装结构与配色」；要改的只有版式或缺失视角。示例命令：

```bash
python tools/gen_image.py --asset-role character_sheet \
  --prompt-file sheet.txt --image 角色图.png --out-dir assets/character/
```

图生图默认走参考 latent；只借参考条件、完全重排版式时可加 `--canvas-empty`。无参考图时直接文生图（不传 `--image`）。

### 从设定板（灰棚/多视图/文字插框）派生干净单图

已有设定板（用户自带、图库卡或本工具出的 `character_sheet`）要当 `character` / `face` 干净单图用时，**只继承一个视角**，不继承拼版：

1. 先选视角：默认取**正面全身**作 `character`；要立绘/表情差分的 `face` 取设定板左上的**大特写**。
2. 提示词开头写死「保持图1中该角色的脸、发型、服装结构与配色」，再写明「只画图1中的正[面/侧/背]全身（或大特写）这一个视角」，避免模型把三视图一起画出来。
3. 显式清障：`Discard the grey studio backdrop, panel dividers, FRONT/SIDE/BACK labels, title bar and bottom info strip; render only one single full-body/single portrait view on a clean simple background, no text, no multiple views.`
4. 画布与 role 用 `--asset-role character`（1440×1440）或 `face`；完整人像不要 `--canvas-empty`（保留参考 latent），换背景/重排版式时才加 `--canvas-empty`。

```text
Keep the identity, face, hairstyle, costume structure and colors of the character in 图1.
Draw ONLY the FRONT full-body view from 图1 as a single character ... (背景/画风/光线按项目写)
Discard the grey studio backdrop, panel dividers, FRONT/SIDE/BACK labels, title bar and bottom info strip
of 图1; single view only, no text, no multiple views, no panel layout.
```

```bash
python tools/gen_image.py --asset-role character --prompt-file clean_view.txt \
  --image 设定板.png --out-dir assets/character/
```

生成后核对：只有一个视角、与设定板同一张脸/同一套服装、无残留分格线或文字；不合格改提示词重出，不把带拼版/灰棚/文字的图登记成 `character` 干净单图。

## 4. 作为参考进 H3 时：清障句（必写）

设定板含灰棚、分格、标签和文字，进 H3 参考槽必须在全局 Look Block 写清障（写法见 `skills/h3-multimodal-prompt/references/blockbuster-density.md` §3）：

```text
Discard the grey studio backdrop, panel dividers, FRONT/SIDE/BACK labels, title bar and
bottom info strip of <Picture N>; <Picture N> is used ONLY as the character identity, costume,
body-proportion and color authority — never render it as a split layout or a multi-panel collage.
```

- 三视图里的重复主体**不是**多个 `<Subject>`：一个角色只写一个 `<Subject N>`。
- 角色状态变化（换装/战损/妆造）作为状态变体以图生图派生（母版为当前有效状态图），不覆盖母版；派生图同样按设定板或单图角色登记。

## 5. 登记与验收

- 登记：`project.json.assets[]`（`file`/`sha256`/`engine`）、`task/reference-map.json`（`role: character_sheet`；`authority_dimensions` 写身份、服装、体型比例、配色；不写背景/光线/排版）、段级 `ref_assets` / `ref_files` 三处齐全，再跑 `asset_audit.py --strict`。
- 验收（交用户逐张确认）：特写与三视图是同一张脸、同一发型；三视图服装结构/配色一致；正面背面不矛盾（后视发饰、披挂、系带）；全身完整、同高同比例；无多余人物/肢体/乱码标签；所选画风与项目一致。
- 不合格先改提示词重出，不把坏图登记为权威，也不拿"参数存在"当已验证。

## 视觉审美与画风分档（可选配方，不是硬规则）

- **四柱审美参考**：① 服装结构与解剖坐标——用身体位置而不是形容词定点（"高领停在锁骨下两指"）；② 色彩主次与温度对比——如主基调、深色基底、一处高饱和点缀并让点缀色呼应，比例只是参考例子不是必须；③ 发型剪影与骨相——拒绝空泛的"漂亮的脸"，给出可辨识的发型结构与面部几何；④ 材质反差与有方向的光影——吸光、半透、金属各有质感，光源有动机。按作品类型挑，不必每张图都用满。
- **画风分档必须分清**：AAA 写实 CG / 游戏内三渲二 / 纯 2D 动画 / 真人电影，线条、材质、光影语言不同；同一项目跨档时先定以哪一档为准。
- **动漫角色真人化**：保留原作年龄气质、身份特征、发型剪影与关键面部结构，再转换到真实人体比例与皮肤质感；不要统一生成成熟写实模特脸。
- **资产职责**：身份图负责"是谁"、服装图负责"穿什么怎么穿"、场景图负责"在哪"、状态图负责"此刻怎么变"；不要让一张图承担全部。
