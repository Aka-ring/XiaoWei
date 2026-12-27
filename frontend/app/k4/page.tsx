import type { Metadata } from "next";
import { Shell } from "@/lib/api";
import K4Console from "./K4Console";

export const metadata: Metadata = { title: "K4 MCP 服务演示" };

export default function K4Page() {
  return (
    <Shell active="/k4">
      <div className="mb-5">
        <h1 className="text-2xl font-semibold">MCP 服务演示</h1>
        <p className="text-sm text-[#8fb1b8] mt-1">
          真实 JSON-RPC 2.0 · stdio / SSE · tools/list / tools/call / resources · 门控错误实演
        </p>
      </div>
      <K4Console />
    </Shell>
  );
}
