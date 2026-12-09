import { flushSync } from "react-dom";

type DocWithVT = Document & { startViewTransition?: (cb: () => void) => unknown };

/** Run a navigation inside a View Transition when the browser supports it. */
export function withViewTransition(update: () => void) {
  const doc = document as DocWithVT;
  const reduced = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
  if (!doc.startViewTransition || reduced) return update();
  doc.startViewTransition(() => flushSync(update));
}
