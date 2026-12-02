"use client";

import { useCallback, useEffect, useState } from "react";
import { api, describeError } from "../lib/api.ts";
import { fmtConf, fmtTime } from "../lib/format.ts";
import { highlightSegments, quotedTokens } from "../lib/quotes.ts";
import type { ChangeDetail, Label } from "../lib/types.ts";
import { ErrorState, Loading } from "./States.tsx";

function ThumbIcon({ down }: { down?: boolean }) {
  return (
    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" style={down ? { transform: "rotate(180deg)" } : undefined}>
      <path d="M7 11v9H4v-9h3zM7 11l4-8c1.5 0 2.5 1 2.5 2.5V9h5.2c1.2 0 2 1 1.8 2.2l-1.2 7c-.2 1-1 1.8-2 1.8H7" />
    </svg>
  );
}

/** Diff rendered as plain text nodes: added/removed lines are tinted, quoted tokens marked when they match exactly. */
function DiffText({ diff, tokens }: { diff: string; tokens: string[] }) {
  if (!diff) return <p className="soft">No diff stored: this change was recorded without a text delta.</p>;
  return (
    <pre className="diff" aria-label="Diff">
      {diff.split("\n").map((line, i) => (
        <span key={i} className={line.startsWith("+") && !line.startsWith("+++ ") ? "add" : line.startsWith("-") && !line.startsWith("--- ") ? "del" : undefined}>
          {highlightSegments(line, tokens).map((s, j) => (s.hit ? <mark key={j}>{s.text}</mark> : <span key={j}>{s.text}</span>))}
          {"\n"}
        </span>
      ))}
    </pre>
  );
}

export default function Marginalia({ id, onClose, heading = "h2" }: { id: number; onClose?: () => void; heading?: "h2" | "h3" }) {
  const [data, setData] = useState<ChangeDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(() => {
    setError(null);
    api.change(id).then(setData).catch((e) => setError(describeError(e)));
  }, [id]);
  useEffect(() => { setData(null); load(); }, [load]);

  async function correct(label: Label | null) {
    setBusy(true);
    try {
      setData(await api.correct(id, label));
    } catch (e) {
      setError(describeError(e));
    } finally {
      setBusy(false);
    }
  }

  if (error && !data) return <ErrorState title="Could not load this change" message={error} onRetry={load} />;
  if (!data) return <Loading label="Reading the margin notes…" />;

  const tokens = data.reason ? quotedTokens(data.reason) : [];
  const Head = heading;
  const judged = data.label !== null;
  return (
    <article aria-label={`Change ${data.id}`}>
      <div className="chart-head">
        <Head>Change {data.id}</Head>
        {onClose && <button type="button" onClick={onClose}>Close</button>}
      </div>
      <p className="soft small">
        {data.source.url} · {fmtTime(data.created_at)} {data.source.demo && <span className="tag">demo data</span>}
      </p>
      <p className="soft small">Goal: {data.source.goal || "Alert me about substantive changes."}</p>
      {error && <p className="error-text" role="alert">{error}</p>}
      <div className="marginalia">
        <div>
          <DiffText diff={data.diff || ""} tokens={tokens} />
          {data.status === "prefiltered" && <p className="soft small">Pre-filtered, not judged: {data.prefilter_reason}. Kept for the record.</p>}
        </div>
        <aside className="margin-note" aria-label="Judge's margin note">
          <dl>
            <dt>label</dt><dd>{data.label ?? data.status}{data.user_label && ` (you: ${data.user_label})`}</dd>
            <dt>confidence</dt><dd>{fmtConf(data.confidence)}</dd>
            <dt>model</dt><dd>{data.model ?? "n/a"}</dd>
            <dt>prompt</dt><dd>{data.prompt_version ?? "n/a"}</dd>
            <dt>status</dt><dd>{data.status}</dd>
          </dl>
          <p className="reason">{data.reason ?? (judged ? "" : "No judge reasoning yet.")}</p>
          <details>
            <summary>Raw model output</summary>
            <pre className="diff">{data.raw_output ?? "none"}</pre>
          </details>
        </aside>
      </div>
      <h3 style={{ marginTop: 24 }}>Your correction</h3>
      <div className="actions" role="group" aria-label="Correct the verdict">
        <button type="button" disabled={busy || !judged} onClick={() => correct(data.label)} aria-pressed={data.user_label === data.label && judged}>
          <ThumbIcon /> Judge was right
        </button>
        <button type="button" disabled={busy || !judged} onClick={() => correct(data.label === "significant" ? "noise" : "significant")}>
          <ThumbIcon down /> Judge was wrong
        </button>
        <button type="button" disabled={busy} onClick={() => correct("significant")} aria-pressed={data.user_label === "significant"}>Mark as significant</button>
        <button type="button" disabled={busy} onClick={() => correct("noise")} aria-pressed={data.user_label === "noise"}>Mark as noise</button>
        {data.user_label && <button type="button" disabled={busy} onClick={() => correct(null)}>Clear</button>}
      </div>
      <h3>Verdict history</h3>
      {data.verdicts.length === 0 ? (
        <p className="soft">No verdicts yet. {data.status === "pending_judge" ? "Queued for the judge." : ""}</p>
      ) : (
        <div className="table-wrap">
          <table>
            <thead><tr><th>When</th><th>Kind</th><th>Label</th><th>Conf.</th><th>Model</th><th>Prompt</th></tr></thead>
            <tbody>
              {data.verdicts.map((v) => (
                <tr key={v.id}>
                  <td className="num">{fmtTime(v.judged_at)}</td><td>{v.kind}</td><td>{v.label ?? "failed"}</td>
                  <td className="num">{fmtConf(v.confidence)}</td><td className="mono">{v.model}</td><td className="mono">{v.prompt_version}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {data.alerts.length > 0 && (
        <>
          <h3>Alerts fired</h3>
          <ul>{data.alerts.map((a) => <li key={a.id} className="soft">{a.reason}</li>)}</ul>
        </>
      )}
    </article>
  );
}
