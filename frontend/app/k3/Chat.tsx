"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ArrowDown, Square, ShieldAlert, X, CheckCircle2 } from "lucide-react";
import EvolutionView, { type EvoData } from "@/lib/evolution";
import { callTool, rpc, ANCHOR, MINE_ID, Card, LevelBadge, JsonView } from "@/lib/api";
import K4Console from "../k4/K4Console";
import Audit from "../k5/Audit";

type Route = {
  intent: string; tool: string | null; view: string; result_kind: string;
  mine_id: string; event_id: string | null; window_id: string | null;
  confidence: number; matched: string[]; from_context?: boolean;
};
type Stage = { key: string; title: string; detail: string; status: string };
type DroneSuggest = { event_id: string; level: string; reason: string; prompt: string };
type Msg = {
  id: string; role: "user" | "xiaowei"; text: string;
  decision?: Route; resultKind?: string; payload?: Record<string, unknown>;
  auditId?: string; suggestDrone?: DroneSuggest | null; error?: boolean;
  stages?: Stage[]; followups?: string[]; elapsedMs?: number;
};
type Prop = {
  event_id: string; level: string; reason: string; action: string;
  proposal: { action: string; event_id: string; level: string; flag: string } | null;
  contract: { contract_hash: string; contract_short: string; bounds_digest: string } | null;
  approval_id: string | null; audit_id: string;
};
type WindowData = {
  window_id: string; kpi: Record<string, number>; cells: Record<string, { value: number | null; quality_flag: string; reason?: string }>;
  trend: Array<Record<string, unknown>>; todos: Array<{ event_id: string; level: string; reason: string; time?: string }>;
};
type DayData = {
  date: string; event_count: number; levels: Record<string, number>;
  blast_count: number; natural_count: number; ml_max: number | null; ml_mean: number | null;
  energy_total: number | null; coordinates: Record<string, number[] | null>;
  hourly: Array<{ hour: string; count: number }>;
  top_events: Array<{ event_id: string; time: string; ml: number; level: string; is_blast: boolean; reason?: string }>;
  note: string;
};
type KnowledgeData = {
  topic: string; mine_id: string;
  facts: Record<string, unknown>; capabilities: Record<string, string>;
  doc_ids: string[]; sources: Array<{ doc_id: string; title: string; source_ref: string }>;
  manifest_ok: boolean; note: string;
};

const CAPABILITIES = [
  { icon: "◎", label: "诊断任意事件", hint: "输入 00500 / 04007 / 完整事件ID", prompt: "帮我诊断 00500 事件" },
  { icon: "◷", label: "查询某一天情况", hint: "2010-10-01 · 分级/爆破/分时", prompt: "2010-10-01 的情况怎么样？" },
  { icon: "◔", label: "分析时段微震", hint: "W60_real · KPI / 趋势 / 待办", prompt: "分析一下最近这段时间的微震情况" },
  { icon: "◈", label: "地质演进视图", hint: "帧数封顶 300 · N<50 短路", prompt: "把 W60_real 的地质演进图画出来" },
  { icon: "✈", label: "无人机复核", hint: "HITL 审批 + 合约指纹门控", prompt: `${ANCHOR} 要不要派发无人机？` },
  { icon: "◉", label: "矿山背景与能力", hint: "DeepSeek 基于只读快照讲解", prompt: "介绍一下矿山背景与你能做什么" },
  { icon: "⌘", label: "MCP 服务与工具", hint: "按需展开 · JSON-RPC 2.0", prompt: "查看当前开放的 MCP 服务与工具列表" },
  { icon: "≡", label: "审计与调用链", hint: "按需展开 · Trace / Span", prompt: "查看这次分析的审计 Trace" },
];

const WELCOME: Msg = {
  id: "welcome", role: "xiaowei", resultKind: "chat",
  text: "你好，我是小微，Pyhäsalmi 矿的微震垂类智能助手。\n你可以让我诊断任意事件（如 00500）、查询某一天（如 2010-10-01）或某段时间的微震情况、介绍矿山背景与我的能力、生成 3D 地质演进图；风险升高时我会主动征询是否派发无人机复核。所有数值来自确定性内核，所有动作都有留痕。",
};

let seq = 0;
const nextId = () => `m-${Date.now()}-${++seq}`;

