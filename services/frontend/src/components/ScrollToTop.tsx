import { useEffect, useLayoutEffect, useRef } from "react";
import { useLocation, useNavigationType } from "react-router-dom";

const KEY = "scroll:";
const RESTORE_MS = 1500;
const MOVES = ["wheel", "touchstart", "pointerdown", "keydown"];

/**
 * A new page starts at the top; "back" and "forward" return to where the visitor was.
 * A link to a part of a page (/methodology#next-contract) opens at that part.
 * Changing list filters (same path, URL replaced) keeps the scroll position.
 * Data loads after the page mounts, so the position is held for a moment: the page may still be too
 * short, and a section that arrives above the visitor would push him down.
 */
export function ScrollToTop() {
  const { key, pathname, hash } = useLocation();
  // Every address typed into the tab has the key "default", so the path is needed too: otherwise
  // the page would open where the visitor had scrolled on another one.
  const entry = `${key}:${pathname}`;
  const nav = useNavigationType();
  const lastPath = useRef<string | null>(null);
  const activeKey = useRef(entry);

  useEffect(() => {
    if ("scrollRestoration" in history) history.scrollRestoration = "manual";
  }, []);

  // Save on the click, key press or back/forward that leaves the page, not on scroll events: when the next
  // page renders shorter, the browser clamps the scroll and fires a scroll event with a wrong value.
  useEffect(() => {
    const save = () => sessionStorage.setItem(KEY + activeKey.current, String(window.scrollY));
    window.addEventListener("click", save, true);
    window.addEventListener("keydown", save, true);
    window.addEventListener("pagehide", save);
    // Browser back/forward: the router re-renders after this, so the old key is still active here.
    window.addEventListener("popstate", save);
    return () => {
      window.removeEventListener("popstate", save);
      window.removeEventListener("click", save, true);
      window.removeEventListener("keydown", save, true);
      window.removeEventListener("pagehide", save);
    };
  }, []);

  useLayoutEffect(() => {
    activeKey.current = entry;
    const first = lastPath.current === null;
    const samePage = lastPath.current === pathname;
    lastPath.current = pathname;
    // An address typed or opened from elsewhere starts afresh, whatever was saved in this tab before.
    const opened = first && performance.getEntriesByType("navigation").some((n) => (n as PerformanceNavigationTiming).type === "navigate");
    const saved = opened ? null : sessionStorage.getItem(KEY + entry);
    const part = hash ? document.getElementById(hash.slice(1)) : null;
    if (part && (nav !== "POP" || saved === null)) {
      part.scrollIntoView();
      return;
    }
    if (nav !== "POP") {
      if (!samePage) window.scrollTo(0, 0);
      return;
    }
    const target = Number(saved ?? 0);
    if (!target) {
      window.scrollTo(0, 0);
      return;
    }
    let frame = 0;
    const until = performance.now() + RESTORE_MS;
    const hold = () => {
      const max = document.documentElement.scrollHeight - window.innerHeight;
      const y = Math.min(target, max);
      if (Math.abs(window.scrollY - y) > 1) window.scrollTo(0, y);
      if (performance.now() < until) frame = requestAnimationFrame(hold);
    };
    hold();
    // The visitor moves on by himself: let go at once.
    const stop = () => cancelAnimationFrame(frame);
    for (const e of MOVES) window.addEventListener(e, stop, { passive: true });
    return () => {
      stop();
      for (const e of MOVES) window.removeEventListener(e, stop);
    };
  }, [entry, pathname, hash, nav]);
  return null;
}
