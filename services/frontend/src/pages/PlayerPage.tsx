import { Link, useParams, useSearchParams } from "react-router-dom";
import { getCached, getJson, isMissing, useApi, type Contract, type Player, type PlayerNextContract, type PlayerSeason, type PlayerValue, type SeasonRates, type Team, type TradeBoard } from "../api";
import { PaidOffCard } from "../components/PayMeter";
import { NextContractCard } from "../components/NextContractCard";
import { SeasonChart } from "../components/SeasonChart";
import { TeamLogo } from "../components/TeamLogo";
import { HeroWorth } from "../components/HeroWorth";
import { accentColor, paintStyle } from "../data/teamInfo";
import { TwentyPucks } from "../components/TwentyPucks";
import { playerViews } from "../views";
import { Empty, PageSkeleton, Status } from "../components/Status";
import { BreakEvenTable, ValueCard } from "../components/ValueCard";
import { lastSeason, seasonOn, splitContracts } from "../contracts";
import type { ViewId } from "../explain";
import { heroNumbers } from "../payVerdict";
import { age, money, num, pct, positionName, season, toi } from "../format";

/** Each player gets a page of his own: straight from one player to another, the old one's
 * contract and value must not show under the new name while the new ones load. */
export function PlayerPage() {
  const { id = "" } = useParams();
  return <PlayerView key={id} id={id} />;
}