function ReportCard({ payload }: { payload: Record<string, unknown> }) {
  const level = String(payload.level || "UNKNOWN");
  const slots = (payload.slots || {}) as Record<string, { ok: boolean; verifier: string; output: Record<string, string> }>;
  const evidence = (payload.evidence || { supporting: [], contradicting: [] }) as {
    supporting: Array<{ doc_id: string; title: string }>; contradicting: Array<{ doc_id: string; title: string }>;
  };
  const [tab, setTab] = useState("D05");
  return (
    <div className="mt-3 rounded-xl border p-3 space-y-3" style={{ borderColor: "var(--line)", background: "var(--surface-soft)" }}>
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-xs font-medium" style={{ color: "var(--ink)" }}>诊断结论</span>
        <LevelBadge level={level} />
        <span className="text-[11px] font-mono" style={{ color: "var(--muted)" }}>
          {String(payload.event_id || "").slice(-12)} · {payload.cached ? "预计算命中" : "真链现算"}
        </span>
      </div>
      <div className="text-[11px]" style={{ color: "#b45309" }}>{String(payload.reason || "")}</div>
      <div className="text-xs leading-6 whitespace-pre-wrap max-h-56 overflow-y-auto rounded-lg bg-white p-3 border"
        style={{ borderColor: "var(--line)", color: "var(--ink)" }}>
        {String(payload.report_zh || "")}
      </div>
      <div className="flex flex-wrap gap-1.5">
        {["D04", "D05", "D06"].map((s) => (
          <button key={s} onClick={() => setTab(s)}
            className="rounded-md px-2.5 py-1 text-[11px] font-medium border"
            style={tab === s
              ? { background: "var(--brand)", color: "#fff", borderColor: "var(--brand)" }
              : { background: "#fff", color: "var(--muted)", borderColor: "var(--line)" }}>
            {s} · {slots[s]?.verifier || "verifier"}
          </button>
        ))}
      </div>
      {slots[tab] && (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
          {(["observation", "basis", "explanation", "uncertainty"] as const).map((k) => (
            <div key={k} className="rounded-lg bg-white border p-2.5" style={{ borderColor: "var(--line)" }}>
              <div className="text-[11px] font-semibold mb-1" style={{ color: "var(--brand)" }}>{k}</div>
              <div className="text-[11px] leading-5 whitespace-pre-wrap max-h-36 overflow-y-auto" style={{ color: "var(--muted)" }}>
                {slots[tab].output?.[k]}
              </div>
            </div>
          ))}
        </div>
      )}
      <div className="text-[11px]" style={{ color: "var(--muted)" }}>
        证据溯源：supporting {evidence.supporting.length} 篇 · contradicting {evidence.contradicting.length} 篇
      </div>
      <JsonView data={{ evidence, d01_d08: payload.d01_d08 }} label="展开证据与 D01–D08 详情" />
    </div>
  );
}

function WindowCard({ payload }: { payload: WindowData }) {
  const kpi = payload.kpi || {};
  const cells = payload.cells || {};
  const chartRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!chartRef.current || !(payload.trend || []).length) return;
    let chart: { setOption: (o: unknown, notMerge?: boolean) => void; dispose: () => void; resize: () => void } | null = null;
    let disposed = false;
    const ro = typeof ResizeObserver !== "undefined"
      ? new ResizeObserver(() => chart?.resize()) : null;
    if (ro) ro.observe(chartRef.current);
    (async () => {
      const echarts = await import("echarts");
      if (disposed || !chartRef.current) return;
      chart = echarts.init(chartRef.current);
      const trend = payload.trend || [];
      chart.setOption({
        backgroundColor: "transparent",
        grid: { left: 36, right: 16, top: 22, bottom: 24 },
        tooltip: { trigger: "axis" },
        legend: { data: ["事件数"], right: 0, top: 0, textStyle: { color: "#475569", fontSize: 10 } },
        xAxis: { type: "category", data: trend.map((t) => String(t.label || t.time || "")),
          axisLabel: { color: "#5b6f8c", fontSize: 10 }, axisLine: { lineStyle: { color: "#dbe6f7" } } },
        yAxis: { type: "value", name: "事件数", splitLine: { lineStyle: { color: "#e8f0ff" } },
          axisLabel: { color: "#5b6f8c", fontSize: 10 } },
        series: [{
          type: "bar", name: "事件数",
          data: trend.map((t) => Number(t.count ?? t.n ?? 0)),
          itemStyle: { color: "#1d4ed8", borderRadius: [4, 4, 0, 0] },
          barMaxWidth: 22,
        }],
      });
    })();
    return () => { disposed = true; ro?.disconnect(); chart?.dispose(); };
  }, [payload]);

  return (
    <div className="mt-3 rounded-xl border p-3 space-y-3" style={{ borderColor: "var(--line)", background: "var(--surface-soft)" }}>
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-xs font-medium" style={{ color: "var(--ink)" }}>时段微震概况</span>
        <span className="text-[11px] font-mono rounded-full px-2 py-0.5"
          style={{ background: "var(--brand-soft)", color: "var(--brand)" }}>{payload.window_id}</span>
      </div>
      <div className="grid grid-cols-2 md:grid-cols-4 gap-2">
        {[
          ["事件总数", kpi.window_event_count], ["中风险", kpi.mid_count],
          ["低风险", kpi.low_count], ["高危", kpi.high_count],
        ].map(([label, val]) => (
          <div key={String(label)} className="rounded-lg bg-white border p-2.5" style={{ borderColor: "var(--line)" }}>
            <div className="text-[11px]" style={{ color: "var(--muted)" }}>{label}</div>
            <div className="text-lg font-semibold font-mono" style={{ color: "var(--brand)" }}>{val ?? 0}</div>
          </div>
        ))}
      </div>
      <div className="flex flex-wrap gap-2">
        {Object.entries(cells).map(([fid, c]) => (
          <span key={fid} className="rounded-lg border bg-white px-2.5 py-1 text-[11px] font-mono"
            style={{ borderColor: "var(--line)", color: "var(--ink)" }}>
            {fid}={c.value === null || c.value === undefined ? "UNAVAILABLE" : Number(c.value).toFixed(4)}
            <span className="ml-1" style={{ color: "var(--muted)" }}>({c.quality_flag})</span>
          </span>
        ))}
      </div>
      {(payload.trend || []).length > 0 && <div ref={chartRef} className="h-44 w-full" data-testid="window-trend" />}
      {(payload.todos || []).length > 0 && (
        <div>
          <div className="text-[11px] font-medium mb-1.5" style={{ color: "var(--muted)" }}>优先待核查事件</div>
          <div className="flex flex-wrap gap-1.5">
            {payload.todos.slice(0, 5).map((t) => (
              <span key={t.event_id} className="rounded-md border bg-white px-2 py-1 text-[10px] font-mono"
                style={{ borderColor: "var(--line)", color: "var(--muted)" }}>
                {t.event_id.slice(-8)} · {t.level}
              </span>
            ))}
          </div>
        </div>
      )}
      <JsonView data={payload} label="展开完整时段统计" />
    </div>
  );
}

