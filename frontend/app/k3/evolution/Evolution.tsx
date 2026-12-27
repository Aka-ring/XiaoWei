"use client";

import { useEffect, useState } from "react";
import { callTool, Card, JsonView } from "@/lib/api";
import EvolutionView, { type EvoData } from "@/lib/evolution";

export default function Evolution() {
  const [windowId, setWindowId] = useState("W60_real");
  const [data, setData] = useState<EvoData | null>(null);
  const [err, setErr] = useState("");
  const [loading, setLoading] = useState(false);

  async function load(wid: string) {
    setErr(""); setLoading(true);
    try {
      const resp = await callTool("generate_3d_evolution", { window_id: wid });
      const sc = (resp.result as { structuredContent?: EvoData } | undefined)?.structuredContent;
      if (sc) setData(sc); else setErr(resp.error?.message || "演进加载失败");
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
    } finally { setLoading(false); }
  }

  useEffect(() => { load("W60_real"); }, []);

  return (
    <div className="grid grid-cols-1 lg:grid-cols-4 gap-5">
      <Card className="lg:col-span-3" title="真 3D 地质演进 · WebGL（可拖拽旋转 / 滚轮缩放 / 视角预设）">
        <div className="flex flex-wrap gap-2 mb-3">
          {["W60_real", "W20_real"].map((w) => (
            <button key={w} type="button" onClick={() => { setWindowId(w); load(w); }}
              data-testid={`evo-window-${w}`}
              className={`rounded-lg px-3 py-1.5 text-xs font-mono ${
                windowId === w ? "bg-[#1d4ed8] text-white" : "bg-[#f8fbff] text-[#5b6f8c]"}`}>
              {w}
            </button>
          ))}
          {data && <span className="ml-auto text-xs font-mono text-[#1d4ed8] self-center" data-testid="evo-verifier">
            mode={data.spec.mode} frames={data.spec.frames} · {data.verifier}
          </span>}
        </div>
        {loading && <div className="mb-2 text-xs" style={{ color: "var(--muted)" }} role="status">正在加载演进帧…</div>}
        {err && <div className="mb-2 text-xs text-red-700" role="alert">{err}</div>}
        {data ? <EvolutionView payload={data} /> : !loading && <div className="h-[380px] rounded-xl bg-[#f8fbff] border border-dashed border-[#93b4f5] flex items-center justify-center text-xs text-[#5b6f8c]">暂无演进数据</div>}
      </Card>
      <div className="space-y-4">
        <Card title="帧与短路约束">
          <ul className="text-xs text-[#5b6f8c] space-y-2 leading-5">
            <li>• 帧数上限 <span className="font-mono text-[#1d4ed8]">300</span>（config thresholds）。</li>
            <li>• <span className="font-mono">N&lt;50</span>（如 W20_real）整桶 UNAVAILABLE，直接短路。</li>
            <li>• 事件按真实发生时间排序逐帧揭示；坐标、ML、深度、爆破标记全部来自只读内核快照。</li>
            <li>• 灰色半透明点云为后续事件轨迹，可一键隐藏；支持等轴测/俯视/正视/自动环绕。</li>
          </ul>
          {data && <div className="mt-3"><JsonView data={data.spec} /></div>}
        </Card>
        {data && (
          <Card title="Top-K 事件 chips">
            <div className="flex flex-wrap gap-1.5">
              {(data.spec.ids || []).slice(0, 12).map((id) => (
                <span key={id} className="rounded-md bg-[#f8fbff] border border-[#bfd3f2] px-2 py-1 text-[10px] font-mono text-[#5b6f8c]">
                  {id.slice(-12)}
                </span>
              ))}
            </div>
            <div className="mt-2 text-[10px] font-mono" style={{ color: "var(--muted)" }}>
              审计 ID：{data.audit_id}
            </div>
          </Card>
        )}
      </div>
    </div>
  );
}
