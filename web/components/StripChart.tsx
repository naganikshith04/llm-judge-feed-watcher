"use client";

import { useRef, useState, type KeyboardEvent, type PointerEvent } from "react";
import { api, describeError } from "../lib/api.ts";
import { fmtTime, isMissed, missedCheckLabel } from "../lib/format.ts";
import { isUnjudged, scaleX, timeExtent } from "../lib/series.ts";
import { clampThreshold, countAlerts, nudgeThreshold, thresholdFromY } from "../lib/threshold.ts";
import type { SeriesPoint, Source } from "../lib/types.ts";
import { Empty } from "./States.tsx";

const W = 800;
const H = 170;
const MID = 90;
const AMP = 70;

interface Props {
  source: Source;
  points: SeriesPoint[];
  threshold: number;
  onThreshold: (t: number) => void;
  onSelect: (changeId: number) => void;
  selectedId: number | null;
}

export default function StripChart({ source, points, threshold, onThreshold, onSelect, selectedId }: Props) {
  const svgRef = useRef<SVGSVGElement>(null);
  const dragging = useRef(false);
  const [saved, setSaved] = useState<string | null>(null);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [lo, hi] = timeExtent(points);
  const alerts = countAlerts(points, threshold);
  const yOf = (score: number) => MID - score * AMP;
  const ty = MID - threshold * AMP;
  const check = source.last_check;
  const missed = check !== null && isMissed(check.outcome);

  function setFromPointer(e: PointerEvent<SVGElement>) {
    const svg = svgRef.current;
    if (!svg) return;
    const rect = svg.getBoundingClientRect();
    const y = ((e.clientY - rect.top) / rect.height) * H;
    onThreshold(thresholdFromY(y, MID, AMP));
  }

  function onKey(e: KeyboardEvent<SVGGElement>) {
    const next = nudgeThreshold(threshold, e.key, e.shiftKey);
    if (next !== threshold) {
      e.preventDefault();
      onThreshold(next);
    }
  }

  async function saveRule() {
    setSaved(null);
    setSaveError(null);
    try {
      await api.createRule({
        name: `${source.url.replace(/^https?:\/\//, "").slice(0, 40)} min confidence ${threshold.toFixed(2)}`,
        source_id: source.id,
        label: "significant",
        min_confidence: clampThreshold(threshold),
      });
      setSaved(`Saved rule: significant at confidence ${threshold.toFixed(2)} or higher.`);
    } catch (err) {
      setSaveError(describeError(err));
    }
  }

  const empty = points.length === 0;

  return (
    <section className="chart" id={`source-${source.id}`} aria-labelledby={`chart-title-${source.id}`}>
      <div className="chart-head">
        <div>
          <h3 id={`chart-title-${source.id}`}>
            {source.url.replace(/^https?:\/\//, "")} {source.demo && <span className="tag">demo data</span>}
          </h3>
          <p className="soft small" style={{ margin: 0 }}>Goal: {source.goal || "Alert me about substantive changes."}</p>
        </div>
        <p className="counter" aria-live="polite" style={{ margin: 0 }}>
          <b>{alerts}</b> alerts would have fired in this window
        </p>
      </div>
      {empty && !missed ? (
        <Empty title="No tremors yet.">Add a feed to start listening. This source has stored no changes.</Empty>
      ) : (
        <div className="svg-wrap">
          <svg ref={svgRef} className="strip" viewBox={`0 0 ${W} ${H}`} role="group" aria-label={`Significance over time for ${source.url}`}>
            <line className="axis" x1="0" x2={W} y1={MID} y2={MID} />
            <text className="axis-label" x="2" y={yOf(1) + 4}>+1.0 significant</text>
            <text className="axis-label" x="2" y={yOf(-1) - 2}>-1.0 noise</text>
            <path className="trace" pathLength={1} d={`M0 ${MID} L${W} ${MID}`} />
            {points.map((p) => {
              const x = scaleX(p.t, lo, hi, W);
              const label = `${p.status === "judged" ? p.label : p.status} change ${p.id} at ${fmtTime(p.t)}`;
              const sel = p.id === selectedId;
              if (p.label === "significant" && p.confidence !== null) {
                const dim = p.confidence < threshold;
                return (
                  <g key={p.id} className="hit" role="button" tabIndex={0} aria-label={`${label}, confidence ${p.confidence.toFixed(2)}`}
                    onClick={() => onSelect(p.id)} onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && onSelect(p.id)}>
                    <line x1={x} x2={x} y1={MID} y2={yOf(p.score)} stroke="transparent" strokeWidth={12} />
                    <line className={`spike ${dim ? "dim" : ""}`} x1={x} x2={x} y1={MID} y2={yOf(p.score)} strokeWidth={sel ? 4 : undefined} />
                  </g>
                );
              }
              if (isUnjudged(p)) {
                return (
                  <g key={p.id} className="hit" role="button" tabIndex={0} aria-label={`${label}, not judged yet`}
                    onClick={() => onSelect(p.id)} onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && onSelect(p.id)}>
                    <circle className="unjudged" cx={x} cy={MID} r={sel ? 7 : 5} />
                  </g>
                );
              }
              if (p.label === "noise") {
                return <circle key={p.id} className="noise-dot hit" cx={x} cy={yOf(p.score)} r={sel ? 5 : 3} onClick={() => onSelect(p.id)} />;
              }
              return <line key={p.id} className="pre-tick hit" x1={x} x2={x} y1={MID - 4} y2={MID + 4} onClick={() => onSelect(p.id)} />;
            })}
            {missed && check && (
              <g>
                <line className="gap" x1={W * 0.62} x2={W - 12} y1={MID} y2={MID} />
                <text className="gap-label" x={W * 0.62} y={MID - 8}>{missedCheckLabel(check.fetched_at, check.outcome, check.detail)}</text>
              </g>
            )}
            <g
              role="slider"
              tabIndex={0}
              aria-label="Alert threshold: minimum confidence"
              aria-valuemin={0}
              aria-valuemax={1}
              aria-valuenow={threshold}
              aria-valuetext={`confidence ${threshold.toFixed(2)}`}
              aria-orientation="vertical"
              onKeyDown={onKey}
            >
              <line className="thresh-line" x1="0" x2={W} y1={ty} y2={ty} />
              <circle className="thresh-handle" cx={W - 10} cy={ty} r={6} />
              <text className="axis-label" x={W - 24} y={ty - 8} textAnchor="end">{threshold.toFixed(2)}</text>
              <rect
                x="0" y={ty - 10} width={W} height="20" fill="transparent" style={{ cursor: "ns-resize", touchAction: "none" }}
                onPointerDown={(e) => { dragging.current = true; (e.target as Element).setPointerCapture(e.pointerId); setFromPointer(e); }}
                onPointerMove={(e) => { if (dragging.current) setFromPointer(e); }}
                onPointerUp={() => { dragging.current = false; }}
              />
            </g>
          </svg>
        </div>
      )}
      <div className="actions">
        <button type="button" onClick={saveRule} disabled={threshold <= 0}>Save as rule</button>
        <span className="soft small" style={{ alignSelf: "center" }}>
          {points.length} {points.length === 1 ? "change" : "changes"} in window. Arrow keys nudge the line, Shift for bigger steps.
        </span>
      </div>
      {saved && <p className="soft small" role="status">{saved}</p>}
      {saveError && <p className="error-text small" role="alert">{saveError}</p>}
    </section>
  );
}
