import type { ReactNode } from "react";
import { Link, useSearchParams } from "react-router-dom";
import {
  averageMoney, biggestMisses, errorByKind, errorBySize, miss, rangeHeld, roundMoney, SHORT_SEASONS, summarize, type GroupError,
} from "../accuracy";
import { getCached, useApi, type Accuracy, type PublishedForecast, type RangeTest, type TestedDeal } from "../api";
import { AccuracyChart } from "../components/AccuracyChart";
import { Avatar } from "../components/RowCells";
import { Empty, PageSkeleton } from "../components/Status";
import { pct, season, signedMoneyShort } from "../format";

const day = (d: string) =>
  new Date(`${d}T12:00:00`).toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" });
const years = (n: number) => (n === 1 ? "1 year" : `${n} years`);

function Tile({ value, label, children }: { value: string; label: string; children: ReactNode }) {
  return (
    <div className="acc-tile">
      <span className="cs-label">{label}</span>
      <strong>{value}</strong>
      <p>{children}</p>
    </div>
  );
}

function Misses({ title, rows, kind }: { title: string; rows: TestedDeal[]; kind: "more" | "less" }) {
  return (
    <div>
      <h3><span className={`pv-key acc-${kind}`} aria-hidden="true" /> {title}</h3>
      {rows.length === 0 && <p className="muted">None in this group.</p>}
      <ol className="acc-misses">
        {rows.map((d) => (
          <li key={d.contract_id}>
            <Avatar url={d.headshot_url} first={d.first_name} last={d.last_name} />
            <span className="acc-who">
              <Link to={`/players/${d.player_id}`}>{d.first_name} {d.last_name}</Link>
              <span className="muted">
                {d.position} · {d.fa_status} · {day(d.signed)}{d.paid !== d.cap_hit && " · with bonuses"}
              </span>
            </span>
            <span className="acc-deal">
              <span>{roundMoney(d.predicted)} <span aria-hidden="true">→</span><span className="visually-hidden"> predicted, signed for </span> <strong>{roundMoney(d.paid)}</strong></span>
              <span className="muted">{years(d.predicted_term)} → {years(d.term)}</span>
            </span>
            <span className="acc-miss">{signedMoneyShort(miss(d))}</span>
          </li>
        ))}
      </ol>
    </div>
  );
}

function GroupBars({ title, groups, max }: { title: string; groups: GroupError[]; max: number }) {
  return (
    <div>
      <h3>{title}</h3>
      <ul className="acc-bars">
        {groups.map((g) => (
          <li key={g.label}>
            <span>{g.label} <span className="muted small">{g.n} {g.n === 1 ? "deal" : "deals"}</span></span>
            <span className="acc-track" aria-hidden="true"><span style={{ width: `${(g.error / max) * 100}%` }} /></span>
            <span className="acc-num"><strong>{averageMoney(g.error)}</strong> <span className="muted small hide-phone">{pct(g.share, 0)} of the pay</span></span>
          </li>
        ))}
      </ul>
    </div>
  );
}

/** One column per past season: the share of players who landed inside their 90% range. */
function RangeColumns({ title, rows }: { title: string; rows: RangeTest[] }) {
  const all = rangeHeld(rows);
  if (!all) return null;
  const full = rangeHeld(rows.filter((r) => !SHORT_SEASONS.includes(r.tested_season)));
  return (
    <div>
      <h3>{title}</h3>
      <p className="acc-held">
        <strong>{pct(all.within, 0)}</strong> landed inside their 90% range
        <span className="muted"> ({all.n.toLocaleString("en-US")} player seasons)</span>
      </p>
      <ol className="acc-cols">
        {rows.map((r) => (
          <li key={r.tested_season} title={`${season(r.tested_season)}: ${pct(r.within90)} of ${r.n} players`}>
            <span className="acc-col-n">{pct(r.within90, 0)}</span>
            <span className="acc-col" aria-hidden="true"><span style={{ height: `${r.within90 * 100}%` }} /></span>
            <span className="acc-col-s"><span className="label-full">{season(r.tested_season)}</span><span className="label-short" aria-hidden="true">{season(r.tested_season).slice(2)}</span></span>
          </li>
        ))}
      </ol>
      <p className="muted small">
        The dashed line is 90%. {pct(all.above)} of all players ended up better than the range and {pct(all.below)} worse.
        {full && full.n < all.n && <> Without the shortened 2019-20 and 2020-21 seasons, {pct(full.within)} landed inside.</>}
      </p>
    </div>
  );
}

