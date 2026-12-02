import type { SeriesPoint } from "./types.ts";

export function signedScore(label: string | null, confidence: number | null): number {
  if (label === null || confidence === null) return 0;
  return label === "significant" ? confidence : -confidence;
}

/** Same rule as GET /series?bucket_s=: keep the strongest point per time bucket. */
export function bucketPoints(points: SeriesPoint[], bucketS: number): SeriesPoint[] {
  if (bucketS <= 0) return points;
  const best = new Map<number, SeriesPoint>();
  for (const p of points) {
    const k = Math.floor(p.t / bucketS);
    const cur = best.get(k);
    if (cur === undefined || Math.abs(p.score) > Math.abs(cur.score)) best.set(k, p);
  }
  return [...best.entries()].sort((a, b) => a[0] - b[0]).map(([, p]) => p);
}

export function timeExtent(points: SeriesPoint[]): [number, number] {
  if (points.length === 0) return [0, 1];
  let lo = points[0].t;
  let hi = points[0].t;
  for (const p of points) {
    if (p.t < lo) lo = p.t;
    if (p.t > hi) hi = p.t;
  }
  if (hi === lo) return [lo - 1800, hi + 1800];
  return [lo, hi];
}

export function scaleX(t: number, lo: number, hi: number, width: number, pad = 12): number {
  if (hi === lo) return width / 2;
  return pad + ((t - lo) / (hi - lo)) * (width - 2 * pad);
}

export function isUnjudged(p: SeriesPoint): boolean {
  return p.status === "pending_judge" || p.status === "judge_failed";
}
