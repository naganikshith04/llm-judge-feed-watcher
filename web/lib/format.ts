export function fmtTime(t: number): string {
  return new Date(t * 1000).toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function fmtClock(t: number): string {
  return new Date(t * 1000).toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" });
}

export function fmtConf(c: number | null): string {
  return c === null ? "n/a" : c.toFixed(2);
}

export function fmtPct(x: number): string {
  return x.toFixed(3);
}

/** Human wording for a missed check, e.g. "Missed check 14:05 · robots.txt disallows this URL". */
export function missedCheckLabel(fetchedAt: number, outcome: string, detail: string): string {
  const why = detail || outcome.replace("_", " ");
  return `Missed check ${fmtClock(fetchedAt)} · ${why}`;
}

export function isMissed(outcome: string | undefined): boolean {
  return outcome !== undefined && outcome !== "ok" && outcome !== "not_modified";
}