function Published({ rows, since }: { rows: PublishedForecast[]; since: string | null }) {
  return (
    <section className="card">
      <h2>Predictions made before the signing</h2>
      <p className="acc-lead muted">
        The test above replays the past. This list cannot be polished afterwards: it holds what the site itself said on the
        last day before a player signed{since ? `. Saving started on ${day(since)}` : ""}.
      </p>
      {rows.length === 0 ? (
        <Empty title="Nobody has signed yet">Each new contract of a player on the <Link to="/free-agents">free agents list</Link> will appear here, hit or miss.</Empty>
      ) : (
        <div className="scroll">
          <table className="table">
            <thead><tr><th>Player</th><th>Signed</th><th className="num">We said</th><th className="num">He got</th><th className="num">Difference</th></tr></thead>
            <tbody>
              {rows.map((p) => (
                <tr key={p.contract_id}>
                  <td><Link to={`/players/${p.player_id}`}>{p.first_name} {p.last_name}</Link></td>
                  <td>{day(p.signed)}</td>
                  <td className="num">{roundMoney(p.likely_aav)}{p.likely_term ? ` × ${p.likely_term}` : ""}{p.reported && "*"}</td>
                  <td className="num">{roundMoney(p.paid)} × {p.term}</td>
                  <td className="num">{signedMoneyShort(Number(p.paid) - Number(p.likely_aav))}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {rows.some((p) => p.reported) && <p className="muted small">* The prediction took reported contract talks into account.</p>}
        </div>
      )}
    </section>
  );
}

/** How close the model has been, misses included (Ville 2026-12-25). */
export function AccuracyPage() {
  const [params, setParams] = useSearchParams();
  const pick = (key: string, allowed: string[]) => (allowed.includes(params.get(key) ?? "") ? params.get(key)! : "");
  const position = pick("pos", ["F", "D"]);
  const status = pick("status", ["UFA", "RFA"]);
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
  const got = useApi("accuracy", () => getCached<Accuracy | null>("/accuracy"));
  const a = got.data;
  if (a === undefined) return <PageSkeleton loading={got.loading} error={got.error} />;

  const head = (
    <header className="page-head">
      <p className="eyebrow">Model check</p>
      <h1>How accurate is the model?</h1>
      <p className="muted acc-lead">
        A model is only worth reading if you can see where it goes wrong. Here are its predictions next to what players
        really signed for, biggest misses included.
      </p>
    </header>
  );
  const all = a ? summarize(a.deals) : null;
  if (!a || !all) {
    return <>{head}<section className="card"><Empty title="No test results yet">They appear after the next nightly model run.</Empty></section></>;
  }

  const deals = a.deals.filter((d) => (!position || d.position_group === position) && (!status || d.fa_status === status));
  const shown = summarize(deals);
  const sizes = errorBySize(a.deals);
  const kinds = errorByKind(a.deals);
  const max = Math.max(...[...sizes, ...kinds].map((g) => g.error));
  const skaters = a.ranges.filter((r) => r.player_type === "skater");
  const goalies = a.ranges.filter((r) => r.player_type === "goalie");
  const first = a.deals.reduce((min, d) => (d.signed < min ? d.signed : min), a.deals[0].signed);

  return (
    <>
      {head}
      {!a.in_use && (
        <p className="card acc-warning" role="note">
          In the latest run the model did not beat a simpler guess, so the site does not use it for the likely contract
          for now. The numbers below are the model's.
        </p>
      )}
      <section className="acc-tiles" aria-label="In short">
        <Tile label="Average miss" value={averageMoney(all.error)}>a year, over {all.n} contracts signed since {day(first)}</Tile>
        <Tile label="Within $1M" value={pct(all.closeShare, 0)}>of the contracts landed within a million dollars a year of the prediction</Tile>
        <Tile label="Against a simple guess" value={`${pct(Math.abs(all.better), 0)} ${all.better >= 0 ? "closer" : "further off"}`}>
          than the average of the ten most similar contracts, which misses by {averageMoney(all.simpleError)}
        </Tile>
        <Tile label="Leans" value={Math.abs(all.lean) < 100_000 ? "Neither way" : all.lean > 0 ? "Too low" : "Too high"}>
          players signed for {averageMoney(all.lean)} a year {all.lean > 0 ? "more" : "less"} than predicted on average
        </Tile>
      </section>

      <section className="card">
        <h2>Predicted and signed</h2>
        <p className="acc-lead muted">
          Each dot is a contract. The model saw only contracts signed in earlier months, then said what the player would
          get a year. On the line it was exactly right; in the shaded band it was within $1M.
        </p>
        <div className="filters">
          <select value={position} onChange={(e) => set("pos", e.target.value)} aria-label="Position">
            <option value="">All skaters</option>
            <option value="F">Forwards</option>
            <option value="D">Defense</option>
          </select>
          <select value={status} onChange={(e) => set("status", e.target.value)} aria-label="Free agent status">
            <option value="">UFA and RFA</option>
            <option value="UFA">UFA only</option>
            <option value="RFA">RFA only</option>
          </select>
          {shown && <span className="muted" aria-live="polite">{shown.n} contracts, average miss {averageMoney(shown.error)}</span>}
        </div>
        {shown ? <AccuracyChart deals={deals} /> : <Empty title="No contracts in this group" />}
        <ul className="acc-legend">
          <li><span className="pv-key acc-more" aria-hidden="true" /> Signed for over $1M more</li>
          <li><span className="pv-key acc-close" aria-hidden="true" /> Within $1M</li>
          <li><span className="pv-key acc-less" aria-hidden="true" /> Signed for over $1M less</li>
        </ul>
      </section>

      <section className="card">
        <h2>The biggest misses</h2>
        <div className="acc-two">
          <Misses title="Signed for more than we said" rows={biggestMisses(deals, "more", 6)} kind="more" />
          <Misses title="Signed for less than we said" rows={biggestMisses(deals, "less", 6)} kind="less" />
        </div>
        <p className="muted small">
          What the model said, then the real contract, and the difference a year.{(position || status) && " Only the group chosen above."}
        </p>
      </section>

      <section className="card">
        <h2>Where it is weaker</h2>
        <div className="acc-two">
          <GroupBars title="By the size the model predicted" groups={sizes} max={max} />
          <GroupBars title="By position and status" groups={kinds} max={max} />
        </div>
        <p className="muted small">
          Bars show the average miss a year. The length is off by {all.termError.toFixed(1)} years on average; if the real
          length were known in advance, the average miss would be {averageMoney(all.knownTermError)}.
          {a.goalies && (
            <> Goalies have a rougher formula of their own: tested on {a.goalies.n_deals} contracts, each predicted from all the others, later ones included, it misses by{" "}
            {averageMoney(a.goalies.mae_guess * Number(a.goalies.cap))} a year at today's cap, against{" "}
            {averageMoney(a.goalies.mae_status * Number(a.goalies.cap))} for simply guessing the average goalie contract.</>
          )}
        </p>
      </section>

      {skaters.length > 0 && (
        <section className="card">
          <h2>Do the ranges hold?</h2>
          <p className="acc-lead muted">
            Next to a player's value the site shows a 90% range. If it is honest, about nine players in ten end up inside
            it. For each past season the ranges were rebuilt from earlier seasons only and compared with how the players
            really did.
          </p>
          <div className={goalies.length > 0 ? "acc-two" : undefined}>
            <RangeColumns title="Skaters" rows={skaters} />
            <RangeColumns title="Goalies" rows={goalies} />
          </div>
        </section>
      )}

      <Published rows={a.published} since={a.published_since} />

      <section className="card prose notes">
        <h2>What these numbers do not tell</h2>
        <ul>
          <li>
            <strong>The method was chosen with these contracts in view.</strong> Each prediction uses only earlier contracts, but
            the model itself was built in 2026 and compared on this same test, so expect a slightly larger miss on new ones.
          </li>
          <li>
            <strong>Some contracts are missing.</strong> The test covers contracts on this site with a known signing date, for skaters with enough NHL games. Most
            that have already run out are not on file, so short deals from 2024 are few.
          </li>
          <li>
            <strong>A good prediction is not a good contract.</strong> The test is about the <em>likely</em> contract, what the market
            pays. Whether a player is <em>worth</em> it is an estimate that no signature can prove right.
          </li>
          <li>
            <strong>Bonuses count.</strong> For one-year deals with performance bonuses, three quarters of the bonuses are added to
            the pay, because the cap hit leaves them out. The simple guess does not know about them.
          </li>
          <li>
            <strong>The range test covers one season ahead</strong>, for players who were expected to play at least 300 minutes and did
            play that season. It is measured in dollars, where nobody is worth less than the league minimum, so a very bad season
            seldom counts as a miss. For defensemen the weight of ice time comes from today's prices. The range
            for a whole contract and the narrower range during a season are not tested.
          </li>
        </ul>
        <p>The method is explained in <Link to="/methodology">How the contract value model works</Link>.</p>
      </section>
    </>
  );
}
