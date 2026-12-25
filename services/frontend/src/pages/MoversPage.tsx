import { Link, useSearchParams } from "react-router-dom";
import { getJson, useApi, type Movers } from "../api";
import { MoverList } from "../components/MoverList";
import { Empty, Status } from "../components/Status";
import { coverage } from "../movers";

/** Whose contract value moved most in a week because of games, and why (Ville 2026-12-25). */
export function MoversPage() {
  const [params, setParams] = useSearchParams();
  const wanted = params.get("pos") ?? "";
  const position = ["F", "D", "G"].includes(wanted) ? wanted : "";
  const week = useApi(`movers:${position}`, () => getJson<Movers>("/movers", { position, limit: 10 }));
  const w = week.data;
  return (
    <>
      <header className="page-head">
        <p className="eyebrow">Last seven days</p>
        <h1>Risers and fallers of the week</h1>
        <p className="muted">
          Whose contract gained or lost the most value in the last week of games, and what in his game moved it. The
          amounts are a season's worth, over the whole contract.
        </p>
      </header>
      <section className="card">
        <div className="card-head">
          <p className="muted" aria-live="polite">{w && coverage(w)}</p>
          <div className="filters">
            <select
              value={position}
              aria-label="Position"
              onChange={(e) => setParams(e.target.value ? { pos: e.target.value } : {}, { replace: true, preventScrollReset: true })}
            >
              <option value="">All positions</option>
              <option value="F">Forwards</option>
              <option value="D">Defense</option>
              <option value="G">Goalies</option>
            </select>
          </div>
        </div>
        <Status loading={week.loading && !w} error={week.error} lines={8} />
        {w && !w.since && w.left_out > 0 && (
          <Empty title="Nothing to compare this week">
            More than the games changed between the updates, such as the model itself. The list is back after two nightly
            updates of the same model.
          </Empty>
        )}
        {w && !w.since && w.left_out === 0 && (
          <Empty title="The first week is being collected">
            Values are compared from one night to the next, so the first risers and fallers appear after two nightly updates
            of the same model.
          </Empty>
        )}
        {w?.since && (
          <div className="mv-two">
            <MoverList title="Risers" rows={w.risers} up />
            <MoverList title="Fallers" rows={w.fallers} up={false} />
          </div>
        )}
      </section>
      <section className="card prose notes">
        <h2>How to read this</h2>
        <ul>
          <li>
            <strong>Only games count.</strong> The model is still being improved, and a new version moves many values at once.
            Those nights are left out, and so are nights when nearly every value moved the same way. A correction to one
            player's old statistics can still slip through.
          </li>
          <li>
            <strong>A week is a small sample.</strong> The value rests on several seasons, so a few games move it only a
            little. A big week is news, not proof that a player has changed.
          </li>
          <li>
            <strong>Missed games count too.</strong> A player who sits out adds less to his team this season, and his value slips.
          </li>
          <li>
            <strong>The reasons are the model's.</strong> They name the parts of his game that moved most in the forecast for this
            season. Ice time is one of them: a regular who plays more is worth more.
          </li>
          <li>
            <strong>Last night's games may be missing.</strong> The update starts while the late games are still on, and
            changes under $50K are not listed.
          </li>
        </ul>
        <p>What the value means is explained in <Link to="/methodology">How the contract value model works</Link>.</p>
      </section>
    </>
  );
}
