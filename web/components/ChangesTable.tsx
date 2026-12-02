"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { api, describeError, type ChangeQuery } from "../lib/api.ts";
import { fmtConf, fmtTime } from "../lib/format.ts";
import type { ChangeSummary, Source } from "../lib/types.ts";
import { Empty, ErrorState, Loading } from "./States.tsx";

const PAGE = 20;

export default function ChangesTable({ compact = false }: { compact?: boolean }) {
  const [sources, setSources] = useState<Source[]>([]);
  const [label, setLabel] = useState("");
  const [status, setStatus] = useState("");
  const [alerted, setAlerted] = useState("");
  const [sourceId, setSourceId] = useState("");
  const [q, setQ] = useState("");
  const [offset, setOffset] = useState(0);
  const [data, setData] = useState<{ items: ChangeSummary[]; total: number } | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => {
    const query: ChangeQuery = { limit: compact ? 8 : PAGE, offset };
    if (label) query.label = label as ChangeQuery["label"];
    if (status) query.status = status;
    if (alerted) query.alerted = alerted === "yes";
    if (sourceId) query.source_id = Number(sourceId);
    if (q) query.q = q;
    setError(null);
    api.changes(query).then(setData).catch((e) => setError(describeError(e)));
  }, [compact, offset, label, status, alerted, sourceId, q]);

  useEffect(() => { load(); }, [load]);
  useEffect(() => { api.sources().then(setSources).catch(() => setSources([])); }, []);

  const reset = (fn: (v: string) => void) => (v: string) => { setOffset(0); fn(v); };
  const urlOf = (id: number) => sources.find((s) => s.id === id)?.url.replace(/^https?:\/\//, "") ?? `source ${id}`;
  const filtered = Boolean(label || status || alerted || sourceId || q);

  return (
    <div>
      {!compact && (
        <form className="filters" role="search" onSubmit={(e) => e.preventDefault()}>
          <label>Label
            <select value={label} onChange={(e) => reset(setLabel)(e.target.value)}>
              <option value="">All (noise included)</option><option value="significant">Significant</option>
              <option value="noise">Noise</option><option value="unjudged">Not judged</option>
            </select>
          </label>
          <label>Status
            <select value={status} onChange={(e) => reset(setStatus)(e.target.value)}>
              <option value="">Any</option><option value="judged">Judged</option><option value="pending_judge">Queued</option>
              <option value="judge_failed">Judge failed</option><option value="prefiltered">Pre-filtered</option>
            </select>
          </label>
          <label>Alerted
            <select value={alerted} onChange={(e) => reset(setAlerted)(e.target.value)}>
              <option value="">Any</option><option value="yes">Alerted</option><option value="no">Not alerted</option>
            </select>
          </label>
          <label>Source
            <select value={sourceId} onChange={(e) => reset(setSourceId)(e.target.value)}>
              <option value="">All sources</option>
              {sources.map((s) => <option key={s.id} value={s.id}>{urlOf(s.id)}</option>)}
            </select>
          </label>
          <label className="grow">Search diff, reason or entry
            <input type="text" value={q} maxLength={200} onChange={(e) => reset(setQ)(e.target.value)} />
          </label>
        </form>
      )}
      {error && <ErrorState title="Could not load changes" message={error} onRetry={load} />}
      {!error && !data && <Loading />}
      {!error && data && data.items.length === 0 && (
        filtered ? <Empty title="Nothing matches these filters.">Noise is never hidden by default; loosen a filter to see more.</Empty>
                 : <Empty title="No tremors yet.">Add a feed to start listening. Every change, including noise, will appear here.</Empty>
      )}
      {!error && data && data.items.length > 0 && (
        <>
          <div className="table-wrap">
            <table>
              <caption className="sr-only">Change history</caption>
              <thead><tr><th>When</th><th>Source</th><th>Entry</th><th>Verdict</th><th>Conf.</th><th>Reason</th></tr></thead>
              <tbody>
                {data.items.map((c) => (
                  <tr key={c.id} className={c.label === "noise" ? "noise" : undefined}>
                    <td className="num"><Link href={`/changes/${c.id}`}>{fmtTime(c.created_at)}</Link></td>
                    <td>{urlOf(c.source_id)}</td>
                    <td className="mono">{c.entry_key || "page"}</td>
                    <td>
                      <span className={`chip ${c.label === "significant" ? "sig" : c.label === "noise" ? "noise" : "unj"}`}>
                        {c.label ?? (c.status === "prefiltered" ? "pre-filtered" : c.status === "judge_failed" ? "judge failed" : "queued")}
                      </span>
                      {c.alerted && <span className="chip sig" style={{ marginLeft: 4 }}>alerted</span>}
                      {c.user_label && <span className="chip" style={{ marginLeft: 4 }}>you: {c.user_label}</span>}
                    </td>
                    <td className="num">{fmtConf(c.confidence)}</td>
                    <td className="soft">{c.reason ?? c.prefilter_reason ?? c.diff_preview.slice(0, 80)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {!compact && (
            <div className="pager">
              <button type="button" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE))}>Previous</button>
              <span className="num soft">{offset + 1}-{Math.min(offset + PAGE, data.total)} of {data.total}</span>
              <button type="button" disabled={offset + PAGE >= data.total} onClick={() => setOffset(offset + PAGE)}>Next</button>
              <a className="btn" href={api.exportUrl()} download="corrections.jsonl">Export corrections (JSONL)</a>
            </div>
          )}
        </>
      )}
    </div>
  );
}
