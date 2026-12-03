import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { clampThreshold, countAlerts, nudgeThreshold, thresholdFromY } from "../lib/threshold.ts";

interface Case {
  name: string;
  threshold: number;
  points: { status: string; label: string | null; confidence: number | null }[];
  expected: number;
}

function loadVectors(): { cases: Case[] } {
  // Prefer the shared fixture; fall back to the in-web copy when web/ is used on its own.
  for (const rel of ["../../shared/threshold_vectors.json", "./fixtures/threshold_vectors.json"]) {
    try {
      return JSON.parse(readFileSync(new URL(rel, import.meta.url), "utf8")) as { cases: Case[] };
    } catch (err) {
      if ((err as NodeJS.ErrnoException).code !== "ENOENT") throw err;
    }
  }
  throw new Error("threshold_vectors.json not found");
}

const vectors = loadVectors();

for (const c of vectors.cases) {
  test(`shared vector: ${c.name}`, () => {
    assert.equal(countAlerts(c.points, c.threshold), c.expected);
  });
}

test("keyboard nudging clamps and rounds", () => {
  assert.equal(nudgeThreshold(0.5, "ArrowUp", false), 0.51);
  assert.equal(nudgeThreshold(0.5, "ArrowDown", true), 0.45);
  assert.equal(nudgeThreshold(0.99, "ArrowRight", true), 1);
  assert.equal(nudgeThreshold(0.01, "ArrowLeft", true), 0);
  assert.equal(nudgeThreshold(0.4, "Home", false), 0);
  assert.equal(nudgeThreshold(0.4, "End", false), 1);
  assert.equal(nudgeThreshold(0.4, "a", false), 0.4);
});

test("pointer y maps to a clamped threshold", () => {
  assert.equal(thresholdFromY(20, 90, 70), 1);
  assert.equal(thresholdFromY(90, 90, 70), 0);
  assert.equal(thresholdFromY(55, 90, 70), 0.5);
  assert.equal(thresholdFromY(500, 90, 70), 0);
  assert.equal(clampThreshold(Number.NaN), 0);
});

test("counter handles 600 points", () => {
  const pts = Array.from({ length: 600 }, (_, i) => ({
    status: "judged",
    label: i % 2 === 0 ? "significant" : "noise",
    confidence: (i % 100) / 100,
  }));
  assert.equal(countAlerts(pts, 0.5), 150);
});
