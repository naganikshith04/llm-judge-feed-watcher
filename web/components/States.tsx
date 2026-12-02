import type { ReactNode } from "react";

function FlatLine({ pulse, broken }: { pulse?: boolean; broken?: boolean }) {
  return (
    <svg viewBox="0 0 420 40" role="img" aria-label={broken ? "line with a gap" : "flat line"}>
      {broken ? (
        <>
          <line x1="0" y1="20" x2="170" y2="20" className="trace" style={{ strokeDasharray: "none", strokeDashoffset: 0 }} />
          <line x1="170" y1="20" x2="270" y2="20" className="gap" />
          <line x1="270" y1="20" x2="420" y2="20" className="trace" style={{ strokeDasharray: "none", strokeDashoffset: 0 }} />
        </>
      ) : (
        <line x1="0" y1="20" x2="420" y2="20" className={`trace ${pulse ? "pulse" : ""}`} style={{ strokeDasharray: "none", strokeDashoffset: 0 }} />
      )}
    </svg>
  );
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="state">
      <FlatLine pulse />
      <h3>{title}</h3>
      {children && <p className="soft">{children}</p>}
    </div>
  );
}

export function Loading({ label = "Listening…" }: { label?: string }) {
  return (
    <div className="state" role="status" aria-live="polite">
      <svg viewBox="0 0 420 40" aria-hidden="true">
        <path d="M0 20 L420 20" pathLength={1} className="trace" />
      </svg>
      <p className="soft">{label}</p>
      <div className="skeleton" style={{ width: "92%" }} />
      <div className="skeleton" style={{ width: "74%" }} />
      <div className="skeleton" style={{ width: "83%" }} />
    </div>
  );
}

export function ErrorState({ title, message, onRetry }: { title: string; message: string; onRetry?: () => void }) {
  return (
    <div className="state" role="alert">
      <FlatLine broken />
      <div className="error-box">
        <strong>{title}</strong>
        <p className="soft" style={{ margin: "8px 0 0" }}>{message}</p>
        {onRetry && (
          <div className="actions">
            <button type="button" onClick={onRetry}>Try again</button>
          </div>
        )}
      </div>
    </div>
  );
}
