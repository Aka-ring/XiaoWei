"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { callTool, ANCHOR, Card, LevelBadge, JsonView } from "@/lib/api";

type ReportData = {
  event_id: string; level: string; reason: string; report_zh: string;
  audit_id: string; cached: boolean;
  slots: Record<string, { ok: boolean; verifier: string; output: Record<string, string> }>;
  evidence: { supporting: Array<{ doc_id: string; title: string }>; contradicting: Array<{ doc_id: string; title: string }> };
  d01_d08: Record<string, unknown>;
};

const STEPS = ["D01", "D02", "D03", "D04a", "D04b", "D04c", "D05a", "D05b", "D05c", "D06", "D07", "D08"];

export default function Report() {
  const [eventId, setEventId] = useState(ANCHOR);
  const [data, setData] = useState<ReportData | null>(null);
  const [err, setErr] = useState("");
  const [loading, setLoading] = useState(false);
  const [activeSlot, setActiveSlot] = useState("D05");

  async function load(id: string) {
    setLoading(true); setErr("");
    const resp = await callTool("diagnose_report", { event_id: id });
    const sc = (resp.result as { structuredContent?: ReportData } | undefined)?.structuredContent;
    if (sc) setData(sc);
    else setErr(resp.error?.message || "报告加载失败");
    setLoading(false);
  }

  useEffect(() => { load(ANCHOR); }, []);

  return (
    <div className="space-y-5">
      <Card title="选择事件">
        <div className="flex flex-wrap items-center gap-2">
          <input value={eventId} onChange={(e) => setEventId(e.target.value)}
            data-testid="report-event-input"
            className="flex-1 min-w-[360px] rounded-xl border border-[#bfd3f2] bg-[#f8fbff] px-3 py-2 text-xs font-mono" />
          <button onClick={() => load(eventId)} disabled={loading}
            data-testid="report-load"
            className="rounded-xl bg-[#1d4ed8] px-5 py-2 text-sm font-medium hover:bg-[#1e40af]">
            {loading ? "生成中…" : "生成详细报告"}
          </button>
          <button onClick={() => { setEventId(ANCHOR); load(ANCHOR); }}
            className="rounded-xl border border-[#bfd3f2] px-4 py-2 text-xs">锚点复位</button>
          {data && <Link href={`/k5?audit_id=${data.audit_id}`}
            className="text-xs text-[#1d4ed8] underline ml-auto">在 K5 查看 Trace →</Link>}
        </div>
        {err && <div data-testid="report-error" className="mt-3 rounded-xl bg-red-50 text-red-700 border border-red-200 p-3 text-xs">{err}</div>}
      </Card>

      {data && (
        <>
          <div className="grid grid-cols-1 lg:grid-cols-4 gap-4">
            <Card className="lg:col-span-3" title={`事件 ${data.event_id}`}>
              <div className="flex items-center gap-3 mb-3">
                <LevelBadge level={data.level} />
                <span className="text-xs font-mono text-[#5b6f8c]">audit={data.audit_id}</span>
                <span className="text-xs font-mono text-[#5b6f8c]">{data.cached ? "预计算命中" : "真链现算"}</span>
              </div>
              <p className="text-xs text-amber-800 mb-4">{data.reason}</p>
              <div className="whitespace-pre-wrap text-sm leading-7 text-[#0f172a]" data-testid="report-body">
                {data.report_zh}
              </div>
            </Card>
            <Card title="D01–D08 八步灯">
              <div className="space-y-1.5">
                {STEPS.map((s) => (
                  <div key={s} className="flex items-center justify-between rounded-lg bg-[#f8fbff] px-2.5 py-1.5 text-xs font-mono">
                    <span>{s}</span>
                    <span className="text-[#1d4ed8]">●</span>
                  </div>
                ))}
              </div>
              <div className="mt-3 text-[11px] text-[#5b6f8c]">
                D07 纯代码 · LLM 禁定级 · UNCALIBRATED 封顶 MEDIUM
              </div>
            </Card>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            <Card title="三槽四段式 COT / Verifier">
              <div className="flex gap-2 mb-3">
                {["D04", "D05", "D06"].map((s) => (
                  <button key={s} onClick={() => setActiveSlot(s)}
                    className={`rounded-lg px-3 py-1.5 text-xs font-mono ${
                      activeSlot === s ? "bg-[#1d4ed8] text-white" : "bg-[#f8fbff] text-[#5b6f8c]"}`}>
                    {s}
                  </button>
                ))}
              </div>
              {data.slots[activeSlot] && (
                <div className="space-y-2 text-xs" data-testid="slot-detail">
                  <div className="text-[#1d4ed8] font-mono">
                    verifier: {data.slots[activeSlot].verifier} · ok={String(data.slots[activeSlot].ok)}
                  </div>
                  {(["observation", "basis", "explanation", "uncertainty"] as const).map((k) => (
                    <div key={k} className="rounded-lg bg-[#f8fbff] p-2.5">
                      <div className="text-[#1d4ed8] font-medium mb-1">{k}</div>
                      <div className="whitespace-pre-wrap text-[#334155] leading-5">
                        {data.slots[activeSlot].output[k]}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </Card>
            <Card title="RAG 引用溯源（D06 证据集）">
              <div className="text-xs text-[#1d4ed8] mb-2">supporting</div>
              <div className="space-y-1.5 mb-4">
                {data.evidence.supporting.map((s) => (
                  <div key={s.doc_id} className="rounded-lg bg-[#f8fbff] px-3 py-2 text-xs">
                    <span className="font-mono text-[#1d4ed8]">{s.doc_id}</span>
                    <span className="text-[#5b6f8c] ml-2">{s.title}</span>
                  </div>
                ))}
              </div>
              <div className="text-xs text-[#1d4ed8] mb-2">contradicting</div>
              <div className="space-y-1.5">
                {data.evidence.contradicting.map((s) => (
                  <div key={s.doc_id} className="rounded-lg bg-[#f8fbff] px-3 py-2 text-xs">
                    <span className="font-mono text-amber-700">{s.doc_id}</span>
                    <span className="text-[#5b6f8c] ml-2">{s.title}</span>
                  </div>
                ))}
              </div>
              <div className="mt-4"><JsonView data={data.d01_d08} /></div>
            </Card>
          </div>
        </>
      )}
    </div>
  );
}
