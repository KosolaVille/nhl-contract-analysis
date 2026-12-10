import { useEffect, useLayoutEffect, useRef } from "react";
import { useLocation, useNavigationType } from "react-router-dom";

const KEY = "scroll:";

/**
 * A new page starts at the top; "back" and "forward" return to where the visitor was.
 * Changing list filters (same path, URL replaced) keeps the scroll position.
 * Data loads after the page mounts, so the restore retries until the page is tall enough (max ~1.5 s).
 */
export function ScrollToTop() {
  const { key, pathname } = useLocation();
  const nav = useNavigationType();
  const lastPath = useRef<string | null>(null);
  const activeKey = useRef(key);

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
    activeKey.current = key;
    const samePage = lastPath.current === pathname;
    lastPath.current = pathname;
    if (nav !== "POP") {
      if (!samePage) window.scrollTo(0, 0);
      return;
    }
    const target = Number(sessionStorage.getItem(KEY + key) ?? 0);
    let tries = 0;
    let frame = 0;
    const attempt = () => {
      const max = document.documentElement.scrollHeight - window.innerHeight;
      window.scrollTo(0, Math.min(target, max));
      if (max < target && tries++ < 90) frame = requestAnimationFrame(attempt);
    };
    attempt();
    return () => cancelAnimationFrame(frame);
  }, [key, pathname, nav]);
  return null;
}
