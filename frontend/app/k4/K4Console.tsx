"use client";

import { useEffect, useState } from "react";
import { rpc, BACKEND, ANCHOR, MINE_ID, Card, JsonView } from "@/lib/api";

type Tool = { name: string; description: string; inputSchema: Record<string, unknown> };
type Resp = { jsonrpc: string; id: number; result?: unknown; error?: { code: number; message: string } };

const PRESETS: Record<string, Record<string, unknown>> = {
  diagnose_report: { event_id: ANCHOR, mine_id: MINE_ID },
  dispatch_drone: { event_id: ANCHOR, level: "MEDIUM", approval_id: "APR-UNKNOWN", contract_hash: "0".repeat(64), mine_id: MINE_ID },
  generate_3d_evolution: { window_id: "W60_real", mine_id: MINE_ID },
  get_solution: { event_id: ANCHOR, mine_id: MINE_ID },
  window_summary: { window_id: "W60_real", mine_id: MINE_ID },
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
  const [loading, setLoading] = useState(true);
  const [initErr, setInitErr] = useState("");
  const [argErr, setArgErr] = useState("");

  useEffect(() => {
    let alive = true;
    (async () => {
      try {
        const tl = (await rpc("tools/list")) as { result?: { tools: Tool[] } };
        const rl = (await rpc("resources/list")) as { result?: { resources: unknown[] } };
        if (alive) {
          setTools(tl.result?.tools || []);
          setResources(rl.result?.resources || []);
        }
      } catch (e) {
        if (alive) setInitErr(e instanceof Error ? e.message : String(e));
      } finally {
        if (alive) setLoading(false);
      }
    })();
    return () => { alive = false; };
  }, []);

  function pick(name: string) {
    setSelected(name);
    setArgsText(JSON.stringify(PRESETS[name] || { mine_id: MINE_ID }, null, 2));
    setResp(null);
    setArgErr("");
  }

  function invokeSelected() {
    try {
      const parsed = JSON.parse(argsText);
      if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
        setArgErr("参数必须是 JSON 对象，例如 {\"mine_id\": \"pyhasalmi\"}");
        return;
      }
      setArgErr("");
      void call(selected, parsed as Record<string, unknown>);
    } catch (e) {
      setArgErr(`JSON 解析失败：${e instanceof Error ? e.message : String(e)}`);
    }
  }

  async function call(name: string, args: Record<string, unknown>) {
    setBusy(true);
    const body = { jsonrpc: "2.0", id: Date.now(), method: "tools/call",
                   params: { name, arguments: args } };
    setReq(body);
    const t0 = performance.now();
    try {
      const controller = new AbortController();
      const timer = setTimeout(() => controller.abort(), 45000);
      try {
        const r = await fetch(`${BACKEND}/mcp/rpc`, {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body), signal: controller.signal,
        });
        if (!r.ok) throw new Error(`HTTP ${r.status}`);
        setResp(await r.json());
        setMs(Math.round(performance.now() - t0));
      } finally {
        clearTimeout(timer);
      }
    } catch (e) {
      setResp({ jsonrpc: "2.0", id: body.id, error: { code: -32000, message: String(e) } });
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="grid grid-cols-1 lg:grid-cols-3 gap-4" data-testid="mcp-console">
      <Card title={`tools/list (${tools.length})`}>
        <div className="space-y-1.5 max-h-[420px] overflow-y-auto pr-1" data-testid="mcp-tool-list">
          {loading && <div className="text-xs" style={{ color: "var(--muted)" }}>正在加载工具清单…</div>}
          {initErr && <div className="text-xs text-red-700" role="alert">工具清单加载失败：{initErr}</div>}
          {!loading && !tools.length && !initErr && <div className="text-xs" style={{ color: "var(--muted)" }}>暂无可用工具</div>}
          {tools.map((t) => (
            <button key={t.name} onClick={() => pick(t.name)}
              data-testid={`tool-${t.name}`}
              className={`w-full text-left rounded-xl border p-2.5 transition ${
                selected === t.name ? "border-[#1d4ed8] bg-[#e8f0ff]" : "border-[#dbe6f7] bg-[#f8fbff] hover:border-[#93b4f5]"}`}>
              <div className="font-mono text-xs font-medium" style={{ color: "var(--brand)" }}>{t.name}</div>
              <div className="text-[11px] mt-1 leading-4" style={{ color: "var(--muted)" }}>{t.description}</div>
            </button>
          ))}
        </div>
        <div className="mt-3 border-t pt-3" style={{ borderColor: "var(--line)" }}>
          <div className="text-xs font-medium mb-2" style={{ color: "var(--ink)" }}>resources/list ({resources.length})</div>
          <JsonView data={resources} />
        </div>
      </Card>

      <Card title={`tools/call · ${selected}`} className="lg:col-span-2">
        <label htmlFor="mcp-args-input" className="block text-xs mb-2" style={{ color: "var(--muted)" }}>
          arguments（JSON，mine_id 固定为 pyhasalmi）
        </label>
        <textarea id="mcp-args-input" value={argsText} onChange={(e) => { setArgsText(e.target.value); setArgErr(""); }}
          data-testid="mcp-args"
          className="w-full h-32 rounded-xl border p-3 text-xs font-mono outline-none focus-visible:ring-2 focus-visible:ring-blue-400"
          style={{ borderColor: argErr ? "#dc2626" : "var(--line)", background: "var(--surface-soft)", color: "var(--ink)" }} />
        {argErr && <div className="mt-1.5 text-xs text-red-700" role="alert" data-testid="mcp-args-error">{argErr}</div>}
        <div className="mt-2 text-[11px]" style={{ color: "var(--muted)" }}>
          参数 schema：{JSON.stringify((tools.find((t) => t.name === selected)?.inputSchema || {}).required || [], null, 0)}
        </div>
        <div className="flex flex-wrap items-center gap-2 mt-3">
          <button onClick={invokeSelected} disabled={busy}
            data-testid="mcp-call"
            className="rounded-xl px-5 py-2 text-sm font-medium text-white disabled:opacity-50"
            style={{ background: "var(--brand)" }}>
            {busy ? "调用中…" : "发送真实调用"}
          </button>
          <span className="text-xs font-mono" style={{ color: "var(--muted)" }}>POST /mcp/rpc · JSON-RPC 2.0</span>
          {resp && <span className="ml-auto text-xs font-mono" style={{ color: "var(--brand)" }}>
            {ms} ms · {resp.error ? `error ${resp.error.code}` : "ok"}</span>}
        </div>
        <div className="mt-3 grid grid-cols-1 md:grid-cols-2 gap-3">
          <div>
            <div className="text-xs font-medium mb-1" style={{ color: "var(--ink)" }}>请求报文</div>
            <pre className="h-52 overflow-auto rounded-xl p-3 text-[11px] font-mono border"
              style={{ background: "var(--surface-soft)", borderColor: "var(--line)", color: "var(--ink)" }}
              data-testid="mcp-request">{req ? JSON.stringify(req, null, 2) : "（尚未调用）"}</pre>
          </div>
          <div>
            <div className="text-xs font-medium mb-1" style={{ color: "var(--ink)" }}>响应报文</div>
            <pre className={`h-52 overflow-auto rounded-xl p-3 text-[11px] font-mono border ${
              resp?.error ? "text-red-700" : ""}`}
              style={{ background: "var(--surface-soft)", borderColor: "var(--line)", color: resp?.error ? "#b91c1c" : "var(--ink)" }}
              data-testid="mcp-response">{resp ? JSON.stringify(resp, null, 2) : "（尚未调用）"}</pre>
          </div>
        </div>
        <div className="mt-3 text-xs" style={{ color: "var(--muted)" }}>
          调用链：小微对话 → MCP JSON-RPC → 确定性内核（K1/K2）→ 审计四表
        </div>
      </Card>

      <Card title="安全门控错误演示" className="lg:col-span-3">
        <div className="flex flex-wrap gap-2">
          {DEMO_ERRORS.map((d) => (
            <button key={d.label} onClick={() => call(d.tool, d.args)}
              data-testid={`demo-${d.label.slice(0, 6)}`}
              className="rounded-xl border px-3 py-2 text-xs hover:border-[#f59e0b]"
              style={{ borderColor: "var(--line)", background: "var(--surface-soft)", color: "var(--ink)" }}>
              {d.label}
            </button>
          ))}
        </div>
      </Card>
    </div>
  );
}
