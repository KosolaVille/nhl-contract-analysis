import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Route, Routes } from "react-router-dom";
import { Layout } from "./components/Layout";
import { Home } from "./pages/Home";
import { PlayerPage } from "./pages/PlayerPage";
import { StandingsPage } from "./pages/StandingsPage";
import { TeamPage } from "./pages/TeamPage";
import { TeamsPage } from "./pages/TeamsPage";
import "./styles.css";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <BrowserRouter>
      <Routes>
        <Route element={<Layout />}>
          <Route index element={<Home />} />
          <Route path="players/:id" element={<PlayerPage />} />
          <Route path="teams" element={<TeamsPage />} />
          <Route path="teams/:abbrev" element={<TeamPage />} />
          <Route path="standings" element={<StandingsPage />} />
          <Route path="*" element={<p className="muted">Page not found.</p>} />
        </Route>
      </Routes>
    </BrowserRouter>
  </StrictMode>,
);
