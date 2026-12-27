"use client";

import { useEffect, useState } from "react";
import { rpc, ANCHOR, MINE_ID, Card, JsonView } from "@/lib/api";

type Tool = { name: string; description: string; inputSchema: Record<string, unknown> };
type Resp = { jsonrpc: string; id: number; result?: unknown; error?: { code: number; message: string } };

const PRESETS: Record<string, Record<string, unknown>> = {
  diagnose_report: { event_id: ANCHOR, mine_id: MINE_ID },
  dispatch_drone: { event_id: ANCHOR, level: "MEDIUM", approval_id: "APR-UNKNOWN", contract_hash: "0".repeat(64), mine_id: MINE_ID },
  generate_3d_evolution: { window_id: "W60_real", mine_id: MINE_ID },
  get_solution: { event_id: ANCHOR, mine_id: MINE_ID },
  rag_search: { query: "支护", mine_id: MINE_ID },
  get_audit_trace: { event_id: ANCHOR, mine_id: MINE_ID },
  propose_drone: { event_id: ANCHOR, mine_id: MINE_ID },
  approve_drone: { approval_id: "", approved: true, mine_id: MINE_ID },
  harness_route: { text: `帮我详细诊断 ${ANCHOR}`, mine_id: MINE_ID },
};

const DEMO_ERRORS = [
  { label: "缺 mine_id（-32602）", tool: "rag_search", args: { query: "blast" } },
  { label: "未审批 dispatch（403）", tool: "dispatch_drone", args: PRESETS.dispatch_drone },
  { label: "篡改 contract_hash（403）", tool: "dispatch_drone", args: { ...PRESETS.dispatch_drone, contract_hash: "f".repeat(64) } },
  { label: "W20 3D 短路", tool: "generate_3d_evolution", args: { window_id: "W20_real", mine_id: MINE_ID } },
];

export default function K4Console() {
  const [tools, setTools] = useState<Tool[]>([]);
  const [resources, setResources] = useState<unknown[]>([]);
  const [selected, setSelected] = useState("diagnose_report");
  const [argsText, setArgsText] = useState(JSON.stringify(PRESETS.diagnose_report, null, 2));
  const [req, setReq] = useState<unknown>(null);
  const [resp, setResp] = useState<Resp | null>(null);
  const [ms, setMs] = useState(0);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    (async () => {
      const tl = (await rpc("tools/list")) as { result?: { tools: Tool[] } };
      const rl = (await rpc("resources/list")) as { result?: { resources: unknown[] } };
      setTools(tl.result?.tools || []);
      setResources(rl.result?.resources || []);
    })();
  }, []);

  function pick(name: string) {
    setSelected(name);
    setArgsText(JSON.stringify(PRESETS[name] || { mine_id: MINE_ID }, null, 2));
    setResp(null);
  }

  async function call(name: string, args: Record<string, unknown>) {
    setBusy(true);
    const body = { jsonrpc: "2.0", id: Date.now(), method: "tools/call",
                   params: { name, arguments: args } };
    setReq(body);
    const t0 = performance.now();
    try {
      const r = await fetch("/bff/mcp/rpc", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      setResp(await r.json());
      setMs(Math.round(performance.now() - t0));
    } catch (e) {
      setResp({ jsonrpc: "2.0", id: body.id, error: { code: -32000, message: String(e) } });
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
      <Card title={`tools/list (${tools.length})`}>
        <div className="space-y-2 max-h-[560px] overflow-y-auto pr-1" data-testid="mcp-tool-list">
          {tools.map((t) => (
            <button key={t.name} onClick={() => pick(t.name)}
              data-testid={`tool-${t.name}`}
              className={`w-full text-left rounded-xl border p-3 transition ${
                selected === t.name ? "border-[#5eead4] bg-[#164e52]/40" : "border-[#1e353d] bg-[#0c1a20] hover:border-[#3a5a64]"}`}>
              <div className="font-mono text-xs text-[#99f6e4]">{t.name}</div>
              <div className="text-[11px] text-[#8fb1b8] mt-1 leading-4">{t.description}</div>
            </button>
          ))}
        </div>
        <div className="mt-4 border-t border-[#1e353d] pt-3">
          <div className="text-xs text-[#99f6e4] mb-2">resources/list ({resources.length})</div>
          <JsonView data={resources} />
        </div>
      </Card>

      <Card title={`tools/call · ${selected}`} className="lg:col-span-2">
        <div className="text-xs text-[#8fb1b8] mb-2">arguments（JSON）</div>
        <textarea value={argsText} onChange={(e) => setArgsText(e.target.value)}
          data-testid="mcp-args"
          className="w-full h-40 rounded-xl border border-[#26464f] bg-[#081216] p-3 text-xs font-mono outline-none focus:border-[#5eead4]" />
        <div className="flex flex-wrap items-center gap-2 mt-3">
          <button onClick={() => call(selected, JSON.parse(argsText))} disabled={busy}
            data-testid="mcp-call"
            className="rounded-xl bg-[#0f766e] hover:bg-[#115e59] disabled:opacity-50 px-5 py-2 text-sm font-medium">
            {busy ? "调用中…" : "发送真实调用"}
          </button>
          <span className="text-xs font-mono text-[#7fa0a8]">POST /mcp/rpc · JSON-RPC 2.0</span>
          {resp && <span className="ml-auto text-xs font-mono text-[#5eead4]">{ms} ms · {resp.error ? `error ${resp.error.code}` : "ok"}</span>}
        </div>

        <div className="mt-4 grid grid-cols-1 md:grid-cols-2 gap-3">
          <div>
            <div className="text-xs text-[#99f6e4] mb-1">请求报文</div>
            <pre className="h-64 overflow-auto rounded-xl bg-[#081216] p-3 text-[11px] font-mono text-[#a7c4cb]"
              data-testid="mcp-request">{req ? JSON.stringify(req, null, 2) : "（尚未调用）"}</pre>
          </div>
          <div>
            <div className="text-xs text-[#99f6e4] mb-1">响应报文</div>
            <pre className={`h-64 overflow-auto rounded-xl bg-[#081216] p-3 text-[11px] font-mono ${
              resp?.error ? "text-red-300" : "text-[#a7c4cb]"}`}
              data-testid="mcp-response">{resp ? JSON.stringify(resp, null, 2) : "（尚未调用）"}</pre>
          </div>
        </div>
        <div className="mt-4 text-xs text-[#7fa0a8]">
          调用链：K4 页面 → MCP JSON-RPC → 小微 Harness / K1-K2 内核 → 审计四表（K5 可查）
        </div>
      </Card>

      <Card title="安全门控错误演示" className="lg:col-span-3">
        <div className="flex flex-wrap gap-2">
          {DEMO_ERRORS.map((d) => (
            <button key={d.label} onClick={() => call(d.tool, d.args)}
              data-testid={`demo-${d.label.slice(0, 6)}`}
              className="rounded-xl border border-[#3a5a64] bg-[#0c1a20] hover:border-amber-500 px-3 py-2 text-xs">
              {d.label}
            </button>
          ))}
        </div>
      </Card>
    </div>
  );
}