function PlayerView({ id }: { id: string }) {
  const [params, setParams] = useSearchParams();
  const player = useApi(`p:${id}`, () => getJson<Player>(`/players/${id}`));
  const contracts = useApi(`c:${id}`, () => getJson<Contract[]>(`/players/${id}/contracts`));
  const rates = useApi(`r:${id}`, () => getJson<SeasonRates[]>(`/players/${id}/season-rates`));
  const value = useApi(`v:${id}`, () => getJson<PlayerValue>(`/players/${id}/value`));
  const teams = useApi("teams", () => getCached<Team[]>("/teams"));
  const seasons = useApi(`s:${id}`, () => getJson<PlayerSeason[]>(`/players/${id}/seasons`));
  const next = useApi(`n:${id}`, () => getJson<PlayerNextContract | null>(`/players/${id}/next-contract`));

  const board = useApi("trade-board", () => getCached<TradeBoard>("/trade-board"));
  const rumour = board.data?.players.find((r) => r.player_id === Number(id));

  if (isMissing(player.error)) {
    return <Empty title="We do not know this player">The address may be mistyped. Search for him by name, or start from the <Link to="/">front page</Link>.</Empty>;
  }
  if (!player.data) return <PageSkeleton loading={player.loading} error={player.error} />;
  const p = player.data;
  const { current, upcoming } = splitContracts(contracts.data ?? [], seasonOn(new Date()));
  const signed = upcoming ?? current;
  const v = value.data;
  const team = teams.data?.find((t) => t.team_abbrev === p.current_team_abbrev);
  const teamColor = p.current_team_abbrev ? accentColor(p.current_team_abbrev) : "#7fd3ff";
  // The hero opens on the period the visitor picked on the list (default: whole contract); a period
  // without numbers for this player falls back to the projection.
  const { views, view: viewId } = playerViews(v, params.get("view"));
  const pickView = (view: ViewId) => setParams((prev) => { const q = new URLSearchParams(prev); q.set("view", view); return q; }, { replace: true, preventScrollReset: true });
  const shown = v?.status === "valued" ? (viewId === "projection" ? v : v.views[viewId]) : undefined;
  const heroLoading = value.loading || contracts.loading;
  const initials = `${p.first_name?.[0] ?? ""}${p.last_name?.[0] ?? ""}`;

  return (
    <>
      <header className={`paint paint-wide player-hero${heroLoading ? " waiting" : ""}`} style={paintStyle(p.current_team_abbrev)}>
        {p.current_team_abbrev && <span className="paint-mark" aria-hidden="true">{p.current_team_abbrev}</span>}
        <div className="player-hero-photo">
          {p.headshot_url ? <img className="headshot" src={p.headshot_url} alt="" /> : <span className="headshot headshot-empty" aria-hidden="true">{initials}</span>}
          {team && <TeamLogo abbrev={team.team_abbrev} url={team.logo_url} className="player-hero-badge" />}
        </div>
        <div className="player-hero-text">
          <p className="eyebrow">
            {positionName(p.position)}
            {p.current_team_abbrev && <> · <Link to={`/teams/${p.current_team_abbrev}`}>{team?.name ?? p.current_team_abbrev}</Link></>}
          </p>
          <h1><span className="first">{p.first_name}</span> {p.last_name}</h1>
          <p className="muted">
            Age {age(p.birth_date) ?? "–"} · {p.position === "G" ? "Catches" : "Shoots"} {p.shoots_catches ?? "–"}
            {p.height_cm ? ` · ${p.height_cm} cm` : ""}
            {p.weight_kg ? ` · ${p.weight_kg} kg` : ""}
            {p.birth_country ? ` · ${[p.birth_city, p.birth_country].filter(Boolean).join(", ")}` : ""}
          </p>
          {p.current_team_abbrev && <div className="player-actions">
            <Link className="btn-link" to={`/cards?at=${p.player_id}${p.current_team_abbrev ? `&team=${p.current_team_abbrev}` : ""}`}>View card</Link>
            <Link className="btn-link" to={`/compare?ids=${p.player_id}`}>Compare</Link>
            {rumour && <Link className="btn-link" to={`/trade-board?team=${rumour.team}`}>On the trade board</Link>}
          </div>}
        </div>
        {!heroLoading && (
          <HeroWorth
            key={id}
            {...heroNumbers(v ?? undefined, viewId, current?.cap_hit ?? null)}
            views={views}
            view={viewId}
            onView={pickView}
            until={signed ? season(lastSeason(signed)) : null}
          />
        )}
      </header>

      <div className="grid-2">
        <div className="stack">
          <section className="card">
            <h2>Contract</h2>
            {current ? (
              <dl className="kv">
                <dt>Cap hit</dt><dd className="big">{money(current.cap_hit)}</dd>
                <dt>Term</dt><dd>{current.length_years} {current.length_years === 1 ? "year" : "years"}, {season(current.start_season)} → {season(lastSeason(current))}</dd>
                <dt>% of cap at signing</dt><dd>{current.cap_hit_pct ? `${Number(current.cap_hit_pct).toFixed(2)}%` : "–"}</dd>
                <dt>Signed as</dt><dd>{current.signing_status}{current.signing_team_abbrev ? ` with ${current.signing_team_abbrev}` : ""}</dd>
                <dt>Expires as</dt><dd>{current.expiry_status ?? "–"}</dd>
                <dt>Clauses</dt><dd>{[current.has_nmc && "NMC", current.has_ntc && "NTC"].filter(Boolean).join(", ") || "None recorded"}</dd>
              </dl>
            ) : contracts.loading || contracts.error ? <Status loading={contracts.loading} error={contracts.error} /> : (
              <p className="muted">{upcoming ? "No contract on file for this season." : "No contract on file yet."}</p>
            )}
            {upcoming && (
              <>
                <h3 className="next-sub">Extension signed</h3>
                <dl className="kv">
                  <dt>Cap hit</dt><dd className="big">{money(upcoming.cap_hit)}</dd>
                  <dt>Term</dt><dd>{upcoming.length_years} {upcoming.length_years === 1 ? "year" : "years"}, {season(upcoming.start_season)} → {season(lastSeason(upcoming))}</dd>
                  <dt>Signed as</dt><dd>{upcoming.signing_status}{upcoming.signing_team_abbrev ? ` with ${upcoming.signing_team_abbrev}` : ""}</dd>
                </dl>
              </>
            )}
          </section>
          {shown && (
            <TwentyPucks
              key={`${id}:${viewId}`}
              value={Number(shown.value)} low={Number(shown.value_low)} high={Number(shown.value_high)} capHit={Number(shown.cap_hit)}
            />
          )}
        </div>
        <div className="stack">
          {value.data ? <ValueCard v={value.data} view={viewId} /> : (
            <section className="card"><h2>Contract value</h2><Status loading={value.loading} error={value.error} /></section>
          )}
          <PaidOffCard playerId={p.player_id} />
        </div>
      </div>

      {next.data && <NextContractCard n={next.data} />}

      {value.data && <BreakEvenTable v={value.data} />}

      {seasons.data && seasons.data.length > 1 && (
        <section className="card">
          <h2>Season by season</h2>
          <p className="muted small">NHL regular seasons. GAR is the model's goals above replacement, the measure the contract value is built on. Pick a season for the details.</p>
          <SeasonChart seasons={seasons.data} color={teamColor} />
        </section>
      )}

      {/* The rates are skater statistics; a goalie has none, however long his career. */}
      {p.position !== "G" && <section className="card">
        <h2>Regular-season rates</h2>
        <Status loading={rates.loading} error={rates.error} />
        {rates.data && rates.data.length === 0 && <Empty title="No NHL seasons yet">Stats appear after the first regular-season game.</Empty>}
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
      </section>}
    </>
  );
}
