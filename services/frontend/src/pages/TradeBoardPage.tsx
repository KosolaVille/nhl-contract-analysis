import { Link, useSearchParams } from "react-router-dom";
import { getCached, useApi, type SettledCandidate, type Team, type TradeBoard, type TradeCandidate } from "../api";
import { Avatar, TeamCellLink } from "../components/RowCells";
import { Empty, Status } from "../components/Status";
import { TeamLogo } from "../components/TeamLogo";
import { money, season } from "../format";
import { boardTeams, daysTo, filterBoard, likelihoodClass, shortDate, STANCE } from "../tradeBoard";

function stats(p: TradeCandidate): string {
  if (!p.games_played) return "No games yet";
  if (p.position === "G") return `${p.games_played} GP${p.save_pct ? `, ${Number(p.save_pct).toFixed(3).replace(/^0/, "")}` : ""}`;
  return `${p.points ?? 0} P in ${p.games_played} GP`;
}

function Candidate({ p, teams }: { p: TradeCandidate; teams?: Team[] }) {
  const name = (abbrev: string) => teams?.find((t) => t.team_abbrev === abbrev);
  return (
    <li className="card tb-card" id={`p${p.player_id}`}>
      <div className="tb-top">
        <Link to={`/players/${p.player_id}`} className="tb-player">
          <Avatar url={p.headshot_url} first={p.first_name} last={p.last_name} />
          <span>
            <strong>{p.first_name} {p.last_name}</strong>
            <span className="muted">{p.position} · {name(p.team)?.name ?? p.team}</span>
          </span>
        </Link>
        <div className={`tb-likelihood ${likelihoodClass(p.likelihood)}`}>
          <strong>{p.likelihood}%</strong>
          <span className="tb-meter" aria-hidden="true"><span style={{ width: `${p.likelihood}%` }} /></span>
          <span className="cs-label">Trade chance</span>
        </div>
      </div>
      <p className="tb-tags">
        <span className={`badge tb-${p.stance}`} title={STANCE[p.stance].title}>{STANCE[p.stance].label}</span>
        {p.pending_ufa && <span className="badge" title="His contract ends this season, and he can then sign with any team">Rental</span>}
      </p>
      <p className="tb-note">{p.note}</p>
      <dl className="tb-facts">
        <div><dt>Cap hit</dt><dd>{money(p.cap_hit)}</dd></div>
        <div><dt>Worth</dt><dd>{p.value === null ? "–" : money(Math.round(Number(p.value) / 100_000) * 100_000)}</dd></div>
        <div><dt>Through</dt><dd>{p.end_season ? season(p.end_season) : "–"}</dd></div>
        <div><dt>Season</dt><dd>{stats(p)}</dd></div>
      </dl>
      <dl className="tb-more">
        {p.linked.length > 0 && (
          <div>
            <dt>Linked to</dt>
            <dd className="tb-linked">
              {p.linked.map((t) => (
                <Link key={t} to={`/teams/${t}`} title={name(t)?.name ?? t} aria-label={`${t}, ${name(t)?.name ?? t}`}>
                  <TeamLogo abbrev={t} url={name(t)?.logo_url ?? null} className="row-team-logo" onDark />
                  {t}
                </Link>
              ))}
            </dd>
          </div>
        )}
        {p.asking_price && <div><dt>Reported price</dt><dd>{p.asking_price}</dd></div>}
        {p.clause && <div><dt>Clause</dt><dd>{p.clause}</dd></div>}
      </dl>
      <p className="source tb-source">
        {shortDate(p.as_of)} ·{" "}
        {p.sources.map((s, i) => (
          <span key={s.url}>{i > 0 && ", "}<a href={s.url} target="_blank" rel="noreferrer">{s.publisher}</a></span>
        ))}
      </p>
    </li>
  );
}

function Settled({ rows }: { rows: SettledCandidate[] }) {
  return (
    <section className="card">
      <h2>Off the board</h2>
      <ul className="tb-settled">
        {rows.map((p) => (
          <li key={p.player_id}>
            <Link to={`/players/${p.player_id}`}>{p.first_name} {p.last_name}</Link>{" "}
            {p.outcome === "traded" ? <>moved from {p.team} to <TeamCellLink abbrev={p.current_team_abbrev} /></> : <>signed an extension with {p.team}</>}
          </li>
        ))}
      </ul>
    </section>
  );
}

