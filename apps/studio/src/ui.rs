slint::slint! {
#[edition = "1.19"]
import { ListView, ComboBox, TextEdit, LineEdit, Palette } from "std-widgets.slint";

export struct Project { title: string, hint: string, path: string }
export struct Asset {name:string,thumb:image,loaded:bool}
export struct Job { files:string, code: string, duration: string, fraction: float, strategy: string, refs: string, audio: string, prompt: string, workflow: string }
export struct Param { key:string, title: string, value: string, source: string }

component Label inherits Text {
    color: #222d39;
    font-size: 14px;
    vertical-alignment: center;
    overflow: elide;
}
component Hint inherits Label { color: #647584; font-size: 13px; }
component Card inherits Rectangle {
    background: #ffffff;
    border-radius: 12px;
    border-color: #dde4e8;
    border-width: 1px;
}
component Action inherits Rectangle {
    in property <string> caption;
    in property <bool> primary;
    in property <bool> active;
    in property <bool> enabled: true;
    callback hit();
    height: 36px;
    border-radius: 7px;
    background: !enabled ? #e7ebee : primary ? (touch.has-hover ? #086c5f : #107d6f) :
        active ? #e2f6ef : touch.has-hover ? #edf2f4 : #fff;
    border-width: 1px;
    border-color: primary && enabled ? #107d6f : active ? #65bca9 : #d9e1e6;
    Label { text: root.caption; horizontal-alignment: center;
        color: !root.enabled ? #8997a1 : root.primary ? #fff : root.active ? #076a5e : #293947;
        font-size: 13px; font-weight: 600; }
    touch := TouchArea { enabled: root.enabled; mouse-cursor: pointer; clicked => { root.hit(); } }
}
component Stat inherits Rectangle {
    horizontal-stretch: 1;
    in property <string> title; in property <string> value;
    VerticalLayout { spacing: 3px; Hint {text: root.title;} Label {text:root.value; font-size:21px; font-weight:650;} }
}
export component Studio inherits Window {
    init => { Palette.color-scheme = ColorScheme.light; }
    title: "H3 Studio   /   工程工作台";
    preferred-width: 1230px; preferred-height: 796px; min-width: 1040px; min-height: 700px;
    background: #f2f5f7; default-font-family: "Microsoft YaHei UI";
    in property <[Project]> projects;
    in property <[Project]> library;
    in-out property <string> query;
    callback filter-projects(string);
    in property <[Job]> jobs;
    in property <[Param]> params;
    in property <string> current-path;
    in property <string> heading;
    in property <string> route;
    in property <string> stage;
    in property <string> engine;
    in property <string> total;
    in property <string> aspect;
    in property <string> mp;
    in property <string> fps;
    in property <string> size-hint;
    in property <string> origin;
    in property <string> message;
    in property <string> detail-message;
    in property <bool> busy;
    in property <bool> failed;
    in property <int> selected: -1;
    in-out property <int> tab: 0;
    in-out property <string> ratio-choice;
    in-out property <string> mp-choice;
    in property <string> applied-ratio;
    in property <string> applied-mp;
    private property <bool> loaded: current-path != "";
    private property <bool> changed: ratio-choice != applied-ratio || mp-choice != applied-mp;
    in-out property <bool> editing;
    in property <[Asset]> assets;
    in property <[string]> choices;
    callback details(int);
    callback edit(string,string);
    in-out property <string> draft;
    in-out property <string> original;
    in-out property <string> feedback;
    in-out property <string> revision;
    in-out property <string> token;
    in-out property <string> before;
    in-out property <string> edit-title;
    in-out property <string> field;
    in-out property <string> checked;
    in-out property <bool> console-open;
    in property <[string]> task-ids;
    in property <string> task-id;
    in property <string> snapshot-id;
    in property <string> panel;
    in-out property <string> report;
    in-out property <string> pending;
    in property <bool> can-pause;
    in property <bool> can-resume;
    in property <bool> can-stop;
    callback operation(string,string);
    callback browse();
    callback reload();
    callback open-project(string);
    callback select-job(int);
    callback preview(string, string);
    VerticalLayout {
        spacing: 0px;
        Rectangle {
            height: 64px; background: #162430;
            HorizontalLayout { padding-left: 24px; padding-right: 24px; padding-top:15px; padding-bottom:15px; alignment: start; spacing: 12px;
                Rectangle {width: 34px; height: 34px; border-radius: 9px; background:#73e1bd;
                    Label {text:"H3"; font-weight:800; color:#102c2b; horizontal-alignment:center; font-size:18px;} }
                Label {text:"H3 Studio"; color:#ffffff; font-size:21px; font-weight:650; width:111px;}
                Label {text:"/    工程工作台"; color:#b4c4cf; width:135px;}
            }
            HorizontalLayout { alignment:end; padding-right:24px; padding-top:14px; padding-bottom:14px; spacing:12px;
                Action {width:124px;caption:"检查与任务";enabled:!root.busy && !root.editing;hit=>{root.operation(root.loaded?"inspect":"doctor","");}}
                Action {width:84px; caption:"刷新"; enabled: !root.editing && !root.busy; hit => {root.reload();}}
                Action {width:128px; caption:"＋  打开工程"; primary:true; enabled: !root.editing && !root.busy; hit => {root.browse();}}
            }
        }
        HorizontalLayout {
            Rectangle {
                width: 244px; background:#ffffff;
                VerticalLayout {
                    padding-top: 24px; spacing: 14px;
                    HorizontalLayout {height:24px; padding-left:20px; padding-right:20px;
                        Label {text:"工程库"; font-weight:700; font-size:16px;}
                        Hint {text: root.projects.length + " 个目录"; horizontal-alignment:right;} }
                    HorizontalLayout { padding-left:14px; padding-right:14px; height:34px;
                        LineEdit {text <=> root.query; placeholder-text:"搜索名称、路径或引擎"; edited(value)=>{root.filter-projects(value);} }
                    }
                    ListView {
                        for item in root.projects: Rectangle {
                            height:72px;
                            private property <bool> picked: item.path == root.current-path;
                            Rectangle {x:10px; width:parent.width - 20px; height:66px; border-radius:8px;
                                background:parent.picked ? #e3f5f0 : pt.has-hover ? #f2f5f7 : #ffffff;
                                VerticalLayout {padding:11px; spacing:3px;
                                    Label {text:item.title; color: item.path == root.current-path ? #09685d : #223343; font-weight:600;}
                                    Hint {text:item.hint; font-size:12px;}
                                }
                            }
                            pt := TouchArea {enabled:!root.editing && !root.busy; mouse-cursor:pointer; clicked=>{root.open-project(item.path);}}
                        }
                    }
                    Rectangle {height:1px; background:#edf0f3;}
                    VerticalLayout { height:64px; padding-left:20px; padding-bottom:18px;
                        Hint {text:"H3 AUTOVIDEO    /    0.3"; font-size:12px; font-weight:600;}
                        Hint {text:"软件渲染   ·   按需加载"; font-size:12px;}
                    }
                }
            }
            if !root.loaded: Rectangle {
                VerticalLayout {padding:56px; spacing:16px; alignment:center;
                    Label {height:26px; text:"H3   /   STUDIO"; font-weight:700; color:#087b67; letter-spacing:2px;}
                    Label {height:60px; text:"选择一个视频工程"; font-size:34px; font-weight:700;}
                    Hint {height:32px; text:"从左侧选择已登记工程，或打开包含 project.json 的文件夹。"; font-size:16px;}
                    HorizontalLayout {alignment:start; height:52px;
                        Action {caption:"打开工程文件夹"; width:166px; primary:true; enabled:!root.editing && !root.busy; hit=>{root.browse();}}}
                    Label {text:root.failed ? root.message : "浏览分段与提示词，比较输出设置。所有预览仅在当前窗口生效。";
                        color:root.failed ? #af3928 : #647584; wrap:word-wrap; height:95px;}
                }
            }
            if root.loaded: VerticalLayout {
                padding:22px; spacing:16px;
                HorizontalLayout {height:62px; spacing:18px;
                    VerticalLayout {spacing:4px;
                        Label {text: root.heading; font-size:23px; font-weight:700;}
                        Hint {text:root.current-path; font-size:12px;}
                    }
                    VerticalLayout {width:158px;alignment:center; Rectangle {height:34px; border-radius:16px; background:#e1ecef;
                        Label {text:root.route+"  /  "+root.stage; horizontal-alignment:center; color:#365262;font-size:13px;} }}
                }
                Card {height:88px;
                    HorizontalLayout {padding:18px; spacing:18px;
                        Stat {title:"执行引擎"; value:root.engine; horizontal-stretch:1.4;}
                        Rectangle {width:1px;background:#e5eaed;}
                        Stat {title:"分段"; value: root.jobs.length + " 段";}
                        Stat {title:"计划总时长"; value:root.total;}
                        Stat {title:"画幅"; value:root.aspect;}
                        Stat {title:"像素预算"; value:root.mp;}
                        Stat {title:"帧率"; value:root.fps;}
                    }
                }
                HorizontalLayout {spacing:16px;
                    VerticalLayout {spacing:14px; horizontal-stretch:6;
                        Card {
                            VerticalLayout {padding:15px; spacing:8px;
                                HorizontalLayout {height:28px;
                                    Label {text:"分段计划"; font-weight:700; font-size:16px;}
                                    Hint {text:"按计划时长显示"; horizontal-alignment:right;} }
                                HorizontalLayout {height:23px; padding-left:10px; padding-right:10px;
                                    Hint {text:"编号"; width:62px;} Hint {text:"时长"; width:75px;}
                                    Hint {text:"相对时长";} Hint {text:"参考图"; width:60px; horizontal-alignment:right;}
                                    Hint {text:"音频"; width:54px; horizontal-alignment:right;} }
                                ListView {
                                    for job[i] in root.jobs: Rectangle {
                                        height:37px;
                                        background:i==root.selected ? #e6f6f1 : jt.has-hover ? #f4f7f9 : #fff;
                                        border-radius:7px;
                                        HorizontalLayout {padding-left:10px;padding-right:10px;
                                            Label {text:job.code; width:62px; font-weight:650;}
                                            Label {text:job.duration; width:75px; font-size:13px;}
                                            Rectangle {horizontal-stretch:1;
                                            Rectangle {height:9px; width:100%; border-radius:4px; background:#edf1f3;
                                                Rectangle {x:0px;height:100%;width:parent.width*job.fraction; border-radius:4px;
                                                    background:i==root.selected ? #13927d : #96b8c1;}}}
                                            Label {text:job.refs; width:60px; horizontal-alignment:right;}
                                            Label {text:job.audio; width:54px; horizontal-alignment:right;}
                                        }
                                        jt:=TouchArea {enabled:!root.editing && !root.busy; mouse-cursor:pointer; clicked=>{root.select-job(i);}}
                                    }
                                }
                            }
                        }
                        Card {height:184px;
                            VerticalLayout {padding:15px;spacing:9px;
                                HorizontalLayout {height:24px;
                                    Label {text:"输出预览"; font-size:16px; font-weight:700;}
                                    Hint {text:root.origin; horizontal-alignment:right;}}
                                HorizontalLayout {height:36px;spacing:6px;
                                    Hint {text:"画幅";width:60px;}
                                    for choice in ["", "9:16", "16:9", "1:1"]: Action {caption:choice==""?"原设置":choice;
                                        active:root.ratio-choice==choice; enabled:!root.editing && !root.busy; hit=>{root.ratio-choice=choice;}}
                                }
                                HorizontalLayout {height:36px;spacing:6px;
                                    Hint {text:"像素预算";width:60px;}
                                    for choice in ["", "0.8", "1.0", "1.2"]: Action {caption:choice==""?"原设置":choice+" MP";
                                        active:root.mp-choice==choice;enabled:!root.editing && !root.busy; hit=>{root.mp-choice=choice;}}
                                }
                                HorizontalLayout {height:36px;spacing:8px;
                                    Hint {text:root.changed ? "等待预览，尚未应用" : root.size-hint; font-size:12px;}
                                    Action {width:64px;caption:"还原"; enabled:!root.editing && !root.busy && (root.changed || root.applied-mp!="" || root.applied-ratio!=""); hit=>{root.ratio-choice="";root.mp-choice="";root.preview("","");}}
                                    Action {width:104px;caption:"预览变更";primary:true; enabled:root.changed && !root.editing && !root.busy;hit=>{root.preview(root.ratio-choice,root.mp-choice);}}
                                }
                            }
                        }
                    }
                    Card {horizontal-stretch:4; min-width:314px;
                        VerticalLayout {padding:16px;spacing:10px;
                            Label {height:26px;text:root.selected>=0?root.jobs[root.selected].code+"   /   分段详情":"暂无分段";font-size:16px;font-weight:700;}
                            Hint {height:22px; text:root.selected>=0 ? root.jobs[root.selected].strategy+"  ·  "+root.jobs[root.selected].workflow:"";}
                            HorizontalLayout {height:36px;spacing:6px;
                                Action {caption:"分段参数";active:root.tab==0;enabled:!root.busy;hit=>{root.tab=0;}}
                                Action {caption:"提示词";active:root.tab==1;enabled:!root.busy;hit=>{root.tab=1;}}
                                Action {caption:"素材";active:root.tab==2;enabled:!root.busy;hit=>{root.details(2);}}
                                Action {caption:"任务";enabled:!root.busy;hit=>{root.operation("tasks","");}}
                            }
                            if root.tab==0: ListView {
                                for param in root.params: Rectangle {
                                    height:70px;
                                    VerticalLayout {padding-top:6px; padding-bottom:6px; spacing:3px;
                                        HorizontalLayout {height:20px; Label {text:param.title;color:param.key!=""?#087969:#365262;font-size:13px;font-weight:600;}
                                            Hint {text:param.source;font-size:12px;horizontal-alignment:right;} }
                                        Label {text:param.value;wrap:char-wrap;font-size:13px;color:#365262;}
                                    }
                                    if param.key!="": TouchArea {enabled:!root.busy; mouse-cursor:pointer;clicked=>{root.edit("read",param.key);}}
                                    Rectangle {height:1px; y:parent.height - 1px; background:#e9edef;}
                                }
                            }
                            if root.tab==1: TextEdit { text:root.selected>=0?root.jobs[root.selected].prompt:"";read-only:true;wrap:word-wrap;font-size:14px;}
                            if root.tab==1 && root.route=="短剧": Action {caption:"整集节奏风格";enabled:!root.busy && root.selected>=0;hit=>{root.edit("read","rhythm_preference");}}
                            if root.tab==1: Action {caption:"编辑提示词源文件";enabled:!root.busy && root.selected>=0;hit=>{root.edit("read","prompt");}}
                            if root.tab==2: ListView {
                                for asset in root.assets: Rectangle {height:asset.loaded?166px:56px;
                                    VerticalLayout {spacing:4px;
                                        if asset.loaded: Image {height:110px;source:asset.thumb;image-fit:contain;}
                                        Label {text:asset.name;wrap:char-wrap;font-size:12px;}
                                    }
                                }
                            }
                            Hint {height:36px; text:root.tab==1 ? "上方为已编译内容，源文件需重新构建" : root.tab==2?"已编译分段素材 · 仅预览本地图片":root.detail-message;wrap:word-wrap;font-size:12px;}

                        }
                    }
                }
            }
        }
        Rectangle {height:38px;background:#e7edf0;
            HorizontalLayout {padding-left:20px;padding-right:20px;spacing:14px;
                Label {text: root.busy ? "正在读取工程…" : root.message; color:root.failed ? #b13f34 : #48616b;font-size:12px;}
                Hint {text:"本地 CLI    /    按需调用";width:165px;horizontal-alignment:right; font-size:12px;} }
        }
    }
    if root.console-open: Rectangle {
        background:#162b3c88;
        TouchArea {}
        Card {width:parent.width * 0.88;height:parent.height * 0.88;
            x:(parent.width - self.width)/2;y:(parent.height - self.height)/2;
            VerticalLayout {padding:24px;spacing:14px;
                HorizontalLayout {height:36px;spacing:14px;
                    Label {text:"检查与任务";font-size:19px;font-weight:700;width:120px;}
                    Hint {text:root.current-path;overflow:elide;}
                    Action {width:88px;caption:"关闭";enabled:!root.busy;hit=>{root.console-open=false;root.editing=false;root.report="";root.pending="";}}
                }
                HorizontalLayout {height:36px;spacing:8px;
                    Action {caption:"环境诊断";active:root.panel=="doctor";enabled:!root.busy && root.pending=="";hit=>{root.operation("doctor","");}}
                    Action {caption:"参数核对";active:root.panel=="inspect";enabled:root.loaded && !root.busy && root.pending=="";hit=>{root.operation("inspect","");}}
                    Action {caption:"构建前检查";active:root.panel=="build";enabled:root.loaded && !root.busy && root.pending=="";hit=>{root.operation("build","");}}
                    Action {caption:"执行前检查";active:root.panel=="run";enabled:root.loaded && !root.busy && root.pending=="";hit=>{root.operation("run","");}}
                    Action {caption:"任务与日志";active:root.panel=="tasks";enabled:root.loaded && !root.busy && root.pending=="";hit=>{root.operation("tasks","");}}
                }
                if root.panel=="tasks" && root.task-ids.length>0: HorizontalLayout {height:36px;spacing:8px;
                    ComboBox {model:root.task-ids;current-value:root.task-id;enabled:!root.busy && root.pending=="";selected(id)=>{root.operation("refresh",id);}}
                    Action {width:78px;caption:"刷新";enabled:!root.busy && root.pending=="";hit=>{root.operation("refresh",root.task-id);}}
                    Action {width:78px;caption:"暂停";enabled:root.can-pause && root.pending=="";hit=>{root.pending="pause";}}
                    Action {width:78px;caption:"继续";enabled:root.can-resume && root.pending=="";hit=>{root.pending="resume";}}
                    Action {width:78px;caption:"停止";enabled:root.can-stop && root.pending=="";hit=>{root.pending="stop";}}
                }
                TextEdit {text:root.report;read-only:true;wrap:word-wrap;font-size:14px;}
                if root.pending=="": Hint {height:34px;wrap:word-wrap;text:root.panel=="tasks"?"任务状态为快照。刷新查看当前任务，点击「任务与日志」重载列表。":root.panel=="doctor"?"检查 Skillpack 安装、门禁依赖和文件指纹。未检测实时显存或服务。":"使用工程落盘配置，不含画幅和像素预算预览。静态检查可能更新检查记录，不会编译或启动生成。";}
                if root.pending!="": HorizontalLayout {height:54px;spacing:10px;
                    Label {wrap:word-wrap;color:#9f4426;font-size:14px;text:root.task-id+"   /   "+(root.pending=="pause"?"请求在当前段结束后暂停。":root.pending=="resume"?"将恢复已有任务，可能立即使用 GPU。":"请求停止。超过 30 秒可能终止进程树并中断当前段。");}
                    Action {width:90px;caption:"取消";hit=>{root.pending="";}}
                    Action {width:124px;primary:true;caption:root.pending=="pause"?"确认暂停":root.pending=="resume"?"确认继续":"确认停止";hit=>{root.operation(root.pending,root.task-id);}}
                }
            }
        }
    }
    if root.editing && !root.console-open: Rectangle {
        background:#162b3c88;
        TouchArea {}
        Card { width:parent.width * 0.74; height:root.field=="prompt"?parent.height * 0.82:335px;
            x:(parent.width - self.width)/2;y:(parent.height - self.height)/2;
            VerticalLayout {padding:24px;spacing:14px;
                Label {height:32px;text:root.edit-title;font-weight:700;font-size:17px;}
                if root.field!="prompt": Hint {height:30px;text:"原值     "+root.original;}
                if root.field=="prompt": TextEdit {text <=> root.draft; read-only:root.busy || root.before!=""; wrap:word-wrap;}
                if root.field!="prompt" && root.choices.length==0: LineEdit {text <=> root.draft;enabled:!root.busy && root.before=="";}
                if root.field!="prompt" && root.choices.length>0: ComboBox {model:root.choices;current-value:root.draft;enabled:!root.busy && root.before=="";selected(v)=>{root.draft=v;}}
                Hint {text:root.busy?"正在处理…":root.token!="" && root.draft!=root.checked?"已修改，请重新校验":root.feedback; wrap:word-wrap;min-height:52px;}
                HorizontalLayout {height:36px;spacing:10px;
                    Action {width:100px;caption:root.before==""?"取消":"完成";enabled:!root.busy;hit=>{root.editing=false;root.draft="";root.original="";root.checked="";}}
                    Rectangle {horizontal-stretch:1;}
                    if root.before!="": Action {caption:"撤销保存";width:120px;enabled:!root.busy;hit=>{root.edit("undo",root.field);}}
                    if root.before=="": Action {caption:"校验修改";width:120px;enabled:!root.busy && root.draft!=root.original;hit=>{root.edit("preview",root.field);}}
                    if root.before=="": Action {caption:"保存源文件";width:130px;primary:true;enabled:!root.busy && root.token!="" && root.draft==root.checked;hit=>{root.edit("save",root.field);}}
                }
            }
        }
    }
}
}
