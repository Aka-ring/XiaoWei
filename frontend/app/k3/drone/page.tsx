import type { Metadata } from "next";
import { Shell } from "@/lib/api";
import Drone from "./Drone";

export const metadata: Metadata = { title: "无人机派发 · 小微" };

export default function DronePage() {
  return (
    <Shell active="/k3">
      <div className="mb-5">
        <h1 className="text-2xl font-semibold">是否派发无人机</h1>
        <p className="text-sm text-[#8fb1b8] mt-1">
          propose → contract(bounds_digest) → HITL 人工审批 → 校验 contract_hash → dispatch
        </p>
      </div>
      <Drone />
    </Shell>
  );
}
