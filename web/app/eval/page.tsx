"use client";

import { useCallback, useEffect, useState } from "react";
import { Empty, ErrorState, Loading } from "../../components/States.tsx";
import { api, describeError } from "../../lib/api.ts";
import { fmtPct } from "../../lib/format.ts";
import type { EvalResult, MethodSummary } from "../../lib/types.ts";

function row(name: string, s: MethodSummary) {
  const ci = (v: number, c: number[]) => `${fmtPct(v)} [${fmtPct(c[0])}, ${fmtPct(c[1])}]`;
  return (
    <tr key={name}>
      <td>{name}</td><td className="num">{ci(s.precision, s.ci.precision)}</td><td className="num">{ci(s.recall, s.ci.recall)}</td>
      <td className="num">{fmtPct(s.f1)}</td><td className="num">{ci(s.false_alert_rate, s.ci.false_alert_rate)}</td>
    </tr>
  );
}

export default function EvalPage() {
  const [results, setResults] = useState<EvalResult[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const load = useCallback(() => {
    setError(null);
    api.evalResults().then((r) => setResults(r.results)).catch((e) => setError(describeError(e)));
  }, []);
  useEffect(() => { load(); }, [load]);

  return (
    <>
      <h1>Judge evaluation</h1>
      <p className="soft">
        These are the committed results of the offline harness on the held-out split. They are indicative only (n=40, one person&apos;s labels). Nothing here is computed in the browser.
      </p>
      {error && <ErrorState title="Could not load results" message={error} onRetry={load} />}
      {!error && results === null && <Loading />}
      {!error && results !== null && results.length === 0 && (
        <Empty title="No results committed yet.">Pull a model and run the eval command from the README. The numbers appear here after the first real run.</Empty>
      )}
      {results?.map((r) => (
        <section key={r.file} aria-label={`${r.model} results`}>
          <h2>{r.model} <span className="muted small">prompt {r.prompt_version}</span></h2>
          <p className="soft small">Ollama {r.ollama_version} · {r.n} items × {r.runs} runs · agreement {fmtPct(r.agreement)} · judge failures {r.judge_failures}</p>
          <div className="table-wrap">
            <table>
              <thead><tr><th>Method</th><th>Precision</th><th>Recall</th><th>F1</th><th>False-alert rate</th></tr></thead>
              <tbody>
                {row("LLM judge", r.judge)}
                {Object.entries(r.baselines).map(([k, v]) => row(k.replaceAll("_", " "), v))}
              </tbody>
            </table>
          </div>
          <h3 style={{ marginTop: 16 }}>Confusion matrix per category</h3>
          <div className="table-wrap">
            <table>
              <thead><tr><th>Category</th><th>TP</th><th>FP</th><th>FN</th><th>TN</th></tr></thead>
              <tbody>
                {Object.entries(r.per_category).map(([cat, c]) => (
                  <tr key={cat}><td>{cat}</td><td className="num">{c.tp}</td><td className="num">{c.fp}</td><td className="num">{c.fn}</td><td className="num">{c.tn}</td></tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      ))}
      <h2 id="ollama-setup">Fixing &quot;Judge offline&quot;</h2>
      <ol>
        <li>Install Ollama and start it: <code>ollama serve</code>.</li>
        <li>Pull the model the watcher is configured for: <code>ollama pull llama3.1:8b</code> (or set <code>WATCHER_MODEL</code>).</li>
        <li>Check that <code>OLLAMA_HOST</code> points at the daemon (default <code>http://127.0.0.1:11434</code>).</li>
        <li>Queued changes are retried with backoff and judged automatically. Nothing is lost while the judge is offline.</li>
      </ol>
    </>
  );
}
