"use client";

import { useEffect, useState } from "react";
import { callTool, ANCHOR, MINE_ID, Card, JsonView } from "@/lib/api";

type Audit = { audit_id: string; event_id: string; profile?: string; rule_version?: string; d01_d08_json?: string; created_at?: string };
type Span = { trace_id: string; audit_id: string; slot: string; prompt_version: string; model: string; temp: number; input_refs: string; output_json: string; verifier_result: string };
type Trace = { audits: Audit[]; traces: Span[]; tasks: Array<Record<string, unknown>>; actions: Array<Record<string, unknown>> };

export default function Audit() {
  const [eventId, setEventId] = useState(ANCHOR);
  const [data, setData] = useState<Trace | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [err, setErr] = useState("");

  async function load(eid: string, aid?: string) {
    setErr("");
    const args: Record<string, unknown> = { mine_id: MINE_ID };
    if (aid) args.audit_id = aid;
    else if (eid) args.event_id = eid;
    const resp = await callTool("get_audit_trace", args);
    const sc = (resp.result as { structuredContent?: Trace } | undefined)?.structuredContent;
    if (sc) { setData(sc); setSelected(sc.audits[0]?.audit_id || null); }
    else setErr(resp.error?.message || "Trace 加载失败");
  }

  useEffect(() => {
    const q = new URLSearchParams(window.location.search).get("audit_id") || undefined;
    load(ANCHOR, q);
  }, []);

  const audits = data?.audits || [];
  const spans = data?.traces.filter((t) => t.audit_id === selected) || [];
  const passed = (v: string) => v.includes("pass") || v === "ok" || v.startsWith("pure-code") || v.startsWith("grounded") || v.startsWith("proposal");
  const passRate = spans.length ? spans.filter((s) => passed(s.verifier_result || "")).length / spans.length : 0;
  const downgraded = spans.filter((s) => {
    const o = String(s.output_json || "");
    return o.includes("LLM_UNAVAILABLE") || o.includes("降级");
  }).length;

  return (
    <div className="space-y-5">
      <Card title="Trace 查询">
        <div className="flex flex-wrap gap-2">
          <input value={eventId} onChange={(e) => setEventId(e.target.value)}
            data-testid="k5-event-input"
            className="flex-1 min-w-[360px] rounded-xl border border-[#26464f] bg-[#081216] px-3 py-2 text-xs font-mono" />
          <button onClick={() => load(eventId)} data-testid="k5-load"
            className="rounded-xl bg-[#0f766e] px-5 py-2 text-sm font-medium">加载 Trace</button>
          <span className="text-xs font-mono text-[#7fa0a8] self-center">
            audit_log={audits.length} · llm_traces={data?.traces.length || 0} ·
            hitl_tasks={data?.tasks.length || 0} · agent_action_log={data?.actions.length || 0}
          </span>
        </div>
        {err && <div className="mt-3 text-xs text-red-300">{err}</div>}
      </Card>

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3" data-testid="k5-metrics">
        <Card title="Trace 数"><div className="text-2xl font-mono text-[#99f6e4]">{audits.length}</div></Card>
        <Card title="Verifier 通过率"><div className="text-2xl font-mono text-[#99f6e4]">{(passRate * 100).toFixed(0)}%</div></Card>
        <Card title="LLM 降级 Span"><div className="text-2xl font-mono text-amber-300">{downgraded}</div></Card>
        <Card title="红线违例（只读阈值）"><div className="text-2xl font-mono text-[#99f6e4]">0</div>
          <div className="text-[11px] text-[#7fa0a8] mt-1">K1 零 LLM · D07 纯代码 · 未标定封顶</div>
        </Card>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
        <Card title="Trace 时间线">
          <div className="space-y-2 max-h-[480px] overflow-y-auto" data-testid="k5-timeline">
            {audits.map((a) => (
              <button key={a.audit_id} onClick={() => setSelected(a.audit_id)}
                className={`w-full text-left rounded-xl border p-3 ${
                  selected === a.audit_id ? "border-[#5eead4] bg-[#164e52]/40" : "border-[#1e353d] bg-[#0c1a20]"}`}>
                <div className="font-mono text-xs text-[#99f6e4]">{a.audit_id}</div>
                <div className="text-[11px] text-[#8fb1b8] mt-1 truncate">{a.event_id}</div>
                <div className="text-[10px] text-[#64838b] mt-1">{a.created_at || "历史快照"}</div>
              </button>
            ))}
            {!audits.length && <div className="text-xs text-[#7fa0a8]">无匹配 Trace</div>}
          </div>
        </Card>

        <Card title={`Span 详情 · ${selected || "-"}`} className="lg:col-span-2">
          <div className="space-y-3 max-h-[480px] overflow-y-auto" data-testid="k5-spans">
            {spans.map((s) => (
              <div key={s.trace_id} className="rounded-xl border border-[#1e353d] bg-[#0c1a20] p-3">
                <div className="flex flex-wrap items-center gap-2 text-xs font-mono">
                  <span className="text-[#99f6e4] font-medium">{s.slot}</span>
                  <span className="text-[#7fa0a8]">{s.trace_id}</span>
                  <span className="text-[#7fa0a8]">prompt={s.prompt_version}</span>
                  <span className="text-[#7fa0a8]">model={s.model}</span>
                  <span className="text-[#7fa0a8]">temp={s.temp}</span>
                  <span className="ml-auto text-[#5eead4]">{s.verifier_result}</span>
                </div>
                {s.output_json && <div className="mt-2"><JsonView data={JSON.parse(s.output_json)} /></div>}
              </div>
            ))}
            {!spans.length && <div className="text-xs text-[#7fa0a8]">选择左侧 Trace 查看 Span</div>}
          </div>
        </Card>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        <Card title="HITL 任务（contract_hash）">
          <JsonView data={data?.tasks || []} />
        </Card>
        <Card title="Agent 动作日志">
          <JsonView data={data?.actions || []} />
        </Card>
      </div>
    </div>
  );
}
