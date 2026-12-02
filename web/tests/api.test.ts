import assert from "node:assert/strict";
import test from "node:test";
import { ApiError, describeError, errorFromResponse, queryString } from "../lib/api.ts";
import { isMissed, missedCheckLabel } from "../lib/format.ts";

test("422 maps to a validation error with field text", () => {
  const body = JSON.stringify({ detail: [{ loc: ["body", "interval_s"], msg: "Input should be greater than or equal to 60" }] });
  const err = errorFromResponse(422, body);
  assert.ok(err instanceof ApiError);
  assert.equal(err.kind, "validation");
  assert.match(err.message, /interval_s: Input should be greater than or equal to 60/);
});

test("400 maps to blocked, 404 to not_found, 5xx to server", () => {
  assert.equal(errorFromResponse(400, JSON.stringify({ detail: "URL refused: private" })).kind, "blocked");
  assert.equal(errorFromResponse(404, "{}").kind, "not_found");
  assert.equal(errorFromResponse(503, "oops").kind, "server");
  assert.equal(errorFromResponse(418, "").kind, "unknown");
});

test("network errors get a recovery hint", () => {
  assert.match(describeError(new ApiError("network", 0, "x")), /Cannot reach the watcher API/);
  assert.equal(describeError(new ApiError("blocked", 400, "URL refused")), "URL refused");
});

test("query strings skip empty values", () => {
  assert.equal(queryString({}), "");
  assert.equal(queryString({ label: "noise", q: "", limit: 20, alerted: false }), "?label=noise&limit=20&alerted=false");
});

test("missed check wording names the reason", () => {
  assert.equal(isMissed("ok"), false);
  assert.equal(isMissed("robots"), true);
  assert.match(missedCheckLabel(1_700_000_000, "robots", "robots.txt disallows this URL"), /^Missed check .+ · robots\.txt disallows this URL$/);
});
