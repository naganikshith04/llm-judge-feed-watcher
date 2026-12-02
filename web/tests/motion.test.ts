import assert from "node:assert/strict";
import test from "node:test";
import { contrastRatio } from "../lib/contrast.ts";
import { motionMode } from "../lib/motion.ts";

test("reduced motion yields static mode", () => {
  assert.equal(motionMode(true), "static");
  assert.equal(motionMode(false), "animated");
});

test("palette contrast", () => {
  assert.ok(contrastRatio("#E4ECF3", "#04060D") >= 4.5);
  assert.ok(contrastRatio("#6A8AA6", "#04060D") >= 3);
  assert.ok(Math.abs(contrastRatio("#000000", "#FFFFFF") - 21) < 0.01);
});
