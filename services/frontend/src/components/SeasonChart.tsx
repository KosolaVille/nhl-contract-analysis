import { useEffect, useRef, useState } from "react";
import type { PlayerSeason } from "../api";
import { money, season, toi } from "../format";
import { niceScale, peakIndex, yOf } from "../seasonChart";

// Two small multiples on one season axis: points and GAR have different scales, so each
// gets its own panel (never a second y-axis). One series per panel, so no legend.
const LEFT = 44;
const RIGHT = 12;
const PANEL_H = 120;
const GAP = 48;
const TOP = 36;
const AXIS_H = 40;

interface Panel {
  key: "points" | "gar";
  title: string;
  values: (number | null)[];
  format: (v: number) => string;
}

export function SeasonChart({ seasons, color }: { seasons: PlayerSeason[]; color: string }) {
  const [hover, setHover] = useState<number | null>(null);
  // Drawn at the container's own width, so text keeps its size on a phone.
  const box = useRef<HTMLDivElement>(null);
  const [W, setW] = useState(720);
  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const ro = new ResizeObserver(([e]) => setW(Math.max(280, Math.round(e.contentRect.width))));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  const n = seasons.length;
  const hasGar = seasons.some((s) => s.gar !== null);
  const panels: Panel[] = [
    { key: "points", title: "Points", values: seasons.map((s) => s.points), format: (v) => String(v) },
    ...(hasGar
      ? [{ key: "gar" as const, title: "Goals above replacement (GAR)", values: seasons.map((s) => (s.gar === null ? null : Number(s.gar))), format: (v: number) => v.toFixed(1) }]
      : []),
  ];
  const height = TOP + panels.length * PANEL_H + (panels.length - 1) * GAP + AXIS_H;
  const plotW = W - LEFT - RIGHT;
  const band = plotW / Math.max(n, 1);
  const barW = Math.max(6, Math.min(34, band * 0.62));
  const xMid = (i: number) => LEFT + band * (i + 0.5);
  const h = hover !== null ? seasons[hover] : null;
  // Label every other season when they get crowded.
  const every = band < 26 ? 3 : band < 48 ? 2 : 1;

  return (
    <div className="season-chart" ref={box} onMouseLeave={() => setHover(null)}>
      <svg viewBox={`0 0 ${W} ${height}`} role="group" aria-label={`Points and GAR per season, ${season(seasons[0].season_id)} to ${season(seasons[n - 1].season_id)}`}>
        <defs>
          <pattern id="sc-hatch" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
            <rect width="6" height="6" fill={color} opacity="0.35" />
            <line x1="0" y1="0" x2="0" y2="6" stroke={color} strokeWidth="3" />
          </pattern>
        </defs>
        {hover !== null && <rect className="sc-hover-band" x={LEFT + band * hover} y={TOP - 18} width={band} height={height - TOP + 18 - AXIS_H + 4} rx="6" />}
        {panels.map((p, pi) => {
          const top = TOP + pi * (PANEL_H + GAP);
          const nums = p.values.filter((v): v is number => v !== null);
          const s = niceScale(Math.min(0, ...nums), Math.max(0, ...nums), 5);
          const zero = yOf(0, s, top, PANEL_H);
          const peak = peakIndex(p.values);
          return (
            <g key={p.key}>
              <text className="sc-title" x={LEFT} y={top - 22}>{p.title}</text>
              {s.ticks.map((t) => (
                <g key={t}>
                  <line className={t === 0 ? "sc-zero" : "sc-grid"} x1={LEFT} x2={W - RIGHT} y1={yOf(t, s, top, PANEL_H)} y2={yOf(t, s, top, PANEL_H)} />
                  <text className="sc-tick" x={LEFT - 8} y={yOf(t, s, top, PANEL_H) + 4} textAnchor="end">{t}</text>
                </g>
              ))}
              {p.values.map((v, i) => {
                if (v === null) return null;
                const y = yOf(v, s, top, PANEL_H);
                const up = v >= 0;
                const hgt = Math.max(1, Math.abs(zero - y));
                const r = Math.min(4, barW / 2, hgt);
                const x = xMid(i) - barW / 2;
                // Rounded at the data end only, square on the zero line.
                const d = up
                  ? `M${x},${zero} V${y + r} Q${x},${y} ${x + r},${y} H${x + barW - r} Q${x + barW},${y} ${x + barW},${y + r} V${zero} Z`
                  : `M${x},${zero} V${y - r} Q${x},${y} ${x + r},${y} H${x + barW - r} Q${x + barW},${y} ${x + barW},${y - r} V${zero} Z`;
                const live = seasons[i].in_progress;
                return (
                  <g key={i}>
                    <path d={d} fill={live ? "url(#sc-hatch)" : color} opacity={hover === null || hover === i ? 1 : 0.45} />
                    {(i === peak || live) && (
                      <text className="sc-label" x={xMid(i)} y={up ? y - 6 : y + 14} textAnchor="middle">
                        {p.format(v)}
                      </text>
                    )}
                  </g>
                );
              })}
            </g>
          );
        })}
        {seasons.map((s, i) => (
          <g key={s.season_id}>
            {(i % every === (n - 1) % every) && (
              <text className="sc-tick" x={xMid(i)} y={height - 22} textAnchor="middle">
                {band < 64 ? season(s.season_id).slice(2) : season(s.season_id)}
              </text>
            )}
            {s.in_progress && (
              <text className="sc-tick sc-sofar" x={xMid(i)} y={height - 7} textAnchor="middle">so far</text>
            )}
            <rect
              className="sc-hit"
              x={LEFT + band * i}
              y={0}
              width={band}
              height={height}
              tabIndex={0}
              role="img"
              aria-label={summary(s)}
              onMouseEnter={() => setHover(i)}
              onFocus={() => setHover(i)}
              onBlur={() => setHover(null)}
            />
          </g>
        ))}
      </svg>
      {h && hover !== null && (
        <div
          className="sc-tip"
          style={{ left: `${(xMid(hover) / W) * 100}%`, transform: `translateX(${hover > n / 2 ? "-100%" : "0"})` }}
          role="status"
        >
          <strong>{season(h.season_id)}{h.in_progress ? " (so far)" : ""}</strong>
          <span className="muted">{h.teams ?? "–"}</span>
          <dl>
            <dt>GP</dt><dd>{h.games_played ?? "–"}</dd>
            <dt>G-A-P</dt><dd>{h.goals ?? 0}-{h.assists ?? 0}-{h.points ?? 0}</dd>
            <dt>TOI/GP</dt><dd>{toi(h.toi_per_game_sec)}</dd>
            <dt>GAR</dt><dd>{h.gar === null ? "–" : Number(h.gar).toFixed(1)}</dd>
            <dt>Cap hit</dt><dd>{h.cap_hit ? money(h.cap_hit) : "Not on file"}</dd>
          </dl>
        </div>
      )}
    </div>
  );
}

function summary(s: PlayerSeason): string {
  const gar = s.gar === null ? "" : `, ${Number(s.gar).toFixed(1)} GAR`;
  return `${season(s.season_id)}${s.in_progress ? " so far" : ""}: ${s.games_played ?? 0} games, ${s.points ?? 0} points${gar}`;
}
