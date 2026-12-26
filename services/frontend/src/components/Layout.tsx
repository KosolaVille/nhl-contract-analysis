import { useEffect, useState } from "react";
import { Link, NavLink, Outlet, useLocation } from "react-router-dom";
import { ApiError, getCached, useApi, type ModelInfo } from "../api";
import { season } from "../format";
import { BrandMark } from "./BrandMark";
import { DocumentTitle } from "./DocumentTitle";
import { PlayerSearch } from "./PlayerSearch";
import { ScrollToTop } from "./ScrollToTop";

const NAV: { to: string; label: string; end?: boolean; menuOnly?: boolean; also?: string }[] = [
  { to: "/", label: "Players", end: true },
  { to: "/games", label: "Games" },
  { to: "/cards", label: "Cards" },
  { to: "/movers", label: "Weekly movers", menuOnly: true }, // linked from the front page
  { to: "/paid-off", label: "Paid off", menuOnly: true }, // linked from the front page
  { to: "/quiz", label: "Beat the model", menuOnly: true }, // linked from the front page
  { to: "/compare", label: "Compare" },
  { to: "/teams", label: "Teams", also: "/cap-value" },
  { to: "/cap-value", label: "Value for the cap", menuOnly: true }, // linked from the teams list
  { to: "/free-agents", label: "Free agents" },
  { to: "/trade-board", label: "Trade board", also: "/trade-simulator" },
  { to: "/trade-simulator", label: "Trade simulator", menuOnly: true }, // linked from the trade board
  { to: "/standings", label: "Standings" },
  { to: "/methodology", label: "Methodology", also: "/accuracy" },
  // In the footer and the phone menu; the desktop bar has no room for a tenth link.
  { to: "/accuracy", label: "Accuracy", menuOnly: true }, // linked from the methodology
  { to: "/about", label: "About", menuOnly: true },
];

export function Layout() {
  const { pathname } = useLocation();
  const [menuOpen, setMenuOpen] = useState(false);
  const model = useApi("model", () => getCached<ModelInfo>("/model"));
  useEffect(() => setMenuOpen(false), [pathname]);
  useEffect(() => {
    if (!menuOpen) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setMenuOpen(false);
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [menuOpen]);

  return (
    <div className="app">
      <ScrollToTop />
      <DocumentTitle />
      <a className="skip-link" href="#main">Skip to content</a>
      <header className={`topbar ${menuOpen ? "menu-open" : ""}`}>
        <div className="topbar-inner">
          <NavLink to="/" className="brand" aria-label="FairPuck, front page">
            <BrandMark />
            <span className="brand-text">
              <span className="brand-name">FairPuck</span>
              <span className="brand-sub">NHL contract value</span>
            </span>
          </NavLink>
          <nav id="site-nav" aria-label="Main">
            {NAV.map((n) => (
              <NavLink key={n.to} to={n.to} end={n.end} className={({ isActive }) => [isActive ? "active" : pathname === n.also && "active-parent", n.menuOnly && "menu-only"].filter(Boolean).join(" ")}>{n.label}</NavLink>
            ))}
          </nav>
          {pathname !== "/" && <PlayerSearch compact />}
          <button
            type="button"
            className="menu-toggle"
            aria-expanded={menuOpen}
            aria-controls="site-nav"
            aria-label={menuOpen ? "Close menu" : "Open menu"}
            onClick={() => setMenuOpen((o) => !o)}
          >
            <span /><span /><span />
          </button>
        </div>
      </header>
      <main id="main" className="content" tabIndex={-1}>
        <Outlet />
      </main>
      <footer className="footer">
        <div className="footer-inner">
          <div className="footer-brand">
            <Link to="/" className="brand"><BrandMark size={26} /><span className="brand-name">FairPuck</span></Link>
            <p className="muted">
              A one-person, non-commercial project that estimates what every NHL contract is worth on the ice.
              It is a work in progress, updated and improved step by step. Not affiliated with the NHL or its teams.{" "}
              <Link to="/about">About this project</Link>
            </p>
          </div>
          <div className="footer-explore">
            <h2>Explore</h2>
            <ul>
              {NAV.map((n) => <li key={n.to}><Link to={n.to}>{n.label}</Link></li>)}
            </ul>
          </div>
          <div>
            <h2>Data</h2>
            <ul>
              <li>Stats: NHL (unofficial public API)</li>
              <li>Advanced stats: <a href="https://moneypuck.com" target="_blank" rel="noreferrer">MoneyPuck.com</a></li>
              <li>Contracts: team announcements and news reports, reviewed before publishing</li>
            </ul>
          </div>
          <div>
            <h2>Model</h2>
            <ul>
              {model.data ? (
                <>
                  <li>Season {season(model.data.season_id)}</li>
                  <li>{model.data.n_valued} contracts valued</li>
                  <li>Updated {new Date(model.data.built_at).toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" })}</li>
                </>
              ) : (
                <li className="muted">
                  {model.loading ? "Loading…" : model.error instanceof ApiError && model.error.status === 404 ? "Not built yet" : "Unavailable right now"}
                </li>
              )}
              <li><Link to="/methodology">How it works</Link></li>
              <li><Link to="/accuracy">How accurate it is</Link></li>
            </ul>
          </div>
        </div>
        <p className="footer-legal">
          Team names and logos are trademarks of the NHL and its teams. <Link to="/about">About</Link> · <Link to="/privacy">Privacy</Link>
        </p>
      </footer>
    </div>
  );
}
