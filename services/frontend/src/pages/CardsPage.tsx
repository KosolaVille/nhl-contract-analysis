import { useCallback, useEffect, useMemo, useRef, useState, type CSSProperties, type PointerEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { getCached, useApi, type PlayerCard as Card, type Team } from "../api";
import { sortCards, type CardSort } from "../cards";
import { PlayerCard } from "../components/PlayerCard";
import { Empty, Status } from "../components/Status";

const SORTS: { id: CardSort; label: string }[] = [
  { id: "points", label: "Most points" },
  { id: "value", label: "Best value" },
  { id: "cap", label: "Highest cap hit" },
  { id: "name", label: "Name" },
  { id: "number", label: "Jersey number" },
];
const WINDOW = 3; // cards drawn on each side of the one in view

/** Every current player as a card, in a deck you swipe, drag or arrow through. */
export function CardsPage() {
  const [params, setParams] = useSearchParams();
  const team = params.get("team") ?? "";
  const pos = params.get("pos") ?? "";
  const sort = (SORTS.find((s) => s.id === params.get("sort"))?.id ?? "points") as CardSort;
  const at = Number(params.get("at")) || null;

  const all = useApi("cards", () => getCached<Card[]>("/cards"));
  const teams = useApi("teams", () => getCached<Team[]>("/teams"));

  const deck = useMemo(() => {
    const rows = (all.data ?? []).filter(
      (c) =>
        (!team || c.current_team_abbrev === team) &&
        (!pos || (pos === "F" ? ["C", "L", "R"].includes(c.position ?? "") : c.position === pos)),
    );
    return sortCards(rows, sort);
  }, [all.data, team, pos, sort]);

  const [index, setIndex] = useState(0);
  const [flipped, setFlipped] = useState(false);
  // A new deck (data loaded, filter or order changed) opens at the player named in the URL
  // (?at=, from "View card"), otherwise at the top.
  useEffect(() => {
    if (!deck.length) return;
    const i = at ? deck.findIndex((c) => c.player_id === at) : -1;
    setIndex(i >= 0 ? i : 0);
    setFlipped(false);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [deck]);

  const go = useCallback(
    (i: number) => {
      if (!deck.length) return;
      setIndex(Math.max(0, Math.min(deck.length - 1, i)));
      setFlipped(false);
    },
    [deck],
  );

  // Once the deck stops moving (scrubbing fires many steps), remember the card in the URL and
  // let the nearby cards look up their photos.
  const [settled, setSettled] = useState(-1);
  useEffect(() => {
    const t = setTimeout(() => {
      setSettled(index);
      const id = deck[index]?.player_id;
      if (!id) return;
      setParams(
        (prev) => {
          if (prev.get("at") === String(id)) return prev;
          const p = new URLSearchParams(prev);
          p.set("at", String(id));
          return p;
        },
        { replace: true, preventScrollReset: true },
      );
    }, 250);
    return () => clearTimeout(t);
  }, [index, deck, setParams]);

  const setFilter = (key: string, value: string) => {
    const p = new URLSearchParams(params);
    if (value) p.set(key, value);
    else p.delete(key);
    p.delete("at");
    setParams(p, { replace: true, preventScrollReset: true });
  };

  // Arrow keys move through the deck unless the visitor is typing.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.target as HTMLElement).closest("input, textarea, select")) return;
      if (e.key === "ArrowRight") go(index + 1);
      else if (e.key === "ArrowLeft") go(index - 1);
      else return;
      e.preventDefault();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [go, index]);

  // Drag or swipe: the deck follows the pointer, and a long enough pull moves one card.
  const stage = useRef<HTMLDivElement>(null);
  const drag = useRef<{ x: number; id: number; moved: boolean } | null>(null);
  const onDown = (e: PointerEvent<HTMLDivElement>) => {
    if (e.button !== 0) return;
    drag.current = { x: e.clientX, id: e.pointerId, moved: false };
  };
  const onMove = (e: PointerEvent<HTMLDivElement>) => {
    const d = drag.current;
    if (!d || d.id !== e.pointerId || !stage.current) return;
    const dx = e.clientX - d.x;
    if (!d.moved && Math.abs(dx) > 8) {
      d.moved = true;
      stage.current.setPointerCapture(e.pointerId);
      stage.current.classList.add("is-dragging");
    }
    if (d.moved) stage.current.style.setProperty("--drag", `${dx}px`);
  };
  const onUp = (e: PointerEvent<HTMLDivElement>) => {
    const d = drag.current;
    drag.current = null;
    if (!d || !stage.current) return;
    stage.current.classList.remove("is-dragging");
    stage.current.style.setProperty("--drag", "0px");
    if (!d.moved) return;
    const dx = e.clientX - d.x;
    const w = stage.current.querySelector(".deck-slot")?.getBoundingClientRect().width ?? 300;
    const steps = Math.round(-dx / (w * 0.55));
    if (steps) go(index + Math.max(-5, Math.min(5, steps)));
    // A drag is not a click: keep the card from flipping when the pointer is released on it.
    const stop = (ev: Event) => ev.stopPropagation();
    window.addEventListener("click", stop, { capture: true, once: true });
    setTimeout(() => window.removeEventListener("click", stop, { capture: true }), 0);
  };

  const current = deck[index];
  const slots = [];
  for (let off = -WINDOW; off <= WINDOW; off++) {
    const c = deck[index + off];
    if (!c) continue;
    slots.push(
      <div
        key={c.player_id}
        className={`deck-slot ${off ? "is-side" : ""}`}
        style={{ "--off": off, "--abs": Math.abs(off) } as CSSProperties}
        onClick={off ? () => go(index + off) : undefined}
        aria-hidden={off !== 0}
      >
        <PlayerCard
          card={c}
          live={off === 0}
          load={Math.abs(off) <= 2 && settled === index}
          flipped={off === 0 ? flipped : false}
          onFlip={off === 0 ? setFlipped : undefined}
        />
      </div>,
    );
  }

  return (
    <div className="deck-page">
      <header className="page-head">
        <div>
          <h1>Player cards</h1>
          <p className="muted">Every NHL player as a card. Swipe or use the arrows, and tap a card to flip it. Bargain contracts get the gold foil.</p>
        </div>
        <div className="filters">
          <select aria-label="Team" value={team} onChange={(e) => setFilter("team", e.target.value)}>
            <option value="">All teams</option>
            {teams.data?.map((t) => <option key={t.team_abbrev} value={t.team_abbrev}>{t.name}</option>)}
          </select>
          <select aria-label="Position" value={pos} onChange={(e) => setFilter("pos", e.target.value)}>
            <option value="">All positions</option>
            <option value="F">Forwards</option>
            <option value="D">Defense</option>
            <option value="G">Goalies</option>
          </select>
          <select aria-label="Order" value={sort} onChange={(e) => setFilter("sort", e.target.value === "points" ? "" : e.target.value)}>
            {SORTS.map((s) => <option key={s.id} value={s.id}>{s.label}</option>)}
          </select>
        </div>
      </header>

      <Status loading={all.loading} error={all.error} lines={6} />
      {all.data && deck.length === 0 && <Empty title="No cards match">Try another team or position.</Empty>}
      {current && (
        <>
          <div
            ref={stage}
            className="deck-stage"
            onPointerDown={onDown}
            onPointerMove={onMove}
            onPointerUp={onUp}
            onPointerCancel={onUp}
            role="region"
            aria-roledescription="card deck"
            aria-label={`Card ${index + 1} of ${deck.length}: ${current.first_name} ${current.last_name}`}
          >
            {slots}
          </div>
          <div className="deck-controls">
            <button type="button" className="deck-btn" onClick={() => go(index - 1)} disabled={index === 0} aria-label="Previous card">‹</button>
            <span className="deck-count" aria-live="polite"><strong>{index + 1}</strong> / {deck.length}</span>
            <button type="button" className="deck-btn" onClick={() => go(index + 1)} disabled={index === deck.length - 1} aria-label="Next card">›</button>
          </div>
          {deck.length > 1 && (
            <input
              className="deck-scrub"
              type="range"
              min={0}
              max={deck.length - 1}
              value={index}
              onChange={(e) => go(Number(e.target.value))}
              aria-label="Jump through the deck"
            />
          )}
          <p className="deck-hint">
            <span className="for-mouse"><kbd>←</kbd> <kbd>→</kbd> to browse · click the card to flip</span>
            <span className="for-touch">Swipe to browse · tap the card to flip</span>
          </p>
          <div className="deck-actions">
            <button type="button" className="btn-ghost" onClick={() => go(Math.floor(Math.random() * deck.length))}>Shuffle</button>
            <Link className="btn-link" to={`/compare?ids=${current.player_id}`}>Compare {current.last_name}</Link>
            <Link className="btn-link" to={`/players/${current.player_id}`}>Player page</Link>
          </div>
        </>
      )}
    </div>
  );
}
