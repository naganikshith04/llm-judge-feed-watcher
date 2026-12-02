import assert from "node:assert/strict";
import test from "node:test";
import { highlightSegments, quotedTokens } from "../lib/quotes.ts";

test("extracts quoted tokens from a reason", () => {
  assert.deepEqual(quotedTokens('Price moved from "$19" to “$29” and `USD`.'), ["$19", "$29", "USD"]);
  assert.deepEqual(quotedTokens("no quotes here"), []);
});

test("highlights only exact matches", () => {
  const segs = highlightSegments("-Price: $19\n+Price: $29", ["$19", "$29", "$30"]);
  assert.deepEqual(segs.filter((s) => s.hit).map((s) => s.text), ["$19", "$29"]);
  assert.equal(segs.map((s) => s.text).join(""), "-Price: $19\n+Price: $29");
});

test("case differences do not match", () => {
  const segs = highlightSegments("Price changed", ["price"]);
  assert.deepEqual(segs, [{ text: "Price changed", hit: false }]);
});

test("markup in tokens stays inert text", () => {
  const evil = "<img src=x onerror=alert(1)>";
  const segs = highlightSegments(`before ${evil} after`, [evil]);
  assert.equal(segs.length, 3);
  assert.deepEqual(segs[1], { text: evil, hit: true });
  assert.equal(segs.map((s) => s.text).join(""), `before ${evil} after`);
});

test("longest token wins at the same position", () => {
  const segs = highlightSegments("abcd", ["ab", "abcd"]);
  assert.deepEqual(segs, [{ text: "abcd", hit: true }]);
});
