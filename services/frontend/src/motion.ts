import { useEffect, useLayoutEffect, useRef, useState, type RefObject } from "react";

/** Site-wide rule for motion: it shows a change in the data, once, in under half a second. */
export const reducedMotion = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;

/**
 * How far each kept row has to travel, in px (old place minus new place), and which rows are new.
 * `limit` keeps a row that comes from far away inside the table, so nothing scrolls while it moves.
 */
export function rowMoves(prev: ReadonlyMap<string, number>, next: ReadonlyMap<string, number>, limit: number) {
  const moved = new Map<string, number>();
  const added: string[] = [];
  let kept = 0;
  for (const [id, top] of next) {
    const old = prev.get(id);
    if (old === undefined) {
      added.push(id);
      continue;
    }
    kept++;
    const by = Math.min(old, limit) - top;
    if (Math.abs(by) >= 1) moved.set(id, by);
  }
  // Nothing in common (another tab, the first load): a different list, not a reordered one.
  return kept === 0 ? { moved, added: [] } : { moved, added };
}

const EASE = "cubic-bezier(0.2, 0.8, 0.2, 1)";

/** Rows with a `data-row` id slide from their old place to the new one when `rows` changes. */
export function useRowMoves(rows: unknown): RefObject<HTMLTableSectionElement | null> {
  const body = useRef<HTMLTableSectionElement>(null);
  const places = useRef<Map<string, number>>(new Map());
  useLayoutEffect(() => {
    const trs = [...(body.current?.querySelectorAll<HTMLTableRowElement>("tr[data-row]") ?? [])];
    // offsetTop is the resting place: neither scrolling nor a move still under way changes it.
    const next = new Map(trs.map((tr) => [tr.dataset.row!, tr.offsetTop]));
    const { moved, added } = rowMoves(places.current, next, Math.max(0, ...next.values()));
    places.current = next;
    if (reducedMotion()) return;
    const running: Animation[] = [];
    for (const tr of trs) {
      const by = moved.get(tr.dataset.row!);
      if (by !== undefined) {
        running.push(tr.animate([{ transform: `translateY(${by}px)` }, { transform: "none" }], { duration: 350, easing: EASE }));
      } else if (added.includes(tr.dataset.row!)) {
        running.push(tr.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 350, easing: "ease-out" }));
      }
    }
    return () => running.forEach((a) => a.cancel());
  }, [rows]);
  return body;
}

/** "wait" until the element is on screen, then "go". "still" for visitors who ask for less motion. */
export function useOnSeen(ref: RefObject<Element | null>): "still" | "wait" | "go" {
  const [phase, setPhase] = useState<"still" | "wait" | "go">(() =>
    reducedMotion() || !("IntersectionObserver" in window) ? "still" : "wait",
  );
  useEffect(() => {
    if (phase !== "wait" || !ref.current) return;
    const io = new IntersectionObserver(
      (seen) => {
        if (seen.some((e) => e.isIntersecting)) setPhase("go");
      },
      { threshold: 0.6 },
    );
    io.observe(ref.current);
    return () => io.disconnect();
  }, [phase, ref]);
  return phase;
}
