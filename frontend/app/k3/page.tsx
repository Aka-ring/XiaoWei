import type { Metadata } from "next";
import { Shell } from "@/lib/api";
import Chat from "./Chat";

export const metadata: Metadata = { title: "K3 · 小微智能体交互" };

export default function K3Page() {
  return (
    <Shell active="/k3">
      <div className="mb-5 flex items-baseline justify-between">
        <div>
          <h1 className="text-2xl font-semibold">小微智能体交互</h1>
          <p className="text-sm text-[#8fb1b8] mt-1">
            自然语言输入 → 确定性意图路由 → MCP 工具 → 诊断报告 / 无人机派发 / 3D 演进
          </p>
        </div>
        <span className="text-xs font-mono text-[#5eead4]">mine_id=pyhasalmi</span>
      </div>
      <Chat />
    </Shell>
  );
}
