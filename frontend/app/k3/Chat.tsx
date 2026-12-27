"use client";

import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { callTool, rpc, ANCHOR, Card, LevelBadge, JsonView } from "@/lib/api";

type Msg = { role: "user" | "xiaowei"; text: string; decision?: Record<string, unknown>; auditId?: string; view?: string };

const EXAMPLES = [
  { label: "详细诊断报告", text: `帮我详细诊断 ${ANCHOR}` },
  { label: "是否派发无人机", text: `${ANCHOR} 要不要派发无人机？` },
  { label: "地质三维演进图", text: "把 W60_real 的地质三维演进图画出来" },
];

export default function Chat() {
  const router = useRouter();
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [msgs, setMsgs] = useState<Msg[]>([
    { role: "xiaowei", text: "你好，我是小微。输入自然语言即可调用确定性内核与 MCP 工具，所有动作都有 Trace 审计。" },
  ]);

  async function send(input: string) {
    if (!input.trim() || busy) return;
    setBusy(true);
    setText("");
    setMsgs((m) => [...m, { role: "user", text: input }]);
    try {
      const resp = await rpc("initialize");
      if (resp.error) throw new Error(resp.error.message);
      const d = (await rpc("tools/call", {
        name: "harness_route",
        arguments: { text: input, mine_id: "pyhasalmi" },
      })) as Record<string, unknown>;
      const content = (d.result as { structuredContent?: Record<string, unknown> } | undefined)?.structuredContent;
      if (content) {
        const out = content as { reply: string; decision: Record<string, unknown>; audit_id: string; view: string };
        setMsgs((m) => [...m, { role: "xiaowei", text: out.reply,
          decision: out.decision, auditId: out.audit_id, view: out.view }]);
        if (out.view && out.view !== "/k3") router.push(out.view);
      } else {
        setMsgs((m) => [...m, { role: "xiaowei", text: `小微调用失败：${JSON.stringify(d.error || d)}` }]);
      }
    } catch (e) {
      setMsgs((m) => [...m, { role: "xiaowei", text: `连接后端失败：${String(e)}` }]);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
      <Card title="小微对话流" className="lg:col-span-2 flex flex-col min-h-[560px]">
        <div className="flex-1 space-y-3 overflow-y-auto max-h-[520px] pr-2" data-testid="chat-stream">
          {msgs.map((m, i) => (
            <div key={i} className={`rounded-2xl p-4 ${m.role === "user"
              ? "bg-[#164e52]/60 ml-16" : "bg-[#0c1a20] mr-16 border border-[#1e353d]"}`}>
              <div className="text-xs font-mono text-[#5eead4] mb-1">
                {m.role === "user" ? "你" : "小微 · 确定性路由"}
              </div>
              <div className="text-sm leading-relaxed whitespace-pre-wrap">{m.text}</div>
              {m.decision && (
                <div className="mt-3 flex flex-wrap items-center gap-2 text-xs">
                  <span className="rounded-lg bg-[#1a333b] px-2 py-1 font-mono text-[#99f6e4]">
                    intent={String(m.decision.intent)}
                  </span>
                  <span className="rounded-lg bg-[#1a333b] px-2 py-1 font-mono text-[#99f6e4]">
                    tool={String(m.decision.tool)}
                  </span>
                  <span className="font-mono text-[#7fa0a8]">audit={m.auditId}</span>
                  <Link href={m.view || "/k3"} className="text-[#5eead4] underline ml-auto">
                    进入功能子视图 →
                  </Link>
                </div>
              )}
              {m.decision && <JsonView data={m.decision} />}
            </div>
          ))}
        </div>
        <div className="mt-4 flex gap-2">
          <input
            data-testid="chat-input"
            value={text}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && send(text)}
            placeholder="输入自然语言，例如：帮我详细诊断锚点事件 / 要不要派无人机 / W60_real 演进图"
            className="flex-1 rounded-xl border border-[#26464f] bg-[#081216] px-4 py-3 text-sm outline-none focus:border-[#5eead4]"
          />
          <button
            data-testid="chat-send"
            onClick={() => send(text)}
            disabled={busy}
            className="rounded-xl bg-[#0f766e] hover:bg-[#115e59] disabled:opacity-50 px-6 text-sm font-medium"
          >
            {busy ? "调度中…" : "发送"}
          </button>
        </div>
      </Card>
      <div className="space-y-4">
        <Card title="快捷示例（导师现场一键触发）">
          <div className="space-y-2">
            {EXAMPLES.map((ex) => (
              <button key={ex.label} onClick={() => send(ex.text)}
                data-testid={`example-${ex.label}`}
                className="w-full text-left rounded-xl border border-[#26464f] bg-[#0c1a20] hover:border-[#5eead4] px-3 py-2.5 text-sm">
                <div className="text-[#99f6e4] font-medium">{ex.label}</div>
                <div className="text-xs text-[#7fa0a8] mt-0.5 truncate">{ex.text}</div>
              </button>
            ))}
          </div>
        </Card>
        <Card title="三个功能子视图">
          <div className="space-y-2 text-sm">
            <Link href="/k3/report" className="block rounded-xl bg-[#0c1a20] p-3 hover:border-[#5eead4] border border-[#1e353d]">
              ① 详细诊断报告 <span className="text-xs text-[#7fa0a8]">D01–D08 · 三槽 COT</span>
            </Link>
            <Link href="/k3/drone" className="block rounded-xl bg-[#0c1a20] p-3 hover:border-[#5eead4] border border-[#1e353d]">
              ② 无人机派发 <span className="text-xs text-[#7fa0a8]">propose → HITL → hash</span>
            </Link>
            <Link href="/k3/evolution" className="block rounded-xl bg-[#0c1a20] p-3 hover:border-[#5eead4] border border-[#1e353d]">
              ③ 3D 地质演进 <span className="text-xs text-[#7fa0a8]">frames≤300 · N&lt;50 短路</span>
            </Link>
          </div>
        </Card>
        <Card title="锚点真值">
          <div className="flex items-center justify-between text-sm">
            <span className="font-mono text-xs">..._00001</span>
            <LevelBadge level="MEDIUM" />
          </div>
          <p className="text-xs text-[#8fb1b8] mt-2">
            L-SD = 89.51 · UNCALIBRATED · 封顶 MEDIUM，禁 HIGH
          </p>
        </Card>
      </div>
    </div>
  );
}
