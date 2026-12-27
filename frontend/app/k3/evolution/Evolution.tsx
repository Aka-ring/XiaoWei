"use client";

import { useEffect, useRef, useState } from "react";
import { callTool, Card, JsonView } from "@/lib/api";

type Point = { x: number | null; y: number | null; z: number | null; ml: number | null; e: number | null; time: string | null };
type Evo = {
  window_id: string; ok: boolean; verifier: string; audit_id: string;
  spec: { mode: string; frames: number; ids: string[]; narration?: string; reason?: string };
  points: Record<string, Point>;
};

export default function Evolution() {
  const [windowId, setWindowId] = useState("W60_real");
  const [data, setData] = useState<Evo | null>(null);
  const [frame, setFrame] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [err, setErr] = useState("");
  const chartRef = useRef<HTMLDivElement>(null);

  async function load(wid: string) {
    setErr(""); setFrame(0); setPlaying(false);
    const resp = await callTool("generate_3d_evolution", { window_id: wid });
    const sc = (resp.result as { structuredContent?: Evo } | undefined)?.structuredContent;
    if (sc) setData(sc); else setErr(resp.error?.message || "演进加载失败");
  }

  useEffect(() => { load("W60_real"); }, []);

  const ids = data ? Object.keys(data.points).sort() : [];
  const maxFrame = Math.max(1, ids.length);
  useEffect(() => {
    if (!playing || !data) return;
    const t = setInterval(() => setFrame((f) => (f + 1 >= maxFrame ? 0 : f + 1)), 250);
    return () => clearInterval(t);
  }, [playing, maxFrame, data]);

  useEffect(() => {
    if (!chartRef.current || !data || data.spec.mode === "unknown-short") return;
    let chart: { setOption: (o: unknown) => void; dispose: () => void } | null = null;
    (async () => {
      const echarts = await import("echarts");
      chart = echarts.init(chartRef.current);
      const visible = ids.slice(0, Math.max(1, frame + 1));
      const vals = visible.map((id) => {
        const p = data.points[id];
        return [p.x, p.y, p.ml, p.z, id];
      });
      chart.setOption({
        backgroundColor: "#0c1a20",
        tooltip: { formatter: (p: { data: unknown[] }) => `${p.data[4]}<br/>ML=${p.data[2]} z=${p.data[3]}` },
        grid: { left: 50, right: 30, top: 40, bottom: 40 },
        title: { text: `${data.window_id} · frame ${frame + 1}/${maxFrame}`, textStyle: { color: "#99f6e4", fontSize: 13 } },
        xAxis: { type: "value", name: "X (m)", nameTextStyle: { color: "#8fb1b8" }, axisLabel: { color: "#8fb1b8" }, splitLine: { lineStyle: { color: "#1e353d" } } },
        yAxis: { type: "value", name: "Y (m)", nameTextStyle: { color: "#8fb1b8" }, axisLabel: { color: "#8fb1b8" }, splitLine: { lineStyle: { color: "#1e353d" } } },
        series: [{
          type: "scatter",
          symbolSize: (d: unknown[]) => 4 + Math.max(0, Number(d[2] || 0) + 2) * 2,
          itemStyle: { color: "#5eead4", opacity: 0.75 },
          data: vals.filter((v) => v[0] !== null && v[1] !== null),
        }],
      });
    })();
    return () => { chart?.dispose(); };
  }, [data, frame, ids, maxFrame]);

  return (
    <div className="grid grid-cols-1 lg:grid-cols-4 gap-5">
      <Card className="lg:col-span-3" title="事件演进（平面投影 + 深度透明度，非真 3D 引擎）">
        <div className="flex flex-wrap gap-2 mb-3">
          {["W60_real", "W20_real"].map((w) => (
            <button key={w} onClick={() => { setWindowId(w); load(w); }}
              data-testid={`evo-window-${w}`}
              className={`rounded-lg px-3 py-1.5 text-xs font-mono ${
                windowId === w ? "bg-[#0f766e] text-white" : "bg-[#0c1a20] text-[#8fb1b8]"}`}>
              {w}
            </button>
          ))}
          {data && <span className="ml-auto text-xs font-mono text-[#5eead4] self-center" data-testid="evo-verifier">
            mode={data.spec.mode} frames={data.spec.frames} · {data.verifier}
          </span>}
        </div>
        {data?.spec.mode === "unknown-short" ? (
          <div data-testid="evo-short" className="h-[420px] rounded-xl bg-[#0c1a20] border border-dashed border-[#3a5a64] flex flex-col items-center justify-center text-center p-6">
            <div className="text-lg text-amber-300 font-medium">N &lt; 50 · 短路，不调用 LLM</div>
            <p className="text-xs text-[#8fb1b8] mt-2">{data.spec.reason}</p>
            <span className="text-xs font-mono text-[#5eead4] mt-3">verifier: {data.verifier}</span>
          </div>
        ) : (
          <div ref={chartRef} data-testid="evo-chart" className="h-[420px] w-full rounded-xl bg-[#0c1a20]" />
        )}
        {err && <div className="mt-3 text-xs text-red-300">{err}</div>}
        {data && data.spec.mode !== "unknown-short" && (
          <div className="mt-3 flex items-center gap-3">
            <button onClick={() => setPlaying(!playing)} data-testid="evo-play"
              className="rounded-lg bg-[#0f766e] px-4 py-1.5 text-xs">{playing ? "暂停" : "播放"}</button>
            <input type="range" min={0} max={maxFrame - 1} value={frame}
              onChange={(e) => setFrame(Number(e.target.value))}
              className="flex-1 accent-[#5eead4]" />
            <span className="text-xs font-mono text-[#8fb1b8]">{frame + 1}/{maxFrame}</span>
          </div>
        )}
      </Card>
      <div className="space-y-4">
        <Card title="帧与短路约束">
          <ul className="text-xs text-[#8fb1b8] space-y-2 leading-5">
            <li>• 帧数上限 <span className="font-mono text-[#99f6e4]">300</span>（config thresholds）。</li>
            <li>• <span className="font-mono">N&lt;50</span>（如 W20_real）整桶 UNAVAILABLE，直接短路。</li>
            <li>• Top-K 事件 chips 与 narrating 文案均受 verifier_3d 坐标回查。</li>
          </ul>
          {data && <div className="mt-3"><JsonView data={data.spec} /></div>}
        </Card>
        {data && (
          <Card title="Top-K 事件 chips">
            <div className="flex flex-wrap gap-1.5">
              {(data.spec.ids || []).slice(0, 12).map((id) => (
                <span key={id} className="rounded-md bg-[#0c1a20] border border-[#26464f] px-2 py-1 text-[10px] font-mono text-[#8fb1b8]">
                  {id.slice(-12)}
                </span>
              ))}
            </div>
          </Card>
        )}
      </div>
    </div>
  );
}
