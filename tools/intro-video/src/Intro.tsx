import React from "react";
import {
  AbsoluteFill,
  interpolate,
  spring,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";

// H3-AutoVideo-Skillpack intro video.
// Scenes: title -> four modes -> pipeline -> engineering -> galgame -> outro.

const INK = "#f3ead9";
const DIM = "#b7ad9c";
const ACCENT = "#e0b36a";
const CYAN = "#00bcd4";

const BG_GRADIENT =
  "linear-gradient(140deg,#0a0c12 0%,#141726 55%,#1c1626 100%)";

const FONT =
  '"Microsoft YaHei","PingFang SC","Noto Sans SC",system-ui,sans-serif';

const Fade: React.FC<{ delay: number; children: React.ReactNode; y?: number }> = ({
  delay,
  children,
  y = 26,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const progress = spring({
    frame: frame - delay,
    fps,
    config: { damping: 18, stiffness: 110 },
  });
  const opacity = interpolate(progress, [0, 1], [0, 1]);
  const translateY = interpolate(progress, [0, 1], [y, 0]);
  return (
    <div
      style={{
        opacity,
        transform: `translateY(${translateY}px)`,
      }}
    >
      {children}
    </div>
  );
};

const SceneTitle: React.FC<{ title: string; subtitle?: string }> = ({
  title,
  subtitle,
}) => (
  <div style={{ textAlign: "center" }}>
    <Fade delay={8}>
      <div
        style={{
          fontSize: 58,
          fontWeight: 700,
          color: INK,
          letterSpacing: "0.06em",
        }}
      >
        {title}
      </div>
    </Fade>
    {subtitle ? (
      <Fade delay={30}>
        <div
          style={{
            marginTop: 26,
            fontSize: 24,
            color: DIM,
            letterSpacing: "0.12em",
          }}
        >
          {subtitle}
        </div>
      </Fade>
    ) : null}
  </div>
);

const Card: React.FC<{ title: string; desc: string; color: string }> = ({
  title,
  desc,
  color,
}) => (
  <div
    style={{
      background: "rgba(255,255,255,0.06)",
      border: `1px solid ${color}55`,
      borderLeft: `4px solid ${color}`,
      borderRadius: 12,
      padding: "22px 26px",
      width: 480,
    }}
  >
    <div style={{ fontSize: 27, fontWeight: 700, color: INK }}>{title}</div>
    <div style={{ fontSize: 16, color: DIM, marginTop: 8, lineHeight: 1.6 }}>
      {desc}
    </div>
  </div>
);

const CardGrid: React.FC<{
  cards: { title: string; desc: string; color: string }[];
}> = ({ cards }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  return (
    <div
      style={{
        display: "flex",
        flexWrap: "wrap",
        gap: 26,
        justifyContent: "center",
        maxWidth: 1010,
      }}
    >
      {cards.map((card, index) => {
        const progress = spring({
          frame: frame - 10 - index * 11,
          fps,
          config: { damping: 15, stiffness: 120 },
        });
        const scale = interpolate(progress, [0, 1], [0.86, 1]);
        const opacity = interpolate(progress, [0, 1], [0, 1]);
        return (
          <div key={card.title} style={{ opacity, transform: `scale(${scale})` }}>
            <Card {...card} />
          </div>
        );
      })}
    </div>
  );
};

const PipelineStep: React.FC<{ label: string; sub: string; accent?: boolean }> = ({
  label,
  sub,
  accent,
}) => (
  <div style={{ display: "flex", flexDirection: "column", alignItems: "center", gap: 10 }}>
    <div
      style={{
        background: accent ? "rgba(0,188,212,0.16)" : "rgba(255,255,255,0.06)",
        border: `1px solid ${accent ? CYAN + "88" : "rgba(255,255,255,0.16)"}`,
        borderRadius: 12,
        padding: "16px 20px",
        width: 196,
        textAlign: "center",
      }}
    >
      <div style={{ fontSize: 20, fontWeight: 600, color: accent ? CYAN : INK }}>
        {label}
      </div>
      <div style={{ fontSize: 13, color: DIM, marginTop: 6 }}>{sub}</div>
    </div>
  </div>
);

const Arrow: React.FC<{ delay: number }> = ({ delay }) => {
  const frame = useCurrentFrame();
  const opacity = interpolate(frame - delay, [0, 10], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });
  return (
    <div
      style={{
        color: ACCENT,
        fontSize: 24,
        opacity,
        alignSelf: "center",
        padding: "0 2px",
      }}
    >
      →
    </div>
  );
};

const Chip: React.FC<{ label: string; sub: string }> = ({ label, sub }) => (
  <div
    style={{
      background: "rgba(224,179,106,0.10)",
      border: "1px solid rgba(224,179,106,0.45)",
      borderRadius: 999,
      padding: "14px 34px",
      textAlign: "center",
    }}
  >
    <div style={{ fontSize: 24, fontWeight: 600, color: ACCENT }}>{label}</div>
    <div style={{ fontSize: 14, color: DIM, marginTop: 5 }}>{sub}</div>
  </div>
);

const MODES = [
  {
    title: "舞蹈 MV",
    desc: "音乐分析 → 动作链 / 运镜 → 分段视频 → 合成",
    color: "#e0b36a",
  },
  {
    title: "短剧视频",
    desc: "小说 → 角色 / 场景 / 道具 → 剧情节段 → 合成",
    color: "#9ecfe5",
  },
  {
    title: "动作迁移",
    desc: "参考视频反推编舞 → ≤15s 分段 → 换角色复刻",
    color: "#d98f8f",
  },
  {
    title: "Galgame 视觉小说",
    desc: "小说 → 分支剧情 → 零依赖本地 UI 可玩",
    color: "#9ecf9e",
  },
];

const PIPELINE = [
  { label: "素材 + 工作流", sub: "你自带 ComfyUI API JSON", accent: false },
  { label: "AI 意图路由", sub: "dance / drama / 迁移 / galgame", accent: true },
  { label: "提示词与映射", sub: "知识库溯源 · 质量门", accent: true },
  { label: "ComfyUI 执行", sub: "唯一执行者 · HTTP API", accent: false },
  { label: "分段与合成", sub: "断点续跑 → merged.mp4", accent: false },
];

const ENGINEERING = [
  { label: "断点续跑", sub: "产物文件判据，中断接着跑" },
  { label: "指纹幂等", sub: "工作流哈希 + 素材 SHA，不重复烧显存" },
  { label: "诚实失败", sub: "node_errors 原样透出，不吞错" },
  { label: "双质量门", sub: "结构门 --check + 生成门 --check-filled" },
];

const GALGAME = [
  { label: "零依赖启动器", sub: "Python 标准库 + 浏览器原生 UI" },
  { label: "点击音效", sub: "Web Audio API 现场合成" },
  { label: "模拟图片测试", sub: "--mock-images 无需 ComfyUI" },
  { label: "导出 Ren'Py", sub: "导出质量门，绝不交付半残脚本" },
];

const SCENE_STARTS = [0, 220, 440, 660, 880, 1130];
const SCENE_LENGTH = 220;

const Scene: React.FC<{ start: number; children: React.ReactNode }> = ({
  start,
  children,
}) => {
  const frame = useCurrentFrame();
  const fadeIn = interpolate(frame, [start + 4, start + 24], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });
  const fadeOut = interpolate(
    frame,
    [start + SCENE_LENGTH - 14, start + SCENE_LENGTH],
    [1, 0],
    { extrapolateLeft: "clamp", extrapolateRight: "clamp" },
  );
  if (frame < start || frame >= start + SCENE_LENGTH) {
    return null;
  }
  return (
    <AbsoluteFill style={{ opacity: Math.min(fadeIn, fadeOut) }}>
      {children}
    </AbsoluteFill>
  );
};

