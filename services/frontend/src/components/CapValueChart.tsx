import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { closeAxis, leaguePerDollar, lineInside, perDollarText, type TeamCapValue } from "../capValue";
import { moneyShort, signedMoneyShort } from "../format";
import { TeamLogo } from "./TeamLogo";

const LEFT = 50;
const RIGHT = 22;
const TOP = 14;
const BOTTOM = 44;
const TIP_W = 220;

/** Every team as its logo: cap hits across, what the players are worth up. */
export function CapValueChart({ rows, names, logos }: {
  rows: TeamCapValue[];
  names: Map<string, string>;
  logos: Map<string, string | null>;
}) {
  const box = useRef<HTMLDivElement>(null);
  const [W, setW] = useState(1100);
  const [active, setActive] = useState<string | null>(null);
  const [touch, setTouch] = useState(false);
  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const ro = new ResizeObserver(([e]) => setW(Math.max(280, Math.round(e.contentRect.width))));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  useEffect(() => {
    if (!touch || active === null) return;
    const close = (e: PointerEvent) => !box.current?.contains(e.target as Node) && setActive(null);
    document.addEventListener("pointerdown", close);
    return () => document.removeEventListener("pointerdown", close);
  }, [touch, active]);

  const small = W < 600;
  const H = small ? 420 : 540;
  const right = W - RIGHT;
  const bottom = H - BOTTOM;
  const x = closeAxis(rows.map((r) => r.paid), small ? 5 : 10);
  const y = closeAxis(rows.map((r) => r.worth), small ? 7 : 8);
  const px = (v: number) => LEFT + ((v - x.lo) / (x.hi - x.lo)) * (right - LEFT);
  const py = (v: number) => bottom - ((v - y.lo) / (y.hi - y.lo)) * (bottom - TOP);
  const league = leaguePerDollar(rows);
  const average = lineInside(league, x, y);
  const even = lineInside(1, x, y);
  const shown = rows.find((r) => r.team === active);

  return (
    <div className="pv-chart cv-chart" ref={box} onPointerLeave={(e) => e.pointerType === "mouse" && setActive(null)}>
      <svg viewBox={`0 0 ${W} ${H}`} aria-hidden="true">
        {average && (
          <polygon
            className="pv-zone-up"
            points={`${px(average.x1)},${py(average.y1)} ${px(average.x2)},${py(average.y2)} ${average.x2 === x.hi ? `${right},${TOP}` : ""} ${LEFT},${TOP} ${average.x1 === x.lo ? "" : `${LEFT},${bottom}`}`}
          />
        )}
        {y.ticks.map((t) => (
          <g key={t}>
            <line className="sc-grid" x1={LEFT} x2={right} y1={py(t)} y2={py(t)} />
            <text className="sc-tick" x={LEFT - 8} y={py(t) + 4} textAnchor="end">{moneyShort(t)}</text>
          </g>
        ))}
        {x.ticks.map((t) => (
          <g key={t}>
            <line className="sc-grid" x1={px(t)} x2={px(t)} y1={TOP} y2={bottom} />
            <text className="sc-tick" x={px(t)} y={bottom + 17} textAnchor="middle">{moneyShort(t)}</text>
          </g>
        ))}
        {even && (
          <>
            <line className="cv-one" x1={px(even.x1)} y1={py(even.y1)} x2={px(even.x2)} y2={py(even.y2)} />
            <text className="pv-zone cv-one-label" x={px(even.x2) - 6} y={py(even.y2) + (small ? 36 : 22)} textAnchor="end">$1 for $1</text>
          </>
        )}
        {average && <line className="pv-even" x1={px(average.x1)} y1={py(average.y1)} x2={px(average.x2)} y2={py(average.y2)} />}
        <text className="sc-title" x={right} y={H - 6} textAnchor="end">Cap hits →</text>
        <text className="sc-title" x={LEFT + 8} y={TOP + 12}>↑ Worth</text>
        <text className="pv-zone" x={LEFT + 8} y={TOP + 32}>{small ? "Above average" : "More than average for the money"}</text>
        <text className="pv-zone" x={right - 8} y={bottom - 12} textAnchor="end">{small ? "Below average" : "Less than average for the money"}</text>
      </svg>
      {rows.map((r) => (
        <Link
          key={r.team}
          to={`/teams/${r.team}`}
          className={`cv-team ${active === r.team ? "is-active" : ""}`}
          style={{ left: px(r.paid), top: py(r.worth) }}
          aria-label={`${names.get(r.team) ?? r.team}: ${perDollarText(r.perDollar)} of play for each dollar, number ${r.rank} of ${rows.length}. Cap hits ${moneyShort(r.paid)}, worth ${moneyShort(r.worth)}`}
          onPointerDown={(e) => setTouch(e.pointerType !== "mouse")}
          onPointerEnter={(e) => e.pointerType === "mouse" && (setTouch(false), setActive(r.team))}
          onFocus={(e) => e.currentTarget.matches(":focus-visible") && setActive(r.team)}
          onBlur={() => !touch && setActive(null)}
          onClick={(e) => {
            // A finger has no hover: the first tap shows the numbers, the second opens the team.
            if (touch && active !== r.team) {
              e.preventDefault();
              setActive(r.team);
            }
          }}
        >
          <TeamLogo abbrev={r.team} url={logos.get(r.team) ?? null} className="cv-logo" onDark />
        </Link>
      ))}
      {shown && (
        <div
          className="sc-tip"
          style={{
            width: TIP_W,
            left: Math.max(0, Math.min(W - TIP_W, px(shown.paid) - TIP_W / 2)),
            ...(py(shown.worth) > H / 2 ? { top: "auto", bottom: H - py(shown.worth) + 22 } : { top: py(shown.worth) + 22 }),
          }}
        >
          <strong>{names.get(shown.team) ?? shown.team}</strong>
          <span className="muted">#{shown.rank} of {rows.length}</span>
          <dl>
            <dt>For each $1</dt><dd>{perDollarText(shown.perDollar)}</dd>
            <dt>Cap hits</dt><dd>{moneyShort(shown.paid)}</dd>
            <dt>Worth</dt><dd>{moneyShort(shown.worth)}</dd>
            <dt>Surplus</dt><dd>{signedMoneyShort(shown.surplus)}</dd>
          </dl>
          {touch && <span className="muted">Tap again to open the team</span>}
        </div>
      )}
    </div>
  );
}
