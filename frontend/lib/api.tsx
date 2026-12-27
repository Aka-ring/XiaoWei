"use client";

import { useState } from "react";
import Link from "next/link";

export const BACKEND = process.env.NEXT_PUBLIC_BACKEND_URL || "/bff";
export const MINE_ID = "pyhasalmi";
export const ANCHOR = "PYHASALMI_catalog_7059_seismic_events_00001";

export async function rpc(method: string, params: Record<string, unknown> = {},
                         signal?: AbortSignal) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 45000);
  const onAbort = () => controller.abort();
  signal?.addEventListener("abort", onAbort, { once: true });
  try {
    const res = await fetch(`${BACKEND}/mcp/rpc`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ jsonrpc: "2.0", id: Date.now(), method, params }),
      signal: controller.signal,
    });
    if (!res.ok) {
      throw new Error(`MCP 服务返回 HTTP ${res.status}，请稍后重试。`);
    }
    const data = await res.json();
    if (data?.error) {
      throw new Error(data.error.message || `MCP 错误 ${data.error.code}`);
    }
    return data;
  } finally {
    clearTimeout(timer);
    signal?.removeEventListener("abort", onAbort);
  }
}

export async function callTool(name: string, args: Record<string, unknown>,
                               signal?: AbortSignal) {
  return rpc("tools/call", { name, arguments: { ...args, mine_id: MINE_ID } }, signal);
}

/** 生产态主导航：只有小微助手，K4/K5 由自然语言按需内联，不在导航暴露。 */
export const NAV = [{ href: "/k3", label: "小微工作台" }];

export function Shell({ children, active = "/k3" }: { children: React.ReactNode; active?: string }) {
  return (
    <div className="min-h-screen flex flex-col" style={{ background: "var(--canvas)" }}>
      <header className="border-b px-6 py-3 flex items-center justify-between bg-white"
        style={{ borderColor: "var(--line)" }}>
        <div className="flex items-center gap-3">
          <div className="h-9 w-9 rounded-xl flex items-center justify-center text-white font-semibold text-lg shadow-sm"
            style={{ background: "var(--brand)" }}>微</div>
          <div>
            <div className="text-base font-semibold tracking-tight" style={{ color: "var(--ink)" }}>小微</div>
            <div className="text-[11px]" style={{ color: "var(--muted)" }}>Pyhäsalmi 矿 · 微震垂类智能助手</div>
          </div>
        </div>
        <nav className="flex items-center gap-3" data-testid="top-nav">
          {NAV.map((n) => (
            <Link key={n.href} href={n.href}
              className={`rounded-lg px-3 py-1.5 text-sm ${
                active === n.href ? "font-medium" : ""}`}
              style={active === n.href
                ? { background: "var(--brand-soft)", color: "var(--brand)" }
                : { color: "var(--muted)" }}>
              {n.label}
            </Link>
          ))}
          <span className="inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-medium"
            style={{ background: "#ecfdf5", color: "#047857" }}>
            <span className="h-1.5 w-1.5 rounded-full bg-emerald-500" />内核在线
          </span>
        </nav>
      </header>
      <main className="flex-1 w-full max-w-[1600px] mx-auto px-5 py-5">{children}</main>
      <footer className="border-t bg-white px-6 py-2.5 text-[11px] flex items-center justify-between"
        style={{ borderColor: "var(--line)", color: "var(--muted)" }}>
        <span>确定性物理内核 · D07 纯代码定级 · 未标定封顶 MEDIUM · 全程留痕</span>
        <span className="font-mono">mine_id=pyhasalmi</span>
      </footer>
    </div>
  );
}

export function Card({ title, children, className = "", action }: {
  title?: string; children: React.ReactNode; className?: string; action?: React.ReactNode;
}) {
  return (
    <section className={`rounded-2xl border bg-white shadow-[0_1px_3px_rgba(29,78,216,0.05)] p-4 ${className}`}
      style={{ borderColor: "var(--line)" }}>
      {(title || action) && (
        <div className="flex items-center justify-between gap-2 mb-3">
          {title && <h2 className="text-sm font-semibold" style={{ color: "var(--ink)" }}>{title}</h2>}
          {action}
        </div>
      )}
      {children}
    </section>
  );
}

export function LevelBadge({ level }: { level: string }) {
  const zh: Record<string, string> = { HIGH: "高风险", MEDIUM: "中风险", LOW: "低风险", UNKNOWN: "未知", "高": "高风险", "中": "中风险" };
  const styles: Record<string, { bg: string; fg: string; bd: string }> = {
    HIGH: { bg: "#fef2f2", fg: "#b91c1c", bd: "#fecaca" },
    MEDIUM: { bg: "#fffbeb", fg: "#b45309", bd: "#fde68a" },
    LOW: { bg: "#eff6ff", fg: "#1d4ed8", bd: "#bfdbfe" },
    UNKNOWN: { bg: "#f1f5f9", fg: "#475569", bd: "#cbd5e1" },
  };
  const key = level === "高" ? "HIGH" : level === "中" ? "MEDIUM" : level;
  const s = styles[key] || styles.UNKNOWN;
  return (
    <span className="inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-xs font-medium"
      style={{ background: s.bg, color: s.fg, borderColor: s.bd }}>
      <span className="h-1.5 w-1.5 rounded-full" style={{ background: s.fg }} />
      {zh[key] || level}
    </span>
  );
}

export function JsonView({ data, label }: { data: unknown; label?: string }) {
  const [open, setOpen] = useState(false);
  return (
    <div>
      <button onClick={() => setOpen(!open)} className="text-xs hover:underline"
        style={{ color: "var(--brand)" }}>
        {open ? "收起" : (label || "查看详细数据")}
      </button>
      {open && (
        <pre className="mt-2 max-h-80 overflow-auto rounded-xl p-3 text-[11px] font-mono border"
          style={{ background: "var(--surface-soft)", borderColor: "var(--line)", color: "var(--ink)" }}>
          {JSON.stringify(data, null, 2)}
        </pre>
      )}
    </div>
  );
}
