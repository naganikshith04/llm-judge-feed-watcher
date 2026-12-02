import type { ReactNode } from "react";
import Shell from "../components/Shell.tsx";
import "./globals.css";

export const metadata = {
  title: "Feed watcher",
  description: "Self-hosted change watcher with a local LLM judge",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body>
        <Shell>{children}</Shell>
      </body>
    </html>
  );
}