function DayCard({ payload }: { payload: DayData }) {
  const chartRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!chartRef.current || !(payload.hourly || []).length) return;
    let chart: { setOption: (o: unknown) => void; dispose: () => void; resize: () => void } | null = null;
    let disposed = false;
    const ro = typeof ResizeObserver !== "undefined"
      ? new ResizeObserver(() => chart?.resize()) : null;
    if (ro) ro.observe(chartRef.current);
    (async () => {
      const echarts = await import("echarts");
      if (disposed || !chartRef.current) return;
      chart = echarts.init(chartRef.current);
      chart.setOption({
        backgroundColor: "transparent",
        grid: { left: 34, right: 14, top: 20, bottom: 24 },
        tooltip: { trigger: "axis" },
        legend: { data: ["事件数"], right: 0, top: 0, textStyle: { color: "#475569", fontSize: 10 } },
        xAxis: { type: "category", data: payload.hourly.map((h) => h.hour),
          axisLabel: { color: "#5b6f8c", fontSize: 10 }, axisLine: { lineStyle: { color: "#dbe6f7" } } },
        yAxis: { type: "value", name: "事件数", splitLine: { lineStyle: { color: "#e8f0ff" } },
          axisLabel: { color: "#5b6f8c", fontSize: 10 } },
        series: [{ type: "bar", name: "事件数",
          data: payload.hourly.map((h) => h.count),
          itemStyle: { color: "#1d4ed8", borderRadius: [4, 4, 0, 0] }, barMaxWidth: 18 }],
      });
    })();
    return () => { disposed = true; ro?.disconnect(); chart?.dispose(); };
  }, [payload]);

  return (
    <div className="mt-3 rounded-xl border p-3 space-y-3" style={{ borderColor: "var(--line)", background: "var(--surface-soft)" }} data-testid="day-summary-card">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-xs font-medium" style={{ color: "var(--ink)" }}>自然日微震真值</span>
        <span className="text-[11px] font-mono rounded-full px-2 py-0.5"
          style={{ background: "var(--brand-soft)", color: "var(--brand)" }}>{payload.date}</span>
      </div>
      <div className="grid grid-cols-2 md:grid-cols-4 gap-2">
        {[
          ["事件总数", payload.event_count], ["爆破", payload.blast_count],
          ["天然微震", payload.natural_count], ["最大 ML", payload.ml_max],
        ].map(([label, val]) => (
          <div key={String(label)} className="rounded-lg bg-white border p-2.5" style={{ borderColor: "var(--line)" }}>
            <div className="text-[11px]" style={{ color: "var(--muted)" }}>{label}</div>
            <div className="text-lg font-semibold font-mono" style={{ color: "var(--brand)" }}>
              {val === null || val === undefined ? "—" : typeof val === "number" ? Number(val).toFixed(3) : val}
            </div>
          </div>
        ))}
      </div>
      <div className="flex flex-wrap gap-1.5">
        {Object.entries(payload.levels || {}).map(([lv, n]) => (
          <span key={lv} className="rounded-md border bg-white px-2 py-0.5 text-[11px] font-mono"
            style={{ borderColor: "var(--line)", color: "var(--ink)" }}>{lv}: {n}</span>
        ))}
        {Object.entries(payload.coordinates || {}).filter(([, v]) => v).map(([axis, r]) => (
          <span key={axis} className="rounded-md border bg-white px-2 py-0.5 text-[11px] font-mono"
            style={{ borderColor: "var(--line)", color: "var(--muted)" }}>
            {axis}=[{(r as number[]).join(", ")}]
          </span>
        ))}
      </div>
      <div ref={chartRef} className="h-40 w-full" data-testid="day-hourly-chart" />
      {(payload.top_events || []).length > 0 && (
        <div>
          <div className="text-[11px] font-medium mb-1.5" style={{ color: "var(--muted)" }}>当日重点事件（按 ML 排序）</div>
          <div className="flex flex-wrap gap-1.5">
            {payload.top_events.slice(0, 6).map((e) => (
              <span key={e.event_id} className="rounded-md border bg-white px-2 py-1 text-[10px] font-mono"
                style={{ borderColor: "var(--line)", color: "var(--ink)" }}>
                {e.event_id.slice(-8)} · ML {e.ml === null ? "—" : Number(e.ml).toFixed(2)} · {e.level}
                {e.is_blast ? " · 爆破" : ""}
              </span>
            ))}
          </div>
        </div>
      )}
      <div className="text-[10px]" style={{ color: "var(--muted)" }}>{payload.note}</div>
      <JsonView data={payload} label="展开当日完整事件清单" />
    </div>
  );
}

