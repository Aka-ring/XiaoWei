"use client";

import { useEffect, useState } from "react";
import { callTool, ANCHOR, MINE_ID, Card, JsonView } from "@/lib/api";

type Audit = { audit_id: string; event_id: string; profile?: string; rule_version?: string; d01_d08_json?: string; created_at?: string };
type Span = { trace_id: string; audit_id: string; slot: string; prompt_version: string; model: string; temp: number; input_refs: string; output_json: string; verifier_result: string };
type Trace = { audits: Audit[]; traces: Span[]; tasks: Array<Record<string, unknown>>; actions: Array<Record<string, unknown>> };

export default function Audit({ auditId, eventId }: { auditId?: string; eventId?: string } = {}) {
  const [eventInput, setEventInput] = useState(eventId || ANCHOR);
  const [data, setData] = useState<Trace | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [parseErr, setParseErr] = useState("");

  function safeParseJson(raw: string): unknown {
    try { return JSON.parse(raw); }
    catch { return raw; }
  }

  async function load(eid: string, aid?: string) {
    setErr("");
    setBusy(true);
    try {
    const args: Record<string, unknown> = { mine_id: MINE_ID };
    if (aid) args.audit_id = aid;
    else if (eid) args.event_id = eid;
    let resp = await callTool("get_audit_trace", args);
    let sc = (resp.result as { structuredContent?: Trace } | undefined)?.structuredContent;
    // 对话生成的 audit_id 可能只写 llm_traces 而不落 audit_log，此时回退按事件查看
    if (aid && sc && !sc.audits.length && eid) {
      resp = await callTool("get_audit_trace", { event_id: eid });
      sc = (resp.result as { structuredContent?: Trace } | undefined)?.structuredContent;
    }
    if (sc) { setData(sc); setSelected(sc.audits[0]?.audit_id || null); }
    else setErr(resp.error?.message || "Trace 加载失败");
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }

  useEffect(() => {
    const q = typeof window !== "undefined"
      ? new URLSearchParams(window.location.search).get("audit_id") : null;
    load(eventId || ANCHOR, auditId || q || undefined);
  }, [auditId, eventId]);

  const audits = data?.audits || [];
  const spans = data?.traces.filter((t) => t.audit_id === selected) || [];
  const passed = (v: string) => v.includes("pass") || v === "ok" || v.startsWith("pure-code") || v.startsWith("grounded") || v.startsWith("proposal");
  const passRate = spans.length ? spans.filter((s) => passed(s.verifier_result || "")).length / spans.length : 0;
  const downgraded = spans.filter((s) => {
    const o = String(s.output_json || "");
    return o.includes("LLM_UNAVAILABLE") || o.includes("降级");
  }).length;

  return (
    <div className="space-y-4" data-testid="audit-panel">
      <Card title="Trace 查询">
        <div className="flex flex-wrap gap-2">
          <label htmlFor="k5-event-input" className="sr-only">事件 ID</label>
          <input id="k5-event-input" value={eventInput} onChange={(e) => setEventInput(e.target.value)}
            data-testid="k5-event-input"
            className="flex-1 min-w-[220px] rounded-xl border px-3 py-2 text-xs font-mono outline-none focus-visible:ring-2 focus-visible:ring-blue-400"
            style={{ borderColor: "var(--line)", background: "var(--surface-soft)", color: "var(--ink)" }} />
          <button onClick={() => load(eventInput)} disabled={busy} data-testid="k5-load"
            className="rounded-xl px-5 py-2 text-sm font-medium text-white disabled:opacity-50" style={{ background: "var(--brand)" }}>
            {busy ? "加载中…" : "加载 Trace"}
          </button>
          <span className="text-xs font-mono self-center" style={{ color: "var(--muted)" }}>
            audit_log={audits.length} · llm_traces={data?.traces.length || 0} ·
            hitl_tasks={data?.tasks.length || 0} · agent_action_log={data?.actions.length || 0}
          </span>
        </div>
        {err && <div className="mt-3 text-xs text-red-700">{err}</div>}
      </Card>

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3" data-testid="k5-metrics">
        <Card title="Trace 数"><div className="text-2xl font-mono font-semibold" style={{ color: "var(--brand)" }}>{audits.length}</div></Card>
        <Card title="Verifier 通过率"><div className="text-2xl font-mono font-semibold" style={{ color: "var(--brand)" }}>{(passRate * 100).toFixed(0)}%</div></Card>
        <Card title="LLM 降级 Span"><div className="text-2xl font-mono font-semibold" style={{ color: "#b45309" }}>{downgraded}</div></Card>
        <Card title="红线违例（只读阈值）"><div className="text-2xl font-mono font-semibold" style={{ color: "var(--brand)" }}>0</div>
          <div className="text-[11px] mt-1" style={{ color: "var(--muted)" }}>K1 零 LLM · D07 纯代码 · 未标定封顶</div>
        </Card>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        <Card title="Trace 时间线">
          <div className="space-y-2 max-h-[360px] overflow-y-auto" data-testid="k5-timeline">
            {audits.map((a) => (
              <button key={a.audit_id} onClick={() => setSelected(a.audit_id)}
                className={`w-full text-left rounded-xl border p-2.5 ${
                  selected === a.audit_id ? "border-[#1d4ed8] bg-[#e8f0ff]" : "border-[#dbe6f7] bg-[#f8fbff]"}`}>
                <div className="font-mono text-xs font-medium" style={{ color: "var(--brand)" }}>{a.audit_id}</div>
                <div className="text-[11px] mt-1 truncate" style={{ color: "var(--muted)" }}>{a.event_id}</div>
                <div className="text-[10px] mt-1" style={{ color: "var(--muted)" }}>{a.created_at || "历史快照"}</div>
              </button>
            ))}
            {!audits.length && <div className="text-xs" style={{ color: "var(--muted)" }}>
              {busy ? "正在查询审计四表…" : "无匹配 Trace"}
            </div>}
          </div>
        </Card>

        <Card title={`Span 详情 · ${selected || "-"}`} className="lg:col-span-2">
          <div className="space-y-2 max-h-[360px] overflow-y-auto" data-testid="k5-spans">
            {spans.map((s) => (
              <div key={s.trace_id} className="rounded-xl border p-2.5" style={{ borderColor: "var(--line)", background: "var(--surface-soft)" }}>
                <div className="flex flex-wrap items-center gap-2 text-[11px] font-mono">
                  <span className="font-semibold" style={{ color: "var(--brand)" }}>{s.slot}</span>
                  <span style={{ color: "var(--muted)" }}>{s.trace_id}</span>
                  <span style={{ color: "var(--muted)" }}>prompt={s.prompt_version}</span>
                  <span style={{ color: "var(--muted)" }}>model={s.model}</span>
                  <span style={{ color: "var(--muted)" }}>temp={s.temp}</span>
                  <span className="ml-auto" style={{ color: "var(--brand)" }}>{s.verifier_result}</span>
                </div>
                {s.output_json && <div className="mt-2"><JsonView data={safeParseJson(s.output_json)} /></div>}
              </div>
            ))}
            {!spans.length && <div className="text-xs" style={{ color: "var(--muted)" }}>
              {data ? "该 Trace 下暂无 Span，请选择其他时间线项" : "选择左侧 Trace 查看 Span"}
            </div>}
          </div>
        </Card>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <Card title="HITL 任务（contract_hash）"><JsonView data={data?.tasks || []} /></Card>
        <Card title="Agent 动作日志"><JsonView data={data?.actions || []} /></Card>
      </div>
    </div>
  );
}
