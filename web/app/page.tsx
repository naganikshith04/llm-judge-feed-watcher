"use client";

import Link from "next/link";
import { useCallback, useEffect, useState, type FormEvent } from "react";
import ChangesTable from "../components/ChangesTable.tsx";
import Marginalia from "../components/Marginalia.tsx";
import { Empty, ErrorState, Loading } from "../components/States.tsx";
import StripChart from "../components/StripChart.tsx";
import { api, describeError } from "../lib/api.ts";
import type { SeriesPoint, Source } from "../lib/types.ts";

function AddSource({ onAdded }: { onAdded: () => void }) {
  const [url, setUrl] = useState("");
  const [kind, setKind] = useState<"feed" | "page">("feed");
  const [goal, setGoal] = useState("");
  const [ack, setAck] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setMsg(null);
    try {
      const src = await api.createSource({ kind, url, goal, owned_ack: ack, interval_s: 3600 });
      await api.runSource(src.id).catch(() => undefined);
      setUrl("");
      onAdded();
    } catch (err) {
      setMsg(describeError(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="form" onSubmit={submit} aria-label="Add a source">
      <label className="grow">URL
        <input type="url" required value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://example.org/feed.xml" />
      </label>
      <label>Kind
        <select value={kind} onChange={(e) => setKind(e.target.value as "feed" | "page")}>
          <option value="feed">RSS/Atom feed</option><option value="page">Page I own</option>
        </select>
      </label>
      <label className="grow">What matters to you?
        <input type="text" maxLength={500} value={goal} onChange={(e) => setGoal(e.target.value)} placeholder="Alert me when pricing changes" />
      </label>
      {kind === "page" && (
        <label className="inline">
          <input type="checkbox" checked={ack} onChange={(e) => setAck(e.target.checked)} />
          I own this page or have permission to check it
        </label>
      )}
      <button className="primary" type="submit" disabled={busy || !url || (kind === "page" && !ack)}>Start listening</button>
      {msg && <p className="error-text" role="alert">{msg}</p>}
    </form>
  );
}

export default function Home() {
  const [sources, setSources] = useState<Source[] | null>(null);
  const [series, setSeries] = useState<Record<number, SeriesPoint[]>>({});
  const [error, setError] = useState<string | null>(null);
  const [threshold, setThreshold] = useState(0.7);
  const [selected, setSelected] = useState<number | null>(null);

  const load = useCallback(async () => {
    setError(null);
    try {
      const list = await api.sources();
      const entries = await Promise.all(list.map(async (s) => [s.id, (await api.series(s.id)).points] as const));
      setSeries(Object.fromEntries(entries));
      setSources(list);
    } catch (e) {
      setError(describeError(e));
    }
  }, []);

  useEffect(() => { void load(); }, [load]);

  return (
    <>
      <h1>Seismograph</h1>
      <p className="soft">Each trace is one source. Spikes are changes the judge called significant; faint dots are noise, kept and never hidden. Drag the dashed line to see what an alert rule would have caught.</p>
      <AddSource onAdded={() => void load()} />
      {error && <ErrorState title="The line is broken" message={error} onRetry={() => void load()} />}
      {!error && sources === null && <Loading />}
      {!error && sources !== null && sources.length === 0 && (
        <Empty title="No tremors yet.">Add a feed to start listening. Feeds and pages you own are checked on a schedule and every change is stored.</Empty>
      )}
      {sources !== null && sources.length > 0 && (
        <div className={`split ${selected !== null ? "open" : ""}`}>
          <div>
            {sources.map((s) => (
              <StripChart key={s.id} source={s} points={series[s.id] ?? []} threshold={threshold}
                onThreshold={setThreshold} onSelect={setSelected} selectedId={selected} />
            ))}
          </div>
          {selected !== null && (
            <div className="panel" role="complementary" aria-label="Change detail">
              <Marginalia id={selected} heading="h3" onClose={() => setSelected(null)} />
            </div>
          )}
        </div>
      )}
      <h2>Recent changes</h2>
      <ChangesTable compact />
      <p><Link href="/changes">Open the full history</Link></p>
    </>
  );
}
