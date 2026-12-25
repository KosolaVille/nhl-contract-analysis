import { useState } from "react";
import { Link } from "react-router-dom";
import { getJson, useApi, type TeamLineup } from "../api";
import { moneyShort } from "../format";
import { gameDay, gameResult, linesNote, MIN_GAIN } from "../lineup";
import { LineupBoard } from "./LineupBoard";
import { Status } from "./Status";

/** The team's latest lineup and its best one if everyone were healthy (Ville 2026-12-25). */
export function TeamLineupCard({ abbrev }: { abbrev: string }) {
  const { data, loading, error } = useApi(`lineup:${abbrev}`, () => getJson<TeamLineup>(`/teams/${abbrev}/lineup`));
  const [view, setView] = useState<"latest" | "best">("latest");
  if (data && !data.latest && !data.best) return null;
  const { latest, best } = data ?? {};
  const shown = (view === "best" || !latest ? best : latest) ?? null;
  const gain = Number(data?.best_gain ?? 0);
  const missing = new Set(data?.missing.map((p) => p.player_id));
  const note = latest && shown === latest ? linesNote(latest.lines_from) : null;
  const estimated = shown ? [...shown.forwards, ...shown.defence].some((u) => u.players.some((p) => p.value_estimated)) : false;

  return (
    <section className="card">
      <div className="card-head">
        <h2>Lineup</h2>
        {latest && best && (
          <div className="segmented" role="group" aria-label="Lineup shown">
            <button type="button" className={view === "latest" ? "active" : ""} aria-pressed={view === "latest"} onClick={() => setView("latest")}>Last game</button>
            <button type="button" className={view === "best" ? "active" : ""} aria-pressed={view === "best"} onClick={() => setView("best")}>Everyone healthy</button>
          </div>
        )}
      </div>
      <Status loading={loading} error={error} lines={6} />
      {data && shown && (
        <>
          <p className="muted lu-lead">
            {latest && shown === latest
              ? <>{gameResult(latest.game, abbrev)}, {gameDay(latest.game.game_date)}.</>
              : <>The team's most valuable lineup by the model, if every player were available.</>}
          </p>
          {latest && best && (
            <>
              <div className="cap-summary lu-summary">
                <div><span className="cs-label">Last game</span><strong>{moneyShort(latest.skater_value)}</strong></div>
                <div><span className="cs-label">Everyone healthy</span><strong>{moneyShort(best.skater_value)}</strong></div>
                <div><span className="cs-label">Missing value</span><strong className={gain >= MIN_GAIN ? "neg" : ""}>{gain >= MIN_GAIN ? moneyShort(gain) : "About none"}</strong></div>
              </div>
              {data.missing.length > 0 && (
                <p className="lu-missing">
                  <span className="muted">In the best lineup but did not dress:</span>{" "}
                  {data.missing.map((p) => (
                    <Link key={p.player_id} className="chip" to={`/players/${p.player_id}`}>{p.last_name} {p.value && <b>{p.value_estimated ? "~" : ""}{moneyShort(p.value)}</b>}</Link>
                  ))}
                </p>
              )}
            </>
          )}
          <LineupBoard lineup={shown} marked={shown === best ? missing : undefined} goalieLabels={shown === best ? ["First", "Second"] : undefined} />
          {note && <p className="source">{note}</p>}
          <p className="source">
            Totals are the model value of the 18 skaters over a full season, goalies left out. A player can be missing because of an injury, a suspension, rest or the coach's choice, or because he joined after the game; the NHL data does not say which.{" "}
            {shown === best && "The best lineup goes by value alone and does not know who plays well together. "}
            {estimated && "~ marks a rough estimate for a player whose contract is not on file. "}
            Time together and expected goals share (xG) at five-on-five this season: <a href="https://moneypuck.com" target="_blank" rel="noreferrer">MoneyPuck</a>.
          </p>
        </>
      )}
    </section>
  );
}
