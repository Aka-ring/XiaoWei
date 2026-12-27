"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { Play, Pause, RotateCcw, StepForward, Eye, Layers, Maximize2, Info } from "lucide-react";

export type EvoPoint = {
  x: number | null; y: number | null; z: number | null;
  ml: number | null; e: number | null; time?: string | null;
  is_blast?: number | null; level?: string | null;
};
export type EvoData = {
  window_id: string; ok: boolean; verifier: string; audit_id: string;
  spec: { mode: string; frames: number; ids: string[]; narration?: string; reason?: string };
  points: Record<string, EvoPoint>;
};

type Chart = { setOption: (o: unknown, notMerge?: boolean) => void; dispose: () => void; resize: () => void };
type ViewPreset = "iso" | "top" | "front" | "auto";

const VIEW_ANGLES: Record<Exclude<ViewPreset, "auto">, { alpha: number; beta: number }> = {
  iso: { alpha: 35, beta: 28 },
  top: { alpha: 0, beta: 0 },
  front: { alpha: 0, beta: 80 },
};
const ML_COLORS: Array<[number, string]> = [
  [0, "#38bdf8"], [0.5, "#2563eb"], [1.0, "#f59e0b"], [2.0, "#f97316"], [3.0, "#dc2626"],
];
const fmt1 = (v: unknown) => (v === null || v === undefined || Number.isNaN(Number(v)) ? "—" : Number(v).toFixed(1));

