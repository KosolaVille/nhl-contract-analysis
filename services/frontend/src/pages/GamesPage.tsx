import { Link, useSearchParams } from "react-router-dom";
import { getCached, useApi, type GameForecast, type GameForecasts, type Team } from "../api";
import { Empty, Status } from "../components/Status";
import { gameColors } from "../data/teamInfo";
import { chances, dayLabel, isFinal, isStarted, pickDay } from "../gameForecast";

/** One game as a strip in both teams' colours: the wider side is the likelier winner. */
function GameStrip({ game, teams }: { game: GameForecast; teams: Team[] }) {
  const pct = chances(game.home_win);
  const colors = gameColors(game.away_team, game.home_team);
  const over = isFinal(game) && game.home_score !== null && game.away_score !== null;
  const sides = [
    { who: "away", abbrev: game.away_team, score: game.away_score, won: over && game.away_score! > game.home_score! },
    { who: "home", abbrev: game.home_team, score: game.home_score, won: over && game.home_score! > game.away_score! },
  ] as const;
  const start = game.start_time_utc && new Date(game.start_time_utc).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
  const status = over ? `Final${game.last_period_type && game.last_period_type !== "REG" ? ` (${game.last_period_type})` : ""}` : isStarted(game) ? "Started, result in the morning" : (start ?? "Time not set");
  return (
    <li>
      <Link to={`/games/${game.game_id}`} className="gs">
        <span className="gs-when">{status}</span>
        <span className="gs-strip">
          {sides.map((s) => (
            <span
              key={s.who}
              className={`gs-side gs-${s.who} ${over && !s.won ? "gs-lost" : ""}`}
              style={{ background: colors[s.who].paint, color: colors[s.who].ink, flexGrow: s.who === "home" ? game.home_win : 1 - game.home_win }}
            >
              <span className="gs-name">{teams.find((t) => t.team_abbrev === s.abbrev)?.common_name ?? s.abbrev}<span className="visually-hidden">{s.who === "home" ? " at home" : ""}</span></span>
              {over && <span className="gs-score">{s.score}<span className="visually-hidden">{s.score === 1 ? " goal" : " goals"},</span></span>}
              <strong>{pct[s.who]}%<span className="visually-hidden">{over ? " to win before the game" : " to win"}</span></strong>
            </span>
          ))}
        </span>
      </Link>
    </li>
  );
}

function DayButtons({ label, days, shown, onPick }: { label: string; days: string[]; shown: string | null; onPick: (day: string) => void }) {
  if (!days.length) return null;
  return (
    <div className="gs-days" role="group" aria-label={label}>
      <span className="gs-days-label" aria-hidden="true">{label}</span>
      {days.map((d) => {
        const date = new Date(`${d}T12:00:00`);
        return (
          <button key={d} type="button" aria-pressed={d === shown} onClick={() => onPick(d)}>
            <span>{date.toLocaleDateString("en-US", { weekday: "short" })}</span>
            {" "}<strong>{date.getDate()}</strong>
          </button>
        );
      })}
    </div>
  );
}

/** Win chances of the coming games (Ville 2026-12-25: "Kokoonpano ja sopimukset"). */
export function GamesPage() {
  const teams = useApi("teams", () => getCached<Team[]>("/teams"));
  const list = useApi("game-forecasts", () => getCached<GameForecasts>("/game-forecasts"));
  const games = list.data?.games ?? [];
  const [params, setParams] = useSearchParams();
  const pick = pickDay(games, params.get("day"));
  const show = (day: string) => setParams({ day }, { replace: true, preventScrollReset: true });
  const record = list.data?.record;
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
      {list.data && pick.coming.length === 0 && <Empty title="No forecasts right now">Forecasts cover the next seven days and are made every morning during the regular season.</Empty>}
      {pick.day && (
        <section className="gs-day">
          <div className="gs-pick">
            <DayButtons label="Coming" days={pick.coming} shown={pick.day} onPick={show} />
            <DayButtons label="Results" days={pick.results} shown={pick.day} onPick={show} />
          </div>
          <h2 aria-live="polite">{dayLabel(pick.day)}</h2>
          <p className="muted small">The visitor is on the left, the home team on the right. The wider colour is the likelier winner.</p>
          <ul className="gs-list">{pick.games.map((g) => <GameStrip key={g.game_id} game={g} teams={teams.data ?? []} />)}</ul>
        </section>
      )}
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
