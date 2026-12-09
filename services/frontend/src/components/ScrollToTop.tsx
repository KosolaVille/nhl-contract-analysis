import { useLayoutEffect } from "react";
import { useLocation } from "react-router-dom";

/** Start each new page at the top (React Router keeps the old scroll position). */
export function ScrollToTop() {
  const { pathname } = useLocation();
  useLayoutEffect(() => {
    window.scrollTo(0, 0);
  }, [pathname]);
  return null;
}