function countdown(days: number): string {
  if (days < 0) return "The deadline has passed";
  if (days === 0) return "Deadline day";
  return days === 1 ? "1 day to go" : `${days} days to go`;
}

/** Players who may be traded before the deadline (Ville 2026-12-25). */
export function TradeBoardPage() {
  const [params, setParams] = useSearchParams();
  const position = ["F", "D", "G"].includes(params.get("pos") ?? "") ? (params.get("pos") as string) : "";
  const team = params.get("team") ?? "";
  const rentals = params.get("rentals") === "1";
  const set = (key: string, value: string) =>
    setParams(
      (prev) => {
        const next = new URLSearchParams(prev);
        if (value) next.set(key, value);
        else next.delete(key);
        return next;
      },
      { replace: true, preventScrollReset: true },
    );
  const board = useApi("trade-board", () => getCached<TradeBoard>("/trade-board"));
  const teams = useApi("teams", () => getCached<Team[]>("/teams"));
  const all = board.data?.players ?? [];
  const rows = filterBoard(all, { position, team, rentals });
  const teamName = (t: string) => teams.data?.find((x) => x.team_abbrev === t)?.name ?? t;

  return (
    <>
      <header className="page-head tb-head">
        <div>
          <p className="eyebrow">Trade deadline{board.data ? ` · ${shortDate(board.data.deadline)}, ${board.data.deadline.slice(0, 4)}` : ""}</p>
          <h1>Trade board</h1>
          <p className="muted">
            Players the press expects could move before the deadline, with what each one is worth and an
            estimate of the chance of a trade, based on earlier years. The reports are rumours.
          </p>
        </div>
        {board.data && (
          <p className="tb-count">
            <strong>{countdown(daysTo(board.data.deadline))}</strong>
            <span className="muted">Reports updated {shortDate(board.data.updated)}</span>
          </p>
        )}
      </header>

      <section>
        <div className="filters tb-filters">
          <select value={position} onChange={(e) => set("pos", e.target.value)} aria-label="Position">
            <option value="">All positions</option>
            <option value="F">Forwards</option>
            <option value="D">Defense</option>
            <option value="G">Goalies</option>
          </select>
          <select value={team} onChange={(e) => set("team", e.target.value)} aria-label="Team">
            <option value="">All teams</option>
            {boardTeams(all).map((t) => <option key={t} value={t}>{teamName(t)}</option>)}
          </select>
          <label className="tb-check">
            <input type="checkbox" checked={rentals} onChange={(e) => set("rentals", e.target.checked ? "1" : "")} />
            Rentals only
          </label>
          {board.data && <span className="muted tb-n" aria-live="polite">{rows.length} {rows.length === 1 ? "player" : "players"}</span>}
        </div>
        {team && board.data && <p className="muted small">{teamName(team)}: its own players and the ones linked to it.</p>}
        <Status loading={board.loading} error={board.error} lines={6} />
        {board.data && rows.length === 0 && <Empty title="No players match">Try another position or team.</Empty>}
        <ul className="tb-grid">
          {rows.map((p) => <Candidate key={p.player_id} p={p} teams={teams.data} />)}
        </ul>
      </section>

      {board.data && board.data.settled.length > 0 && <Settled rows={board.data.settled} />}

      <section className="card prose">
        <h2>How to read this</h2>
        <p>
          <strong>Trade chance</strong> starts from 101 players named on mid-season trade boards in the last four
          seasons. Half of them were traded by the deadline. Of players about to become free agents on teams that
          missed the playoffs, 35 of 51 were traded; of players with other contracts on such teams, 13 of 37. A team in a playoff spot
          sells less often. Today's standings decide where each team falls.
        </p>
        <p>
          What the reports say then moves the number: up when a team is shopping the player (“being shopped”), not at
          all when it is taking calls (“team listening”), down when its stance is unclear (“named in reports”), and far
          down when the team or the player says no (“not for sale”). The size of that step is our own
          judgement, because the old boards do not record it. The result is rounded to 5%.
        </p>
        <p>
          <strong>Worth</strong> is the model's value for this season, the {board.data ? season(board.data.season_id) : "season"} projection on the player pages (<Link to="/methodology">how it works</Link>).{" "}
          A <strong>rental</strong> is a player whose contract ends this season. <strong>Linked to</strong> lists teams the press has named as interested or as a good fit. A price is shown only
          when one has been reported.
        </p>
      </section>
    </>
  );
}
