import { useRef, type CSSProperties } from "react";
import { moneyShort } from "../format";
import { useOnSeen } from "../motion";
import { puckChart } from "../twentyPucks";

/** How sure the model is: twenty pucks, each an equally likely answer to what he is worth. */
export function TwentyPucks({ value, low, high, capHit }: { value: number; low: number; high: number; capHit: number }) {
  const box = useRef<HTMLDivElement>(null);
  const phase = useOnSeen(box);
  const c = puckChart(value, low, high, capHit);
  if (!c) return null;
  const n = c.columns.length;
  const at = (v: number) => ((v - c.start) / (c.step * n)) * 100;
  const capAt = (c.capColumn / n) * 100;
  return (
    <section className="card">
      <h2>How sure are we?</h2>
      <p className="tp-count">In our model he is worth his pay in {c.atLeast && "at least "}{c.covers} of 20 cases</p>
      <div ref={box} className={`tp tp-${phase}`} style={{ "--n": n } as CSSProperties} aria-hidden="true">
        <div className="tp-columns">
          {c.columns.map((count, i) => (
            <span key={i} className={i >= c.capColumn ? "tp-over" : ""}>
              {Array.from({ length: count }, (_, k) => <i key={k} style={{ animationDelay: `${i * 12 + k * 30}ms` }} />)}
            </span>
          ))}
        </div>
        <span className={`tp-cap ${capAt > 60 ? "flip" : ""}`} style={{ left: `${capAt}%` }}><b>Cap hit {moneyShort(capHit)}</b></span>
      </div>
      <p className="tp-axis" aria-hidden="true">
        <span style={{ left: `${at(value)}%` }}>{moneyShort(value)}</span>
      </p>
      <p className="muted small tp-foot">
        Each puck is an equally likely value; green ones cover his cap hit.{c.atLeast && " They pile up at the highest salary the league allows."}{" "}
        The spread covers how much his play can vary, not everything the model can get wrong.
      </p>
    </section>
  );
}
