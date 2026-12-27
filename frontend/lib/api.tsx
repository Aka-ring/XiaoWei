"use client";

import { useState } from "react";
import Link from "next/link";

export const BACKEND = process.env.NEXT_PUBLIC_BACKEND_URL || "/bff";
export const MINE_ID = "pyhasalmi";
export const ANCHOR = "PYHASALMI_catalog_7059_seismic_events_00001";

export async function rpc(method: string, params: Record<string, unknown> = {}) {
  const res = await fetch(`${BACKEND}/mcp/rpc`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ jsonrpc: "2.0", id: Date.now(), method, params }),
  });
  return res.json();
}

export async function callTool(name: string, args: Record<string, unknown>) {
  return rpc("tools/call", { name, arguments: { mine_id: MINE_ID, ...args } });
}

export const NAV = [
  { href: "/k3", label: "K3 小微智能体交互" },
  { href: "/k4", label: "K4 MCP 服务演示" },
  { href: "/k5", label: "K5 审计 Trace" },
];

export function Shell({ children, active }: { children: React.ReactNode; active: string }) {
  return (
    <div className="min-h-screen bg-[#0b1418] text-[#e6f0f2] font-sans">
      <header className="border-b border-[#1e353d] bg-[#0e1c22] px-6 py-4 flex items-center justify-between">
        <div className="flex items-center gap-4">
          <span className="text-xl font-semibold tracking-tight text-[#5eead4]">小微</span>
          <span className="text-xs text-[#7fa0a8]">Pyhäsalmi 垂直智能体 · V4</span>
        </div>
        <nav className="flex gap-2" data-testid="top-nav">
          {NAV.map((n) => (
            <Link
              key={n.href}
              href={n.href}
              className={`rounded-xl px-4 py-2 text-sm transition ${
                active === n.href
                  ? "bg-[#164e52] text-[#99f6e4] font-medium"
                  : "text-[#8fb1b8] hover:bg-[#152a31]"
              }`}
            >
              {n.label}
            </Link>
          ))}
        </nav>
      </header>
      <main className="max-w-[1440px] mx-auto px-6 py-6">{children}</main>
      <footer className="border-t border-[#1e353d] px-6 py-3 text-xs text-[#64838b]">
        确定性内核 · D07 纯代码定级 · 未标定封顶 MEDIUM · 所有动作可审计
      </footer>
    </div>
  );
}

export function Card({ title, children, className = "" }: { title?: string; children: React.ReactNode; className?: string }) {
  return (
    <section className={`rounded-2xl border border-[#1e353d] bg-[#112229] p-5 ${className}`}>
      {title && <h2 className="text-sm font-medium text-[#99f6e4] mb-3">{title}</h2>}
      {children}
    </section>
  );
}

export function LevelBadge({ level }: { level: string }) {
  const colors: Record<string, string> = {
    HIGH: "bg-red-900/60 text-red-200 border-red-700",
    MEDIUM: "bg-amber-900/50 text-amber-200 border-amber-700",
    LOW: "bg-sky-900/50 text-sky-200 border-sky-700",
    UNKNOWN: "bg-slate-800 text-slate-300 border-slate-600",
  };
  return (
    <span className={`inline-block rounded-lg border px-2.5 py-0.5 text-xs font-mono ${colors[level] || colors.UNKNOWN}`}>
      {level}
    </span>
  );
}

export function JsonView({ data }: { data: unknown }) {
  const [open, setOpen] = useState(false);
  return (
    <div>
      <button onClick={() => setOpen(!open)} className="text-xs text-[#5eead4] hover:underline">
        {open ? "收起 JSON" : "展开 JSON"}
      </button>
      {open && (
        <pre className="mt-2 max-h-80 overflow-auto rounded-xl bg-[#081216] p-3 text-xs font-mono text-[#a7c4cb]">
          {JSON.stringify(data, null, 2)}
        </pre>
      )}
    </div>
  );
}
