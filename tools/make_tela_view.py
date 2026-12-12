#!/usr/bin/env python3
"""给既有的 ComfyUI 工程补一份 Tela 视图——不重建、不读不写提示词。

老工程是 ComfyUI 构建产物（project.json 里没有 tela_checkpoint / tela_project），
在启动器菜单里切到 Tela 会因为没有 Tela 模板视图而被 Runner 拒绝。重新构建代价大，
而且会重写提示词文件；本工具只做结构搬运：

  1. 读写 project.json（只动 engine / workflow 指针 / map / tela_* 四个字段）；
  2. 写 project.tela.json（engine=tela 的自洽视图）；
  3. 写 tela/workflow_tela_{ref2va,image}.api.json（包内单节点模板 + 本机权重）；
  4. 在 execution-policy.json 上补 tela_base_url / tela_transport / tela_models，
     已有值不覆盖。

scenes 里的 prompt 字段原样复制，本工具不解析、不打印、不落任何提示词文件。

用法：
  python tools/make_tela_view.py <任务目录>
  python tools/make_tela_view.py <任务目录> --checkpoint minimax_h3_hybrid_fl2va_ref2va_b25-49-int8.safetensors \
      --quant "dit=int8,vae-video-dec=int8" --lora "pika_h3_flex_ref2va_v1_bf16.safetensors:1.0:fold"
  python tools/make_tela_view.py <任务目录> --force      # 覆盖已有的 Tela 视图

不给 --checkpoint 时调 tools/tela_env.py resolve-ref2va，从本机 doctor 扫描结果里选
一份兼容的 Ref2VA 权重；选不到就退出 1，绝不猜。
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path


def load_build_module(repo: Path):
    """按路径加载 templates/build.py，复用它的视图生成函数（唯一实现，不复制一份）。"""
    path = repo / "templates" / "build.py"
    if not path.is_file():
        raise SystemExit(f"找不到 {path}（--skillpack-root 指向含 templates/ 的仓库根）")
    spec = importlib.util.spec_from_file_location("h3av_build_for_view", path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def resolve_tela(repo: Path) -> dict:
    probe = repo / "tools" / "tela_env.py"
    if not probe.is_file():
        raise SystemExit(f"找不到 {probe}")
    env = dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8", PYTHONDONTWRITEBYTECODE="1")
    r = subprocess.run([sys.executable, "-X", "utf8", str(probe), "resolve-ref2va", "--json"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
    try:
        data = json.loads(r.stdout)
    except ValueError:
        raise SystemExit("resolve-ref2va 没有返回 JSON：\n" + (r.stdout or "") + (r.stderr or ""))
    if not data.get("ok"):
        lines = ["没有可自动选用的 Ref2VA 权重。"]
        for item in data.get("rejected_checkpoints") or []:
            lines.append(f"  - {item.get('name')}：{item.get('reason')}")
        lines.append("用 --checkpoint/--quant 显式指定，或先补权重（见 TELA_SETUP_GUIDE.md）。")
        raise SystemExit("\n".join(lines))
    return data


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="为既有工程生成 Tela 视图（不碰提示词）")
    ap.add_argument("task", help="任务目录（含 project.json）")
    ap.add_argument("--project", default="project.json",
                    help="要迁移的工程文件（变体工程写 project_xxx.json；视图名随之变 <stem>.tela.json）")
    ap.add_argument("--skillpack-root", default="", help="skill 仓库根（缺省=本工具所在仓库）")
    ap.add_argument("--checkpoint", default="", help="显式权重文件名（须与 --quant 一起给）")
    ap.add_argument("--quant", default="", help='例如 "dit=int8,vae-video-dec=int8"')
    ap.add_argument("--lora", default="", help="显式 LoRA 规格（如 name:1.0:branch）；"
                                               "不给则不带 LoRA，避免旧模板的 :fold 落到 NVFP4 上")
    ap.add_argument("--force", action="store_true", help="覆盖已存在的 Tela 视图")
    args = ap.parse_args(argv)

    repo = Path(args.skillpack_root).resolve() if args.skillpack_root else Path(__file__).resolve().parents[1]
    root = Path(args.task).resolve()
    proj_path = root / args.project
    if not proj_path.is_file():
        raise SystemExit(f"找不到 {proj_path}")
    project = json.loads(proj_path.read_text(encoding="utf-8"))
    # 变体工程（project_erotic_30.json 这类）各自要一份视图，名字跟着工程走
    tela_name = ("project.tela.json" if proj_path.name == "project.json"
                 else proj_path.stem + ".tela.json")

    tela_view = root / tela_name
    if tela_view.exists() and not args.force:
        raise SystemExit(f"{tela_view.name} 已存在；确认要重建请加 --force")

    if args.checkpoint:
        if not args.quant:
            raise SystemExit("给了 --checkpoint 就必须同时给 --quant（checkpoint 与量化必须成对）")
        tela = {"checkpoint": args.checkpoint, "quant": args.quant,
                "lora": args.lora or None}
    else:
        if args.lora:
            raise SystemExit("--lora 只与显式 --checkpoint 一起用；自动解析会从 profiles 带出配套 LoRA")
        tela = resolve_tela(repo)
        print(f"权重：{tela['checkpoint']} / {tela['quant']}（来源：{tela.get('source', 'resolve-ref2va')}）")
        if tela.get("lora"):
            print(f"LoRA：{tela['lora']}（{tela.get('lora_mode') or '未声明模式'}）")

    build = load_build_module(repo)

    pol_path = root / "execution-policy.json"
    policy = {}
    if pol_path.is_file():
        try:
            policy = json.loads(pol_path.read_text(encoding="utf-8"))
        except ValueError:
            raise SystemExit(f"{pol_path} 不是合法 JSON，先修好再跑")

    writes: dict[Path, str] = {}
    notes = build.stage_tela_dual_engine(project, root, writes, repo, tela)

    # 视图名对齐本工程（变体工程不能都写 project.tela.json，否则互相覆盖）
    stage_key = root / build.TELA_PROJECT_NAME
    if tela_name != build.TELA_PROJECT_NAME and stage_key in writes:
        writes[root / tela_name] = writes.pop(stage_key)
    project["tela_project"] = tela_name

    # Tela 视图里的服务地址要跟 policy 一致：视图默认写 8791，换过端口就跟着换，
    # 否则 Runner 与 serve 会各指一处。显存档位与文本量化同理——视图不写这两项时
    # 启动器会退回默认，必须在重建时从 policy 抄过去，不能让它们凭空消失。
    tp_key = root / tela_name
    if tp_key in writes:
        obj = json.loads(writes[tp_key])
        if policy.get("tela_base_url"):
            obj["tela_server"] = policy["tela_base_url"]
        for k in ("tela_vram_budget", "tela_text_quant"):
            if policy.get(k):
                obj[k] = policy[k]
            elif not obj.get(k):
                print(f"  note: execution-policy.json 没有 {k}，视图沿用缺省")
        writes[tp_key] = build.dumps(obj)

    for path, body in writes.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8", newline="\n")
        print("  写入 " + path.relative_to(root).as_posix())

    # 主 project.json：只补指针，其余原样（含 scenes，不解析内容）
    proj_path.write_text(build.dumps(project), encoding="utf-8", newline="\n")
    print(f"  更新 {proj_path.name}（tela_enabled / tela_project / tela_checkpoint / tela_quant）")

    policy.setdefault("tela_base_url", "http://127.0.0.1:8791")
    policy.setdefault("tela_transport", "server")
    models = os.environ.get("TELA_MODELS") or (tela.get("models_dir") if isinstance(tela, dict) else "")
    if models:
        policy.setdefault("tela_models", str(models))
    tela_bin = os.environ.get("TELA_BIN")
    if tela_bin:
        policy.setdefault("tela_bin", tela_bin)
    pol_path.write_text(json.dumps(policy, ensure_ascii=False, indent=2) + "\n",
                        encoding="utf-8", newline="\n")
    print("  更新 execution-policy.json（tela_base_url / tela_transport / tela_models）")

    for n in notes:
        print("  note: " + n)
    print(f"OK：切引擎时启动器会用 {tela_name}；ComfyUI 路线不受影响。")
    print("提示：tela serve 的端口若落在 Windows 保留段（WSA 10013），改 tela_base_url 换端口。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


