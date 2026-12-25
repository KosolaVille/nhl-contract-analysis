import { Link, useSearchParams } from "react-router-dom";
import { getCached, getJson, useApi, type ModelInfo, type NextContractRow } from "../api";
import { Avatar, RankCell, TeamCellLink } from "../components/RowCells";
import { Empty, Status } from "../components/Status";
import { talksText } from "../components/NextContractCard";
import { money, moneyShort, num, signedMoney, signedMoneyShort } from "../format";

type FaStatus = "UFA" | "RFA";
type Order = "deserved" | "likely" | "gap" | "overpay";
const SIZES = [25, 50, 100];
const FEW_GAMES = 50; // a goalie with fewer: the list says so next to his name
const ORDERS: { id: Order; label: string }[] = [
  { id: "deserved", label: "Deserved AAV" },
  { id: "likely", label: "Likely AAV" },
  { id: "gap", label: "Market underpays most" },
  { id: "overpay", label: "Market overpays most" },
];

const tone = (gap: string | null) => (gap === null ? "muted" : Number(gap) >= 0 ? "pos" : "neg");

function Deal({ aav, term }: { aav: string | null | undefined; term: number | null | undefined }) {
  if (aav == null) return <span className="muted">–</span>;
  return (
    <>
      <span className="label-full">{money(aav)}</span><span className="label-short">{moneyShort(aav)}</span>{" "}
      <span className="muted">× {term}</span>
    </>
  );
}

