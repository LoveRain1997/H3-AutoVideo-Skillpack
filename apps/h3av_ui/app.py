"""H3 AutoVideo 工程台（tkinter 原生窗口，零依赖）。

为什么是 tkinter：规格第八条原则要的是「终端用户不安装界面也能完整操作」，
反过来也成立——**界面不该给用户添依赖**。tkinter 随 Python 自带，不用装任何
东西，打开就是一个本机窗口；界面只管理项目、配置与产物，执行一律走命令行
（`scripts/h3av.py`），这里没有任何生成逻辑。

启动：
    python scripts/h3av_ui.py
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import threading
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from . import view_model as vm
from .service import CliError, H3avService, projects_home


def _package_version() -> str:
    """读仓库版本号；只用于窗口标识，读不到就显示 dev。"""
    try:
        data = json.loads((Path(__file__).resolve().parents[2] / "VERSION.json")
                          .read_text(encoding="utf-8"))
        return str(data.get("package_version") or "")
    except Exception:
        return ""

LAYERS = ("project", "target", "job", "run")
LAYER_LABELS = {"project": "项目默认", "target": "Target", "job": "Job（段）", "run": "Run"}
TASK_ACTIVE_STATES = {"queued", "running", "pause_requested", "paused",
                      "stop_requested", "stopping"}


def _tree(parent, columns, widths=None):
    """一张表：竖直滚动条 + 可调列宽。"""
    frame = ttk.Frame(parent)
    frame.rowconfigure(0, weight=1)
    frame.columnconfigure(0, weight=1)
    tree = ttk.Treeview(frame, columns=list(columns), show="headings", selectmode="browse")
    for i, name in enumerate(columns):
        tree.heading(name, text=name)
        width = (widths or {}).get(name, 120)
        tree.column(name, width=width, anchor="w", stretch=(name in ("参数", "显示名", "文件", "路径")))
    vsb = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
    tree.configure(yscrollcommand=vsb.set)
    tree.grid(row=0, column=0, sticky="nsew")
    vsb.grid(row=0, column=1, sticky="ns")
    return frame, tree


class H3avApp:
    """工程台窗口。"""

    def __init__(self, root: tk.Tk, service: H3avService | None = None,
                 project: str | None = None):
        self.root = root
        self.service = service or H3avService()
        self.project = project
        self.version = _package_version() or "dev"
        self.catalog: dict = {}
        self._task_id: str | None = None
        self._engine_loaded_for: str | None = None
        self._task_watch = False
        self._models = None
        self._readiness = None
        self.engine_scan: dict = {}
        self._scan_loaded = False
        # CLI 后台化：结果缓存 + 代次防串 + 线程去重（换项目/重复点不堆叠）
        self._cache: dict[tuple[str, str], object] = {}
        self._gen: dict[str, int] = {}
        self._bg_busy: set[str] = set()
        self._bg_lock = threading.Lock()
        self._build()
        self.refresh_projects()
        # 首页不要长期停在“还没检查”：启动后后台探一次本机工具，结果走缓存。
        self.root.after(600, lambda: self._refresh_engine_scan(tell=False))
        self.root.after(3000, self._tick_tasks)
        if project:
            self.select_project(project)

    # ---------------------------------------------------------------- 界面

    def _build(self):
        self.root.title(f"H3 AutoVideo v{self.version} · 项目 / 生成 / 视频")
        self.root.geometry("1180x780")
        style = ttk.Style(self.root)
        try:
            style.configure("Accent.TButton", font=("Microsoft YaHei UI", 11, "bold"),
                            padding=(16, 7))
        except tk.TclError:
            pass

        menu = tk.Menu(self.root)
        run_menu = tk.Menu(menu, tearoff=0)
        run_menu.add_command(label="准备提示词（只检查）", command=self.on_build_dry,
                             accelerator="Ctrl+B")
        run_menu.add_command(label="准备提示词", command=self.on_build, accelerator="Ctrl+Shift+B")
        run_menu.add_command(label="开始生成视频", command=self.on_generate, accelerator="Ctrl+G")
        run_menu.add_separator()
        run_menu.add_command(label="检查设置", command=self.on_check, accelerator="Ctrl+K")
        run_menu.add_command(label="刷新", command=self.on_refresh, accelerator="F5")
        menu.add_cascade(label="操作", menu=run_menu)
        self.root.config(menu=menu)
        self.root.bind("<Control-b>", lambda e: self.on_build_dry())
        self.root.bind("<Control-B>", lambda e: self.on_build())
        self.root.bind("<Control-g>", lambda e: self.on_generate())
        self.root.bind("<Control-k>", lambda e: self.on_check())
        self.root.bind("<F5>", lambda e: self.on_refresh())

        header = ttk.Frame(self.root, padding=(12, 8))
        header.pack(fill="x")
        ttk.Label(header, text="H3 AutoVideo",
                  font=("Segoe UI", 14, "bold")).pack(side="left")
        ttk.Label(header, text=f"v{self.version}", foreground="#666").pack(
            side="left", padx=(6, 0))
        self.advanced_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(header, text="显示高级功能", variable=self.advanced_var,
                        command=self._apply_mode).pack(side="right")

        # 常驻状态条：不点任何页也能看到“项目 / 工具 / 任务 / 成片”四个结论。
        strip = ttk.Frame(self.root, padding=(12, 2, 12, 4))
        strip.pack(fill="x")
        self.sb_project = ttk.Label(strip, text="● 项目：未选择")
        self.sb_engine = ttk.Label(strip, text="● 出片：—")
        self.sb_task = ttk.Label(strip, text="● 任务：空闲")
        self.sb_output = ttk.Label(strip, text="● 成片：无")
        for label in (self.sb_project, self.sb_engine, self.sb_task, self.sb_output):
            label.pack(side="left", padx=(0, 12))
        self.sb_preflight = ttk.Label(strip, text="还没预检", foreground="#666")
        self.sb_preflight.pack(side="left", padx=(0, 8))
        ttk.Button(strip, text="生成前预检", width=11,
                   command=self.on_home_preflight).pack(side="right")

        body = ttk.Frame(self.root, padding=(8, 0, 8, 4))
        body.pack(fill="both", expand=True)
        body.columnconfigure(1, weight=1)
        body.rowconfigure(0, weight=1)
        self.side = self._build_side(body)
        self.side.grid(row=0, column=0, sticky="ns", padx=(0, 8))
        self.content = self._build_tabs(body)
        self.content.grid(row=0, column=1, sticky="nsew")
        self.status = ttk.Label(self.root, text=f"就绪 · v{self.version}", anchor="w")
        self.status.pack(fill="x", side="bottom")
        ttk.Label(self.root, text=f"H3 AutoVideo · v{self.version}", anchor="e",
                  foreground="#666").pack(fill="x", side="bottom", padx=8)

    def _build_side(self, parent) -> ttk.Frame:
        side = ttk.Frame(parent, padding=4)
        ttk.Label(side, text="我的项目").pack(anchor="w")
        list_frame = ttk.Frame(side)
        list_frame.pack(fill="both", expand=True)
        self.project_list = tk.Listbox(list_frame, exportselection=False, width=34)
        sb = ttk.Scrollbar(list_frame, orient="vertical", command=self.project_list.yview)
        self.project_list.configure(yscrollcommand=sb.set)
        self.project_list.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.project_list.bind("<<ListboxSelect>>", self._on_project_pick)

        self.path_var = tk.StringVar()
        ttk.Label(side, textvariable=self.path_var, foreground="#666",
                  wraplength=240).pack(fill="x", pady=(6, 2))
        row = ttk.Frame(side)
        row.pack(fill="x")
        ttk.Button(row, text="新建…", width=8, command=self.on_new_project).pack(side="left")
        ttk.Button(row, text="导入现有项目…", width=14,
                   command=self.on_import_project).pack(side="left", padx=(4, 0))
        row2 = ttk.Frame(side)
        row2.pack(fill="x", pady=(4, 0))
        ttk.Button(row2, text="打开文件夹", width=10, command=self.on_open_dir).pack(side="left")
        ttk.Button(row2, text="从列表移除", width=12,
                   command=self.on_remove_project).pack(side="left", padx=(4, 0))
        self.info_var = tk.StringVar(value="")
        ttk.Label(side, textvariable=self.info_var, justify="left", wraplength=240,
                  foreground="#555").pack(anchor="w", pady=(6, 0))
        ttk.Label(side, text="这里是项目列表；日常用“开始”页即可。",
                  foreground="#777", wraplength=240).pack(anchor="w", pady=(8, 0))
        return side

    def _apply_mode(self):
        """默认只显示三页；高级页和项目列表按需出现。"""
        advanced = bool(self.advanced_var.get())
        for page in (self.params_page, self.controls_page, self.engine_page,
                     self.layers_page, self.models_page, self.log_page):
            self.notebook.tab(page, state="normal" if advanced else "hidden")
        if advanced:
            self.side.grid()
        else:
            self.side.grid_remove()
            selected = self.notebook.select()
            if selected and selected not in (str(self.home_page), str(self.settings_page),
                                             str(self.task_page), str(self.artifacts_page)):
                self.notebook.select(self.home_page)

    def _build_tabs(self, parent) -> ttk.Frame:
        holder = ttk.Frame(parent)
        self.notebook = ttk.Notebook(holder)
        self.notebook.pack(fill="both", expand=True)
        self.home_page = self._build_home_tab()
        self.notebook.add(self.home_page, text="开始")
        self.settings_page = self._build_settings_tab()
        self.notebook.add(self.settings_page, text="设置")
        self.params_page = self._build_params_tab()
        self.notebook.add(self.params_page, text="参数")
        self.controls_page = self._build_controls_tab()
        self.notebook.add(self.controls_page, text="高级设置")
        self.engine_page = self._build_engines_tab()
        self.notebook.add(self.engine_page, text="出片方式")
        self.layers_page = self._build_layers_tab()
        self.notebook.add(self.layers_page, text="设置层级")
        self.models_page = self._build_models_tab()
        self.notebook.add(self.models_page, text="模型文件")
        self.task_page = self._build_tasks_tab()
        self.notebook.add(self.task_page, text="进度")
        self.artifacts_page = self._build_artifacts_tab()
        self.notebook.add(self.artifacts_page, text="视频")
        self.log_page = self._build_log_tab()
        self.notebook.add(self.log_page, text="运行记录")
        self.notebook.bind("<<NotebookTabChanged>>", self._on_tab_changed)
        self._apply_mode()
        return holder

    def _build_home_tab(self) -> ttk.Frame:
        """普通用户入口：先回答“现在能不能生成”，再给下一步动作。"""
        page = ttk.Frame(self.root, padding=(22, 16))
        page.columnconfigure(0, weight=1)

        head = ttk.Frame(page)
        head.grid(row=0, column=0, sticky="ew")
        ttk.Label(head, text="H3 AutoVideo",
                  font=("Microsoft YaHei UI", 20, "bold")).pack(anchor="w")
        ttk.Label(head, text="选项目 → 看检查 → 生成 → 看成片；参数和工作流都收在高级里。",
                  font=("Microsoft YaHei UI", 10), foreground="#555").pack(
            anchor="w", pady=(4, 0))

        project = ttk.LabelFrame(page, text=" 当前项目 ", padding=(12, 10))
        project.grid(row=1, column=0, sticky="ew", pady=(14, 0))
        prow = ttk.Frame(project)
        prow.pack(fill="x")
        self.home_project_var = tk.StringVar()
        self.home_project_box = ttk.Combobox(prow, textvariable=self.home_project_var,
                                              state="readonly", width=54)
        self.home_project_box.pack(side="left", fill="x", expand=True)
        self.home_project_box.bind("<<ComboboxSelected>>", self._on_home_project_pick)
        ttk.Button(prow, text="导入现有项目…", width=14,
                   command=self.on_import_project).pack(side="left", padx=(6, 0))
        ttk.Button(prow, text="新建项目…", width=10,
                   command=self.on_new_project).pack(side="left", padx=(6, 0))
        ttk.Button(prow, text="刷新", width=6,
                   command=self.on_home_refresh_projects).pack(side="left", padx=(6, 0))
        self.home_project_detail = tk.StringVar(value="还没有选择项目。先导入一个现有项目。")
        ttk.Label(project, textvariable=self.home_project_detail, wraplength=1080,
                  foreground="#333").pack(anchor="w", pady=(8, 0))

        # 下一步：只保留一个主按钮，按预检结果自动换动作，避免用户自己判断。
        next_card = ttk.LabelFrame(page, text=" 下一步 ", padding=(14, 12))
        next_card.grid(row=2, column=0, sticky="ew", pady=(12, 0))
        nrow = ttk.Frame(next_card)
        nrow.pack(fill="x")
        self.home_next_var = tk.StringVar(value="导入或新建项目")
        ttk.Label(nrow, textvariable=self.home_next_var,
                  font=("Microsoft YaHei UI", 15, "bold")).pack(side="left")
        self.home_next_btn = ttk.Button(nrow, text="去选择项目", style="Accent.TButton",
                                        command=self.on_home_next)
        self.home_next_btn.pack(side="right")
        self.home_next_hint = tk.StringVar(
            value="还没有项目。先导入现有项目，或新建一个舞蹈 / 短剧工程。")
        ttk.Label(next_card, textvariable=self.home_next_hint, wraplength=1080,
                  foreground="#555").pack(anchor="w", pady=(8, 0))
        self.home_task_status = tk.StringVar(value="还没有开始生成")
        ttk.Label(next_card, textvariable=self.home_task_status, wraplength=1080,
                  foreground="#333").pack(anchor="w", pady=(4, 0))

        # 出片工具：保留原有切换能力，但只占一行。
        engine = ttk.Frame(page)
        engine.grid(row=3, column=0, sticky="ew", pady=(10, 0))
        ttk.Label(engine, text="出片工具").pack(side="left")
        self.home_engine_var = tk.StringVar(value="ComfyUI")
        self.home_engine_box = ttk.Combobox(
            engine, textvariable=self.home_engine_var, state="readonly", width=20,
            values=["ComfyUI", "Tela"])
        self.home_engine_box.pack(side="left", padx=(6, 10))
        ttk.Button(engine, text="检查本机工具", width=12,
                   command=self.on_home_check_engine).pack(side="left")
        ttk.Button(engine, text="切换方式", width=9,
                   command=self.on_home_switch_engine).pack(side="left", padx=(6, 0))
        ttk.Button(engine, text="设置安装位置", width=12,
                   command=lambda: self.notebook.select(self.settings_page)).pack(
            side="left", padx=(6, 0))
        self.home_engine_status = tk.StringVar(
            value="当前出片方式由项目配置决定；高级用户可在这里切换。")
        ttk.Label(engine, textvariable=self.home_engine_status,
                  foreground="#666").pack(side="left", padx=(12, 0))

        # 四张检查卡：项目 / 工具 / 模型 / 成片。只读现有 CLI 结果，不另造业务逻辑。
        checks = ttk.LabelFrame(page, text=" 生成前检查 ", padding=(12, 10))
        checks.grid(row=4, column=0, sticky="ew", pady=(12, 0))
        for col in range(4):
            checks.columnconfigure(col, weight=1, uniform="readiness")
        self.readiness_vars: dict[str, tk.StringVar] = {}
        self.readiness_labels: dict[str, ttk.Label] = {}
        cards = (
            ("project", "项目", "切换 / 新建", self.on_home_choose_project),
            ("engine", "出片工具", "检查", self.on_home_preflight),
            ("models", "模型文件", "查看", lambda: self.notebook.select(self.models_page)),
            ("output", "成片", "打开", self.on_home_open_output),
        )
        for col, (key, title, action, command) in enumerate(cards):
            card = ttk.LabelFrame(checks, text=title, padding=(10, 8))
            card.grid(row=0, column=col, sticky="nsew",
                      padx=(0 if col == 0 else 6, 0))
            var = tk.StringVar(value="未检查")
            label = ttk.Label(card, textvariable=var, wraplength=220,
                              foreground="#555", justify="left")
            label.pack(anchor="w", fill="x")
            self.readiness_vars[key] = var
            self.readiness_labels[key] = label
            ttk.Button(card, text=action, width=10,
                       command=command).pack(anchor="w", pady=(6, 0))

        self.home_output_status = tk.StringVar(value="还没有视频")
        ttk.Label(page, textvariable=self.home_output_status, wraplength=1080,
                  foreground="#666").grid(row=5, column=0, sticky="w", pady=(8, 0))
        return page

    def _build_settings_tab(self) -> ttk.Frame:
        """普通用户设置：只放“这台电脑装在哪、找没找到、怎么装”。"""
        page = ttk.Frame(self.root, padding=(16, 12))
        ttk.Label(page, text="这台电脑上的出片工具",
                  font=("Microsoft YaHei UI", 14, "bold")).pack(anchor="w")
        ttk.Label(page, text="工具会自动扫描常见安装位置；找不到时，用下面的按钮选一下文件夹。",
                  foreground="#555").pack(anchor="w", pady=(4, 8))

        frame, self.scan_tree = _tree(
            page, vm.ENGINE_SCAN_COLUMNS,
            {"工具": 90, "状态": 80, "位置": 430, "模型 / LoRA": 220, "服务": 180})
        frame.pack(fill="both", expand=True)

        bar = ttk.Frame(page)
        bar.pack(fill="x", pady=(8, 0))
        ttk.Button(bar, text="重新扫描", command=self.on_scan_engines).pack(side="left")
        ttk.Button(bar, text="选择 ComfyUI 文件夹…",
                   command=self.on_pick_comfyui).pack(side="left", padx=(6, 0))
        ttk.Button(bar, text="选择 Tela 程序…",
                   command=self.on_pick_tela_bin).pack(side="left", padx=(6, 0))
        ttk.Button(bar, text="选择 Tela 模型文件夹…",
                   command=self.on_pick_tela_models).pack(side="left", padx=(6, 0))
        ttk.Button(bar, text="打开安装说明",
                   command=self.on_open_help).pack(side="right")

        self.scan_status = tk.StringVar(value="点“重新扫描”查看本机情况")
        ttk.Label(page, textvariable=self.scan_status, wraplength=1080,
                  foreground="#333").pack(anchor="w", pady=(10, 0))
        ttk.Label(page, text="ComfyUI 与 Tela 至少找到一个，才能真正开始生成视频。",
                  foreground="#666").pack(anchor="w", pady=(4, 0))
        return page

    def _build_controls_tab(self) -> ttk.Frame:
        """工程策略：参考图增强（工程级）、一镜到底（CF 的 Job 级）。"""
        page = ttk.Frame(self.root, padding=6)
        frame, self.control_tree = _tree(page, vm.CONTROL_COLUMNS,
                                         {"控制项": 220, "显示名": 260, "当前值": 110,
                                          "可改层": 110, "说明": 420})
        frame.pack(fill="both", expand=True)
        self.control_tree.bind("<<TreeviewSelect>>", self._on_control_pick)

        edit = ttk.Frame(page)
        edit.pack(fill="x", pady=(6, 0))
        self.control_name_var = tk.StringVar()
        ttk.Label(edit, text="控制项").pack(side="left")
        ttk.Entry(edit, textvariable=self.control_name_var, width=30,
                  state="readonly").pack(side="left", padx=(4, 12))
        self.control_value_var = tk.StringVar()
        self.control_value_box = ttk.Combobox(edit, textvariable=self.control_value_var, width=14,
                                              values=["true", "false"], state="readonly")
        self.control_value_box.pack(side="left", padx=(0, 12))
        ttk.Label(edit, text="段 id").pack(side="left")
        self.control_job_var = tk.StringVar()
        ttk.Entry(edit, textvariable=self.control_job_var, width=8).pack(side="left", padx=(4, 12))
        ttk.Button(edit, text="写入这一层", command=self.on_save_control).pack(side="left")

        self.control_note = tk.Text(page, height=5, wrap="word", background="#f5f5f0",
                                    foreground="#222", relief="flat")
        self.control_note.pack(fill="x", pady=(6, 0))
        self.control_note.configure(state="disabled")
        return page

    def _build_params_tab(self) -> ttk.Frame:
        page = ttk.Frame(self.root, padding=6)
        controls = ttk.Frame(page)
        controls.pack(fill="x")
        ttk.Label(controls, text="改到哪一层").pack(side="left")
        self.layer_var = tk.StringVar(value="project")
        self.layer_box = ttk.Combobox(controls, textvariable=self.layer_var, width=10,
                                      values=[LAYER_LABELS[name] for name in LAYERS],
                                      state="readonly")
        self.layer_box.pack(side="left", padx=(4, 12))
        self.layer_box.bind("<<ComboboxSelected>>", lambda e: self._sync_layer_inputs())
        ttk.Label(controls, text="段 id").pack(side="left")
        self.job_var = tk.StringVar()
        self.job_entry = ttk.Entry(controls, textvariable=self.job_var, width=8)
        self.job_entry.pack(side="left", padx=(4, 12))
        ttk.Label(controls, text="引擎").pack(side="left")
        self.engine_var = tk.StringVar(value="comfyui")
        self.engine_box = ttk.Combobox(controls, textvariable=self.engine_var, width=8,
                                       values=["comfyui", "tela"], state="readonly")
        self.engine_box.pack(side="left", padx=(4, 12))
        ttk.Label(controls, text="过滤").pack(side="left")
        self.filter_var = tk.StringVar()
        self.filter_entry = ttk.Entry(controls, textvariable=self.filter_var, width=24)
        self.filter_entry.pack(side="left", padx=(4, 0))
        self.filter_entry.bind("<KeyRelease>", lambda e: self._render_params())

        body = ttk.Frame(page)
        body.pack(fill="both", expand=True, pady=6)
        param_frame, self.param_tree = _tree(
            body, vm.PARAM_COLUMNS,
            {"参数": 190, "显示名": 150, "当前值": 180, "选项 / 枚举": 150,
             "引擎映射": 110, "兼容性": 160})
        param_frame.pack(fill="both", expand=True)
        self.param_tree.bind("<<TreeviewSelect>>", self._on_param_pick)
        lora_frame, self.lora_tree = _tree(
            body, vm.LORA_COLUMNS, {"LoRA": 320, "模式要求": 90})
        lora_frame.pack(fill="both", expand=True)
        self.lora_tree.bind("<<TreeviewSelect>>", self._on_lora_pick)

        edit = ttk.Frame(page)
        edit.pack(fill="x")
        ttk.Label(edit, text="参数名").pack(side="left")
        self.param_name_var = tk.StringVar()
        ttk.Entry(edit, textvariable=self.param_name_var,
                  width=38).pack(side="left", padx=(4, 12))
        ttk.Label(edit, text="值").pack(side="left")
        self.value_var = tk.StringVar()
        value_holder = ttk.Frame(edit)
        value_holder.pack(side="left", padx=(4, 12))
        self.value_entry = ttk.Entry(value_holder, textvariable=self.value_var, width=24)
        self.value_entry.pack()
        self.value_combo = ttk.Combobox(value_holder, textvariable=self.value_var,
                                        width=22, state="readonly")
        ttk.Button(edit, text="写入这一层", command=self.on_save_parameter).pack(side="left")
        ttk.Button(edit, text="删掉这一层的值", command=self.on_delete_parameter).pack(side="left")

        self.detail = tk.Text(page, height=6, wrap="word", background="#f5f5f0",
                              foreground="#222", relief="flat")
        self.detail.pack(fill="x", pady=(6, 0))
        self.detail.configure(state="disabled")
        self._sync_layer_inputs()
        return page

    def _build_layers_tab(self) -> ttk.Frame:
        page = ttk.Frame(self.root, padding=6)
        self.layers_text = tk.Text(page, wrap="none", background="#f5f5f0", foreground="#222")
        self.layers_text.pack(fill="both", expand=True)
        self.layers_text.configure(state="disabled")
        return page

    def _build_models_tab(self) -> ttk.Frame:
        page = ttk.Frame(self.root, padding=6)
        frame, self.model_tree = _tree(page, vm.MODEL_COLUMNS,
                                       {"类别": 110, "文件": 380, "格式 / 量化": 150})
        frame.pack(fill="both", expand=True)
        return page

    def _build_engines_tab(self) -> ttk.Frame:
        page = ttk.Frame(self.root, padding=6)
        bar = ttk.Frame(page)
        bar.pack(fill="x")
        ttk.Label(bar, text="目标引擎").pack(side="left")
        self.engine_target_var = tk.StringVar(value="comfyui")
        ttk.Combobox(bar, textvariable=self.engine_target_var,
                     values=["comfyui", "tela"], state="readonly",
                     width=10).pack(side="left", padx=(4, 10))
        self.engine_force_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(bar, text="强制重建 Tela", variable=self.engine_force_var).pack(side="left")
        ttk.Button(bar, text="刷新", width=6, command=self.on_engine_refresh).pack(side="right")
        ttk.Button(bar, text="重检路由", width=9,
                   command=self.on_engine_route_refresh).pack(side="right", padx=(4, 0))
        ttk.Button(bar, text="切换", width=6, command=self.on_engine_switch).pack(side="right", padx=(4, 0))
        ttk.Button(bar, text="校验", width=6, command=self.on_engine_validate).pack(side="right", padx=(4, 0))
        ttk.Button(bar, text="派生", width=6, command=self.on_engine_derive).pack(side="right", padx=(4, 0))

        self.engine_summary_var = tk.StringVar(value="选中工程后点刷新")
        ttk.Label(page, textvariable=self.engine_summary_var, foreground="#555").pack(
            anchor="w", pady=(6, 0))
        frame, self.engine_tree = _tree(
            page, vm.ENGINE_COLUMNS,
            {"引擎": 90, "当前": 55, "状态": 80, "配置": 150, "工作流": 220, "说明": 300})
        frame.pack(fill="both", expand=True, pady=(6, 0))
        self.engine_tree.tag_configure("ready", foreground="#166534")
        self.engine_tree.tag_configure("stale", foreground="#b45309")
        self.engine_tree.tag_configure("missing", foreground="#b91c1c")
        self.engine_tree.tag_configure("invalid", foreground="#b91c1c")
        self.engine_tree.bind("<<TreeviewSelect>>", self._on_engine_pick)

        self.engine_detail_text = tk.Text(page, height=7, wrap="word", background="#f5f5f0",
                                          foreground="#222", relief="flat")
        self.engine_detail_text.pack(fill="x", pady=(6, 0))
        self.engine_detail_text.configure(state="disabled")

        assets = ttk.LabelFrame(page, text="这个项目实际会用到的模型和 LoRA", padding=(8, 6))
        assets.pack(fill="both", expand=True, pady=(8, 0))
        aframe, self.engine_asset_tree = _tree(
            assets, vm.ENGINE_ASSET_COLUMNS,
            {"用途": 100, "名字": 420, "当前值": 360, "状态": 100})
        aframe.pack(fill="both", expand=True)

        lora = ttk.Frame(assets)
        lora.pack(fill="x", pady=(6, 0))
        ttk.Label(lora, text="按集 / 按段改 LoRA").pack(side="left")
        self.lora_pick_var = tk.StringVar()
        self.lora_pick_box = ttk.Combobox(lora, textvariable=self.lora_pick_var,
                                          state="readonly", width=38)
        self.lora_pick_box.pack(side="left", padx=(6, 4))
        ttk.Label(lora, text="强度").pack(side="left")
        self.lora_strength_var = tk.StringVar(value="1.0")
        ttk.Entry(lora, textvariable=self.lora_strength_var, width=6).pack(
            side="left", padx=(4, 4))
        ttk.Label(lora, text="模式").pack(side="left")
        self.lora_mode_var = tk.StringVar(value="")
        ttk.Combobox(lora, textvariable=self.lora_mode_var, values=["", "fold", "branch", "ref"],
                     state="readonly", width=8).pack(side="left", padx=(4, 6))
        ttk.Label(lora, text="集").pack(side="left")
        self.lora_episode_var = tk.StringVar(value="按段范围")
        self.lora_episode_box = ttk.Combobox(
            lora, textvariable=self.lora_episode_var, state="readonly", width=14,
            values=["按段范围"])
        self.lora_episode_box.pack(side="left", padx=(4, 6))
        self.lora_episode_box.bind("<<ComboboxSelected>>", self._on_episode_pick)
        ttk.Label(lora, text="从").pack(side="left")
        self.lora_from_var = tk.StringVar()
        ttk.Entry(lora, textvariable=self.lora_from_var, width=6).pack(side="left", padx=(4, 2))
        ttk.Label(lora, text="到").pack(side="left")
        self.lora_to_var = tk.StringVar()
        ttk.Entry(lora, textvariable=self.lora_to_var, width=6).pack(side="left", padx=(4, 6))
        ttk.Button(lora, text="应用到这一段范围",
                   command=self.on_engine_apply_lora).pack(side="left")
        ttk.Button(lora, text="设为整部默认",
                   command=self.on_engine_apply_lora_all).pack(side="left", padx=(4, 0))
        self.lora_apply_status = tk.StringVar(value="留空“从/到”表示整部；段号可写 3 或 S03。")
        ttk.Label(assets, textvariable=self.lora_apply_status,
                  foreground="#555").pack(anchor="w", pady=(4, 0))
        return page

    def _build_tasks_tab(self) -> ttk.Frame:
        page = ttk.Frame(self.root, padding=6)
        bar = ttk.Frame(page)
        bar.pack(fill="x")
        ttk.Label(bar, text="生成范围").pack(side="left")
        self.task_scope_var = tk.StringVar()
        ttk.Entry(bar, textvariable=self.task_scope_var, width=18).pack(side="left", padx=(4, 6))
        ttk.Label(bar, text="留空=全部；3-7=第3到7段；1,5=只生成第1和第5段",
                  foreground="#555").pack(side="left")
        actions = ttk.Frame(page)
        actions.pack(fill="x", pady=(6, 0))
        ttk.Button(actions, text="开始生成", width=9, command=self.on_task_start).pack(side="left")
        ttk.Button(actions, text="重新生成", width=9, command=self.on_task_rerun).pack(side="left", padx=(6, 0))
        ttk.Button(actions, text="暂停", width=6, command=self.on_task_pause).pack(side="left", padx=(12, 0))
        ttk.Button(actions, text="继续", width=6, command=self.on_task_resume).pack(side="left", padx=(6, 0))
        ttk.Button(actions, text="停止", width=6, command=self.on_task_stop).pack(side="left", padx=(6, 0))
        ttk.Button(actions, text="运行记录", width=9, command=self.on_task_logs).pack(side="left", padx=(12, 0))
        ttk.Button(actions, text="刷新", width=6, command=self.on_task_refresh).pack(side="right")

        frame, self.task_tree = _tree(
            page, vm.TASK_COLUMNS,
            {"编号": 190, "状态": 90, "正在做": 110, "开始时间": 150, "更新时间": 150})
        frame.pack(fill="both", expand=True, pady=(6, 0))
        self.task_tree.bind("<<TreeviewSelect>>", self._on_task_pick)

        self.task_detail_text = tk.Text(page, height=8, wrap="word", background="#f5f5f0",
                                        foreground="#222", relief="flat")
        self.task_detail_text.pack(fill="x", pady=(6, 0))
        self.task_detail_text.configure(state="disabled")
        return page

    def _build_artifacts_tab(self) -> ttk.Frame:
        page = ttk.Frame(self.root, padding=6)
        top = ttk.LabelFrame(page, text="视频和文件")
        top.pack(fill="both", expand=True)
        frame, self.artifact_tree = _tree(top, vm.ARTIFACT_COLUMNS,
                                          {"类别": 70, "名称": 200, "路径": 520})
        frame.pack(fill="both", expand=True)
        actions = ttk.Frame(top)
        actions.pack(fill="x", pady=(4, 0))
        ttk.Button(actions, text="打开", command=self.on_open_artifact).pack(side="left")
        ttk.Button(actions, text="打开文件夹", command=self.on_open_artifact_dir).pack(side="left", padx=(4, 0))
        ttk.Button(actions, text="复制位置", command=self.on_copy_artifact).pack(side="left", padx=(4, 0))
        self.artifact_tree.bind("<Double-1>", lambda e: self.on_open_artifact())

        # 成片连续播放：一条时间线、一个播放器，不逐段启动多个窗口
        playbar = ttk.LabelFrame(page, text="连续播放（统一时间线）")
        playbar.pack(fill="x", pady=(6, 0))
        ttk.Button(playbar, text="合成预览", width=10,
                   command=self.on_preview_timeline).pack(side="left")
        ttk.Button(playbar, text="▶ 播放", width=8,
                   command=self.on_preview_play).pack(side="left", padx=(4, 0))
        ttk.Button(playbar, text="⏸ 暂停", width=8,
                   command=self.on_preview_pause).pack(side="left", padx=(2, 0))
        ttk.Button(playbar, text="⏹ 停止", width=8,
                   command=self.on_preview_stop).pack(side="left", padx=(2, 0))
        self.playback_hint = tk.StringVar(value="点“合成预览”生成 preview.mp4，再点“播放”连续看全片")
        ttk.Label(playbar, textvariable=self.playback_hint, foreground="#555").pack(
            side="left", padx=(8, 0))

        bottom = ttk.LabelFrame(page, text="参考图记录（一般不用看）")
        bottom.pack(fill="both", expand=True, pady=(6, 0))
        bar = ttk.Frame(bottom)
        bar.pack(fill="x")
        ttk.Button(bar, text="读取参考图记录", command=self.on_load_resolution).pack(side="left")
        self.resolution_hint = tk.StringVar(value="生成前准备完成后，可在这里核对每段用了哪些参考图")
        ttk.Label(bar, textvariable=self.resolution_hint,
                  foreground="#555").pack(side="left", padx=(8, 0))
        holder = ttk.Frame(bottom)
        holder.pack(fill="both", expand=True)
        holder.rowconfigure(0, weight=1)
        holder.columnconfigure(0, weight=1)
        self.resolution_tree = ttk.Treeview(holder, columns=vm.RESOLUTION_COLUMNS,
                                            show="tree headings", selectmode="browse")
        self.resolution_tree.heading("#0", text="段 / 参考图")
        self.resolution_tree.column("#0", width=380, anchor="w")
        for name in vm.RESOLUTION_COLUMNS:
            self.resolution_tree.heading(name, text=name)
            self.resolution_tree.column(name, width=260, anchor="w", stretch=True)
        vsb = ttk.Scrollbar(holder, orient="vertical", command=self.resolution_tree.yview)
        self.resolution_tree.configure(yscrollcommand=vsb.set)
        self.resolution_tree.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        return page

    def _build_log_tab(self) -> ttk.Frame:
        page = ttk.Frame(self.root, padding=6)
        self.log_text = tk.Text(page, wrap="word", background="#101318", foreground="#d8dee9")
        self.log_text.pack(fill="both", expand=True)
        self.log_text.configure(state="disabled")
        return page

    # ---------------------------------------------------------------- 数据

    def _set_text(self, widget: tk.Text, text: str):
        widget.configure(state="normal")
        widget.delete("1.0", "end")
        widget.insert("1.0", text)
        widget.configure(state="disabled")

    def _append_log(self, text: str):
        self.log_text.configure(state="normal")
        self.log_text.insert("end", text + "\n")
        self.log_text.see("end")
        self.log_text.configure(state="disabled")

    def _fill_tree(self, tree: ttk.Treeview, rows: list[list[str]]):
        tree.delete(*tree.get_children())
        for row in rows:
            tree.insert("", "end", values=row)

    # ---------------------------------------------------------------- 后台 CLI（不阻塞 Tk）
    # 所有慢 CLI 都经这里：线程池里跑，after(0) 回主线程更新控件。
    # 三道保护：①缓存命中直接回主线程、零子进程；②代次不符丢弃旧结果（换项目后
    # 先前线程的慢结果不会覆盖新项目）；③同名任务在跑就不再起一个（防连点堆叠）。

    def _cache_get(self, kind: str, key: str):
        return self._cache.get((kind, key))

    def _cache_set(self, kind: str, key: str, value):
        self._cache[(kind, key)] = value

    def _invalidate(self, *kinds: str, drop_all: bool = False):
        """换项目/改配置后选择性失效缓存。只失效受影响的 kind。"""
        if drop_all:
            self._cache.clear()
            return
        for k in list(self._cache):
            if k[0] in kinds:
                del self._cache[k]

    def _bump_gen(self, kind: str) -> int:
        self._gen[kind] = self._gen.get(kind, 0) + 1
        return self._gen[kind]

    def _bg(self, kind: str, key: str, work, on_done, *, on_error=None,
            use_cache: bool = True):
        """后台跑一个 CLI，完成后回主线程回调。

        work(): 在后台线程执行，返回数据（只做纯 CLI，不碰 Tk）。
        on_done(value): 在主线程执行，更新界面。
        on_error(msg): 在主线程执行，失败提示。
        """
        cache_key = (kind, key)
        if use_cache and cache_key in self._cache:
            self.root.after(0, lambda: on_done(self._cache[cache_key]))
            return
        with self._bg_lock:
            if kind in self._bg_busy:
                return
            self._bg_busy.add(kind)
        gen = self._gen.get(kind, 0)

        def runner():
            try:
                value = work()
            except Exception as ex:                      # noqa: BLE001 - 后台线程不让异常逃逸
                self.root.after(0, lambda e=ex: self._bg_finish(kind, on_error, str(e)))
                return
            self.root.after(0, lambda v=value, g=gen: self._bg_apply(
                kind, key, v, g, on_done, use_cache))

        threading.Thread(target=runner, daemon=True, name=f"h3av-bg-{kind}").start()

    def _bg_finish(self, kind, callback, payload):
        with self._bg_lock:
            self._bg_busy.discard(kind)
        if callback:
            callback(payload)

    def _bg_apply(self, kind, key, value, gen, on_done, use_cache):
        with self._bg_lock:
            self._bg_busy.discard(kind)
        if self._gen.get(kind, 0) != gen:                # 换项目/手动刷新后的旧结果，丢弃
            return
        if use_cache:
            self._cache_set(kind, key, value)
        on_done(value)

    # ---------------------------------------------------------------- 引擎

    def _on_tab_changed(self, _event=None):
        if (self.project and self.notebook.select() == str(self.engine_page)
                and self._engine_loaded_for != self.project):
            self._refresh_engines()
        if (self.notebook.select() == str(self.settings_page)
                and not getattr(self, "_scan_loaded", False)):
            self._refresh_engine_scan()

    # ---------------------------------------------------------------- 设置 / 扫描

    def _apply_engine_scan(self, result, tell: bool):
        """在主线程回填扫描结果（由 _bg 回调）。"""
        self.engine_scan = result
        self._scan_loaded = True
        self._fill_tree(self.scan_tree, vm.engine_scan_rows(result))
        parts = []
        for key, label in (("comfyui", "ComfyUI"), ("tela", "Tela")):
            data = (result or {}).get(key) or {}
            parts.append(f"{label}{'已找到' if data.get('found') else '没找到'}")
        self.scan_status.set("；".join(parts) + "。找不到就用下面的按钮选位置。")
        self._update_readiness()
        if tell:
            self._say("已重新扫描本机工具")

    def _refresh_engine_scan(self, tell: bool = True, force: bool = False):
        """扫描放后台线程：设置页不再阻塞 Tk（实测原来同步要 8.7 秒）。

        结果按本机路径缓存；换项目不自动失效（扫描的是本机安装，与具体工程无关）。
        只有用户点「重新扫描」或保存了安装路径才 force 重扫。
        """
        if not hasattr(self, "scan_tree"):
            return
        if force:
            self._invalidate("engines_scan", drop_all=False)
            self._bump_gen("engines_scan")
        if not force and self._scan_loaded:
            return
        self.scan_status.set("正在扫描本机工具（不卡界面）…")
        self._bg("engines_scan", "local",
                 lambda: self.service.engines_scan(self.project),
                 lambda r: self._apply_engine_scan(r, tell),
                 on_error=lambda msg: self.scan_status.set("扫描失败：" + msg))

    def on_scan_engines(self):
        self._refresh_engine_scan(force=True)

    def _after_path_saved(self, text: str):
        self._say(text)
        self._refresh_engine_scan(tell=False, force=True)
        self.scan_status.set(text)

    def on_pick_comfyui(self):
        start = str((getattr(self, "engine_scan", {}) or {}).get("comfyui", {})
                    .get("models_dir") or projects_home())
        path = filedialog.askdirectory(
            parent=self.root, title="选择 ComfyUI 安装文件夹（里面有 models）",
            initialdir=start, mustexist=True)
        if not path:
            return
        root = Path(path)
        if not (root / "models").is_dir() and root.name.lower() != "models":
            if not messagebox.askyesno(
                    "这个文件夹里没有 models",
                    f"{root}\n\n这里没有 models 文件夹，仍然保存吗？\n"
                    "通常要选 ComfyUI 安装目录（里面能看到 models）。"):
                return
        try:
            self.service.engines_set_paths(comfyui_root=str(root))
        except CliError as ex:
            messagebox.showwarning("保存失败", ex.message)
            return
        self._after_path_saved(f"已记下 ComfyUI：{root}")

    def on_pick_tela_bin(self):
        start = str(Path((getattr(self, "engine_scan", {}) or {}).get("tela", {})
                         .get("binary") or "").parent or projects_home())
        path = filedialog.askopenfilename(
            parent=self.root, title="选择 Tela 程序（tela.exe）",
            initialdir=start,
            filetypes=[("Tela 程序", "tela.exe"), ("程序", "*.exe"), ("所有文件", "*.*")])
        if not path:
            return
        try:
            self.service.engines_set_paths(tela_bin=str(Path(path)))
        except CliError as ex:
            messagebox.showwarning("保存失败", ex.message)
            return
        self._after_path_saved(f"已记下 Tela 程序：{path}")

    def on_pick_tela_models(self):
        start = str((getattr(self, "engine_scan", {}) or {}).get("tela", {})
                    .get("models_dir") or projects_home())
        path = filedialog.askdirectory(
            parent=self.root, title="选择 Tela 模型文件夹",
            initialdir=start, mustexist=True)
        if not path:
            return
        try:
            self.service.engines_set_paths(tela_models=str(Path(path)))
        except CliError as ex:
            messagebox.showwarning("保存失败", ex.message)
            return
        self._after_path_saved(f"已记下 Tela 模型目录：{path}")

    def on_open_help(self):
        """打开随包安装说明；先弹一句人话，再让用户决定是否打开文件。"""
        guide = Path((getattr(self, "engine_scan", {}) or {}).get("comfyui", {})
                     .get("help") or "")
        if not guide.is_file():
            guide = Path(__file__).resolve().parents[2] / "COMFYUI_SETUP_GUIDE.md"
        if not guide.is_file():
            messagebox.showinfo("安装说明", "没找到随包的安装说明文件。")
            return
        if messagebox.askyesno(
                "安装说明",
                "ComfyUI：解压后选它的安装文件夹（里面有 models）。\n"
                "Tela：先装 Tela，再选 tela.exe 和模型文件夹。\n\n"
                f"说明文件：\n{guide}\n\n现在打开吗？"):
            try:
                webbrowser.open(guide.as_uri())
            except Exception:
                self._open_path(str(guide))

    def _apply_engine_index(self, index):
        """主线程回填引擎视图（由 _bg 回调）。"""
        self.engine_tree.delete(*self.engine_tree.get_children())
        for row in vm.engine_rows(index):
            status = str(row[2] or "missing")
            try:
                self.engine_tree.insert("", "end", values=row, tags=(status,))
            except tk.TclError:
                self.engine_tree.insert("", "end", values=row)
        self.engine_summary_var.set(vm.engine_summary(index))
        active = str(index.get("active_engine") or "")
        if active:
            self.engine_target_var.set(active)
        self._engine_loaded_for = self.project

    def _refresh_engines(self, force: bool = False):
        """engine list 会重算创作源指纹（实测 1.1s），放后台并按工程缓存。
        切页不重复算；手动刷新或切换引擎后 force 重读。"""
        if not self.project:
            self.engine_tree.delete(*self.engine_tree.get_children())
            self.engine_summary_var.set("选中工程后点刷新")
            self._set_text(self.engine_detail_text, "")
            self._engine_loaded_for = None
            return
        if force:
            self._invalidate("engine_list")
            self._bump_gen("engine_list")
        self._bg("engine_list", self.project,
                 lambda: self.service.engine_list(self.project),
                 self._apply_engine_index,
                 on_error=lambda msg: self._say("读引擎视图失败：" + msg))

    def _engine_target(self) -> str:
        engine = self.engine_target_var.get().strip().lower()
        if engine not in ("comfyui", "tela"):
            raise ValueError("目标引擎只能选 comfyui / tela")
        return engine

    def _on_engine_pick(self, _event=None):
        sel = self.engine_tree.selection()
        if not sel:
            return
        row = list(self.engine_tree.item(sel[0], "values"))
        lines = [f"{row[0]}｜状态 {row[2]}｜当前 {'是' if row[1] == '是' else '否'}",
                 f"配置 {row[3]}",
                 f"工作流 {row[4]}"]
        if row[5]:
            lines.append("说明 " + row[5])
        self._set_text(self.engine_detail_text, "\n".join(lines))

    def on_engine_refresh(self):
        self._refresh_engines(force=True)
        self._say("引擎视图刷新中…")

    def on_engine_route_refresh(self):
        """重检四道能力门；UI 只展示和二次确认，判定仍由 CLI 完成。"""
        if not self.project:
            self._say("先选一个工程")
            return
        try:
            report = self.service.engine_refresh_route(self.project, apply=False)
        except CliError as ex:
            messagebox.showwarning("重检路由失败", ex.message)
            return
        if report.get("error"):
            messagebox.showwarning("重检路由", str(report["error"]))
            self._say("路由重检未给出可用引擎")
            return
        gates = report.get("gates") or {}
        gate_lines = []
        for name in ("runtime", "hardware", "weights", "templates"):
            g = gates.get(name) or {}
            gate_lines.append(f"[{'ok' if g.get('ok') else 'fail'}] {name}"
                              f"：{g.get('detail') or g.get('reason') or '-'}")
        old = report.get("old_engine") or "-"
        new = report.get("recommended") or "-"
        if not report.get("changed"):
            self._set_text(self.engine_detail_text,
                           "\n".join([f"原引擎 {old}｜推荐 {new}"] + gate_lines
                                     + ["结论：一致，无需修改"]))
            self._say(f"路由一致：{old}")
            return
        summary = "\n".join([f"原引擎 {old} → 推荐 {new}"] + gate_lines
                            + [f"· {x}" for x in (report.get("reasons") or [])])
        if not messagebox.askyesno(
                "重检路由", summary + "\n\n确认更新工程配置？\n"
                "会原子更新 build-config / project.json / engine-views，"
                "并写入路由历史；取消则不改任何文件。"):
            self._say("已取消，未修改配置")
            return
        try:
            applied = self.service.engine_refresh_route(self.project, apply=True)
        except CliError as ex:
            messagebox.showwarning("更新路由失败", ex.message)
            return
        self._append_log(f"—— 重检路由 {old} -> {applied.get('recommended') or new} ——")
        self._invalidate("engine_list")
        self._refresh_engines(force=True)
        self.refresh_projects()
        self._say(f"路由已更新：{applied.get('recommended') or new}；请重新构建")

    def on_engine_derive(self):
        if not self.project:
            self._say("先选一个工程")
            return
        try:
            engine = self._engine_target()
            index = self.service.engine_derive(
                self.project, engine, force=self.engine_force_var.get())
        except (ValueError, CliError) as ex:
            messagebox.showwarning("派生失败", str(ex))
            return
        self._append_log(f"—— 派生引擎视图 {engine} ——")
        self._refresh_engines(force=True)
        self.engine_summary_var.set(vm.engine_summary(index))
        self._say(f"{engine} 视图已派生")

    def on_engine_validate(self):
        if not self.project:
            self._say("先选一个工程")
            return
        try:
            engine = self._engine_target()
            report = self.service.engine_validate(self.project, engine)
        except (ValueError, CliError) as ex:
            messagebox.showwarning("校验失败", str(ex))
            return
        lines = [f"{'OK' if report.get('ok') else 'FAIL'} {engine}",
                 f"配置 {report.get('config') or '-'}"]
        for item in report.get("issues") or []:
            lines.append(f"[error] {item.get('code')} {item.get('message')}")
        for item in report.get("warnings") or []:
            lines.append(f"[warn] {item.get('code')} {item.get('message')}")
        if len(lines) == 2:
            lines.append("没有发现问题。")
        self._set_text(self.engine_detail_text, "\n".join(lines))
        self._say(f"{engine} 校验{'通过' if report.get('ok') else '未通过'}")

    def on_engine_switch(self):
        if not self.project:
            self._say("先选一个工程")
            return
        try:
            engine = self._engine_target()
        except ValueError as ex:
            messagebox.showwarning("目标引擎不对", str(ex))
            return
        if not messagebox.askyesno(
                "切换引擎", f"切换到 {engine}？会先派生并校验视图，失败就不切换。"):
            return
        try:
            report = self.service.engine_switch(
                self.project, engine, force=self.engine_force_var.get())
        except CliError as ex:
            messagebox.showwarning("切换失败", ex.message)
            return
        self._append_log(f"—— 切换引擎 {engine} ——")
        self._invalidate("engine_list")
        self._refresh_engines(force=True)
        self.refresh_projects()
        self._say(f"当前执行引擎：{report.get('active_engine') or engine}")

    def _refresh_engine_assets(self):
        """引擎页下半段：当前工程的真实 checkpoint / LoRA 与按集/段覆盖入口。"""
        if not hasattr(self, "engine_asset_tree"):
            return
        self._fill_tree(self.engine_asset_tree, vm.engine_asset_rows(self.catalog))
        loras = [str(item.get("file") or "")
                 for item in (self.catalog or {}).get("loras") or []
                 if item.get("installed") and item.get("file")]
        self.lora_pick_box.configure(values=loras)
        if loras and self.lora_pick_var.get() not in loras:
            self.lora_pick_var.set(loras[0])

        groups = []
        if self.project:
            try:
                doc = json.loads((Path(self.project) / "project.json")
                                 .read_text(encoding="utf-8"))
                groups = vm.episode_groups(doc)
            except (OSError, ValueError):
                groups = []
        self._episode_groups = groups
        values = ["按段范围"] + [
            f"第{name}集（{start}–{end}）" if not str(name).startswith("第")
            else f"{name}（{start}–{end}）"
            for name, start, end in groups]
        self.lora_episode_box.configure(values=values)
        self.lora_episode_var.set("按段范围")

    def _on_episode_pick(self, _event=None):
        text = self.lora_episode_var.get()
        for name, start, end in getattr(self, "_episode_groups", []):
            if start in text and end in text:
                self.lora_from_var.set(start)
                self.lora_to_var.set(end)
                return

    def _apply_lora(self, layer: str):
        if not self.project:
            self._say("先选一个工程")
            return
        file_name = self.lora_pick_var.get().strip()
        if not file_name:
            messagebox.showinfo("没有选 LoRA", "先在旁边选一个 LoRA。")
            return
        stem = vm.lora_stem(file_name)
        strength = self.lora_strength_var.get().strip()
        mode = self.lora_mode_var.get().strip()
        from_seg = self.lora_from_var.get().strip() if layer == "job" else ""
        to_seg = self.lora_to_var.get().strip() if layer == "job" else ""
        try:
            if strength:
                self.service.set_parameter(
                    self.project, f"lora.{stem}.strength", strength, layer=layer,
                    from_seg=from_seg, to_seg=to_seg)
            if mode:
                self.service.set_parameter(
                    self.project, f"lora.{stem}.mode", mode, layer=layer,
                    from_seg=from_seg, to_seg=to_seg)
        except CliError as ex:
            messagebox.showwarning("写不进去", ex.message)
            return
        scope = "整部默认" if layer == "project" else (
            f"{from_seg or '开头'}–{to_seg or '结尾'}")
        self.lora_apply_status.set(f"已写入 {file_name}｜强度 {strength or '默认'}"
                                   f"｜模式 {mode or '默认'}｜{scope}")
        self.reload_all()
        self._say("LoRA 设置已保存")

    def on_engine_apply_lora(self):
        self._apply_lora("job")

    def on_engine_apply_lora_all(self):
        self._apply_lora("project")

    # ---------------------------------------------------------------- 任务

    def _refresh_tasks(self):
        tree = getattr(self, "task_tree", None)
        if tree is None:
            return
        if not self.project:
            tree.delete(*tree.get_children())
            self._task_id = None
            self._task_watch = False
            self._tasks = []
            self._set_text(self.task_detail_text, "")
            self._update_home()
            return
        self._bg("tasks", self.project,
                 lambda: self.service.list_tasks(self.project),
                 self._apply_task_list,
                 on_error=lambda m: self._say("读任务失败：" + m))

    def _apply_task_list(self, rows):
        """主线程回填任务列表（由 _bg 回调；轮询与首次加载共用）。"""
        tree = getattr(self, "task_tree", None)
        if tree is None or not self.project:
            return
        selected = self._task_id
        was_watch = self._task_watch
        self._tasks = rows
        self._task_watch = any(str(row.get("state") or "") in TASK_ACTIVE_STATES
                               for row in rows)
        tree.delete(*tree.get_children())
        for row in rows:
            task_id = str(row.get("task_id") or "")
            if not task_id:
                continue
            values = vm.task_rows([row])[0]
            try:
                tree.insert("", "end", iid=task_id, values=values)
            except tk.TclError:
                continue
        if selected and tree.exists(selected):
            tree.selection_set(selected)
        elif rows:
            self._task_id = str(rows[0].get("task_id") or "")
            tree.selection_set(self._task_id)
        else:
            self._task_id = None
            self._set_text(self.task_detail_text, "")
        if was_watch and not self._task_watch and self._task_id:
            self._on_task_pick()
        self._update_home()

    def _tick_tasks(self):
        """只在进度页可见且有活动任务时轮询，间隔放宽到 3 秒。
        _bg 的任务去重保证上一轮没回来时不叠加新 CLI；空闲时零子进程。"""
        page = self.notebook.select()
        if (self._task_watch and self.project
                and page == str(self.task_page)):
            self._refresh_tasks()
        self.root.after(3000, self._tick_tasks)

    def _on_task_pick(self, _event=None):
        sel = self.task_tree.selection()
        if not sel:
            return
        self._task_id = sel[0]
        try:
            task = self.service.task_status(self.project, self._task_id)
        except CliError as ex:
            self._set_text(self.task_detail_text, ex.message)
            return
        detail = vm.task_detail(task)
        if task.get("log_path"):
            detail += "\n日志路径 " + str(task["log_path"])
        if task.get("attention"):
            detail += "\n[注意] " + str(task["attention"])
        self._set_text(self.task_detail_text, detail)

    def _task_scope(self) -> dict:
        """段范围：空=整片，3-7=区间，1,5=指定段，3=只第 3 段。"""
        text = self.task_scope_var.get().strip()
        if not text:
            return {}
        if not re.fullmatch(r"[\d,\s\-]+", text):
            raise ValueError("段范围只写数字：留空、3-7、1,5 或 3")
        if "-" in text:
            if not re.fullmatch(r"\d+\s*-\s*\d+", text):
                raise ValueError("段区间只写一个短横线，例如 3-7")
            left, right = re.split(r"\s*-\s*", text, maxsplit=1)
            return {"from_seg": left, "to_seg": right}
        return {"segments": text}

    def on_task_refresh(self):
        self._refresh_tasks()
        if self._task_id:
            self._on_task_pick()
        self._say("任务已刷新")

    def on_task_start(self):
        if not self.project:
            self._say("先选一个工程")
            return
        try:
            scope = self._task_scope()
            result = self.service.task_start(self.project, **scope)
        except (ValueError, CliError) as ex:
            messagebox.showwarning("启动不了", str(ex))
            return
        self._append_log(f"—— 任务启动 {result.get('task_id')} ——")
        self._say(f"任务已启动 {result.get('task_id')}")
        self.notebook.select(self.task_page)
        self._refresh_tasks()

    def _start_quick(self, label: str, **kwargs):
        if not self.project:
            self._say("先选一个工程")
            return
        try:
            result = self.service.task_start(self.project, **kwargs)
        except CliError as ex:
            messagebox.showwarning(label + "失败", ex.message)
            return
        self._append_log(f"—— {label} {result.get('task_id')} ——")
        self._say(f"{label}已启动 {result.get('task_id')}")
        self.notebook.select(self.task_page)
        self._refresh_tasks()

    def on_task_rerun(self):
        if not self.project:
            self._say("先选一个工程")
            return
        try:
            scope = self._task_scope()
        except ValueError as ex:
            messagebox.showwarning("段范围不对", str(ex))
            return
        if not scope and not messagebox.askyesno(
                "整片重跑", "会先归档旧产物、run.log 和运行状态，再从零重跑整片。继续？"):
            return
        try:
            result = self.service.task_rerun(self.project, **scope)
        except CliError as ex:
            messagebox.showwarning("重跑不了", ex.message)
            return
        self._append_log(f"—— 任务重跑 {result.get('task_id')} ——")
        self._say(f"重跑已启动 {result.get('task_id')}（{result.get('scope', '全片')}）")
        self.notebook.select(self.task_page)
        self._refresh_tasks()

    def _task_action(self, action: str, label: str, confirm: bool = False):
        if not self.project or not self._task_id:
            self._say("先在任务表里选一个任务")
            return
        if confirm and not messagebox.askyesno(
                label, f"确定{label}任务 {self._task_id}？停止在当前段结束后生效。"):
            return
        try:
            self.service.task_control(self.project, action, task_id=self._task_id)
        except CliError as ex:
            messagebox.showwarning(label + "失败", ex.message)
            return
        self._append_log(f"—— 任务{label} {self._task_id} ——")
        self._say(f"已请求{label} {self._task_id}")
        self._refresh_tasks()

    def on_task_pause(self):
        self._task_action("pause", "暂停")

    def on_task_resume(self):
        self._task_action("resume", "继续")

    def on_task_stop(self):
        self._task_action("stop", "停止", confirm=True)

    def on_task_logs(self):
        if not self.project or not self._task_id:
            self._say("先在任务表里选一个任务")
            return
        try:
            lines = self.service.task_logs(self.project, self._task_id, lines=200)
        except CliError as ex:
            messagebox.showwarning("读日志失败", ex.message)
            return
        self._append_log(f"—— 任务日志 {self._task_id} ——")
        text = "".join(lines).rstrip("\n")
        self._append_log(text if text else "（没有日志）")
        self.advanced_var.set(True)
        self._apply_mode()
        self.notebook.select(self.log_page)

    def refresh_projects(self):
        try:
            rows = self.service.list_projects()
        except CliError as ex:
            self._say("读工程登记失败：" + ex.message)
            return
        self.project_list.delete(0, "end")
        self._projects = rows
        self._home_projects = rows
        values = []
        for row in rows:
            name = row.get("name") or row.get("path")
            self.project_list.insert("end", f"{name}　{vm.friendly_engine(row.get('engine'))}　{row.get('scenes', 0)} 段")
            values.append(f"{name}  ·  {row.get('path')}")
        self.home_project_box.configure(values=values)
        if self.project:
            for i, row in enumerate(rows):
                if row.get("path") == self.project:
                    self.project_list.selection_set(i)
                    self.home_project_box.current(i)
                    break
        self._update_home()

    def _on_project_pick(self, _event=None):
        sel = self.project_list.curselection()
        if not sel:
            return
        rows = getattr(self, "_projects", [])
        index = sel[0]
        if index >= len(rows):
            return
        self.select_project(rows[index].get("path"))

    def _on_home_project_pick(self, _event=None):
        index = self.home_project_box.current()
        rows = getattr(self, "_home_projects", [])
        if 0 <= index < len(rows):
            self.select_project(rows[index].get("path"))

    def on_home_refresh_projects(self):
        self.refresh_projects()
        self._update_home()
        self._say("工程列表已刷新")

    def select_project(self, path: str):
        if path == self.project and getattr(self, "_state", None):
            return                      # 同一工程重复点击，不再整段重载
        self.project = path
        self.path_var.set(path)
        # 扫描的是本机安装（与具体工程无关）：换项目不重置 _scan_loaded，
        # 避免每次换工程后再进设置页都同步重扫 8.7 秒。
        for i, row in enumerate(getattr(self, "_home_projects", [])):
            if row.get("path") == path:
                self.home_project_box.current(i)
                break
        self.reload_all(light=True)

    def _home_output(self) -> Path:
        return Path(self.project or "") / "output" / "merged.mp4"

    def _update_home(self):
        if not hasattr(self, "home_project_detail"):
            return
        state = getattr(self, "_state", {}) or {}
        merged = self._home_output() if self.project else None
        if not self.project:
            self.home_project_detail.set("还没有选择项目")
            self.home_task_status.set("还没有开始生成")
            self.home_output_status.set("还没有视频")
        else:
            name = state.get("name") or Path(self.project).name
            scenes = state.get("scenes", 0)
            made = len(state.get("segments") or [])
            self.home_project_detail.set(
                f"{name}｜{scenes} 段｜已生成 {made} 段｜视频"
                f"{'已生成' if merged and merged.is_file() else '还没有'}")
            engine = vm.friendly_engine(state.get("engine"))
            engine_id = str(state.get("engine") or "").lower()
            self.home_engine_var.set("Tela" if engine_id == "tela" else "ComfyUI")
            scan = getattr(self, "engine_scan", None)
            scanned = (scan or {}).get(engine_id) if scan else None
            if scanned:
                where = scanned.get("binary") or scanned.get("models_dir") or ""
                self.home_engine_status.set(
                    f"{engine} 已找到" + (f"：{where}" if where else "")
                    + "。切换只改出片方式，不改剧本和提示词。")
            else:
                self.home_engine_status.set(
                    f"当前出片方式：{engine}。切换只改出片方式，不改剧本和提示词。")
            latest = vm.latest_task(getattr(self, "_tasks", []))
            if latest:
                self.home_task_status.set(
                    f"最近一次：{vm.task_state_text(latest.get('state'))}"
                    f"｜{latest.get('phase') or '—'}")
            else:
                self.home_task_status.set("还没有开始生成")
            self.home_output_status.set(
                f"视频：{merged}" if merged and merged.is_file()
                else "还没有视频。生成完成后，这里会直接出现 merged.mp4。")
        self._update_status_strip()
        self._update_readiness()

    def _update_status_strip(self):
        """常驻状态条：只显示结论，不重复页面里的长说明。"""
        if not hasattr(self, "sb_project"):
            return
        state = getattr(self, "_state", {}) or {}
        if self.project:
            name = state.get("name") or Path(self.project).name
            self.sb_project.configure(text=f"● 项目：{name}")
            self._paint_status(self.sb_project, "ok")
        else:
            self.sb_project.configure(text="● 项目：未选择")
            self._paint_status(self.sb_project, "error")

        engine = vm.friendly_engine(state.get("engine"))
        self.sb_engine.configure(text=f"● 出片：{engine}")
        self._paint_status(self.sb_engine, "ok" if self.project else "unknown")

        latest = vm.latest_task(getattr(self, "_tasks", []))
        if latest and str(latest.get("state") or "") in TASK_ACTIVE_STATES:
            self.sb_task.configure(
                text=f"● 任务：{vm.task_state_text(latest.get('state'))}")
            self._paint_status(self.sb_task, "warn")
        elif latest:
            self.sb_task.configure(
                text=f"● 任务：{vm.task_state_text(latest.get('state'))}")
            self._paint_status(self.sb_task, "ok")
        else:
            self.sb_task.configure(text="● 任务：空闲")
            self._paint_status(self.sb_task, "unknown")

        merged = self._home_output()
        if self.project and merged.is_file():
            self.sb_output.configure(text="● 成片：已生成")
            self._paint_status(self.sb_output, "ok")
        else:
            self.sb_output.configure(text="● 成片：无")
            self._paint_status(self.sb_output, "unknown")

        readiness = self._readiness or {}
        if not self.project:
            self.sb_preflight.configure(text="先选项目")
            self._paint_status(self.sb_preflight, "unknown")
        elif readiness.get("ready") is True:
            self.sb_preflight.configure(text="预检通过")
            self._paint_status(self.sb_preflight, "ok")
        elif readiness.get("ready") is False:
            self.sb_preflight.configure(
                text=f"预检：{len(readiness.get('blockers') or [])} 项待处理")
            self._paint_status(self.sb_preflight, "error")
        else:
            self.sb_preflight.configure(text="还没预检")
            self._paint_status(self.sb_preflight, "unknown")

    @staticmethod
    def _paint_status(widget, kind: str):
        colors = {"ok": "#166534", "warn": "#b45309",
                  "error": "#b91c1c", "unknown": "#666666"}
        try:
            widget.configure(foreground=colors.get(kind, "#333333"))
        except tk.TclError:
            pass

    def _update_readiness(self):
        """把项目 / 工具 / 模型 / 成片压成四张卡，并决定下一步主按钮。"""
        if not hasattr(self, "readiness_vars"):
            return
        data = vm.project_readiness(
            state=getattr(self, "_state", {}) or {},
            tasks=getattr(self, "_tasks", []) or [],
            scan=getattr(self, "engine_scan", None),
            models=getattr(self, "_models", None),
            output_exists=bool(self.project and self._home_output().is_file()),
        )
        self._readiness = data
        for item in data["items"]:
            var = self.readiness_vars.get(item["key"])
            label = self.readiness_labels.get(item["key"])
            if var:
                var.set(item["detail"])
            if label:
                self._paint_status(label, item["status"])

        kind = data["next_action_kind"]
        self.home_next_var.set(data["next_action"])
        labels = {"task": "查看进度", "project": "去选择项目",
                  "engine": "去检查工具", "models": "去模型页",
                  "output": "播放成片", "generate": "开始生成"}
        self.home_next_btn.configure(text=labels.get(kind, "继续"))
        hints = {
            "task": "已经有任务在跑。先看进度，暂停和停止在当前段结束后生效。",
            "project": "先选一个现有项目；没有项目就新建一个舞蹈 / 短剧工程。",
            "engine": "先确认本机出片工具的位置，再生成。找不到就去设置里选文件夹。",
            "models": "模型没齐时生成会在中途失败。先到模型页核对缺失项。",
            "output": "成片已经生成，可以直接播放或打开所在文件夹。",
            "generate": "检查已通过。按当前工程和引擎生成整片，已有分段会保留。",
        }
        self.home_next_hint.set(hints.get(kind, ""))
        self._update_status_strip()

    def on_home_choose_project(self):
        if self.project:
            self.home_project_box.focus_set()
            self.home_project_box.event_generate("<Button-1>")
        else:
            self.on_new_project()

    def on_home_next(self):
        kind = (self._readiness or {}).get("next_action_kind")
        if kind == "task":
            self.notebook.select(self.task_page)
        elif kind == "project":
            self.on_home_choose_project()
        elif kind == "engine":
            item = next((x for x in (self._readiness or {}).get("items") or []
                         if x["key"] == "engine"), {})
            if item.get("status") == "error":
                self.notebook.select(self.settings_page)
            else:
                self.on_home_preflight()
        elif kind == "models":
            self.notebook.select(self.models_page)
        elif kind == "output":
            self.on_home_open_output()
        else:
            self.on_home_generate()

    def on_home_preflight(self):
        """生成前检查：只读 CLI 结果，不下载、不构建、不改工程。"""
        if not self.project:
            messagebox.showinfo("还没有项目", "先导入或新建一个项目，再预检。")
            return
        self.sb_preflight.configure(text="正在预检…")
        self._paint_status(self.sb_preflight, "unknown")
        self.home_next_hint.set("正在检查项目、出片工具和模型文件…")
        self._bg(
            "preflight", self.project,
            lambda: {
                "scan": self.service.engines_scan(self.project),
                "models": self.service.list_models(project=self.project),
                "index": self.service.engine_list(self.project),
            },
            lambda d, p=self.project: self._apply_preflight(d, p),
            on_error=lambda m, p=self.project: self._preflight_failed(m, p),
            use_cache=False,
        )

    def _preflight_failed(self, message: str, project=None):
        if project and project != self.project:
            return
        self.sb_preflight.configure(text="预检失败")
        self._paint_status(self.sb_preflight, "error")
        self.home_next_hint.set("预检没跑通：" + message)
        self._say("预检失败：" + message)

    def _apply_preflight(self, data: dict, project=None):
        if project and project != self.project:
            return
        scan = (data or {}).get("scan") or {}
        self.engine_scan = scan
        self._scan_loaded = True
        self._models = (data or {}).get("models")
        if hasattr(self, "scan_tree"):
            self._fill_tree(self.scan_tree, vm.engine_scan_rows(scan))
        if self._models is not None and hasattr(self, "model_tree"):
            self._fill_tree(self.model_tree, vm.model_rows(self._models))
        self._update_readiness()
        readiness = self._readiness or {}
        if readiness.get("ready") is True:
            self._say("预检通过，可以生成")
        elif readiness.get("ready") is False:
            self._say("预检有阻塞：" + "；".join(readiness.get("blockers") or []))
        else:
            self._say("预检完成，还有未检查项")

    def _apply_home_check(self, pair):
        """主线程回填「检查工具」结果（由 _bg 回调）。"""
        index, scan = pair
        self.engine_scan = scan
        self._scan_loaded = True
        labels = {"ready": "项目配置可用", "stale": "需要重建",
                  "missing": "项目里没有配置", "invalid": "配置损坏",
                  "mismatch": "配置对不上"}
        parts = []
        for engine in ("comfyui", "tela"):
            data = (scan or {}).get(engine) or {}
            view = (index.get("views") or {}).get(engine) or {}
            found = "已找到" if data.get("found") else "本机没找到"
            status = labels.get(str(view.get("status") or "missing"), "没配置")
            parts.append(f"{vm.friendly_engine(engine)}：{found}｜{status}")
        active = vm.friendly_engine(index.get("active_engine"))
        self.home_engine_status.set("；".join(parts) + f"。当前用 {active}。"
                                    "找不到就去“设置”里选安装位置。")
        if hasattr(self, "scan_tree"):
            self._fill_tree(self.scan_tree, vm.engine_scan_rows(scan))
            self.scan_status.set("；".join(parts) + f"。当前用 {active}。")
        self._update_readiness()

    def on_home_check_engine(self):
        if not self.project:
            self._say("先选一个工程")
            return
        # 两个慢 CLI 放后台（用独立 kind 避免与设置页扫描互锁）
        self.home_engine_status.set("正在检查工具（不卡界面）…")
        self._bg("home_check", self.project,
                 lambda: (self.service.engine_list(self.project),
                          self.service.engines_scan(self.project)),
                 self._apply_home_check,
                 on_error=lambda m: messagebox.showwarning("检查失败", m))

    def on_home_switch_engine(self):
        if not self.project:
            self._say("先选一个工程")
            return
        target = "tela" if "Tela" in self.home_engine_var.get() else "comfyui"
        label = vm.friendly_engine(target)
        scan = getattr(self, "engine_scan", {}) or {}
        if (target == "tela" and getattr(self, "_scan_loaded", False)
                and not ((scan.get("tela") or {}).get("found"))):
            if not messagebox.askyesno(
                    "本机没找到 Tela",
                    "扫描没有找到 Tela 程序。\n\n"
                    "可以先到“设置”里选择 tela.exe，再切换。\n"
                    "现在仍然要把这个项目改成 Tela 吗？"):
                return
        if not messagebox.askyesno(
                "切换出片方式",
                f"切换到 {label}？\n\n只会改变用哪个工具执行，不会改剧本、分镜或提示词。\n"
                "切换前会先校验；失败会保持原来的方式。"):
            return
        self.root.config(cursor="watch")
        self.root.update_idletasks()
        try:
            report = self.service.engine_switch(self.project, target)
        except CliError as ex:
            self._update_home()
            messagebox.showwarning("切换失败", ex.message)
            return
        finally:
            self.root.config(cursor="")
        self.home_engine_status.set(
            f"已切换到 {vm.friendly_engine(report.get('active_engine') or target)}。")
        self.reload_all()
        self.home_engine_status.set(
            f"已切换到 {vm.friendly_engine(report.get('active_engine') or target)}。")

    def on_home_generate(self):
        if not self.project:
            self._say("先选一个工程")
            return
        if self._task_watch:
            messagebox.showinfo("已经有任务在跑", "先到“进度”页看当前进度，或停止它再重新开始。")
            self.notebook.select(self.task_page)
            return
        pre = self._readiness or {}
        if pre.get("ready") is False:
            reasons = "；".join(pre.get("blockers") or []) or "预检有未通过项"
            if not messagebox.askyesno(
                    "预检没通过",
                    f"{reasons}\n\n建议先处理这些项；仍然开始生成整片吗？"):
                self.notebook.select(self.home_page)
                return
        if not messagebox.askyesno(
                "开始生成整片",
                "按当前工程和引擎设置生成整片？\n\n"
                "已有分段会保留，缺失的段会继续生成；暂停和停止在当前段结束后生效。"):
            return
        try:
            result = self.service.task_start(self.project)
        except CliError as ex:
            messagebox.showwarning("启动不了", ex.message)
            return
        self._append_log(f"—— 任务启动 {result.get('task_id')} ——")
        self._say(f"任务已启动 {result.get('task_id')}")
        self.notebook.select(self.task_page)
        self._refresh_tasks()

    def on_home_open_output(self):
        path = self._home_output()
        if not path.is_file():
            messagebox.showinfo("还没有成片", f"没有找到：\n{path}")
            return
        try:
            self._open_path(str(path))
        except OSError as ex:
            messagebox.showwarning("打不开成片", f"{path}\n{ex}")

    def on_home_open_output_dir(self):
        if not self.project:
            self._say("先选一个工程")
            return
        target = Path(self.project) / "output"
        target.mkdir(parents=True, exist_ok=True)
        try:
            self._open_path(str(target))
        except OSError as ex:
            messagebox.showwarning("打不开文件夹", f"{target}\n{ex}")

    def reload_all(self, *, light: bool = False):
        """选中/切换工程后的重载。

        light=True（选项目时）：主线程只跑一次 show_project（~143ms）更新概览与视频页，
        其余重活全部后台并行，不再一次同步跑 6 个 CLI（原来 ~1 秒卡住 Tk）。
        light=False（显式刷新）：同样后台，但先作废旧缓存强制重读。
        """
        if not self.project:
            self._update_home()
            return
        if not light:
            self._invalidate("show", "params", "layers", "models", "resolution", "tasks")
        self._engine_loaded_for = None
        self._models = None
        self._readiness = None
        if hasattr(self, "engine_tree"):
            self.engine_tree.delete(*self.engine_tree.get_children())
            self.engine_summary_var.set("点「刷新」读取引擎视图")
            self._set_text(self.engine_detail_text, "")
        self._say("读工程…")

        def apply_state(state):
            self._state = state
            merged = self._home_output()
            self.info_var.set(
                f"{state.get('scenes')} 段｜已出 {len(state.get('segments') or [])} 段\n"
                f"成片 {'已生成' if merged.is_file() else '还没有'}\n"
                f"引擎 {vm.friendly_engine(state.get('engine'))}")
            self._fill_tree(self.artifact_tree, vm.artifact_rows(state))
            self._update_home()

        # 概览同步读一次（唯一留在主线程的 CLI），结果也进缓存供后续命中
        try:
            state = self.service.show_project(self.project)
        except CliError as ex:
            self._say("读工程失败：" + ex.message)
            return
        self._cache_set("show", self.project, state)
        apply_state(state)

        # 其余五项后台并行；各用独立 kind，互不阻塞，切页即命中缓存
        self._bg("params", self.project,
                 lambda: self.service.list_parameters(project=self.project),
                 self._apply_params,
                 on_error=lambda m: self._say("读参数目录失败：" + m))
        self._bg("layers", self.project,
                 lambda: self.service.config_layers(self.project),
                 lambda layers: self._set_text(self.layers_text, vm.layer_text(layers)),
                 on_error=lambda m: self._say("读四层配置失败：" + m))
        self._bg("models", self.project,
                 lambda: self.service.list_models(project=self.project),
                 lambda m, p=self.project: self._apply_models(m, p),
                 on_error=lambda m: self._say("读模型清单失败：" + m))
        self._bg("resolution", self.project,
                 lambda: self.service.read_resolution(self.project),
                 self._fill_resolution,
                 on_error=lambda m: self.resolution_hint.set(
                     "这个工程还没构建出 reference-resolution.json"))
        self._bg("tasks", self.project,
                 lambda: self.service.list_tasks(self.project),
                 self._apply_task_list,
                 on_error=lambda m: self._say("读任务列表失败：" + m))
        self._say("就绪（其余信息后台加载中）")

    def _apply_models(self, models, project=None):
        if project and project != self.project:
            return
        self._models = models
        self._fill_tree(self.model_tree, vm.model_rows(models))
        self._update_readiness()

    def _apply_params(self, catalog):
        self.catalog = catalog
        self._render_params()
        self._fill_tree(self.lora_tree, vm.lora_rows(catalog))
        self._fill_tree(self.control_tree, vm.control_rows(catalog))
        self._refresh_engine_assets()

    def _render_params(self):
        rows = vm.param_rows(self.catalog, self.filter_var.get())
        self._fill_tree(self.param_tree, rows)

    def _set_value_widget(self, values: list[str]):
        if values:
            self.value_combo.configure(values=values)
            self.value_entry.pack_forget()
            self.value_combo.pack()
        else:
            self.value_combo.pack_forget()
            self.value_entry.pack()

    def _on_param_pick(self, _event=None):
        sel = self.param_tree.selection()
        if not sel:
            return
        row = list(self.param_tree.item(sel[0], "values"))
        self.param_name_var.set(row[0])
        self.value_var.set(row[3].strip('"'))
        self._set_value_widget(vm.param_values(self.catalog, row[0]))
        self._set_text(self.detail, vm.param_detail(row))

    def _on_lora_pick(self, _event=None):
        sel = self.lora_tree.selection()
        if not sel:
            return
        row = list(self.lora_tree.item(sel[0], "values"))
        self.param_name_var.set(vm.lora_strength_param(row[0]))
        self.value_var.set(row[4])
        self._set_value_widget([])
        self._set_text(self.detail, vm.lora_detail(row))

    def _on_control_pick(self, _event=None):
        sel = self.control_tree.selection()
        if not sel:
            return
        row = list(self.control_tree.item(sel[0], "values"))
        cid = row[0]
        self.control_name_var.set(cid)
        values = ["true", "false"]
        for c in (self.catalog or {}).get("project_controls") or []:
            if c.get("control_id") == cid:
                values = [str(x) for x in (c.get("enum") or ["true", "false"])]
                break
        self.control_value_box.configure(values=values)
        self.control_value_var.set(str(row[2]).lower() if isinstance(row[2], bool) else str(row[2]))
        self._set_text(self.control_note,
                       f"{row[1]}\n可改层 {row[3]}｜当前值 {row[2]}\n{row[4]}\n"
                       f"一镜到底：段 id 留空 = 写工程默认值；填段 id = 只覆盖该 Job。\n"
                       f"Tela 工程不显示一镜到底，也只保留关键帧参考。")

    def _fill_resolution(self, doc: dict):
        tree = self.resolution_tree
        tree.delete(*tree.get_children())
        for iid, parent, text, values in vm.resolution_tree(doc):
            try:
                tree.insert(parent, "end", iid=iid, text=text, values=values)
            except tk.TclError:          # 父节点不存在时不整页崩掉
                continue
        segs = len((doc or {}).get("segments") or {})
        assist = ((doc or {}).get("reference_assist") or {}).get("enabled")
        self.resolution_hint.set(f"{segs} 段｜引擎 {(doc or {}).get('engine')}｜"
                                 f"参考增强 {'开' if assist else '关'}")

    def on_load_resolution(self):
        if not self.project:
            self._say("先选一个工程")
            return
        try:
            doc = self.service.read_resolution(self.project)
        except CliError as ex:
            messagebox.showwarning("没有参考解析清单", ex.message)
            return
        self._fill_resolution(doc)
        self._say("已读参考解析")

    def on_save_control(self):
        if not self.project:
            self._say("先选一个工程")
            return
        cid = self.control_name_var.get().strip()
        if not cid:
            self._say("先在表里选一个控制项")
            return
        value = self.control_value_var.get().strip()
        job = self.control_job_var.get().strip() or None
        layer = "job" if (job and cid == "shot_execution.mode") else "project"
        try:
            self.service.set_control(self.project, cid, value, layer=layer, job=job)
        except CliError as ex:
            messagebox.showwarning("写不进去", ex.message)
            return
        self._say(f"已写入 {cid} = {value}（{LAYER_LABELS[layer]} 层）")
        self.reload_all()

    def _sync_layer_inputs(self):
        layer = self._layer_key()
        self.job_entry.configure(state="normal" if layer == "job" else "disabled")
        self.engine_box.configure(state="readonly" if layer == "target" else "disabled")
        if layer != "job":
            self.job_var.set("")

    def _layer_key(self) -> str:
        label = self.layer_var.get()
        for key, text in LAYER_LABELS.items():
            if text == label:
                return key
        return "project"

    def _layer_args(self) -> dict:
        layer = self._layer_key()
        return {
            "layer": layer,
            "job": self.job_var.get().strip() if layer == "job" else None,
            "engine": self.engine_var.get() if layer == "target" else None,
        }

    def _say(self, text: str):
        self.status.configure(text=text)

    # ---------------------------------------------------------------- 动作

    def on_new_project(self):
        """新建工程：选父目录 + 名字 + 模板 → CLI 建骨架 → 自动登记并选中。"""
        dialog = tk.Toplevel(self.root)
        dialog.title("新建工程")
        dialog.transient(self.root)
        dialog.grab_set()
        dialog.resizable(False, False)

        base_var = tk.StringVar(value=str(projects_home()))
        name_var = tk.StringVar(value="")
        template_var = tk.StringVar(value="舞蹈")
        engine_var = tk.StringVar(value="自动（按本机能力）")
        path_var = tk.StringVar(value="")

        def sync_path(*_):
            base = base_var.get().strip()
            nm = name_var.get().strip()
            path_var.set(str(Path(base) / nm) if nm else base)

        body = ttk.Frame(dialog, padding=10)
        body.pack(fill="both", expand=True)
        ttk.Label(body, text="保存到").grid(row=0, column=0, sticky="w")
        ttk.Entry(body, textvariable=base_var, width=46).grid(row=0, column=1, padx=4)
        ttk.Button(body, text="选择位置…", width=10, command=lambda: (
            base_var.set(filedialog.askdirectory(initialdir=base_var.get() or ".")
                         or base_var.get()), sync_path())).grid(row=0, column=2)
        ttk.Label(body, text="工程名称").grid(row=1, column=0, sticky="w", pady=(6, 0))
        ttk.Entry(body, textvariable=name_var, width=46).grid(row=1, column=1, padx=4, pady=(6, 0))
        ttk.Label(body, text="类型").grid(row=2, column=0, sticky="w", pady=(6, 0))
        ttk.Combobox(body, textvariable=template_var, values=["舞蹈", "短剧"],
                     state="readonly", width=12).grid(row=2, column=1, sticky="w",
                                                      padx=4, pady=(6, 0))
        ttk.Label(body, text="引擎").grid(row=3, column=0, sticky="w", pady=(6, 0))
        ttk.Combobox(body, textvariable=engine_var,
                     values=["自动（按本机能力）", "ComfyUI", "Tela"],
                     state="readonly", width=18).grid(row=3, column=1, sticky="w",
                                                      padx=4, pady=(6, 0))
        ttk.Label(body, text="将创建").grid(row=4, column=0, sticky="w", pady=(6, 0))
        ttk.Label(body, textvariable=path_var, foreground="#555",
                  wraplength=380).grid(row=4, column=1, columnspan=2, sticky="w", padx=4,
                                       pady=(6, 0))
        ttk.Label(body, text="自动只探测一次并把结果写进工程；Tela 不可用会直接失败。",
                  foreground="#555").grid(row=5, column=0, columnspan=3, sticky="w",
                                          pady=(8, 0))
        name_var.trace_add("write", sync_path)
        base_var.trace_add("write", sync_path)

        def submit():
            nm = name_var.get().strip()
            if not nm:
                messagebox.showwarning("新建工程", "先填工程名", parent=dialog)
                return
            try:
                template = "drama" if template_var.get().strip() == "短剧" else "dance"
                engine = {"ComfyUI": "comfyui", "Tela": "tela"}.get(
                    engine_var.get().strip(), "auto")
                self.service.create_project(directory=path_var.get().strip(), name=nm,
                                            template=template, engine=engine)
            except CliError as ex:
                messagebox.showwarning("新建失败", ex.message, parent=dialog)
                return
            dialog.destroy()
            self.refresh_projects()
            self.select_project(path_var.get().strip())
            self._say(f"已新建 {path_var.get().strip()}")

        row = ttk.Frame(body)
        row.grid(row=6, column=0, columnspan=3, sticky="e", pady=(10, 0))
        ttk.Button(row, text="取消", command=dialog.destroy).pack(side="right")
        ttk.Button(row, text="创建", command=submit).pack(side="right", padx=(0, 6))

    def on_import_project(self):
        """用文件浏览器选一个现有工程目录，登记后直接打开。"""
        start = Path(self.project).parent if self.project else projects_home()
        path = filedialog.askdirectory(
            parent=self.root, title="选择现有工程文件夹",
            initialdir=str(start), mustexist=True)
        if not path:
            return
        root = Path(path)
        if not (root / "project.json").is_file():
            messagebox.showwarning(
                "不是工程文件夹",
                "选中的文件夹里没有 project.json。\n"
                "请选到具体工程目录（里面有 project.json），不要选它的上级目录。")
            return
        try:
            self.service.add_project(str(root))
        except CliError as ex:
            messagebox.showwarning("导入失败", ex.message)
            return
        self.refresh_projects()
        self.select_project(str(root))
        self._say(f"已导入 {root}")

    def on_add_project(self):
        """兼容旧入口：现在也只能通过文件浏览器导入。"""
        self.on_import_project()

    def on_remove_project(self):
        if not self.project:
            self._say("先选一个工程")
            return
        try:
            self.service.remove_project(self.project)
        except CliError as ex:
            messagebox.showwarning("移除失败", ex.message)
            return
        self.project = None
        self.refresh_projects()
        self._say("已移除登记")

    def _open_path(self, path: str):
        target = str(Path(path).expanduser())
        if os.name == "nt":
            os.startfile(target)       # noqa: S606
        elif sys.platform == "darwin":
            subprocess.Popen(["open", target])
        else:
            subprocess.Popen(["xdg-open", target])

    def on_open_dir(self):
        if not self.project:
            return
        try:
            self._open_path(os.path.abspath(self.project))
        except OSError as ex:
            self._say(f"打不开目录：{ex}")

    def _artifact_path(self) -> str:
        sel = self.artifact_tree.selection()
        if not sel:
            self._say("先在产物表里选一项")
            return ""
        row = list(self.artifact_tree.item(sel[0], "values"))
        return str(row[2]) if len(row) > 2 else ""

    def on_preview_timeline(self):
        """合成一条连续时间线（脚本做确定性拼接，UI 只发命令）。"""
        if not self.project:
            self._say("先选一个工程")
            return
        self._say("正在合成预览时间线…")
        try:
            doc = self.service.playback_timeline(self.project, write=True)
        except Exception as ex:
            messagebox.showwarning("合成失败", str(ex))
            self._say("预览合成失败")
            return
        if doc.get("ok"):
            self.playback_hint.set(
                f"{doc.get('segment_count')} 段｜{doc.get('duration', 0):.1f}s｜"
                f"{doc.get('fps')}fps｜preview.mp4 已就绪")
            self._say("预览时间线已合成，点“播放”连续看")
        else:
            self._say(doc.get("error") or "预览合成失败")
            messagebox.showwarning("不能合成预览", doc.get("error") or "未知原因")

    def _playback_action(self, action: str):
        if not self.project:
            self._say("先选一个工程")
            return
        try:
            if action == "open":
                doc = self.service.playback_open(self.project)
            else:
                doc = self.service.playback_control(action)
        except Exception as ex:
            messagebox.showwarning("播放控制失败", str(ex))
            self._say("播放控制失败")
            return
        if not doc.get("ok"):
            self._say(doc.get("error") or "播放控制不可用")
            if doc.get("error") == "unsupported：未装 mpv，暂停/进度由系统播放器控制":
                self.playback_hint.set("未装 mpv：播放用系统默认播放器，暂停/进度由它控制")
            return
        self._say(f"播放控制：{action}")

    def on_preview_play(self):
        self._playback_action("open")

    def on_preview_pause(self):
        self._playback_action("pause")

    def on_preview_stop(self):
        self._playback_action("stop")

    def on_open_artifact(self):
        path = self._artifact_path()
        if not path:
            return
        try:
            self._open_path(path)
        except OSError as ex:
            messagebox.showwarning("打不开", f"{path}\n{ex}")

    def on_open_artifact_dir(self):
        path = self._artifact_path()
        if not path:
            return
        target = path if Path(path).is_dir() else str(Path(path).parent)
        try:
            self._open_path(target)
        except OSError as ex:
            messagebox.showwarning("打不开目录", f"{target}\n{ex}")

    def on_copy_artifact(self):
        path = self._artifact_path()
        if not path:
            return
        self.root.clipboard_clear()
        self.root.clipboard_append(path)
        self._say("路径已复制")

    def on_save_parameter(self):
        if not self.project:
            self._say("先选一个工程")
            return
        pid = self.param_name_var.get().strip()
        if not pid:
            self._say("先填参数名")
            return
        value = self.value_var.get()
        try:
            self.service.set_parameter(self.project, pid, value, **self._layer_args())
        except CliError as ex:
            messagebox.showwarning("写不进去", ex.message)
            return
        self._say(f"已写入 {pid} = {value}（{LAYER_LABELS[self._layer_key()]} 层）")
        self.reload_all()

    def on_delete_parameter(self):
        if not self.project:
            self._say("先选一个工程")
            return
        pid = self.param_name_var.get().strip()
        if not pid:
            self._say("先填参数名")
            return
        try:
            self.service.unset_parameter(self.project, pid, **self._layer_args())
        except CliError as ex:
            messagebox.showwarning("删不掉", ex.message)
            return
        self._say(f"已删掉 {pid}")
        self.reload_all()

    def on_check(self):
        if not self.project:
            self._say("先选一个工程")
            return
        try:
            result = self.service.check_parameters(self.project)
        except CliError as ex:
            messagebox.showwarning("检查失败", ex.message)
            return
        issues = result.get("issues") or []
        lines = [f"[{i.get('level')}] {i.get('code')}：{i.get('message')}" for i in issues]
        self._append_log("—— 参数检查 ——")
        self._append_log("\n".join(lines) if lines else "没有问题：账本与目录一致。")
        self.notebook.select(self.log_page)
        self._say(f"检查完成：{result.get('errors', 0)} 个错误，{result.get('warnings', 0)} 个警告")

    def on_refresh(self):
        self.refresh_projects()
        if self.project:
            self.reload_all()

    # ---------------------------------------------------------------- 快捷执行

    def on_build(self):
        """菜单里的构建也走 task start，和任务页同一套状态/日志/停止语义。"""
        self._start_quick("构建", build_only=True)

    def on_build_dry(self):
        self._start_quick("构建（试跑）", build_only=True, dry_run=True)

    def on_generate(self):
        self._start_quick("生成", generate_only=True)


def main(argv=None) -> int:
    """开窗口。返回退出码。"""
    import argparse
    import sys

    ap = argparse.ArgumentParser(description="H3 AutoVideo 工程台（tkinter 原生窗口）")
    ap.add_argument("--project", help="启动时选中的工程目录")
    ap.add_argument("--repo", help="skill 仓库根目录（缺省用本仓）")
    args = ap.parse_args(argv)

    try:
        root = tk.Tk()
    except tk.TclError as ex:
        print(f"开不了图形窗口（没有桌面会话？）：{ex}", file=sys.stderr)
        print("命令行路线不受影响：python scripts/h3av.py project/config/models/params",
              file=sys.stderr)
        return 2
    H3avApp(root, H3avService(repo=args.repo), project=args.project)
    root.mainloop()
    return 0
