import type { Metadata } from "next";
import { Shell } from "@/lib/api";
import Chat from "./Chat";

export const metadata: Metadata = { title: "小微 · Pyhäsalmi 微震智能助手" };

export default function K3Page() {
  return (
    <Shell active="/k3">
      <Chat />
    </Shell>
  );
}
