import { memo, useEffect, useMemo, useRef, useState, type KeyboardEvent, type MouseEvent, type PointerEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import type { ContractValueRow } from "../api";
import { categoryClass, money, signedMoney } from "../format";
import { useDotMoves } from "../motion";
import { isHighlighted, layoutLabels, moneyAxis, nearestDot, placeDots, type Dot, type Highlight } from "../payValue";

const LEFT = 46;
const RIGHT = 10;
const TOP = 14;
const BOTTOM = 44;
/** How close (px) the pointer must be to a dot to pick it up. */
const REACH = 24;
const TIP_W = 210;

/** Every contract as a dot: cap hit across, model value up. Above the diagonal = worth more than it costs. */
export function PayValueChart({ rows, highlight, view, stale }: {
  rows: ContractValueRow[];
  highlight: Highlight;
  view: string;
  stale?: boolean;
}) {
  // Drawn at the container's own width, so text keeps its size on a phone.
  const box = useRef<HTMLDivElement>(null);
  const [W, setW] = useState(1100);
  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const ro = new ResizeObserver(([e]) => setW(Math.max(280, Math.round(e.contentRect.width))));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  const navigate = useNavigate();
  const [activeId, setActiveId] = useState<number | null>(null);
  // A finger has no hover: the first tap shows the player, the second (or the link) opens the page.
  const [touch, setTouch] = useState(false);

  const small = W < 600;
  const H = small ? 400 : 520;
  const R = small ? 3.5 : 4.5;
  const plot = useMemo(() => ({ left: LEFT, top: TOP, width: W - LEFT - RIGHT, height: H - TOP - BOTTOM }), [W, H]);
  const xAxis = useMemo(() => moneyAxis(Math.max(0, ...rows.map((r) => Number(r.cap_hit)))), [rows]);
  const yAxis = useMemo(() => moneyAxis(Math.max(0, ...rows.map((r) => Number(r.value)))), [rows]);
  const { position, team, category, status } = highlight;
  const filtered = Boolean(position || team || category || status);
  const { lit, dimmed } = useMemo(() => {
    const h = { position, team, category, status };
    const all = placeDots(rows, plot, xAxis.hi, yAxis.hi);
    return { lit: all.filter((d) => isHighlighted(d.row, h)), dimmed: all.filter((d) => !isHighlighted(d.row, h)) };
  }, [rows, plot, xAxis, yAxis, position, team, category, status]);
  const labels = useMemo(
    () => layoutLabels(lit, plot, small ? 6 : filtered ? 24 : 14, R),
    [lit, plot, small, filtered, R],
  );
  // Another view: each dot glides to its new value, so you see who gains and who drops.
  const svg = useDotMoves(rows, lit);
  // Arrow keys walk the highlighted dots from the best contract to the worst.
  const ranked = useMemo(() => [...lit].sort((a, b) => Number(b.row.surplus) - Number(a.row.surplus)), [lit]);

  useEffect(() => {
    if (!touch || activeId === null) return;
    const close = (e: globalThis.PointerEvent) => !box.current?.contains(e.target as Node) && setActiveId(null);
    document.addEventListener("pointerdown", close);
    return () => document.removeEventListener("pointerdown", close);
  }, [touch, activeId]);

  const active = lit.find((d) => d.row.contract_id === activeId) ?? null;
  const pageOf = (d: Dot) => `/players/${d.row.player_id}?view=${view}`;
  const at = (e: PointerEvent | MouseEvent) => {
    const r = box.current!.getBoundingClientRect();
    return nearestDot(lit, e.clientX - r.left, e.clientY - r.top, REACH);
  };
  const onKeyDown = (e: KeyboardEvent) => {
    if (e.target !== e.currentTarget || ranked.length === 0) return;
    const i = active ? ranked.indexOf(active) : -1;
    const step = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[e.key];
    if (step) {
      const next = i < 0 ? (step > 0 ? 0 : ranked.length - 1) : (i + step + ranked.length) % ranked.length;
      setActiveId(ranked[next].row.contract_id);
    } else if (e.key === "Enter" && active) navigate(pageOf(active));
    else if (e.key === "Escape") setActiveId(null);
    else return;
    e.preventDefault();
  };

  // The line where value equals cap hit, up to whichever axis ends first.
  const even = Math.min(xAxis.hi, yAxis.hi);
  const px = (v: number) => plot.left + (v / xAxis.hi) * plot.width;
  const py = (v: number) => plot.top + (1 - v / yAxis.hi) * plot.height;
  const right = plot.left + plot.width;
  const bottom = plot.top + plot.height;
  // The top right corner belongs to the side the line does not end on.
  const corner = `${right},${plot.top}`;

  return (
    <div
      className={`pv-chart ${stale ? "stale" : ""}`}
      ref={box}
      tabIndex={0}
      role="application"
      aria-label={`Cap hit against model value for ${lit.length} contracts. Use the arrow keys to go from the best contract to the worst, Enter to open the player.`}
      onKeyDown={onKeyDown}
      onPointerDown={(e) => setTouch(e.pointerType !== "mouse")}
      onPointerMove={(e) => {
        if (e.pointerType !== "mouse") return;
        setTouch(false);
        setActiveId(at(e)?.row.contract_id ?? null);
      }}
      onPointerLeave={(e) => e.pointerType === "mouse" && setActiveId(null)}
      onBlur={(e) => !touch && !e.currentTarget.contains(e.relatedTarget) && setActiveId(null)}
    >
      <svg
        ref={svg}
        viewBox={`0 0 ${W} ${H}`}
        aria-hidden="true"
        onClick={(e) => touch && setActiveId(at(e)?.row.contract_id ?? null)}
      >
        <polygon className="pv-zone-up" points={`${px(0)},${py(0)} ${px(even)},${py(even)} ${even === xAxis.hi ? corner : ""} ${plot.left},${plot.top}`} />
        <polygon className="pv-zone-down" points={`${px(0)},${py(0)} ${px(even)},${py(even)} ${even === yAxis.hi ? corner : ""} ${right},${bottom}`} />
        {yAxis.ticks.map((t) => (
          <g key={t}>
            <line className={t === 0 ? "sc-zero" : "sc-grid"} x1={plot.left} x2={right} y1={py(t)} y2={py(t)} />
            <text className="sc-tick" x={plot.left - 8} y={py(t) + 4} textAnchor="end">{tick(t)}</text>
          </g>
        ))}
        {xAxis.ticks.map((t) => (
          <g key={t}>
            {t > 0 && <line className="sc-grid" x1={px(t)} x2={px(t)} y1={plot.top} y2={bottom} />}
            <text className="sc-tick" x={px(t)} y={bottom + 17} textAnchor="middle">{tick(t)}</text>
          </g>
        ))}
        <text className="sc-title" x={right} y={H - 6} textAnchor="end">Cap hit →</text>
        <text className="sc-title" x={plot.left + 8} y={plot.top + 12}>↑ Value</text>
        <text className="pv-zone" x={plot.left + 8} y={plot.top + 34}>Worth more than the cap hit</text>
        <text className="pv-zone" x={right - 8} y={bottom - 12} textAnchor="end">Costs more than it is worth</text>
        <line className="pv-even" x1={px(0)} y1={py(0)} x2={px(even)} y2={py(even)} />
        <Dots dots={dimmed} r={R} dim />
        <Dots dots={lit} r={R} />
        {labels.map((l) => (
          <text key={l.id} data-dot-label className="pv-label" x={l.x} y={l.y} textAnchor={l.anchor}>{l.text}</text>
        ))}
        {active && (
          <Link
            to={pageOf(active)}
            tabIndex={-1}
            onClick={(e) => {
              // A tap that is closer to another dot picks that one instead of opening this one.
              if (touch && at(e) !== active) e.preventDefault();
            }}
          >
            <circle cx={active.x} cy={active.y} r={REACH + 1} fill="transparent" />
            <circle className={`pv-dot pv-active ${categoryClass(active.row.category)}`} cx={active.x} cy={active.y} r={R + 2.5} />
          </Link>
        )}
      </svg>
      <div aria-live="polite" aria-atomic="true">
        {active && <Tip dot={active} W={W} H={H} to={pageOf(active)} touch={touch} />}
      </div>
    </div>
  );
}

const tick = (t: number) => (t === 0 ? "$0" : `$${t / 1_000_000}M`);

/** Drawn once per layout, not on every hover. */
const Dots = memo(function Dots({ dots, r, dim }: { dots: Dot[]; r: number; dim?: boolean }) {
  return (
    <g>
      {dots.map((d) => (
        <circle key={d.row.contract_id} data-dot={d.row.contract_id} className={dim ? "pv-dot pv-dim" : `pv-dot ${categoryClass(d.row.category)}`} cx={d.x} cy={d.y} r={r} />
      ))}
    </g>
  );
});

function Tip({ dot, W, H, to, touch }: { dot: Dot; W: number; H: number; to: string; touch: boolean }) {
  const { row: r, x, y } = dot;
  const left = Math.max(0, Math.min(W - TIP_W, x - TIP_W / 2));
  const place = y > H / 2 ? { top: "auto", bottom: H - y + 16 } : { top: y + 16 };
  return (
    <div className={`sc-tip pv-tip ${touch ? "touch" : ""}`} style={{ left, width: TIP_W, ...place }}>
      <strong>{r.first_name} {r.last_name}</strong>
      <span className="muted">{[r.position, r.team_abbrev].filter(Boolean).join(" · ")}</span>
      <dl>
        <dt>Cap hit</dt><dd>{money(r.cap_hit)}</dd>
        <dt>Value</dt><dd>{money(r.value)}</dd>
        <dt>Surplus</dt><dd>{signedMoney(r.surplus)}</dd>
      </dl>
      <span className={`pv-tip-cat ${categoryClass(r.category)}`}><span className="pv-key" aria-hidden="true" />{r.category}</span>
      {touch && <Link to={to}>Open player page →</Link>}
    </div>
  );
}
