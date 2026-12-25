import { Link } from "react-router-dom";
import type { PlayerNextContract, ReportedTalks } from "../api";
import { money, num, season } from "../format";

/** "Summer 2027": free agency opens the summer before the new deal's first season. */
export function faSummer(seasonId: number): string {
  return `Summer ${Math.floor(seasonId / 10000) + 1}`;
}

function years(n: number | null | undefined): string {
  if (!n) return "–";
  return `${n} ${n === 1 ? "year" : "years"}`;
}

/** One sentence on the gap between what he is worth and what the market will likely pay. */
export function gapText(gap: number, status: string): string {
  if (Math.abs(gap) < 250_000) return "The market is likely to pay about what he is worth.";
  if (gap > 0) {
    return status === "RFA"
      ? `RFA discount: his RFA status likely saves his team about ${money(gap)} a season.`
      : `The market is likely to pay him about ${money(gap)} a season less than he is worth.`;
  }
  return `The market is likely to pay him about ${money(-gap)} a season more than he is worth.`;
}

/** What the press has said of his talks, in one sentence. */
export function talksText(t: ReportedTalks): string {
  const ask = t.asked ? ` and to be asking for ${money(t.asked)}` : "";
  const length = t.years ? ` over ${t.years} years` : "";
  return `He is reported to have turned down about ${money(t.refused)} a season${ask}${length}.`;
}

/** Average annual value for each contract length, with the suggested length highlighted. */
function TermBars({ terms, best, label }: { terms: { term: number; aav: string }[]; best: number | null; label: string }) {
  const max = Math.max(...terms.map((t) => Number(t.aav)), 1);
  return (
    <ol className="term-bars" aria-label={label}>
      {terms.map((t) => (
        <li key={t.term} className={t.term === best ? "best" : ""}>
          <span className="term-n">{t.term}y</span>
          <span className="term-bar"><span style={{ width: `${(Number(t.aav) / max) * 100}%` }} /></span>
          <span className="term-aav">{money(t.aav)}</span>
        </li>
      ))}
    </ol>
  );
}

