import { Link, useParams } from "react-router-dom";
import { getJson, useApi, type Contract, type Player, type SeasonRates } from "../api";
import { Status } from "../components/Status";
import { age, money, num, pct, positionName, season, toi } from "../format";

export function PlayerPage() {
  const { id } = useParams();
  const player = useApi(`p:${id}`, () => getJson<Player>(`/players/${id}`));
  const contracts = useApi(`c:${id}`, () => getJson<Contract[]>(`/players/${id}/contracts`));
  const rates = useApi(`r:${id}`, () => getJson<SeasonRates[]>(`/players/${id}/season-rates`));

  if (!player.data) return <Status loading={player.loading} error={player.error} />;
  const p = player.data;
  const current = contracts.data?.[contracts.data.length - 1];

  return (
    <>
      <section className="player-head card">
        {p.headshot_url && <img className="headshot" src={p.headshot_url} alt="" />}
        <div>
          <h1>{p.first_name} {p.last_name}</h1>
          <p className="muted">
            {positionName(p.position)} ·{" "}
            {p.current_team_abbrev ? <Link to={`/teams/${p.current_team_abbrev}`}>{p.current_team_abbrev}</Link> : "–"} ·
            Age {age(p.birth_date) ?? "–"} · Shoots {p.shoots_catches ?? "–"}
            {p.height_cm ? ` · ${p.height_cm} cm` : ""}
            {p.weight_kg ? ` · ${p.weight_kg} kg` : ""}
          </p>
        </div>
      </section>

      <div className="grid-2">
        <section className="card">
          <h2>Contract</h2>
          {current ? (
            <dl className="facts">
              <dt>Cap hit</dt><dd className="big">{money(current.cap_hit)}</dd>
              <dt>Term</dt><dd>{current.length_years} years, {season(current.start_season)} → {season(current.start_season + (current.length_years - 1) * 10001)}</dd>
              <dt>% of cap at signing</dt><dd>{current.cap_hit_pct ? `${Number(current.cap_hit_pct).toFixed(2)}%` : "–"}</dd>
              <dt>Signed as</dt><dd>{current.signing_status}{current.signing_team_abbrev ? ` with ${current.signing_team_abbrev}` : ""}</dd>
              <dt>Expires as</dt><dd>{current.expiry_status ?? "–"}</dd>
              <dt>Clauses</dt><dd>{[current.has_nmc && "NMC", current.has_ntc && "NTC"].filter(Boolean).join(", ") || "None recorded"}</dd>
            </dl>
          ) : (
            <p className="muted">No approved contract yet.</p>
          )}
        </section>
        <section className="card">
          <h2>Contract value</h2>
          <p className="badge badge-pending">Model in progress</p>
          <p className="muted">
            The estimate will compare this cap hit with what similar production has cost
            (expected cap % from even-strength and power-play scoring, ice time, shot shares, age and
            position), for this season and for the whole contract.
          </p>
        </section>
      </div>

      <section className="card">
        <h2>Regular-season rates</h2>
        <Status loading={rates.loading} error={rates.error} />
        {rates.data && rates.data.length === 0 && <p className="muted">No NHL season data.</p>}
        {rates.data && rates.data.length > 0 && (
          <div className="scroll">
            <table className="table">
              <thead>
                <tr>
                  <th>Season</th><th>Team</th><th className="num">GP</th><th className="num">G</th><th className="num">A</th><th className="num">P</th>
                  <th className="num">EV P/60</th><th className="num">PP P/60</th>
                  <th className="num">EV TOI</th><th className="num">PP TOI</th><th className="num">SH TOI</th>
                  <th className="num">CF% 5v5</th><th className="num">FF% 5v5</th><th className="num">xGF% 5v5</th>
                </tr>
              </thead>
              <tbody>
                {[...rates.data].reverse().map((r) => (
                  <tr key={r.season_id}>
                    <td>{season(r.season_id)}</td><td>{r.team_abbrevs}</td>
                    <td className="num">{r.games_played}</td><td className="num">{r.goals}</td><td className="num">{r.assists}</td><td className="num">{r.points}</td>
                    <td className="num">{num(r.ev_points_per_60)}</td><td className="num">{num(r.pp_points_per_60)}</td>
                    <td className="num">{toi(r.ev_toi_per_game_sec)}</td><td className="num">{toi(r.pp_toi_per_game_sec)}</td><td className="num">{toi(r.sh_toi_per_game_sec)}</td>
                    <td className="num">{pct(r.corsi_pct_5v5)}</td><td className="num">{pct(r.fenwick_pct_5v5)}</td><td className="num">{pct(r.xgoals_pct_5v5)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <p className="source">5v5 shot shares: MoneyPuck.com</p>
      </section>
    </>
  );
}