/** 真 3D 演进视图 (echarts-gl WebGL scatter3D) + 统一播放控制。所有坐标来自只读内核点集。 */
export default function EvolutionView({
  payload, compact = false,
}: {
  payload: EvoData;
  compact?: boolean;
}) {
  const hostRef = useRef<HTMLDivElement>(null);
  const chartRef = useRef<Chart | null>(null);
  const [frame, setFrame] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [speedMs, setSpeedMs] = useState(250);
  const [view, setView] = useState<ViewPreset>("iso");
  const [showTrail, setShowTrail] = useState(true);
  const [webglError, setWebglError] = useState("");
  const [full, setFull] = useState(false);
  const [ready, setReady] = useState(false);

  const ids = useMemo(
    () => Object.keys(payload.points || {})
      .filter((id) => {
        const p = payload.points[id];
        return p && p.x !== null && p.y !== null && p.z !== null;
      })
      .sort((a, b) => (payload.points[a].time || a).localeCompare(payload.points[b].time || b)),
    [payload],
  );
  const maxFrame = Math.max(1, ids.length);
  const valid = payload.points && payload.spec?.mode !== "unknown-short" && ids.length > 0;

  // 初始化 WebGL 实例: 仅在 payload 或全屏切换时重建, 逐帧只 setOption, 避免闪烁
  useEffect(() => {
    if (!valid || !hostRef.current) return;
    let disposed = false;
    const ro = typeof ResizeObserver !== "undefined"
      ? new ResizeObserver(() => chartRef.current?.resize()) : null;
    if (ro) ro.observe(hostRef.current);
    setReady(false);
    (async () => {
      try {
        await import("echarts-gl");
        const echarts = await import("echarts");
        if (disposed || !hostRef.current) return;
        const chart = echarts.init(hostRef.current, undefined, { renderer: "canvas" });
        chartRef.current = chart;
        setWebglError("");
        setReady(true);
      } catch (e) {
        if (!disposed) setWebglError(e instanceof Error ? e.message : String(e));
      }
    })();
    return () => {
      disposed = true;
      ro?.disconnect();
      chartRef.current?.dispose();
      chartRef.current = null;
    };
  }, [valid, full]);

  useEffect(() => {
    if (!playing || !valid) return;
    const t = setInterval(() => setFrame((f) => (f + 1 >= maxFrame ? 0 : f + 1)), speedMs);
    return () => clearInterval(t);
  }, [playing, valid, maxFrame, speedMs]);

  // 自动环绕: 用 setOption 增量更新 viewControl, 不重建实例
  useEffect(() => {
    if (view !== "auto" || !ready) return;
    let alpha = VIEW_ANGLES.iso.alpha;
    const t = setInterval(() => {
      alpha = (alpha + 2) % 360;
      chartRef.current?.setOption({ series: [{ type: "scatter3D", viewControl: { alpha } }] });
    }, 100);
    return () => clearInterval(t);
  }, [view, ready]);

  const visible = useMemo(() => ids.slice(0, Math.max(1, frame + 1)), [ids, frame]);
  const current = visible.length ? payload.points[visible[visible.length - 1]] : null;
  const mlMax = visible.reduce((m, id) => Math.max(m, Number(payload.points[id].ml ?? -Infinity)), -Infinity);
  const blasts = visible.filter((id) => payload.points[id].is_blast === 1).length;

  useEffect(() => {
    const chart = chartRef.current;
    if (!chart || !ready || !valid) return;
    const angle = view === "auto" ? VIEW_ANGLES.iso : VIEW_ANGLES[view];
    const makeData = (list: string[]) => list.map((id) => {
      const p = payload.points[id];
      return { value: [p.x, p.y, p.z, p.ml, p.e, id], name: id };
    });
    chart.setOption({
      backgroundColor: "transparent",
      tooltip: {
        formatter: (p: { value?: unknown[] }) => {
          const v = p.value || [];
          return `${String(v[5] ?? "")}<br/>X ${fmt1(v[0])} m · Y ${fmt1(v[1])} m · Z ${fmt1(v[2])} m<br/>ML ${fmt1(v[3])} · E ${fmt1(v[4])} J`;
        },
      },
      visualMap: [{
        show: false, min: 0, max: 3, dimension: 3,
        inRange: { color: ML_COLORS.map((c) => c[1]) },
      }],
      xAxis3D: { type: "value", name: "X (m)", nameTextStyle: { color: "#475b7a" }, axisLabel: { color: "#475b7a", fontSize: 10 }, splitLine: { lineStyle: { color: "#dbe6f7" } } },
      yAxis3D: { type: "value", name: "Y (m)", nameTextStyle: { color: "#475b7a" }, axisLabel: { color: "#475b7a", fontSize: 10 }, splitLine: { lineStyle: { color: "#dbe6f7" } } },
      zAxis3D: { type: "value", name: "Z (m)", nameTextStyle: { color: "#475b7a" }, axisLabel: { color: "#475b7a", fontSize: 10 }, splitLine: { lineStyle: { color: "#dbe6f7" } } },
      grid3D: {
        boxWidth: 130, boxDepth: 130, boxHeight: 55,
        viewControl: { alpha: angle.alpha, beta: angle.beta, autoRotate: false, distance: 210, minDistance: 90, maxDistance: 420 },
        light: { main: { intensity: 1.25, shadow: true }, ambient: { intensity: 0.45 } },
        environment: "none",
        axisPointer: { show: true, lineStyle: { color: "#93b4f5" } },
      },
      series: [
        {
          type: "scatter3D", name: "当前微震事件",
          symbolSize: (v: unknown[]) => 5 + Math.max(0, Number(v[3] || 0) + 1) * 2.2,
          itemStyle: { opacity: 0.92 },
          emphasis: { itemStyle: { color: "#0f172a", opacity: 1 } },
          data: makeData(visible),
        },
        {
          type: "scatter3D", name: "后续事件（灰色轨迹）",
          symbolSize: 3,
          itemStyle: { color: "#cbd5e1", opacity: 0.28 },
          data: showTrail ? makeData(ids.slice(visible.length)) : [],
          silent: true,
        },
      ],
    });
  }, [ready, valid, payload, ids, visible, view, showTrail]);

  if (!valid) {
    return (
      <div className="h-56 rounded-xl border border-dashed flex flex-col items-center justify-center text-center p-4"
        style={{ borderColor: "var(--line-strong)", color: "#b45309" }} data-testid="evo-short">
        <div className="text-sm font-medium">样本量不足（N &lt; 50），已短路，不调用 LLM</div>
        <div className="text-[11px] mt-1" style={{ color: "var(--muted)" }}>{payload.spec?.reason}</div>
        <span className="text-[11px] font-mono mt-2" style={{ color: "var(--brand)" }}>verifier: {payload.verifier}</span>
      </div>
    );
  }

  return (
    <div className={full ? "fixed inset-2 z-50 rounded-2xl bg-white p-4 shadow-2xl flex flex-col" : "space-y-2"} data-testid="evo-3d">
      <div className="flex flex-wrap items-center gap-2 text-[11px] font-mono" style={{ color: "var(--muted)" }}>
        <span className="font-semibold" style={{ color: "var(--ink)" }}>真 3D 地质演进 · WebGL</span>
        <span>{payload.window_id}</span>
        <span data-testid="evo-verifier">{payload.spec?.mode} · {payload.verifier}</span>
        <span className="ml-auto text-[#1d4ed8] font-mono">{frame + 1}/{maxFrame} 帧</span>
      </div>
      <div className="flex flex-wrap items-center gap-2 text-[11px]" style={{ color: "var(--muted)" }}>
        <span className="inline-flex items-center gap-1"><Layers size={12} /> 已显示 <b style={{ color: "var(--ink)" }}>{visible.length}</b> 起</span>
        <span>当前时间 <b style={{ color: "var(--ink)" }}>{current?.time || "—"}</b></span>
        <span>ML 峰值 <b style={{ color: "var(--ink)" }}>{Number.isFinite(mlMax) ? mlMax.toFixed(3) : "—"}</b></span>
        <span>爆破 <b style={{ color: "var(--ink)" }}>{blasts}</b></span>
        <span className="inline-flex items-center gap-1 ml-auto" title="颜色按 ML 映射：蓝 <0.5 / 青 0.5-1 / 橙 1-2 / 红 ≥2">
          <Info size={12} /> ML 色阶 <span className="rounded px-1 text-white" style={{ background: "#38bdf8" }}>&lt;0.5</span>
          <span className="rounded px-1 text-white" style={{ background: "#2563eb" }}>0.5-1</span>
          <span className="rounded px-1 text-white" style={{ background: "#f59e0b" }}>1-2</span>
          <span className="rounded px-1 text-white" style={{ background: "#dc2626" }}>≥2</span>
        </span>
      </div>
      <div className="relative flex-1 min-h-[260px]" style={{ height: compact ? 260 : full ? "auto" : 380 }}>
        <div ref={hostRef} className="w-full h-full rounded-xl bg-[#f8fbff]" data-testid="evo-chart" role="img" aria-label="真 3D 微震事件空间演进视图" />
        {webglError && (
          <div className="absolute inset-0 rounded-xl bg-white/95 flex flex-col items-center justify-center text-center p-4" role="alert">
            <div className="text-sm font-medium text-amber-700">WebGL 3D 渲染不可用</div>
            <div className="text-[11px] mt-1" style={{ color: "var(--muted)" }}>{webglError}</div>
          </div>
        )}
        {!ready && !webglError && (
          <div className="absolute inset-0 rounded-xl flex items-center justify-center text-xs" style={{ color: "var(--muted)" }} role="status">正在初始化 3D 场景…</div>
        )}
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <button type="button" onClick={() => setPlaying((p) => !p)} data-testid="evo-play" aria-label={playing ? "暂停演进" : "播放演进"}
          className="rounded-lg px-3 py-1.5 text-xs text-white inline-flex items-center gap-1" style={{ background: "var(--brand)" }}>
          {playing ? <Pause size={12} /> : <Play size={12} />}{playing ? "暂停" : "播放"}
        </button>
        <button type="button" onClick={() => { setPlaying(false); setFrame(0); }} aria-label="重置演进"
          className="rounded-lg border px-2 py-1.5 text-xs inline-flex items-center gap-1" style={{ borderColor: "var(--line)", color: "var(--muted)" }}>
          <RotateCcw size={12} />重置
        </button>
        <button type="button" onClick={() => setFrame((f) => Math.min(maxFrame - 1, f + 1))} aria-label="单步前进"
          className="rounded-lg border px-2 py-1.5 text-xs inline-flex items-center gap-1" style={{ borderColor: "var(--line)", color: "var(--muted)" }}>
          <StepForward size={12} />单步
        </button>
        <input type="range" min={0} max={maxFrame - 1} value={frame} aria-label="演进帧进度"
          onChange={(e) => { setPlaying(false); setFrame(Number(e.target.value)); }} className="flex-1 min-w-[100px] accent-[#1d4ed8]" />
        <label className="text-[11px] inline-flex items-center gap-1" style={{ color: "var(--muted)" }}>
          速度
          <select value={speedMs} onChange={(e) => setSpeedMs(Number(e.target.value))} aria-label="播放速度"
            className="rounded border px-1 py-1 text-[11px]" style={{ borderColor: "var(--line)", background: "var(--surface)" }}>
            <option value={500}>慢</option><option value={250}>中</option><option value={100}>快</option>
          </select>
        </label>
        <label className="text-[11px] inline-flex items-center gap-1" style={{ color: "var(--muted)" }}>
          <Eye size={12} /> 视角
          <select value={view} onChange={(e) => setView(e.target.value as ViewPreset)} aria-label="3D 视角预设"
            className="rounded border px-1 py-1 text-[11px]" style={{ borderColor: "var(--line)", background: "var(--surface)" }}>
            <option value="iso">等轴测</option><option value="top">俯视</option><option value="front">正视</option><option value="auto">自动环绕</option>
          </select>
        </label>
        <button type="button" onClick={() => setShowTrail((s) => !s)} aria-pressed={showTrail}
          className={`rounded-lg border px-2 py-1.5 text-[11px] ${showTrail ? "bg-[#e8f0ff] text-[#1d4ed8]" : ""}`}
          style={{ borderColor: "var(--line)" }}>
          {showTrail ? "隐藏轨迹" : "显示轨迹"}
        </button>
        {!compact && (
          <button type="button" onClick={() => setFull((f) => !f)} aria-label={full ? "退出全屏" : "全屏查看"}
            className="rounded-lg border px-2 py-1.5 text-xs inline-flex items-center gap-1" style={{ borderColor: "var(--line)", color: "var(--muted)" }}>
            <Maximize2 size={12} />{full ? "退出全屏" : "全屏"}
          </button>
        )}
      </div>
      {payload.spec?.narration && <p className="text-[11px] leading-5" style={{ color: "var(--muted)" }}>{payload.spec.narration}</p>}
    </div>
  );
}