/** Player page: the deal he deserves next to the one the market will likely give (Q2-Q6, Q8). */
export function NextContractCard({ n }: { n: PlayerNextContract }) {
  const best = n.deserved_term;
  const gap = n.gap === null ? null : Number(n.gap);
  const goalie = n.goalie_basis;
  const star = Number(n.deserved_star);
  const priced = n.likely_by_term.length > 0; // second version (2026-12-25)
  // Only one-year deals from the age of 35 may have them (age: at the start of the new deal).
  const withBonuses = priced && n.likely_term === 1 && Number(n.age) >= 35 && !n.likely_reported;
  return (
    <section className="card next-contract">
      <div className="card-head">
        <h2>Next contract</h2>
        <p className="muted small">
          <span className="tag">{n.fa_status}</span> {faSummer(n.season_id)}
          {n.age ? ` · age ${num(n.age, 0)} next season` : ""}
        </p>
      </div>

      {n.extension && (
        <p className="next-extended">
          Already extended: <strong>{money(n.extension.cap_hit)}</strong> × {years(n.extension.term)} from{" "}
          {season(n.season_id + 10001)}. The model's numbers below show how that deal compares.
          {n.extension.term === 1 && Number(n.age) >= 35 && " Any performance bonuses come on top of it."}
        </p>
      )}

      <div className="next-pair">
        <div className="next-box deserved">
          <span className="next-label" title={goalie ? "What his projected play is worth, fading year by year, at the price goalie deals pay per goal" : "What his projected play and his ice time are worth, at the prices signed deals pay for them"}>Deserved</span>
          <span className="next-aav">{money(n.deserved_aav)}</span>
          <span className="next-term">× {years(best)}</span>
          <span className="muted small">
            {goalie ? `Roughly ${money(goalie.low)} to ${money(goalie.high)}` : "Projected play and ice time, no RFA discount"}
          </span>
          {star > 0 && <span className="muted small">Includes a superstar premium of {money(star)}</span>}
        </div>
        <div className={`next-box likely ${n.likely_status !== "public" ? "pending" : ""}`}>
          <span className="next-label" title={goalie ? "What signed goalie deals say about his workload, level, age and status, at next season's cap" : "What signed deals say a player of his age, status, role and production gets, at next season's cap"}>Likely</span>
          {n.likely_aav !== null ? (
            <>
              <span className="next-aav">{money(n.likely_aav)}</span>
              <span className="next-term">× {years(n.likely_term)}</span>
              <span className="muted small">
                {goalie
                  ? "From signed goalie deals: workload, level and age"
                  : n.likely_low !== null && n.likely_high !== null
                    ? `Roughly ${money(n.likely_low)} to ${money(n.likely_high)}`
                    : `From the ${n.n_comparables} most similar signed deals`}
              </span>
              {withBonuses && <span className="muted small">Performance bonuses included</span>}
            </>
          ) : (
            <>
              <span className="next-aav muted">–</span>
              <span className="muted small">
                {n.likely_status === "none" ? "Too little NHL data for an estimate" : goalie ? "The market guess for goalies is still being tested" : "The market estimate is still being tested"}
              </span>
            </>
          )}
        </div>
      </div>

      {!n.extension && n.likely_stay_aav != null && (
        <p className="next-gap">
          If he stays with his team: <strong>{money(n.likely_stay_aav)}</strong> × {years(n.likely_stay_term)}.{" "}
          {n.likely_new_aav !== null && (
            <>
              {n.fa_status === "RFA" ? "On an offer sheet from another team, roughly" : "With a new team"}:{" "}
              <strong>{money(n.likely_new_aav)}</strong> × {years(n.likely_new_term)}.
            </>
          )}
        </p>
      )}

      {n.likely_reported && (
        <p className="next-gap">
          {talksText(n.likely_reported)} The likely number takes that into account; signed deals alone say{" "}
          {money(n.likely_reported.model_aav)} × {years(n.likely_reported.model_term)}.{" "}
          <span className="muted small">
            Reported by{" "}
            {n.likely_reported.sources.map((s, i) => (
              <span key={s.url}>
                {i > 0 && ", "}
                <a href={s.url} target="_blank" rel="noreferrer">{s.publisher}</a>
              </span>
            ))}
            , as of {n.likely_reported.as_of}.
          </span>
        </p>
      )}

      {gap !== null && (
        <p className={`next-gap ${gap >= 0 ? "pos" : "neg"}`}>
          {gapText(gap, n.fa_status)}
        </p>
      )}

      {goalie && (
        <p className="muted small">
          Based on {goalie.games} NHL {goalie.games === 1 ? "game" : "games"} over this season and the last three. Goalie results
          are mostly luck over that many games, so his own count {Math.round(goalie.signal * 100)}% and the league average
          the rest. About half of goalies like him end up worth something inside the range above.
        </p>
      )}

      <h3 className="next-sub">Deserved AAV by term</h3>
      <TermBars terms={n.deserved_by_term} best={best} label="Deserved average annual value for each contract length" />
      <p className="muted small">
        {goalie
          ? "Highlighted: the longest term the model would offer. Goalies get at most three years, or five if they are under 27 and better than average, because a goalie's level today says little about him after that."
          : "Highlighted: the longest term whose last year is still worth at least three quarters of the average (as a share of the cap), ending by age 37. Smaller deals are kept shorter."}
      </p>

      {priced && (
        <>
          <h3 className="next-sub">Likely AAV by term</h3>
          <TermBars terms={n.likely_by_term} best={n.likely_term} label="Likely average annual value for each contract length" />
          <p className="muted small">
            {n.likely_reported?.years
              ? "Highlighted: the length both sides are reported to have in mind."
              : "Highlighted: the length players like him usually sign for."}{" "}
            Longer deals cost more a year.
          </p>
        </>
      )}

      {n.comparables.length > 0 && (
        <>
          <h3 className="next-sub">Most similar signed deals</h3>
          <div className="scroll">
            <table className="table">
              <thead>
                <tr>
                  <th>Player</th>
                  <th>Signed</th>
                  <th className="num">Age</th>
                  <th className="num hide-sm">P/82</th>
                  <th className="num hide-sm">TOI/GP</th>
                  <th className="num">Cap hit</th>
                  <th className="num">At {season(n.season_id + 10001)} cap</th>
                  <th className="num">Term</th>
                </tr>
              </thead>
              <tbody>
                {n.comparables.map((c) => (
                  <tr key={`${c.player_id}-${c.signing_season}`}>
                    <td><Link to={`/players/${c.player_id}`}>{c.name ?? c.player_id}</Link> <span className="tag">{c.status}</span></td>
                    <td>{season(c.signing_season)}</td>
                    <td className="num">{num(c.age, 0)}</td>
                    <td className="num hide-sm">{num(c.points_per82, 0)}</td>
                    <td className="num hide-sm">{num(c.toi_per_game, 1)}</td>
                    <td className="num">{money(c.cap_hit)}</td>
                    <td className="num" title={`${(c.cap_pct * 100).toFixed(2)}% of the cap`}>{money(c.aav_now)}</td>
                    <td className="num">{c.term} y</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="source">The same share of the cap at {season(n.season_id + 10001)}'s upper limit.{priced ? " Shown for context: the likely number is fitted to all signed deals, not only these. Cap hits leave out performance bonuses." : ""}</p>
        </>
      )}
    </section>
  );
}
