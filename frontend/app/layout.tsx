import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "小微 · Pyhäsalmi 垂直智能体",
  description: "确定性优先、可审计、可解释的矿山智能体 Demo",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="zh-CN">
      <body>{children}</body>
    </html>
  );
}