export const Intro: React.FC = () => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const pop = spring({ frame: frame - 1140, fps, config: { damping: 16 } });

  return (
    <AbsoluteFill
      style={{
        background: BG_GRADIENT,
        fontFamily: FONT,
        display: "flex",
        justifyContent: "center",
        alignItems: "center",
      }}
    >
      <Scene start={SCENE_STARTS[0]}>
        <SceneTitle
          title="H3 AutoVideo Skillpack"
          subtitle="AI 负责创作 · ComfyUI 负责执行 · Runner 负责可靠调用"
        />
      </Scene>

      <Scene start={SCENE_STARTS[1]}>
        <div style={{ textAlign: "center" }}>
          <Fade delay={2}>
            <div style={{ fontSize: 34, fontWeight: 700, color: INK, marginBottom: 34 }}>
              四种创作模式 · AI 自动判断意图
            </div>
          </Fade>
          <CardGrid cards={MODES} />
        </div>
      </Scene>

      <Scene start={SCENE_STARTS[2]}>
        <div style={{ textAlign: "center" }}>
          <Fade delay={2}>
            <div style={{ fontSize: 34, fontWeight: 700, color: INK, marginBottom: 44 }}>
              一条流水线 · 控制权在你手里
            </div>
          </Fade>
          <div style={{ display: "flex", justifyContent: "center" }}>
            {PIPELINE.map((step, index) => (
              <React.Fragment key={step.label}>
                {index > 0 ? <Arrow delay={16 + index * 14} /> : null}
                <Fade delay={10 + index * 14} y={18}>
                  <PipelineStep {...step} />
                </Fade>
              </React.Fragment>
            ))}
          </div>
        </div>
      </Scene>

      <Scene start={SCENE_STARTS[3]}>
        <div style={{ textAlign: "center" }}>
          <Fade delay={2}>
            <div style={{ fontSize: 34, fontWeight: 700, color: INK, marginBottom: 40 }}>
              工程可靠性不是可选项
            </div>
          </Fade>
          <div style={{ display: "flex", gap: 22, justifyContent: "center", flexWrap: "wrap" }}>
            {ENGINEERING.map((item, index) => (
              <Fade key={item.label} delay={12 + index * 12} y={18}>
                <Chip {...item} />
              </Fade>
            ))}
          </div>
        </div>
      </Scene>

      <Scene start={SCENE_STARTS[4]}>
        <div style={{ textAlign: "center" }}>
          <Fade delay={2}>
            <div style={{ fontSize: 34, fontWeight: 700, color: INK, marginBottom: 40 }}>
              Galgame 模式 · 零依赖可玩
            </div>
          </Fade>
          <div style={{ display: "flex", gap: 22, justifyContent: "center", flexWrap: "wrap" }}>
            {GALGAME.map((item, index) => (
              <Fade key={item.label} delay={12 + index * 12} y={18}>
                <Chip {...item} />
              </Fade>
            ))}
          </div>
        </div>
      </Scene>

      <Scene start={SCENE_STARTS[5]}>
        <div style={{ textAlign: "center" }}>
          <div
            style={{
              opacity: interpolate(pop, [0, 1], [0, 1]),
              transform: `scale(${interpolate(pop, [0, 1], [0.92, 1])})`,
            }}
          >
            <div style={{ fontSize: 44, fontWeight: 700, color: INK }}>
              素材进来 · 成片出去
            </div>
            <div
              style={{
                marginTop: 30,
                fontSize: 22,
                color: CYAN,
                letterSpacing: "0.04em",
              }}
            >
              github.com/LoveRain1997/H3-AutoVideo-Skillpack
            </div>
            <div style={{ marginTop: 18, fontSize: 16, color: DIM }}>
              不实现执行引擎 · 不硬编码节点 ID · 不出分镜
            </div>
          </div>
        </div>
      </Scene>
    </AbsoluteFill>
  );
};
