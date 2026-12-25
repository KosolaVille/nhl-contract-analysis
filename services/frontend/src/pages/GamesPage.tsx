import { Link } from "react-router-dom";
import { getCached, useApi, type GameForecast, type GameForecasts, type Team } from "../api";
import { ChanceBar } from "../components/ChanceBar";
import { Empty, Status } from "../components/Status";
import { TeamLogo } from "../components/TeamLogo";
import { byDay, chances, dayLabel, isFinal, isStarted } from "../gameForecast";

function GameCard({ game, teams }: { game: GameForecast; teams: Team[] }) {
  const pct = chances(game.home_win);
  const over = isFinal(game) && game.home_score !== null && game.away_score !== null;
  const sides = [
    { who: "away", abbrev: game.away_team, score: game.away_score, won: over && game.away_score! > game.home_score! },
    { who: "home", abbrev: game.home_team, score: game.home_score, won: over && game.home_score! > game.away_score! },
  ] as const;
  const start = game.start_time_utc && new Date(game.start_time_utc).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
  const status = over ? `Final${game.last_period_type && game.last_period_type !== "REG" ? ` (${game.last_period_type})` : ""}` : isStarted(game) ? "Started, result comes in the morning" : (start ?? "Time not set");
  return (
    <li>
      <Link to={`/games/${game.game_id}`} className="card gm-card">
        <span className="gm-when">{status}</span>
        {sides.map((s) => {
          const team = teams.find((t) => t.team_abbrev === s.abbrev);
          return (
            <span key={s.who} className={`gm-line ${s.won ? "gm-won" : ""}`}>
              <TeamLogo abbrev={s.abbrev} url={team?.logo_url ?? null} className="gm-logo" onDark />
              <span className="gm-name">{team?.common_name ?? s.abbrev}<span className="muted">{s.who === "home" ? " home" : ""}</span></span>
              {over && <span className="gm-score">{s.score}</span>}
              <strong>{pct[s.who]}%</strong>
            </span>
          );
        })}
        <ChanceBar home={game.home_win} homeTeam={game.home_team} awayTeam={game.away_team} />
      </Link>
    </li>
  );
}

/** Win chances of the coming games (Ville 2026-12-25: "Kokoonpano ja sopimukset"). */
export function GamesPage() {
  const teams = useApi("teams", () => getCached<Team[]>("/teams"));
  const list = useApi("game-forecasts", () => getCached<GameForecasts>("/game-forecasts"));
  const games = list.data?.games ?? [];
  const coming = byDay(games.filter((g) => !isFinal(g)));
  const done = byDay(games.filter(isFinal)).reverse();
  const record = list.data?.record;
  const cards = (days: [string, GameForecast[]][]) =>
    days.map(([day, of]) => (
      <section key={day} className="gm-day">
        <h2>{dayLabel(day)}</h2>
        <ul className="gm-grid">{of.map((g) => <GameCard key={g.game_id} game={g} teams={teams.data ?? []} />)}</ul>
      </section>
    ));
  return (
    <>
      <header className="page-head">
        <h1>Game forecasts</h1>
        <p className="muted">
          Who wins tonight, worked out from the players in the lineup. Open a game to see what each player adds and what he is
          paid, and swap players or goalies to see how the chances move. Days are game days in North America, times are in your time zone.
        </p>
      </header>
      {!list.data && <Status loading={list.loading} error={list.error} lines={6} />}
      {list.data && coming.length === 0 && <Empty title="No forecasts right now">Forecasts cover the next seven days and are made every morning during the regular season.</Empty>}
      {cards(coming)}
      {done.length > 0 && <h2 className="gm-past">Last few days</h2>}
      {cards(done)}
      {/* Numbers from the walk-forward test saved in services/model/src/nhl_model/game_model.json;
          update them here and on GamePage when the model is fitted again. */}
      <section className="card prose notes gm-notes">
        <h2>How good are these?</h2>
        <p>
          Hockey is hard to predict, and no public model gets far. We tested ours on 9,722 games from the last eight seasons, each season
          forecast only from the ones before it, with the lineup of the last game and a guessed goalie, as here. The favourite won 59.6% of the time.
          Picking the home team every time would have been right 53.6% of the time.
        </p>
        {record && record.games > 0 && (
          <p>
            <strong>So far on this page:</strong> the favourite has won {record.favourite_won} of {record.games} {record.games === 1 ? "game" : "games"} with a forecast
            made before the start.
          </p>
        )}
        <p>
          The chances themselves hold up fairly well: when we said about 75%, the team won 75% of the time, and when we said 67%, it won 64%. A 60% favourite still loses four games in ten, so
          a wrong pick does not mean a bad forecast.
        </p>
        <p>
          Chances include overtime and shootouts. Expected goals: <a href="https://moneypuck.com" target="_blank" rel="noreferrer">MoneyPuck.com</a>.
          This is not betting advice.
        </p>
      </section>
    </>
  );
}
