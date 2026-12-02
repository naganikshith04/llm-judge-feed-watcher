"use client";

import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Empty, ErrorState, Loading } from "../../components/States.tsx";
import { api, describeError } from "../../lib/api.ts";
import { fmtConf, fmtTime } from "../../lib/format.ts";
import type { Rule } from "../../lib/types.ts";

type AlertItem = Awaited<ReturnType<typeof api.alerts>>["items"][number];

const split = (s: string) => s.split(",").map((x) => x.trim()).filter(Boolean);

export default function RulesPage() {
  const [rules, setRules] = useState<Rule[] | null>(null);
  const [alerts, setAlerts] = useState<AlertItem[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [formError, setFormError] = useState<string | null>(null);
  const [name, setName] = useState("");
  const [label, setLabel] = useState<"significant" | "noise" | "any">("significant");
  const [minConf, setMinConf] = useState("0.7");
  const [include, setInclude] = useState("");
  const [exclude, setExclude] = useState("");
  const [pct, setPct] = useState("");
  const [hybrid, setHybrid] = useState(false);

  const load = useCallback(() => {
    setError(null);
    Promise.all([api.rules(), api.alerts()])
      .then(([r, a]) => { setRules(r); setAlerts(a.items); })
      .catch((e) => setError(describeError(e)));
  }, []);
  useEffect(() => { load(); }, [load]);

  async function create(e: FormEvent) {
    e.preventDefault();
    setFormError(null);
    try {
      await api.createRule({
        name: name || "untitled rule", label, min_confidence: Number(minConf), include: split(include), exclude: split(exclude),
        numeric_pct: pct === "" ? null : Number(pct), hybrid,
      });
      setName(""); setInclude(""); setExclude(""); setPct("");
      load();
    } catch (err) {
      setFormError(describeError(err));
    }
  }

  async function remove(id: number) {
    try { await api.deleteRule(id); load(); } catch (err) { setFormError(describeError(err)); }
  }

  return (
    <>
      <h1>Rules</h1>
      <p className="soft">
        A rule is plain data. In hybrid mode a keyword or numeric match alerts even when the judge says noise, and the alert says which rule fired and why.
      </p>
      <form className="form" onSubmit={create} aria-label="New rule">
        <label className="grow">Name<input type="text" value={name} maxLength={100} onChange={(e) => setName(e.target.value)} /></label>
        <label>Label
          <select value={label} onChange={(e) => setLabel(e.target.value as typeof label)}>
            <option value="significant">Significant</option><option value="noise">Noise</option><option value="any">Any</option>
          </select>
        </label>
        <label>Min confidence<input type="number" min="0" max="1" step="0.01" value={minConf} onChange={(e) => setMinConf(e.target.value)} /></label>
        <label className="grow">Keywords to include (comma separated)<input type="text" value={include} onChange={(e) => setInclude(e.target.value)} /></label>
        <label className="grow">Keywords to exclude<input type="text" value={exclude} onChange={(e) => setExclude(e.target.value)} /></label>
        <label>Number changes by at least %<input type="number" min="0" step="1" value={pct} onChange={(e) => setPct(e.target.value)} /></label>
        <label className="inline"><input type="checkbox" checked={hybrid} onChange={(e) => setHybrid(e.target.checked)} />Hybrid: keywords and numbers alert even if the judge says noise</label>
        <button className="primary" type="submit">Create rule</button>
      </form>
      {formError && <p className="error-text" role="alert">{formError}</p>}
      {error && <ErrorState title="Could not load rules" message={error} onRetry={load} />}
      {!error && rules === null && <Loading />}
      {!error && rules !== null && rules.length === 0 && (
        <Empty title="No rules yet.">Without a rule nothing alerts, but every change is still stored. Drag the threshold on a chart and save it as a rule, or create one above.</Empty>
      )}
      {rules !== null && rules.length > 0 && (
        <div className="table-wrap">
          <table>
            <caption className="sr-only">Alert rules</caption>
            <thead><tr><th>Name</th><th>Scope</th><th>Label</th><th>Min conf.</th><th>Keywords</th><th>Number %</th><th>Mode</th><th /></tr></thead>
            <tbody>
              {rules.map((r) => (
                <tr key={r.id}>
                  <td>{r.name}</td><td>{r.source_id === null ? "global" : `source ${r.source_id}`}</td><td>{r.label}</td>
                  <td className="num">{r.min_confidence.toFixed(2)}</td>
                  <td className="mono">{[...r.include, ...r.exclude.map((x) => `-${x}`)].join(" ") || "none"}</td>
                  <td className="num">{r.numeric_pct ?? "none"}</td><td>{r.hybrid ? "hybrid" : "judge-gated"}</td>
                  <td><button type="button" className="warn" onClick={() => void remove(r.id)}>Delete rule</button></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <h2>Alert feed</h2>
      {alerts !== null && alerts.length === 0 && <Empty title="Quiet so far.">No alert has fired yet. Alerts appear here with the rule that fired.</Empty>}
      {alerts !== null && alerts.length > 0 && (
        <ul>
          {alerts.map((a) => (
            <li key={a.id}><span className="num soft">{fmtTime(a.created_at)}</span> {a.reason} <span className="num soft">(conf {fmtConf(a.confidence)})</span></li>
          ))}
        </ul>
      )}
    </>
  );
}
