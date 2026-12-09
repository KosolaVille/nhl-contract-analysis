import { NavLink, Outlet } from "react-router-dom";
import { ScrollToTop } from "./ScrollToTop";

export function Layout() {
  return (
    <div className="app">
      <ScrollToTop />
      <header className="topbar">
        <NavLink to="/" className="brand">
          <span className="brand-mark">◆</span> NHL Contract Analysis
        </NavLink>
        <nav>
          <NavLink to="/" end>Players</NavLink>
          <NavLink to="/teams">Teams</NavLink>
          <NavLink to="/standings">Standings</NavLink>
          <NavLink to="/methodology">Methodology</NavLink>
        </nav>
      </header>
      <main className="content">
        <Outlet />
      </main>
      <footer className="footer">
        <p>
          Stats: NHL (unofficial public API). Advanced stats courtesy of{" "}
          <a href="https://moneypuck.com" target="_blank" rel="noreferrer">MoneyPuck.com</a>.
          Contracts from team announcements and news reports, reviewed before publishing.
          Personal, non-commercial project; not affiliated with the NHL.
        </p>
      </footer>
    </div>
  );
}
