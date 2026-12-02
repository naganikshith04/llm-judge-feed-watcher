export interface CountablePoint {
  status: string;
  label: string | null;
  confidence: number | null;
}

/**
 * Alerts a `label = significant, min_confidence = threshold` rule would have raised.
 * Mirrors backend watcher.rules.count_min_confidence_alerts; both are tested against
 * shared/threshold_vectors.json.
 */
export function countAlerts(points: CountablePoint[], threshold: number): number {
  let n = 0;
  for (const p of points) {
    if (p.status === "judged" && p.label === "significant" && p.confidence !== null && p.confidence >= threshold) n += 1;
  }
  return n;
}

export function clampThreshold(value: number): number {
  if (Number.isNaN(value)) return 0;
  return Math.min(1, Math.max(0, Math.round(value * 100) / 100));
}

export function nudgeThreshold(value: number, key: string, shift: boolean): number {
  const step = shift ? 0.05 : 0.01;
  switch (key) {
    case "ArrowUp":
    case "ArrowRight":
      return clampThreshold(value + step);
    case "ArrowDown":
    case "ArrowLeft":
      return clampThreshold(value - step);
    case "PageUp":
      return clampThreshold(value + 0.1);
    case "PageDown":
      return clampThreshold(value - 0.1);
    case "Home":
      return 0;
    case "End":
      return 1;
    default:
      return value;
  }
}

/** Convert a pointer y (in chart units) to a threshold between 0 and 1. */
export function thresholdFromY(y: number, mid: number, amplitude: number): number {
  return clampThreshold((mid - y) / amplitude);
}
