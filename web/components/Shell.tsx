"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState, type ReactNode } from "react";
import { api } from "../lib/api.ts";
import { isMissed } from "../lib/format.ts";
import { useMotionMode } from "../lib/useMotion.ts";
import type { Health, Source } from "../lib/types.ts";

const NAV = [
  { href: "/", label: "Charts" },
  { href: "/changes", label: "History" },
  { href: "/rules", label: "Rules" },
  { href: "/eval", label: "Eval" },
];

export default function Shell({ children }: { children: ReactNode }) {
  const path = usePathname();
  const mode = useMotionMode();
  const [sources, setSources] = useState<Source[]>([]);
  const [health, setHealth] = useState<Health | null>(null);

  useEffect(() => {
    api.sources().then(setSources).catch(() => setSources([]));
    api.health().then(setHealth).catch(() => setHealth(null));
  }, [path]);

  const offline = health !== null && !health.ollama.reachable;
  const missing = health !== null && health.ollama.reachable && !health.ollama.model_present;

  return (
    <div data-motion={mode}>
      {offline && health && (
        <div className="banner" role="status">
          <span>
            Judge offline. {health.queued} {health.queued === 1 ? "change" : "changes"} queued, none lost.
          </span>
          <Link href="/eval#ollama-setup">Fix steps</Link>
        </div>
      )}
      {missing && health && (
        <div className="banner" role="status">
          <span>Model {health.ollama.model} is not pulled. {health.queued} queued, none lost.</span>
          <Link href="/eval#ollama-setup">Fix steps</Link>
        </div>
      )}
      <div className="app">
        <aside className="rail">
          <Link href="/" className="brand">
            feed<span>watcher</span>
          </Link>
          <nav className="nav" aria-label="Primary">
            {NAV.map((n) => (
              <Link key={n.href} href={n.href} aria-current={path === n.href ? "page" : undefined}>
                {n.label}
              </Link>
            ))}
          </nav>
          <p className="rail-title">Sources</p>
          {sources.length === 0 && <p className="muted small" style={{ paddingLeft: 12 }}>None yet.</p>}
          {sources.map((s) => {
            const bad = isMissed(s.last_check?.outcome);
            return (
              <Link key={s.id} href={`/#source-${s.id}`} className="src-link" title={s.url}>
                <span className={`dot ${s.last_check ? (bad ? "bad" : "ok") : ""}`} aria-hidden="true" />
                <span className="t">{s.url.replace(/^https?:\/\//, "")}</span>
                <span className="sr-only">{bad ? "last check missed" : "last check ok"}</span>
              </Link>
            );
          })}
        </aside>
        <main className="main">{children}</main>
      </div>
    </div>
  );
}
