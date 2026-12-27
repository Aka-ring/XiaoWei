import type { Metadata } from "next";
import { Shell } from "@/lib/api";
import Evolution from "./Evolution";

export const metadata: Metadata = { title: "3D 地质演进 · 小微" };

export default function EvolutionPage() {
  return (
    <Shell active="/k3">
      <div className="mb-5">
        <h1 className="text-2xl font-semibold">地质三维演进图</h1>
        <p className="text-sm text-[#5b6f8c] mt-1">
          ECharts GL 真 3D 空间演进（可旋转/缩放/视角预设） · 帧数封顶 300 · N&lt;50 自动短路
        </p>
      </div>
      <Evolution />
    </Shell>
  );
}