/** Upcoming free agents (Ville 2026-12-11): deserved vs likely next contract, RFA and UFA tabs. */
export function FreeAgentsPage() {
  const [params, setParams] = useSearchParams();
  const status: FaStatus = params.get("status") === "RFA" ? "RFA" : "UFA";
  const order = (ORDERS.find((o) => o.id === params.get("order"))?.id ?? "deserved") as Order;
  const size = SIZES.includes(Number(params.get("top"))) ? Number(params.get("top")) : 25;
  const position = ["F", "D", "G"].includes(params.get("pos") ?? "") ? (params.get("pos") as string) : "";
  const set = (key: string, value: string, fallback: string) =>
    setParams(
      (prev) => {
        const next = new URLSearchParams(prev);
        if (value === fallback) next.delete(key);
        else next.set(key, value);
        return next;
      },
      { replace: true, preventScrollReset: true },
    );
  const model = useApi("model", () => getCached<ModelInfo>("/model"));
  const rows = useApi(`fa:${status}:${order}:${size}:${position}`, () =>
    getJson<NextContractRow[]>("/next-contracts", { status, order, limit: size, position: position || undefined }),
  );
  const year = model.data ? Math.floor(model.data.season_id / 10000) + 1 : null;
  const likelyShown = rows.data?.some((r) => r.likely_aav !== null) ?? false;

  const byTeam = rows.data?.some((r) => r.likely_stay_aav != null) ?? false;
  const goalies = rows.data?.some((r) => r.position_group === "G") ?? false;

  return (
    <>
      <header className="page-head">
        <p className="eyebrow">Next contracts</p>
        <h1>Free agents{year ? ` ${year}` : ""}</h1>
        <p className="muted">
          Every player whose contract ends this season: the deal his play deserves, and the deal the market will
          likely give him. Players who have already extended are left out.
        </p>
      </header>

      <section className="card">
        <div className="card-head">
          <div className="tabs" role="tablist">
            {(["UFA", "RFA"] as const).map((s) => (
              <button key={s} className={`tab ${status === s ? "active" : ""}`} role="tab" aria-selected={status === s} onClick={() => set("status", s, "UFA")}>
                {s === "UFA" ? "Unrestricted (UFA)" : "Restricted (RFA)"}
              </button>
            ))}
          </div>
          <div className="filters">
            <select value={order} onChange={(e) => set("order", e.target.value, "deserved")} aria-label="Order">
              {ORDERS.map((o) => (
                <option key={o.id} value={o.id} disabled={o.id !== "deserved" && !likelyShown}>{o.label}</option>
              ))}
            </select>
            <select value={size} onChange={(e) => set("top", e.target.value, "25")} aria-label="List size">
              {SIZES.map((n) => <option key={n} value={n}>Top {n}</option>)}
            </select>
            <select value={position} onChange={(e) => set("pos", e.target.value, "")} aria-label="Position">
              <option value="">All positions</option>
              <option value="F">Forwards</option>
              <option value="D">Defense</option>
              <option value="G">Goalies</option>
            </select>
          </div>
        </div>
        <Status loading={rows.loading} error={rows.error} />
        {rows.data && rows.data.length === 0 && <Empty title="No upcoming free agents yet">The list fills after the next model run.</Empty>}
        {rows.data && rows.data.length > 0 && (
          <div className="scroll">
            <table className="table contract-table fa-table">
              <thead>
                <tr>
                  <th className="num hide-sm">#</th>
                  <th className="player-col">Player</th>
                  <th className="hide-sm">Pos</th>
                  <th className="team-col">Team</th>
                  <th className="num hide-sm">Age</th>
                  <th className="num hide-sm">Cap hit now</th>
                  <th className="num">Deserved</th>
                  <th className="num">Likely</th>
                  {byTeam && <th className="num hide-sm" title="The likely deal if he signs again with the team he is on, for up to 7 years">Same team</th>}
                  {byTeam && (
                    status === "UFA"
                      ? <th className="num hide-sm" title="The likely deal on the open market, for up to 6 years">New team</th>
                      : <th className="num hide-sm" title="A rough guess at what another team would have to offer. His own team can match it.">Offer sheet</th>
                  )}
                  <th className="num hide-sm">Deserved − Likely</th>
                </tr>
              </thead>
              <tbody>
                {rows.data.map((r, i) => (
                  <tr key={r.player_id}>
                    <RankCell rank={i + 1} />
                    <td className="player-col">
                      <Link to={`/players/${r.player_id}`} className="row-player">
                        <Avatar url={r.headshot_url} first={r.first_name} last={r.last_name} />
                        <span>{r.first_name} {r.last_name}</span>
                      </Link>
                      {r.likely_reported && (
                        <span className="tag few-games" title={talksText(r.likely_reported)}>Talks</span>
                      )}
                      {r.nhl_games !== null && r.nhl_games < FEW_GAMES && (
                        <span className="tag few-games" title="Very little NHL data behind this goalie's numbers">
                          {r.nhl_games} NHL {r.nhl_games === 1 ? "game" : "games"}
                        </span>
                      )}
                    </td>
                    <td className="hide-sm">{r.position}</td>
                    <td><TeamCellLink abbrev={r.team_abbrev} /></td>
                    <td className="num hide-sm">{r.age ? num(r.age, 0) : "–"}</td>
                    <td className="num hide-sm">{money(r.current_cap_hit)}</td>
                    <td className="num"><strong><Deal aav={r.deserved_aav} term={r.deserved_term} /></strong></td>
                    <td className="num">
                      <Deal aav={r.likely_aav} term={r.likely_term} />
                      {r.gap !== null && <span className={`gap-line ${tone(r.gap)}`}><span className="muted">Gap</span> {signedMoneyShort(r.gap)}</span>}
                    </td>
                    {byTeam && <td className="num hide-sm"><Deal aav={r.likely_stay_aav} term={r.likely_stay_term} /></td>}
                    {byTeam && <td className="num hide-sm"><Deal aav={r.likely_new_aav} term={r.likely_new_term} /></td>}
                    <td className={`num hide-sm ${tone(r.gap)}`}>{signedMoney(r.gap)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <p className="source">
          <span className="label-short">Gap is deserved minus likely. Prices by team are on wider screens. </span>
          {position !== "G" && (
            <>
              {goalies ? "Skaters: deserved" : "Deserved"} is his projected play and ice time, priced at what signed deals
              pay for them, at the longest term whose last year still earns its keep. Likely is fitted to signed deals: the
              length players of his age, role and production sign for, then the price of a deal that long, at next season's
              cap. For a one-year deal at 35 or older it includes performance bonuses. In testing about half of deals landed within 25% of it. Players tagged “Talks” have turned
              down an offer according to the press, and their likely deal is above it.{" "}
            </>
          )}
          {byTeam && status === "UFA" && (
            <>
              Same team and new team split the likely deal in two: for a deal of the same length, players who stay
              have taken a little less a year, but they sign for longer, and longer deals cost more a year. A new team can
              offer six years at most, his own team seven.{" "}
            </>
          )}
          {byTeam && status === "RFA" && (
            <>
              A team that cannot agree with an RFA usually trades him while his rights are worth something: about a
              quarter of RFA deals were signed with a team that had just traded for him, for about the same money. So
              same team is also the likely deal after a trade. The offer sheet is a rough guess from
              the few signed since 2019, shown for players likely to get at least 4% of the cap.{" "}
            </>
          )}
          {goalies && (
            <>
              Goalies: deserved lets both workload and level fade year by year, for at most three years, or five for a good
              goalie under 27. Likely is fitted to signed goalie deals. Goalie results swing far more from season to season,
              so treat these numbers as rough.{" "}
            </>
          )}
          {!likelyShown && rows.data && rows.data.length > 0 && "The likely column appears once it beats simpler guesses in testing. "}
          A positive gap means the market likely pays less than the player is worth.{" "}
          <Link to="/methodology#next-contract">How it works</Link>
        </p>
      </section>
    </>
  );
}
