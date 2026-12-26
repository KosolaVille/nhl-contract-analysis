import { useEffect } from "react";
import { matchPath, useLocation } from "react-router-dom";
import { getCached, type Player, type Team } from "../api";

const SITE = "FairPuck";
const STATIC: Record<string, string> = {
  "/teams": "Teams",
  "/cap-value": "Value for the cap",
  "/cards": "Player cards",
  "/compare": "Compare players",
  "/games": "Games",
  "/movers": "Risers and fallers of the week",
  "/paid-off": "Paid off",
  "/quiz": "Beat the model",
  "/free-agents": "Free agents",
  "/trade-board": "Trade board",
  "/trade-simulator": "Trade simulator",
  "/standings": "Standings",
  "/methodology": "How the model works",
  "/accuracy": "How accurate is the model?",
  "/about": "About",
  "/privacy": "Privacy",
};

/** Keeps the browser tab title in step with the page, e.g. "Boston Bruins · FairPuck". */
export function DocumentTitle() {
  const { pathname: raw } = useLocation();
  const pathname = raw.length > 1 ? raw.replace(/\/+$/, "") : raw;
  useEffect(() => {
    let alive = true;
    const set = (page?: string) => {
      if (alive) document.title = page ? `${page} · ${SITE}` : SITE;
    };
    const team = matchPath("/teams/:abbrev", pathname);
    const player = matchPath("/players/:id", pathname);
    if (team) {
      const abbrev = team.params.abbrev!.toUpperCase();
      set(abbrev);
      getCached<Team[]>("/teams").then((ts) => set(ts.find((t) => t.team_abbrev === abbrev)?.name ?? "Page not found"), () => {});
    } else if (player) {
      set("Player");
      getCached<Player>(`/players/${player.params.id}`).then((p) => set(`${p.first_name} ${p.last_name}`), () => {});
    } else if (matchPath("/games/:id", pathname)) {
      set("Game forecast");
    } else {
      set(pathname === "/" ? undefined : (STATIC[pathname] ?? "Page not found"));
    }
    return () => {
      alive = false;
    };
  }, [pathname]);
  return null;
}
