import { Link } from "react-router-dom";
import type { Lineup, LineupPlayer, LineupUnit } from "../api";
import { categoryClass, moneyShort, toi } from "../format";
import { sharedNames, unitNote } from "../lineup";
import { Avatar } from "./RowCells";

type Shown = Pick<Lineup, "forwards" | "defence" | "goalies">;

/**
 * A lineup on the ice: forward lines, defence pairs and goalies. It fetches nothing, so any page
 * can show any lineup. With `onSelect` a player is a button (to swap him, say), otherwise a link
 * to his page. `marked` players are lit up.
 */
export function LineupBoard({ lineup, marked, onSelect, goalieLabels = ["Starter", "Backup"] }: {
  lineup: Shown;
  marked?: ReadonlySet<number>;
  onSelect?: (player: LineupPlayer) => void;
  goalieLabels?: string[];
}) {
  const shared = sharedNames([...lineup.forwards, ...lineup.defence].flatMap((u) => u.players).concat(lineup.goalies));
  const tile = (p: LineupPlayer, label: string = p.slot) => (
    <Tile key={p.player_id} player={p} name={shared.has(p.last_name) ? `${p.first_name[0]}. ${p.last_name}` : p.last_name} label={label} marked={marked?.has(p.player_id) ?? false} onSelect={onSelect} />
  );
  const units = (list: LineupUnit[], size: number, name: string) =>
    list.map((u, i) => {
      const note = unitNote(u);
      const title = u.players.length < size ? "Extra" : `${name} ${i + 1}`;
      return (
        <li key={u.players.map((p) => p.player_id).join("-")} className="lu-unit">
          <p className="lu-unit-head"><span>{title}</span>{note && <span className="lu-note">{note}</span>}</p>
          <div className={`lu-row lu-row-${size}`}>{u.players.map((p) => tile(p))}</div>
        </li>
      );
    });
  return (
    <div className="lu-board">
      <div>
        <h3>Forwards</h3>
        <ol className="lu-units">{units(lineup.forwards, 3, "Line")}</ol>
      </div>
      <div>
        <h3>Defence</h3>
        <ol className="lu-units">{units(lineup.defence, 2, "Pair")}</ol>
        <h3>Goalies</h3>
        <div className="lu-row lu-row-2">{lineup.goalies.map((p, i) => tile(p, goalieLabels[i] ?? "G"))}</div>
      </div>
    </div>
  );
}

function Tile({ player: p, name, label, marked, onSelect }: { player: LineupPlayer; name: string; label: string; marked: boolean; onSelect?: (p: LineupPlayer) => void }) {
  const className = `lu-tile ${marked ? "is-marked" : ""}`;
  const body = (
    <>
      <span className="lu-who">
        <Avatar url={p.headshot_url} first={p.first_name} last={p.last_name} />
        <span className="lu-name">
          <small>{label}{p.toi_sec ? ` · ${toi(p.toi_sec)}` : ""}</small>
          <strong title={`${p.first_name} ${p.last_name}`}>{name}</strong>
        </span>
      </span>
      <span className="lu-money">
        <span className="lu-value" title={p.value_estimated ? "Rough estimate: his contract is not on file" : "Model value of a full season"}>
          {p.category && <i className={`lu-dot ${categoryClass(p.category)}`} title={p.category} />}
          {p.value ? `${p.value_estimated ? "~" : ""}${moneyShort(p.value)}` : "–"}
        </span>
        <span className="lu-cap">{p.cap_hit ? `paid ${moneyShort(p.cap_hit)}` : "pay n/a"}</span>
      </span>
    </>
  );
  if (onSelect) return <button type="button" className={className} onClick={() => onSelect(p)}>{body}</button>;
  if (!p.has_page) return <div className={className}>{body}</div>;
  return <Link className={className} to={`/players/${p.player_id}`}>{body}</Link>;
}
