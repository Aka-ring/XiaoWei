import type { Metadata } from "next";
import { Shell } from "@/lib/api";
import Audit from "./Audit";

export const metadata: Metadata = { title: "K5 审计 Trace" };

export default function K5Page() {
  return (
    <Shell active="/k5">
      <div className="mb-5">
        <h1 className="text-2xl font-semibold">审计 Trace（LangSmith / Langfuse 式）</h1>
        <p className="text-sm text-[#8fb1b8] mt-1">
          Trace 时间线 · Span 详情 · 四段式 COT / Verifier / contract_hash · 指标看板（阈值只读）
        </p>
      </div>
      <Audit />
    </Shell>
  );
}
