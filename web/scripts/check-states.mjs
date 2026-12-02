// Build-time check: every route has empty and error states, and the palette meets contrast targets.
import { readFileSync, readdirSync, statSync } from "node:fs";
import { join } from "node:path";
import { contrastRatio } from "../lib/contrast.ts";

const root = new URL("..", import.meta.url).pathname.replace(/^\/([A-Za-z]:)/, "$1");
const problems = [];

function pages(dir) {
  const out = [];
  for (const name of readdirSync(dir)) {
    const p = join(dir, name);
    if (statSync(p).isDirectory()) out.push(...pages(p));
    else if (name === "page.tsx") out.push(p);
  }
  return out;
}

for (const file of pages(join(root, "app"))) {
  const src = readFileSync(file, "utf8");
  const usesTable = src.includes("ChangesTable");
  // ChangesTable renders its own empty, loading and error states.
  if (!usesTable && !src.includes("ErrorState")) problems.push(`${file}: missing an error state`);
  if (!usesTable && !src.includes("Empty")) problems.push(`${file}: missing an empty state`);
}

const css = readFileSync(join(root, "app", "globals.css"), "utf8");
const v = (name) => {
  const m = css.match(new RegExp(`--${name}:\\s*(#[0-9A-Fa-f]{6})`));
  if (!m) throw new Error(`missing --${name}`);
  return m[1];
};
const checks = [
  ["ink on bg", contrastRatio(v("ink"), v("bg")), 4.5],
  ["muted on bg", contrastRatio(v("muted"), v("bg")), 3],
  ["ink-soft on surface", contrastRatio(v("ink-soft"), v("surface")), 4.5],
  ["accent on bg", contrastRatio(v("accent"), v("bg")), 4.5],
];
for (const [name, ratio, min] of checks) {
  if (ratio < min) problems.push(`${name} contrast ${ratio.toFixed(2)} is below ${min}`);
}

if (problems.length) {
  console.error(problems.join("\n"));
  process.exit(1);
}
console.log("states and contrast ok");