function KnowledgeCard({ payload }: { payload: KnowledgeData }) {
  const facts = payload.facts || {};
  return (
    <div className="mt-3 rounded-xl border p-3 space-y-3" style={{ borderColor: "var(--line)", background: "var(--surface-soft)" }} data-testid="mine-knowledge-card">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-xs font-medium" style={{ color: "var(--ink)" }}>矿山与能力知识卡</span>
        <span className="text-[11px] font-mono rounded-full px-2 py-0.5"
          style={{ background: "var(--brand-soft)", color: "var(--brand)" }}>{payload.topic}</span>
        <span className="ml-auto text-[10px]" style={{ color: "var(--muted)" }}>
          manifest {payload.manifest_ok ? "OK" : "FAIL"} · {payload.doc_ids?.length || 0} 篇溯源
        </span>
      </div>
      <div className="grid grid-cols-2 md:grid-cols-4 gap-2">
        {[
          ["事件总量", facts.event_total], ["爆破 / 天然", `${facts.blast_count ?? "—"} / ${facts.natural_count ?? "—"}`],
          ["覆盖天数", facts.available_days], ["钻孔 / 岩性段", `${facts.drillholes ?? "—"} / ${facts.lithology_intervals ?? "—"}`],
        ].map(([label, val]) => (
          <div key={String(label)} className="rounded-lg bg-white border p-2.5" style={{ borderColor: "var(--line)" }}>
            <div className="text-[11px]" style={{ color: "var(--muted)" }}>{String(label)}</div>
            <div className="text-base font-semibold font-mono" style={{ color: "var(--brand)" }}>{String(val ?? "—")}</div>
          </div>
        ))}
      </div>
      <div className="flex flex-wrap gap-1.5">
        {(payload.sources || []).map((s) => (
          <span key={s.doc_id} className="rounded-md border bg-white px-2 py-1 text-[10px]"
            style={{ borderColor: "var(--line)", color: "var(--muted)" }}>
            {s.title} <span className="font-mono">({s.source_ref})</span>
          </span>
        ))}
      </div>
      <div className="text-[10px]" style={{ color: "var(--muted)" }}>{payload.note}</div>
      <JsonView data={payload} label="展开只读事实与能力清单" />
    </div>
  );
}

function EvolutionCard({ payload }: { payload: EvoData }) {
  return (
    <div className="mt-3 rounded-xl border p-3 space-y-2" style={{ borderColor: "var(--line)", background: "var(--surface-soft)" }}>
      <EvolutionView payload={payload} compact />
    </div>
  );
}

