import type { ReactNode } from "react";

/** Loading and error states. While loading, a shimmering placeholder keeps the layout steady. */
export function Status({ loading, error, lines = 3 }: { loading: boolean; error?: Error; lines?: number }) {
  if (loading) return <Skeleton lines={lines} />;
  if (error) {
    return (
      <div className="state-error" role="alert">
        <span className="state-icon" aria-hidden="true">!</span>
        <div>
          <strong>Could not load this data.</strong>
          <p className="muted">{error.message}</p>
        </div>
        <button type="button" className="btn-ghost" onClick={() => window.location.reload()}>
          Try again
        </button>
      </div>
    );
  }
  return null;
}

export function Skeleton({ lines = 3 }: { lines?: number }) {
  return (
    <div className="skeleton" aria-busy="true" aria-label="Loading">
      {Array.from({ length: lines }, (_, i) => (
        <span key={i} className="sk-line" style={{ width: `${92 - ((i * 17) % 40)}%` }} />
      ))}
    </div>
  );
}

/** A friendly empty state for lists and tables with nothing to show. */
export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="state-empty">
      <span className="state-puck" aria-hidden="true" />
      <strong>{title}</strong>
      {children && <p className="muted">{children}</p>}
    </div>
  );
}

/** Whole-page placeholder: a hero block and two cards, shown before the first data arrives. */
export function PageSkeleton({ loading, error }: { loading: boolean; error?: Error }) {
  if (!loading) return <Status loading={false} error={error} />;
  return (
    <div className="page-skeleton" aria-busy="true" aria-label="Loading">
      <div className="sk-hero"><span className="sk-avatar" /><div><span className="sk-line sk-title" /><span className="sk-line" style={{ width: "40%" }} /></div></div>
      <div className="grid-2">
        <div className="card"><Skeleton lines={4} /></div>
        <div className="card"><Skeleton lines={4} /></div>
      </div>
    </div>
  );
}
