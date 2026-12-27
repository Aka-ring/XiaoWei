import type { Metadata } from "next";
import { Shell } from "@/lib/api";
import Evolution from "./Evolution";

export const metadata: Metadata = { title: "3D 地质演进 · 小微" };

export default function EvolutionPage() {
  return (
    <Shell active="/k3">
      <div className="mb-5">
        <h1 className="text-2xl font-semibold">地质三维演进图</h1>
        <p className="text-sm text-[#8fb1b8] mt-1">
          ECharts 事件散点演进（平面投影 + 深度透明度） · 帧数封顶 300 · N&lt;50 自动短路
        </p>
      </div>
      <Evolution />
    </Shell>
  );
}