function DronePopup({ suggest, onClose }: { suggest: DroneSuggest; onClose: () => void }) {
  const [prop, setProp] = useState<Prop | null>(null);
  const [status, setStatus] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const dialogRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    dialogRef.current?.focus();
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape" && !busy) onClose(); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [busy, onClose]);

  async function prepare() {
    setBusy(true); setErr("");
    try {
      const resp = await callTool("propose_drone", { event_id: suggest.event_id });
      const sc = (resp.result as { structuredContent?: Prop } | undefined)?.structuredContent;
      if (sc) setProp(sc); else setErr(resp.error?.message || "生成处置建议失败");
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
    } finally { setBusy(false); }
  }

  async function approve(yes: boolean) {
    if (!prop?.approval_id) return;
    setBusy(true); setErr("");
    try {
      const r = await callTool("approve_drone", { approval_id: prop.approval_id, approved: yes });
      if (r.error) setErr(r.error.message);
      else if (!yes) setStatus("已驳回无人机派发，动作未落盘。");
      else {
        const d = await callTool("dispatch_drone", {
          approval_id: prop.approval_id,
          contract_hash: prop.contract?.contract_hash,
        });
        if (d.error) setErr(d.error.message);
        else setStatus("合约指纹与围栏门控通过，派发回执已写入动作日志（演示不连接真实硬件）。");
      }
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
    } finally { setBusy(false); }
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 backdrop-blur-[2px] p-4"
      onMouseDown={(e) => { if (e.target === e.currentTarget && !busy) onClose(); }}>
      <div ref={dialogRef} tabIndex={-1} role="dialog" aria-modal="true" aria-labelledby="drone-dialog-title"
        className="w-full max-w-lg rounded-2xl bg-white border shadow-xl p-5 space-y-4 outline-none"
        style={{ borderColor: "var(--line-strong)" }} data-testid="drone-popup">
        <div className="flex items-start justify-between gap-3">
          <div>
            <div className="flex items-center gap-2">
              <ShieldAlert size={18} style={{ color: "#b45309" }} />
              <span id="drone-dialog-title" className="text-base font-semibold" style={{ color: "var(--ink)" }}>风险处置建议 · 无人机复核</span>
              <LevelBadge level={suggest.level} />
            </div>
            <p className="text-xs mt-1.5" style={{ color: "var(--muted)" }}>{suggest.prompt}</p>
          </div>
          <button onClick={onClose} disabled={busy} aria-label="关闭弹窗"
            className="text-slate-400 hover:text-slate-700 disabled:opacity-40"><X size={16} /></button>
        </div>
        <div className="rounded-xl p-3 text-xs" style={{ background: "#fffbeb", color: "#92400e" }}>
          {suggest.reason}
        </div>
        {!prop ? (
          <div className="flex justify-end gap-2">
            <button onClick={onClose} disabled={busy} className="rounded-lg border px-4 py-2 text-xs"
              style={{ borderColor: "var(--line)", color: "var(--muted)" }}>暂不需要</button>
            <button onClick={prepare} disabled={busy}
              className="rounded-lg px-4 py-2 text-xs text-white font-medium"
              style={{ background: "var(--brand)" }} data-testid="drone-prepare">
              {busy ? "生成合约中…" : "查看处置方案"}
            </button>
          </div>
        ) : (
          <div className="space-y-3" data-testid="drone-proposal">
            <div className="rounded-xl border p-3 text-[11px] font-mono space-y-1"
              style={{ borderColor: "var(--line)", background: "var(--surface-soft)" }}>
              <div>action = {prop.action} · approval = {prop.approval_id}</div>
              <div>contract_hash = {prop.contract?.contract_hash}</div>
              <div>bounds_digest = {prop.contract?.bounds_digest}</div>
            </div>
            {status && <div className="rounded-lg p-2.5 text-xs flex items-center gap-2" style={{ background: "#ecfdf5", color: "#047857" }}>
              <CheckCircle2 size={14} />{status}
            </div>}
            {err && <div className="rounded-lg p-2.5 text-xs" role="alert" style={{ background: "#fef2f2", color: "#b91c1c" }}>{err}</div>}
            <div className="flex justify-end gap-2">
              {status ? (
                <button onClick={onClose} className="rounded-lg px-4 py-2 text-xs text-white font-medium"
                  style={{ background: "var(--brand)" }}>关闭</button>
              ) : (
                <>
                  <button onClick={() => approve(false)} disabled={busy}
                    className="rounded-lg border px-4 py-2 text-xs" style={{ borderColor: "var(--line)", color: "var(--muted)" }}>驳回</button>
                  <button onClick={() => approve(true)} disabled={busy}
                    className="rounded-lg px-4 py-2 text-xs text-white font-medium"
                    style={{ background: "#d97706" }} data-testid="drone-approve">审批通过并派发</button>
                </>
              )}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

export default function Chat() {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [msgs, setMsgs] = useState<Msg[]>([WELCOME]);
  const [popup, setPopup] = useState<DroneSuggest | null>(null);
  const [activeContext, setActiveContext] = useState<Msg>(WELCOME);
  const [liveStages, setLiveStages] = useState<Stage[]>([]);
  const [elapsed, setElapsed] = useState(0);
  const [showJump, setShowJump] = useState(false);
  const [ctxDrawer, setCtxDrawer] = useState(false);
  const [sendErr, setSendErr] = useState("");
  const [lastPrompt, setLastPrompt] = useState("");
  const [showTech, setShowTech] = useState(false);
  const liveStartRef = useRef(0);
  const abortRef = useRef<AbortController | null>(null);
  const endRef = useRef<HTMLDivElement>(null);
  const streamRef = useRef<HTMLDivElement>(null);
  const atBottomRef = useRef(true);
  const ctxRef = useRef<Record<string, unknown>>({});

  // 仅当用户已处于底部时才自动滚底; 不在每次更新时强制拉回
  useEffect(() => {
    if (atBottomRef.current) endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [msgs, liveStages]);
  useEffect(() => {
    const t = setInterval(() => { if (busy) setElapsed(Date.now() - liveStartRef.current); }, 100);
    return () => clearInterval(t);
  }, [busy]);
  const onStreamScroll = useCallback(() => {
    const el = streamRef.current;
    if (!el) return;
    const near = el.scrollHeight - el.scrollTop - el.clientHeight < 80;
    atBottomRef.current = near;
    setShowJump(!near && msgs.length > 2);
  }, [msgs.length]);
  const jumpToLatest = () => {
    atBottomRef.current = true;
    endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  };

  function stop() {
    abortRef.current?.abort();
    abortRef.current = null;
    setBusy(false);
    setLiveStages([]);
    setSendErr("已中止本次请求，可重新发送。");
  }

  async function send(input: string) {
    if (!input.trim() || busy) return;
    setBusy(true);
    setSendErr("");
    setShowTech(false);
    setLastPrompt(input);
    setText("");
    atBottomRef.current = true;
    const userMsg: Msg = { id: nextId(), role: "user", text: input };
    setMsgs((m) => [...m, userMsg]);
    liveStartRef.current = Date.now();
    setElapsed(0);
    setLiveStages([{ key: "intent", title: "已提交请求，等待后端真实阶段", detail: "解析问题与会话上下文…", status: "active" }]);
    const controller = new AbortController();
    abortRef.current = controller;
    try {
      const resp = await rpc("tools/call", {
        name: "harness_route",
        arguments: { text: input, mine_id: MINE_ID, context: ctxRef.current },
      }, controller.signal);
      const out = (resp.result as { structuredContent?: Record<string, unknown> } | undefined)?.structuredContent;
      if (out) {
        const decision = out.decision as Route;
        const stages = (out.stages || []) as Stage[];
        const msg: Msg = {
          id: nextId(), role: "xiaowei", text: String(out.reply || ""),
          decision, resultKind: String(out.result_kind || "chat"),
          payload: (out.payload || undefined) as Record<string, unknown> | undefined,
          auditId: out.audit_id ? String(out.audit_id) : undefined,
          suggestDrone: (out.suggest_drone || null) as DroneSuggest | null,
          stages,
          followups: (out.followups || []) as string[],
          elapsedMs: Math.max(1, Date.now() - liveStartRef.current),
        };
        ctxRef.current = {
          event_id: decision.event_id,
          window_id: decision.window_id,
          date: (decision as Route & { date?: string }).date,
          last_intent: decision.intent,
          last_result_kind: msg.resultKind,
          turn_count: Number(ctxRef.current.turn_count || 0) + 1,
        };
        setMsgs((m) => [...m, msg]);
        setActiveContext(msg);
        if (msg.suggestDrone) setPopup(msg.suggestDrone);
      } else {
        const detail = JSON.stringify(resp.error || resp);
        setSendErr("内核未返回结果，请重试。");
        setLastPrompt(input);
        setMsgs((m) => [...m, { id: nextId(), role: "xiaowei", text: `调用失败：${detail}`, error: true }]);
      }
    } catch (e) {
      const aborted = controller.signal.aborted;
      const detail = e instanceof Error ? e.message : String(e);
      setSendErr(aborted ? "已中止本次请求，可重新发送。" : "无法连接内核服务，请检查后端后重试。");
      setLastPrompt(input);
      setMsgs((m) => [...m, { id: nextId(), role: "xiaowei",
        text: aborted ? "已中止本次请求。" : `无法连接内核服务：${detail}`, error: true }]);
    } finally {
      setLiveStages([]);
      setBusy(false);
      abortRef.current = null;
    }
  }

  function ThinkingTrace({ stages, elapsed }: { stages: Stage[]; elapsed: number }) {
    const [open, setOpen] = useState(false);
    const last = stages[stages.length - 1];
    return (
      <div className="mt-2 rounded-xl border" style={{ borderColor: "var(--line)", background: "#fff" }} data-testid="reasoning-trace">
        <button onClick={() => setOpen(!open)} className="w-full flex items-center gap-2 px-3 py-2 text-left text-[11px]">
          <span className="h-1.5 w-1.5 rounded-full" style={{ background: "var(--brand)" }} />
          <span className="font-medium" style={{ color: "var(--brand)" }}>小微推理过程</span>
          <span className="truncate" style={{ color: "var(--muted)" }}>{last?.title}</span>
          <span className="ml-auto font-mono shrink-0" style={{ color: "var(--muted)" }}>
            {stages.length} 步 · {elapsed} ms · {open ? "收起" : "展开"}
          </span>
        </button>
        {open && (
          <div className="border-t px-3 py-2 space-y-1.5" style={{ borderColor: "var(--line)" }}>
            {stages.map((s, i) => (
              <div key={`${s.key}-${i}`} className="flex items-start gap-2 text-[11px]">
                <span className="font-mono shrink-0" style={{ color: "var(--brand)" }}>{String(i + 1).padStart(2, "0")}</span>
                <span className="font-medium shrink-0" style={{ color: "var(--ink)" }}>{s.title}</span>
                <span className="leading-5" style={{ color: "var(--muted)" }}>{s.detail}</span>
              </div>
            ))}
          </div>
        )}
      </div>
    );
  }

  function renderCard(m: Msg) {
    if (!m.payload) return null;
    switch (m.resultKind) {
      case "report": return <ReportCard payload={m.payload} />;
      case "window_summary": return <WindowCard payload={m.payload as unknown as WindowData} />;
      case "day_summary": return <DayCard payload={m.payload as unknown as DayData} />;
      case "mine_knowledge": return <KnowledgeCard payload={m.payload as unknown as KnowledgeData} />;
      case "evolution": return <EvolutionCard payload={m.payload as unknown as EvoData} />;
      case "mcp": return (
        <div className="mt-3" data-testid="inline-mcp-panel">
          <K4Console />
        </div>
      );
      case "audit": return (
        <div className="mt-3" data-testid="inline-audit-panel">
          <Audit auditId={m.auditId} eventId={m.decision?.event_id || undefined} />
        </div>
      );
      default: return null;
    }
  }

  return (
    <div className="grid grid-cols-1 lg:grid-cols-[248px_minmax(0,1fr)_300px] gap-4 items-start">
      <Card title="能力导航" className="lg:sticky lg:top-4">
        <div className="flex gap-1.5 overflow-x-auto pb-1 lg:hidden" data-testid="capability-pills">
          {CAPABILITIES.map((c) => (
            <button key={c.label} onClick={() => send(c.prompt)} disabled={busy}
              className="shrink-0 rounded-full border px-3 py-1.5 text-xs"
              style={{ borderColor: "var(--line)", background: "var(--surface-soft)", color: "var(--ink)" }}>
              {c.label}
            </button>
          ))}
        </div>
        <div className="hidden lg:block space-y-1.5" data-testid="capability-list">
          {CAPABILITIES.map((c) => (
            <button key={c.label} onClick={() => send(c.prompt)} disabled={busy}
              className="w-full text-left rounded-xl border p-2.5 transition hover:border-[#93b4f5]"
              style={{ borderColor: "var(--line)", background: "var(--surface-soft)" }}>
              <div className="flex items-center gap-2 text-xs font-medium" style={{ color: "var(--ink)" }}>
                <span style={{ color: "var(--brand)" }}>{c.icon}</span>{c.label}
              </div>
              <div className="text-[10px] mt-1 pl-5" style={{ color: "var(--muted)" }}>{c.hint}</div>
            </button>
          ))}
        </div>
        <div className="mt-4 pt-3 border-t text-[11px] leading-5" style={{ borderColor: "var(--line)", color: "var(--muted)" }}>
          演示矿山：Pyhäsalmi · 全量 8113 事件已预解算。数值与等级来自确定性内核，模型仅生成解释段。
        </div>
      </Card>

      <Card className="min-h-[calc(100vh-160px)] flex flex-col" title="小微对话">
        <div ref={streamRef} onScroll={onStreamScroll}
          className="flex-1 space-y-4 pr-1" data-testid="chat-stream">
          {showJump && (
            <button onClick={jumpToLatest}
              className="sticky top-0 z-10 ml-auto flex items-center gap-1 rounded-full border px-3 py-1 text-[11px] shadow-sm"
              style={{ borderColor: "var(--line-strong)", background: "#fff", color: "var(--brand)" }}>
              <ArrowDown size={12} />跳到最新
            </button>
          )}
          {msgs.map((m) => (
            <div key={m.id} className={`flex ${m.role === "user" ? "justify-end" : "justify-start"}`}>
              <div className={`max-w-[94%] rounded-2xl px-4 py-3 ${
                m.role === "user" ? "text-white" : "border"}`}
                style={m.role === "user"
                  ? { background: "var(--brand)" }
                  : { background: "var(--surface-soft)", borderColor: "var(--line)" }}>
                <div className="text-[11px] font-medium mb-1.5 flex items-center gap-2"
                  style={{ color: m.role === "user" ? "#dbeafe" : "var(--brand)" }}>
                  {m.role === "user" ? "你" : "小微"}
                  {m.auditId && <span className="font-mono font-normal" style={{ color: "var(--muted)" }}>· {m.auditId}</span>}
                </div>
                <div className="text-sm leading-6 whitespace-pre-wrap"
                  style={{ color: m.error ? "#b91c1c" : (m.role === "user" ? "#fff" : "var(--ink)") }}>
                  {m.text}
                </div>
                {m.stages && m.stages.length > 0 && <ThinkingTrace stages={m.stages} elapsed={m.elapsedMs || 0} />}
                {m.followups && m.followups.length > 0 && (
                  <div className="mt-3 flex flex-wrap gap-1.5" data-testid="followups">
                    {m.followups.map((q) => (
                      <button key={q} onClick={() => send(q)} disabled={busy}
                        className="rounded-full border px-2.5 py-1 text-[11px] hover:border-[#93b4f5] disabled:opacity-50"
                        style={{ borderColor: "var(--line-strong)", background: "#fff", color: "var(--brand)" }}>
                        {q}
                      </button>
                    ))}
                  </div>
                )}
              </div>
            </div>
          ))}
          {/* 内联卡片统一置于消息流下方全宽展示, 不在气泡内嵌套滚动 */}
          {msgs.map((m) => renderCard(m) && (
            <div key={`card-${m.id}`} className="w-full">{renderCard(m)}</div>
          ))}
          {msgs.some((m) => m.suggestDrone) && (
            <div className="w-full rounded-xl border p-3 flex flex-wrap items-center gap-3"
              style={{ borderColor: "#fcd34d", background: "#fffbeb" }} data-testid="drone-inline-cta" role="status">
              <ShieldAlert size={18} style={{ color: "#b45309" }} />
              <div className="text-xs" style={{ color: "#92400e" }}>
                {msgs.filter((m) => m.suggestDrone).slice(-1)[0].suggestDrone?.prompt}
                <span className="block mt-0.5 text-[11px]" style={{ color: "#b45309" }}>
                  仅提示，不自动派发；仍需人工审批与合约指纹校验。
                </span>
              </div>
              <button onClick={() => setPopup(msgs.filter((m) => m.suggestDrone).slice(-1)[0].suggestDrone || null)}
                className="ml-auto rounded-lg px-3 py-1.5 text-xs font-medium"
                style={{ background: "#d97706", color: "#fff" }}>查看无人机处置方案 →</button>
            </div>
          )}
          {busy && (
            <div className="flex justify-start">
              <div className="max-w-[94%] rounded-2xl border px-4 py-3 w-full"
                style={{ background: "var(--surface-soft)", borderColor: "var(--line)" }} data-testid="thinking-panel">
                <div className="flex items-center gap-2 text-xs font-medium mb-2" style={{ color: "var(--brand)" }}>
                  <span className="inline-block h-2 w-2 rounded-full animate-pulse" style={{ background: "var(--brand)" }} />
                  小微正在分析…
                  <span className="ml-auto font-mono font-normal text-[11px]" style={{ color: "var(--muted)" }}>
                    {elapsed} ms
                  </span>
                </div>
                <div className="space-y-1.5">
                  {liveStages.map((s, i) => (
                    <div key={`${s.key}-${i}`} className="flex items-start gap-2 text-[11px]">
                      <span className="font-mono shrink-0" style={{ color: "var(--brand)" }}>
                        {s.status === "done" ? "✓" : "◌"}
                      </span>
                      <span className="font-medium" style={{ color: "var(--ink)" }}>{s.title}</span>
                      <span style={{ color: "var(--muted)" }}>{s.detail}</span>
                    </div>
                  ))}
                </div>
              </div>
            </div>
          )}
          <div ref={endRef} />
        </div>
        {sendErr && (
          <div className="mt-2 rounded-xl border p-2.5 text-xs" role="alert"
            style={{ borderColor: "#fecaca", background: "#fef2f2", color: "#b91c1c" }}>
            <div className="flex items-center gap-2">
              <span>{sendErr}</span>
              <button onClick={() => { setShowTech(!showTech); }}
                aria-expanded={showTech} className="underline text-[11px] ml-auto">{showTech ? "收起技术详情" : "技术详情"}</button>
              <button onClick={() => send(lastPrompt)} disabled={busy}
                className="rounded border px-2 py-0.5 text-[11px]" style={{ borderColor: "#fca5a5" }}>重试</button>
            </div>
            {showTech && <pre className="mt-2 text-[11px] font-mono whitespace-pre-wrap">{sendErr}</pre>}
          </div>
        )}
        <div className="pt-3 mt-3 border-t flex gap-2 items-end" style={{ borderColor: "var(--line)" }}>
          <label htmlFor="chat-input" className="sr-only">向小微提问</label>
          <textarea id="chat-input" data-testid="chat-input" rows={2}
            value={text} onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
                e.preventDefault(); void send(text);
              }
            }}
            aria-label="向小微提问，Enter 发送，Shift+Enter 换行"
            placeholder="例如：帮我诊断 00001 事件 / 分析 W60_real 的微震情况（Enter 发送，Shift+Enter 换行）"
            className="flex-1 rounded-xl border px-4 py-2.5 text-sm outline-none resize-y focus-visible:ring-2 focus-visible:ring-blue-400"
            style={{ borderColor: "var(--line-strong)", background: "#fff", color: "var(--ink)" }} />
          {busy ? (
            <button data-testid="chat-stop" onClick={stop}
              className="rounded-xl px-4 py-2.5 text-sm font-medium text-white inline-flex items-center gap-1"
              style={{ background: "#b91c1c" }} aria-label="中止本次请求">
              <Square size={12} />停止
            </button>
          ) : (
            <button data-testid="chat-send" onClick={() => send(text)}
              className="rounded-xl px-6 py-2.5 text-sm font-medium text-white"
              style={{ background: "var(--brand)" }}>发送</button>
          )}
        </div>
      </Card>

      <div className="space-y-4 lg:sticky lg:top-4">
        <button onClick={() => setCtxDrawer(!ctxDrawer)} aria-expanded={ctxDrawer}
          className="w-full lg:hidden rounded-xl border px-3 py-2 text-xs font-medium"
          style={{ borderColor: "var(--line)", background: "#fff", color: "var(--brand)" }}>
          {ctxDrawer ? "收起上下文栏" : "展开上下文栏"}
        </button>
        <div className={`${ctxDrawer ? "block" : "hidden"} lg:block space-y-4`}>
        <Card title="当前上下文">
          <div className="space-y-2 text-xs">
            <div className="flex justify-between"><span style={{ color: "var(--muted)" }}>任务类型</span>
              <span className="font-medium" style={{ color: "var(--ink)" }}>{{ report: "单事件诊断", day_summary: "自然日概况", window_summary: "时段概况", mine_knowledge: "矿山与能力", evolution: "3D 演进", drone: "无人机处置", mcp: "MCP 服务", audit: "审计链路", clarify: "等待澄清", error: "门控拒绝", chat: "待命" }[activeContext.resultKind || "chat"] || activeContext.resultKind}</span></div>
            <div className="flex justify-between"><span style={{ color: "var(--muted)" }}>目标事件</span>
              <span className="font-mono" style={{ color: "var(--ink)" }}>
                {activeContext.decision?.event_id ? `...${activeContext.decision.event_id.slice(-8)}` : "—"}</span></div>
            <div className="flex justify-between"><span style={{ color: "var(--muted)" }}>分析窗口</span>
              <span className="font-mono" style={{ color: "var(--ink)" }}>{activeContext.decision?.window_id || "—"}</span></div>
            <div className="flex justify-between"><span style={{ color: "var(--muted)" }}>多轮上下文</span>
              <span style={{ color: "var(--brand)" }}>{activeContext.decision?.from_context ? "已承接上文" : "独立提问"}</span></div>
            <div className="flex justify-between"><span style={{ color: "var(--muted)" }}>审计编号</span>
              <span className="font-mono" style={{ color: "var(--brand)" }}>{activeContext.auditId || "—"}</span></div>
          </div>
        </Card>
        <Card title="安全与诚实边界">
          <ul className="text-[11px] space-y-2 leading-5" style={{ color: "var(--muted)" }}>
            <li>· K1 21 项公式与 D07 定级纯代码，模型不参与定级。</li>
            <li>· e0 未标定时封顶 MEDIUM，禁 HIGH。</li>
            <li>· 无人机动作需人工审批并校验 contract_hash。</li>
            <li>· 演示为受控回执，不连接真实无人机硬件。</li>
          </ul>
        </Card>
        <Card title="会话记录">
          <div className="space-y-1.5 max-h-56 overflow-y-auto">
            {msgs.filter((m) => m.role === "user").map((m, i) => (
              <div key={m.id} className="truncate rounded-lg px-2.5 py-1.5 text-[11px]"
                style={{ background: "var(--surface-soft)", color: "var(--muted)" }}>
                {i + 1}. {m.text}
              </div>
            ))}
            {msgs.length === 1 && <div className="text-[11px]" style={{ color: "var(--muted)" }}>尚无提问</div>}
          </div>
        </Card>
        </div>
      </div>

      {popup && <DronePopup suggest={popup} onClose={() => setPopup(null)} />}
    </div>
  );
}
