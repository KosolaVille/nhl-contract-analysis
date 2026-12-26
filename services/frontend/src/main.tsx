import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Route, Routes } from "react-router-dom";
import { Layout } from "./components/Layout";
import { CardsPage } from "./pages/CardsPage";
import { CapValuePage } from "./pages/CapValuePage";
import { ComparePage } from "./pages/ComparePage";
import { GamePage } from "./pages/GamePage";
import { GamesPage } from "./pages/GamesPage";
import { Home } from "./pages/Home";
import { MethodologyPage } from "./pages/MethodologyPage";
import { MoversPage } from "./pages/MoversPage";
import { PaidOffPage } from "./pages/PaidOffPage";
import { QuizPage } from "./pages/QuizPage";
import { NotFound } from "./pages/NotFound";
import { PrivacyPage } from "./pages/PrivacyPage";
import { AboutPage } from "./pages/AboutPage";
import { AccuracyPage } from "./pages/AccuracyPage";
import { PlayerPage } from "./pages/PlayerPage";
import { StandingsPage } from "./pages/StandingsPage";
import { FreeAgentsPage } from "./pages/FreeAgentsPage";
import { TradeBoardPage } from "./pages/TradeBoardPage";
import { TradeSimulatorPage } from "./pages/TradeSimulatorPage";
import { TeamPage } from "./pages/TeamPage";
import { TeamsPage } from "./pages/TeamsPage";
import "@fontsource/inter/400.css";
import "@fontsource/inter/500.css";
import "@fontsource/inter/600.css";
import "@fontsource/inter/700.css";
import "@fontsource/barlow-condensed/600.css";
import "@fontsource/barlow-condensed/700.css";
import "./styles.css";
import "./polish.css";
import "./theme.css";
import "./values.css";
import "./cards.css";
import "./trades.css";
import "./accuracy.css";
import "./games.css";
import "./lineup.css";
import "./capvalue.css";
import "./movers.css";
import "./paidoff.css";
import "./quiz.css";
import "./qa.css";
import "./unify.css";
import "./paint.css";
import "./timeline.css";
import "./duel.css";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <BrowserRouter>
      <Routes>
        <Route element={<Layout />}>
          <Route index element={<Home />} />
          <Route path="players/:id" element={<PlayerPage />} />
          <Route path="teams" element={<TeamsPage />} />
          <Route path="teams/:abbrev" element={<TeamPage />} />
          <Route path="games" element={<GamesPage />} />
          <Route path="games/:id" element={<GamePage />} />
          <Route path="cap-value" element={<CapValuePage />} />
          <Route path="free-agents" element={<FreeAgentsPage />} />
          <Route path="trade-board" element={<TradeBoardPage />} />
          <Route path="trade-simulator" element={<TradeSimulatorPage />} />
          <Route path="standings" element={<StandingsPage />} />
          <Route path="compare" element={<ComparePage />} />
          <Route path="cards" element={<CardsPage />} />
          <Route path="movers" element={<MoversPage />} />
          <Route path="paid-off" element={<PaidOffPage />} />
          <Route path="quiz" element={<QuizPage />} />
          <Route path="methodology" element={<MethodologyPage />} />
          <Route path="accuracy" element={<AccuracyPage />} />
          <Route path="privacy" element={<PrivacyPage />} />
          <Route path="about" element={<AboutPage />} />
          <Route path="*" element={<NotFound />} />
        </Route>
      </Routes>
    </BrowserRouter>
  </StrictMode>,
);
