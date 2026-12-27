import type { Metadata } from "next";
import { Shell } from "@/lib/api";
import Report from "./Report";

export const metadata: Metadata = { title: "诊断报告 · 小微" };

export default function ReportPage() {
  return (
    <Shell active="/k3">
      <div className="mb-5">
        <h1 className="text-2xl font-semibold">详细诊断报告</h1>
        <p className="text-sm text-[#5b6f8c] mt-1">
          D01–D08 八步链 · D04/D05/D06 三槽四段式 COT · 等级仅由 D07 纯代码决定
        </p>
      </div>
      <Report />
    </Shell>
  );
}
