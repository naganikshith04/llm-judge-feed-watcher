import assert from "node:assert/strict";
import test from "node:test";
import { bucketPoints, scaleX, signedScore, timeExtent } from "../lib/series.ts";
import type { SeriesPoint } from "../lib/types.ts";

const pt = (id: number, t: number, score: number): SeriesPoint => ({
  id,
  t,
  magnitude: 0.1,
  label: score === 0 ? null : score > 0 ? "significant" : "noise",
  confidence: score === 0 ? null : Math.abs(score),
  score,
  status: score === 0 ? "pending_judge" : "judged",
});

test("signed score follows the label", () => {
  assert.equal(signedScore("significant", 0.8), 0.8);
  assert.equal(signedScore("noise", 0.6), -0.6);
  assert.equal(signedScore(null, null), 0);
});

test("bucketing keeps the strongest point per bucket, like the backend", () => {
  const pts = [pt(1, 100, 0.2), pt(2, 101, -0.9), pt(3, 104, 0.5), pt(4, 200, 0.1)];
  const out = bucketPoints(pts, 50);
  assert.deepEqual(out.map((p) => p.id), [2, 4]);
  assert.equal(bucketPoints(pts, 0), pts);
});

test("time extent and x scale", () => {
  assert.deepEqual(timeExtent([]), [0, 1]);
  const [lo, hi] = timeExtent([pt(1, 10, 0.1), pt(2, 30, 0.1)]);
  assert.deepEqual([lo, hi], [10, 30]);
  assert.equal(scaleX(10, lo, hi, 800), 12);
  assert.equal(scaleX(30, lo, hi, 800), 788);
  const [a, b] = timeExtent([pt(1, 500, 0.1)]);
  assert.ok(a < 500 && b > 500);
});
