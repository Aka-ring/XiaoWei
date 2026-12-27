import Link from "next/link";

export default function Home() {
  return (
    <div className="min-h-screen bg-[#0b1418] text-[#e6f0f2] flex flex-col items-center justify-center p-8">
      <div className="text-4xl font-semibold text-[#5eead4] mb-2">小微</div>
      <div className="text-sm text-[#8fb1b8] mb-10">Pyhäsalmi 垂直智能体 · 确定性内核 · 可审计</div>
      <div className="grid grid-cols-1 md:grid-cols-3 gap-5 max-w-4xl w-full">
        {[
          { href: "/k3", title: "K3 小微智能体交互", desc: "自然语言 → 诊断报告 / 无人机派发 / 3D 演进" },
          { href: "/k4", title: "K4 MCP 服务演示", desc: "tools/list、报文实调与错误门控" },
          { href: "/k5", title: "K5 审计 Trace", desc: "LangSmith 式时间线、Span 与指标看板" },
        ].map((x) => (
          <Link key={x.href} href={x.href}
            className="rounded-2xl border border-[#1e353d] bg-[#112229] hover:border-[#5eead4] p-6 transition">
            <div className="text-lg font-medium text-[#99f6e4]">{x.title}</div>
            <div className="text-xs text-[#8fb1b8] mt-3 leading-5">{x.desc}</div>
          </Link>
        ))}
      </div>
    </div>
  );
}
