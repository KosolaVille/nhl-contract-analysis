import { useEffect, useMemo, useState, type CSSProperties } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { getCached, getJson, useApi, type PlayerCard as Card, type PlayerSummary } from "../api";
import { compareRows, isGoalie, parseIds, type Scope } from "../cards";
import { Duel } from "../components/Duel";
import { PlayerCard } from "../components/PlayerCard";
import { PlayerSearch } from "../components/PlayerSearch";
import { Avatar } from "../components/RowCells";
import { Empty, Status } from "../components/Status";
import { accentColor } from "../data/teamInfo";
import { season } from "../format";

const MAX = 3;

/** Two players face to face (Duel); one or three as cards, then each stat as bars with the leader marked. */
export function ComparePage() {
  const [params, setParams] = useSearchParams();
  const ids = parseIds(params.get("ids"), MAX);
  const scope: Scope = params.get("scope") === "career" ? "career" : "season";
  const [note, setNote] = useState<string | null>(null);

  const key = ids.join(",");
  // The answer carries the ids it was asked for: right after a pick, the previous answer is
  // still in hand for one render and must not be read as "the new player was not found".
  const res = useApi(key ? `cmp:${key}` : null, () =>
    getJson<Card[]>("/cards", { ids: key }).then((rows) => ({ key, rows })),
  );
  const fresh = res.data?.key === key;
  const cards = { data: res.data?.rows, loading: res.loading || (key !== "" && !fresh && !res.error), error: res.error };
  // Keep the visitor's order, not the API's. Goalies and skaters never share a table: a mixed
  // link keeps the kind of the first player.
  const picked = useMemo(() => {
    const found = ids.map((id) => cards.data?.find((c) => c.player_id === id)).filter((c): c is Card => Boolean(c));
    return found.filter((c) => isGoalie(c) === isGoalie(found[0]));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [cards.data, key]);
  // Ids the API did not return (not on a team now, or the other kind of player): drop them
  // from the link so they do not take up a slot.
  useEffect(() => {
    if (!fresh || res.loading) return;
    const keep = picked.map((c) => c.player_id);
    if (keep.length !== ids.length) {
      setNote(keep.length ? "Some players could not be compared: only current players, and goalies only with goalies." : "Only players currently on an NHL team can be compared.");
      setIds(keep);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [res.data, res.loading, key]);
  const rows = useMemo(() => compareRows(picked, scope), [picked, scope]);

  const setIds = (next: number[]) => {
    const p = new URLSearchParams(params);
    if (next.length) p.set("ids", next.join(","));
    else p.delete("ids");
    setParams(p, { replace: true, preventScrollReset: true });
  };
  const add = (p: PlayerSummary) => {
    setNote(null);
    if (ids.includes(p.player_id)) return;
    if (ids.length >= MAX) return setNote(`Up to ${MAX} players at a time. Remove one first.`);
    if (ids.length && cards.loading) return setNote("One moment, still loading the first pick.");
    if (picked.length && isGoalie(picked[0]) !== (p.position === "G")) {
      return setNote("Goalies are compared with goalies, skaters with skaters.");
    }
    setIds([...ids, p.player_id]);
  };
  const setScope = (s: Scope) => {
    const p = new URLSearchParams(params);
    if (s === "career") p.set("scope", s);
    else p.delete("scope");
    setParams(p, { replace: true, preventScrollReset: true });
  };

  const period = scope === "career" ? "NHL career, regular season" : picked.length ? `Regular season ${season(picked[0].season_id)}` : "";

  return (
    <div className="compare-page">
      <header className="page-head">
        <h1>Compare players</h1>
        <p className="muted">Pick up to three players. The link in the address bar shares the comparison.</p>
      </header>

      <section className="card">
        <div className="compare-pick">
          {ids.length < MAX && (
            <PlayerSearch onSelect={add} id="compare-search" placeholder={ids.length ? "Add a player" : "Search a player to compare"} />
          )}
          <div className="compare-chips">
            {picked.map((c) => (
              <span key={c.player_id} className="compare-chip">
                <Avatar url={c.headshot_url} first={c.first_name} last={c.last_name} />
                {c.first_name} {c.last_name}
                <button type="button" aria-label={`Remove ${c.first_name} ${c.last_name}`} onClick={() => setIds(ids.filter((i) => i !== c.player_id))}>×</button>
              </span>
            ))}
          </div>
          {picked.length > 0 && (
            <div className="segmented" role="radiogroup" aria-label="Period" style={{ marginLeft: "auto" }}>
              {(["season", "career"] as const).map((s) => (
                <button key={s} role="radio" aria-checked={scope === s} className={scope === s ? "active" : ""} onClick={() => setScope(s)}>
                  {s === "season" ? `Season ${season(picked[0].season_id)}` : "Career"}
                </button>
              ))}
            </div>
          )}
        </div>
        {note && <p className="compare-note" role="status">{note}</p>}
      </section>

      {ids.length > 0 && <Status loading={cards.loading} error={cards.error} lines={5} />}
      {ids.length === 0 && <QuickPicks onPick={setIds} />}

      {picked.length === 2 && <Duel cards={[picked[0], picked[1]]} rows={rows} caption={period} />}
      {(picked.length === 1 || picked.length > 2) && (
        <>
          <div className="compare-cards" style={{ "--n": picked.length } as CSSProperties}>
            {picked.map((c) => <PlayerCard key={c.player_id} card={c} />)}
          </div>
          {picked.length === 1 && <p className="muted" style={{ textAlign: "center" }}>Add another player to see who leads each stat.</p>}
          <section className="card">
            <h2>{period}</h2>
            <div className="scroll">
              <table className="compare-table">
                <thead>
                  <tr>
                    <th scope="col"><span className="visually-hidden">Stat</span></th>
                    {picked.map((c) => (
                      <th key={c.player_id} scope="col" style={{ color: accentColor(c.current_team_abbrev ?? "") }}>
                        <Link to={`/players/${c.player_id}`}>{c.last_name}</Link>
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {rows.map((r) => (
                    <tr key={r.label}>
                      <th scope="row">{r.title ? <abbr title={r.title}>{r.label}</abbr> : r.label}</th>
                      {r.values.map((v, i) => (
                        <td
                          key={i}
                          className={`${r.leader === i ? "cmp-lead" : ""} ${(r.raw[i] ?? 0) < 0 ? "cmp-neg" : ""}`}
                          style={{ "--team": accentColor(picked[i].current_team_abbrev ?? "") } as CSSProperties}
                        >
                          <div className="cmp-cell">
                            <span className="cmp-val">{r.short ? <><span className="label-full">{v}</span><span className="label-short">{r.short[i]}</span></> : v}</span>
                            <span className="cmp-bar" aria-hidden="true"><span style={{ width: `${r.bars[i]}%` }} /></span>
                          </div>
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p className="source">Model value and surplus are per season over the whole contract. ▲ marks the leader.</p>
          </section>
        </>
      )}
    </div>
  );
}

/** Ready-made comparisons for an empty page: the league's top scorers, top goalies, best bargains. */
function QuickPicks({ onPick }: { onPick: (ids: number[]) => void }) {
  const all = useApi("cards", () => getCached<Card[]>("/cards"));
  const sets = useMemo(() => {
    const cs = all.data ?? [];
    const skaters = cs.filter((c) => !isGoalie(c));
    const goalies = cs.filter(isGoalie).sort((a, b) => (b.season.wins ?? 0) - (a.season.wins ?? 0));
    const bargains = [...skaters].filter((c) => c.surplus !== null).sort((a, b) => Number(b.surplus) - Number(a.surplus));
    return [
      { label: "Top 3 scorers", ids: skaters.slice(0, 3) },
      { label: "Top 3 goalies by wins", ids: goalies.slice(0, 3) },
      { label: "3 best-value contracts", ids: bargains.slice(0, 3) },
    ].filter((s) => s.ids.length >= 2);
  }, [all.data]);
  return (
    <section className="card compare-empty">
      <Empty title="Nobody picked yet">Search above, or start from one of these.</Empty>
      <div className="btn-row">
        {sets.map((s) => (
          <button key={s.label} type="button" className="btn-link" onClick={() => onPick(s.ids.map((c) => c.player_id))}>
            {s.label}: {s.ids.map((c) => c.last_name).join(", ")}
          </button>
        ))}
      </div>
    </section>
  );
}
