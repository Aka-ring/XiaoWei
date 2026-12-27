"use client";

import { useState } from "react";
import Link from "next/link";
import { callTool, ANCHOR, Card, LevelBadge, JsonView } from "@/lib/api";

type Prop = {
  event_id: string; level: string; reason: string; action: string;
  proposal: Record<string, unknown> | null;
  contract: { contract_hash: string; contract_short: string; bounds_digest: string } | null;
  approval_id: string | null; audit_id: string;
};

export default function Drone() {
  const [eventId, setEventId] = useState(ANCHOR);
  const [prop, setProp] = useState<Prop | null>(null);
  const [approved, setApproved] = useState(false);
  const [dispatch, setDispatch] = useState<Record<string, unknown> | null>(null);
  const [err, setErr] = useState("");

  async function propose() {
    setErr(""); setDispatch(null); setApproved(false);
    const resp = await callTool("propose_drone", { event_id: eventId });
    const sc = (resp.result as { structuredContent?: Prop } | undefined)?.structuredContent;
    if (sc) setProp(sc); else setErr(resp.error?.message || "propose 失败");
  }

  async function approve(yes: boolean) {
    if (!prop?.approval_id) return;
    setErr("");
    const r = await callTool("approve_drone", { approval_id: prop.approval_id, approved: yes });
    if (r.error) { setErr(r.error.message); return; }
    if (!yes) { setApproved(false); return; }
    setApproved(true);
    const d = await callTool("dispatch_drone", {
      event_id: prop.event_id, level: prop.level,
      approval_id: prop.approval_id,
      contract_hash: prop.contract?.contract_hash,
    });
    if (d.error) setErr(d.error.message);
    else setDispatch((d.result as { structuredContent: Record<string, unknown> }).structuredContent);
  }

  async function tamper() {
    if (!prop) return;
    setErr("");
    const d = await callTool("dispatch_drone", {
      event_id: prop.event_id, level: prop.level,
      approval_id: prop.approval_id, contract_hash: "0".repeat(64),
    });
    setErr(d.error?.message || "篡改未被拒绝（异常）");
  }

  return (
    <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
      <div className="lg:col-span-2 space-y-4">
        <Card title="Step 1 · 纯代码 propose / contract">
          <div className="flex flex-wrap gap-2">
            <input value={eventId} onChange={(e) => setEventId(e.target.value)}
              data-testid="drone-event-input"
              className="flex-1 min-w-[320px] rounded-xl border border-[#26464f] bg-[#081216] px-3 py-2 text-xs font-mono" />
            <button onClick={propose} data-testid="drone-propose"
              className="rounded-xl bg-[#0f766e] px-5 py-2 text-sm font-medium">生成处置建议</button>
          </div>
          {prop && (
            <div className="mt-4 space-y-2 text-sm" data-testid="drone-proposal">
              <div className="flex items-center gap-3">
                <LevelBadge level={prop.level} />
                <span className="font-mono text-[#99f6e4]">action={prop.action}</span>
                {prop.approval_id && <span className="text-xs text-[#7fa0a8] font-mono">approval={prop.approval_id}</span>}
              </div>
              <p className="text-xs text-[#8fb1b8]">{prop.reason}</p>
              {prop.contract && (
                <div className="rounded-xl bg-[#0c1a20] p-3 text-xs font-mono space-y-1">
                  <div>contract_hash = {prop.contract.contract_hash}</div>
                  <div>bounds_digest = {prop.contract.bounds_digest}</div>
                </div>
              )}
              <JsonView data={prop} />
            </div>
          )}
        </Card>

        {prop?.contract && (
          <Card title="Step 2 · HITL 人工二次审批">
            <p className="text-xs text-[#8fb1b8] mb-3">
              核对 contract_hash 与围栏/高度/载荷白名单。未审批或 hash 不符时 dispatch 一律 403。
            </p>
            <div className="flex flex-wrap gap-2">
              <button onClick={() => approve(true)} data-testid="drone-approve"
                className="rounded-xl bg-amber-700 hover:bg-amber-600 px-5 py-2 text-sm font-medium">
                审批通过并派发
              </button>
              <button onClick={() => approve(false)}
                className="rounded-xl border border-[#26464f] px-4 py-2 text-sm">驳回</button>
              <button onClick={tamper} data-testid="drone-tamper"
                className="rounded-xl border border-red-800 text-red-300 px-4 py-2 text-sm">
                演示：篡改 hash 被拒
              </button>
              {prop.audit_id && <Link href={`/k5?audit_id=${prop.audit_id}`}
                className="text-xs text-[#5eead4] underline ml-auto self-center">K5 查此 Trace →</Link>}
            </div>
            {err && <div data-testid="drone-error" className="mt-3 rounded-xl bg-red-950/60 border border-red-800 text-red-200 p-3 text-xs font-mono">{err}</div>}
          </Card>
        )}

        {dispatch && (
          <Card title="Step 3 · Dispatch 回执">
            <div className="text-sm text-[#99f6e4] mb-2">已通过 hash 比对与越界门控，动作已落 agent_action_log。</div>
            <JsonView data={dispatch} />
          </Card>
        )}
      </div>
      <Card title="门控规则与诚实边界">
        <ul className="text-xs text-[#8fb1b8] space-y-3 leading-5">
          <li>• <span className="text-[#99f6e4]">MEDIUM + UNCALIBRATED</span> 视同 HIGH，走 inspect_high 管控分支。</li>
          <li>• LOW / UNKNOWN 默认 <span className="font-mono">none</span>，不派发。</li>
          <li>• contract_hash 绑定 proposal + rule_version + bounds_digest，任一改动即拒绝。</li>
          <li>• 高度/围栏/载荷越界由 verifier_drone 纯代码拦截。</li>
          <li>• 演示为受控门禁与回执，<span className="text-amber-300">不连接真实无人机硬件</span>。</li>
        </ul>
      </Card>
    </div>
  );
}
