import { memo, useEffect, useMemo, useRef, useState, type KeyboardEvent, type MouseEvent, type PointerEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { CLOSE, M, miss, roundMoney, side } from "../accuracy";
import type { TestedDeal } from "../api";
import { layoutLabels, moneyAxis, nearestDot, type Dot } from "../payValue";

type Row = TestedDeal & { surplus: string };
const LEFT = 46;
const RIGHT = 10;
const TOP = 14;
const BOTTOM = 44;
const REACH = 24;
const TIP_W = 220;
const tick = (t: number) => (t === 0 ? "$0" : `$${t / M}M`);

/** Every tested deal as a dot: what the model said across, what he signed for up. On the line = exactly right. */
export function AccuracyChart({ deals }: { deals: TestedDeal[] }) {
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
  const H = small ? 400 : 540;
  const R = small ? 3.5 : 4.5;
  const plot = useMemo(() => ({ left: LEFT, top: TOP, width: W - LEFT - RIGHT, height: H - TOP - BOTTOM }), [W, H]);
  // One scale for both axes, so the line is where the two are equal.
  const axis = useMemo(() => moneyAxis(Math.max(0, ...deals.flatMap((d) => [Number(d.paid), Number(d.predicted)]))), [deals]);
  const px = (v: number) => plot.left + (v / axis.hi) * plot.width;
  const py = (v: number) => plot.top + (1 - v / axis.hi) * plot.height;
  const dots = useMemo<Dot<Row>[]>(
    () =>
      deals.map((d) => ({
        row: { ...d, surplus: String(miss(d)) },
        x: plot.left + (Number(d.predicted) / axis.hi) * plot.width,
        y: plot.top + (1 - Number(d.paid) / axis.hi) * plot.height,
      })),
    [deals, plot, axis],
  );
  const labels = useMemo(() => layoutLabels(dots, plot, small ? 6 : 16, R), [dots, plot, small, R]);
  // Arrow keys walk from the largest miss on one side to the largest on the other.
  const ranked = useMemo(() => [...dots].sort((a, b) => miss(b.row) - miss(a.row)), [dots]);

  useEffect(() => {
    if (!touch || activeId === null) return;
    const close = (e: globalThis.PointerEvent) => !box.current?.contains(e.target as Node) && setActiveId(null);
    document.addEventListener("pointerdown", close);
    return () => document.removeEventListener("pointerdown", close);
  }, [touch, activeId]);

  const active = dots.find((d) => d.row.contract_id === activeId) ?? null;
  const at = (e: PointerEvent | MouseEvent) => {
    const r = box.current!.getBoundingClientRect();
    return nearestDot(dots, e.clientX - r.left, e.clientY - r.top, REACH);
  };
  const onKeyDown = (e: KeyboardEvent) => {
    if (e.target !== e.currentTarget || ranked.length === 0) return;
    const i = active ? ranked.indexOf(active) : -1;
    const step = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[e.key];
    if (step) {
      const next = i < 0 ? (step > 0 ? 0 : ranked.length - 1) : (i + step + ranked.length) % ranked.length;
      setActiveId(ranked[next].row.contract_id);
    } else if (e.key === "Enter" && active) navigate(`/players/${active.row.player_id}`);
    else if (e.key === "Escape") setActiveId(null);
    else return;
    e.preventDefault();
  };

  const right = plot.left + plot.width;
  const bottom = plot.top + plot.height;
  const end = axis.hi;
  return (
    <div
      className="pv-chart"
      ref={box}
      tabIndex={0}
      role="application"
      aria-label={`Predicted against signed yearly pay for ${dots.length} contracts. Use the arrow keys to go through them, from players who signed for far more than predicted to those who signed for far less, and Enter to open the player.`}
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
      <svg viewBox={`0 0 ${W} ${H}`} aria-hidden="true" onClick={(e) => touch && setActiveId(at(e)?.row.contract_id ?? null)}>
        <polygon
          className="acc-band"
          points={[[0, 0], [0, CLOSE], [end - CLOSE, end], [end, end], [end, end - CLOSE], [CLOSE, 0]].map(([x, y]) => `${px(x)},${py(y)}`).join(" ")}
        />
        {axis.ticks.map((t) => (
          <g key={t}>
            <line className={t === 0 ? "sc-zero" : "sc-grid"} x1={plot.left} x2={right} y1={py(t)} y2={py(t)} />
            {t > 0 && <line className="sc-grid" x1={px(t)} x2={px(t)} y1={plot.top} y2={bottom} />}
            <text className="sc-tick" x={plot.left - 8} y={py(t) + 4} textAnchor="end">{tick(t)}</text>
            <text className="sc-tick" x={px(t)} y={bottom + 17} textAnchor="middle">{tick(t)}</text>
          </g>
        ))}
        <text className="sc-title" x={right} y={H - 6} textAnchor="end">Model said →</text>
        <text className="sc-title" x={plot.left + 8} y={plot.top + 12}>↑ Signed for</text>
        <text className="pv-zone" x={plot.left + 8} y={plot.top + 34}>Signed for more than we said</text>
        <text className="pv-zone" x={right - 8} y={bottom - 12} textAnchor="end">Signed for less</text>
        <line className="pv-even" x1={px(0)} y1={py(0)} x2={px(end)} y2={py(end)} />
        <Dots dots={dots} r={R} />
        {labels.map((l) => (
          <text key={l.id} className="pv-label" x={l.x} y={l.y} textAnchor={l.anchor}>{l.text}</text>
        ))}
        {active && (
          <Link
            to={`/players/${active.row.player_id}`}
            tabIndex={-1}
            onClick={(e) => {
              // A tap that is closer to another dot picks that one instead of opening this one.
              if (touch && at(e) !== active) e.preventDefault();
            }}
          >
            <circle cx={active.x} cy={active.y} r={REACH + 1} fill="transparent" />
            <circle className={`pv-dot pv-active acc-${side(active.row)}`} cx={active.x} cy={active.y} r={R + 2.5} />
          </Link>
        )}
      </svg>
      <div aria-live="polite" aria-atomic="true">
        {active && <Tip dot={active} W={W} H={H} touch={touch} />}
      </div>
    </div>
  );
}

/** Drawn once per layout, not on every hover. */
const Dots = memo(function Dots({ dots, r }: { dots: Dot<Row>[]; r: number }) {
  return (
    <g>
      {dots.map((d) => <circle key={d.row.contract_id} className={`pv-dot acc-${side(d.row)}`} cx={d.x} cy={d.y} r={r} />)}
    </g>
  );
});

const years = (n: number) => (n === 1 ? "1 year" : `${n} years`);

function Tip({ dot, W, H, touch }: { dot: Dot<Row>; W: number; H: number; touch: boolean }) {
  const { row: r, x, y } = dot;
  const left = Math.max(0, Math.min(W - TIP_W, x - TIP_W / 2));
  const place = y > H / 2 ? { top: "auto", bottom: H - y + 16 } : { top: y + 16 };
  const signed = new Date(`${r.signed}T12:00:00`).toLocaleDateString("en-US", { month: "short", year: "numeric" });
  return (
    <div className={`sc-tip pv-tip ${touch ? "touch" : ""}`} style={{ left, width: TIP_W, ...place }}>
      <strong>{r.first_name} {r.last_name}</strong>
      <span className="muted">{[r.position, r.fa_status, `signed ${signed}`].filter(Boolean).join(" · ")}</span>
      <dl>
        <dt>Model said</dt><dd>{roundMoney(r.predicted)}, {years(r.predicted_term)}</dd>
        <dt>Signed for</dt><dd>{roundMoney(r.paid)}, {years(r.term)}</dd>
      </dl>
      {r.paid !== r.cap_hit && <span className="muted small">Bonuses included</span>}
      {touch && <Link to={`/players/${r.player_id}`}>Open player page →</Link>}
    </div>
  );
}
