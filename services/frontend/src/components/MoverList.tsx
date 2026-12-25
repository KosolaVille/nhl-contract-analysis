import { Link } from "react-router-dom";
import { getCached, useApi, type Mover, type Movers } from "../api";
import { moneyShort, signedMoneyShort } from "../format";
import { coverage, why, workload } from "../movers";
import { Avatar } from "./RowCells";

/** One column: the players whose value went this way, the biggest change first. */
export function MoverList({ title, rows, up, brief = false }: { title: string; rows: Mover[]; up: boolean; brief?: boolean }) {
  return (
    <div className="mv-col">
      <h3><span className={up ? "mv-up" : "mv-down"} aria-hidden="true">{up ? "▲" : "▼"}</span> {title}</h3>
      {rows.length === 0 && <p className="muted">Nobody moved by more than $50K.</p>}
      <ol className="mv-list">
        {rows.map((m) => (
          <li key={m.contract_id}>
            <Avatar url={m.headshot_url} first={m.first_name} last={m.last_name} />
            <div className="mv-who">
              <Link to={`/players/${m.player_id}?view=contract`}>{m.first_name} {m.last_name}</Link>
              <span className="muted">{[m.position, m.current_team_abbrev, !brief && workload(m)].filter(Boolean).join(" · ")}</span>
              {!brief && <span>{why(m)}</span>}
            </div>
            <div className="mv-num">
              <strong className={up ? "mv-up" : "mv-down"}>{signedMoneyShort(m.change)}</strong>
              <span className="muted">now {moneyShort(m.value)}</span>
              {!brief && <span className="muted">paid {moneyShort(m.cap_hit)}</span>}
            </div>
          </li>
        ))}
      </ol>
    </div>
  );
}

/** Front page: the top three each way. Hidden until there is something to compare. */
export function MoversTeaser() {
  const week = useApi("movers:teaser", () => getCached<Movers>("/movers?limit=3"));
  const w = week.data;
  if (!w || w.risers.length + w.fallers.length === 0) return null;
  return (
    <section className="card" aria-labelledby="movers-title">
      <div className="card-head">
        <h2 id="movers-title">Risers and fallers of the week</h2>
        <Link to="/movers">See all and why</Link>
      </div>
      <p className="muted">How much the games changed what a contract is worth per season. {coverage(w)}</p>
      <div className="mv-two">
        <MoverList title="Risers" rows={w.risers} up brief />
        <MoverList title="Fallers" rows={w.fallers} up={false} brief />
      </div>
    </section>
  );
}
