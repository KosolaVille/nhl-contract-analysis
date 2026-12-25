import { useEffect, useState } from "react";
import { ApiError, getCached, useApi, type SeasonOutlook, type TradePlayer } from "../api";
import { effectText, notCounted, notPlaying, percent, tradeEffect, type PlayoffEffect } from "../playoffOdds";
import type { Trade } from "../tradeSim";

type Effects = [PlayoffEffect, PlayoffEffect];

/** Plays the season on in short slices, so the page keeps answering meanwhile. */
function useTradeEffect(data: SeasonOutlook | undefined, teams: [string, string], sends: [number[], number[]]) {
  const key = JSON.stringify([teams, sends]);
  const [got, setGot] = useState<{ key: string; teams: string; traded: boolean; effects: Effects | null } | null>(null);
  useEffect(() => {
    if (!data) return;
    const steps = tradeEffect(data, teams, sends);
    let timer = window.setTimeout(function slice() {
      const end = performance.now() + 12;
      while (performance.now() < end) {
        const { done, value } = steps.next();
        if (done) return setGot({ key, teams: teams.join(), traded: sends.some((s) => s.length > 0), effects: value ?? null });
      }
      timer = window.setTimeout(slice, 0);
    }, 150);
    return () => window.clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [data, key]);
  // Until the new answer is ready the last one stays, unless it is about other teams.
  const last = got?.teams === teams.join() ? got : null;
  return { effects: last?.effects ?? null, traded: last?.traded ?? false, stale: last !== null && last.key !== key, ready: last !== null };
}

function Team({ name, effect, traded }: { name: string; effect: PlayoffEffect; traded: boolean }) {
  const up = effect.after >= effect.before;
  const [from, to] = [Math.min(effect.before, effect.after), Math.max(effect.before, effect.after)];
  return (
    <div className="po-team">
      <h4>{name}</h4>
      <p className="po-chance">
        {traded && <><span className="muted">{percent(effect.before)}</span> <span aria-hidden="true">→</span><span className="visually-hidden">to</span> </>}
        <strong>{percent(effect.after)}</strong>
      </p>
      <div className="po-bar" aria-hidden="true">
        <span className="po-kept" style={{ width: `${from * 100}%` }} />
        <span className={up ? "po-gain" : "po-loss"} style={{ width: `${(to - from) * 100}%` }} />
      </div>
      {traded && <p className="small">{effectText(effect)}</p>}
    </div>
  );
}

/** How a trade moves the two teams' chances to make the playoffs (Ville 2026-12-25). */
export function PlayoffOdds({ trade, names, players }: { trade: Trade; names: [string, string]; players: Map<number, TradePlayer> }) {
  const outlook = useApi("season-outlook", () => getCached<SeasonOutlook>("/season-outlook"));
  const ids = trade.sends.map((ps) => ps.flatMap((p) => (p.kind === "player" ? [p.id] : []))) as [number[], number[]];
  const { effects, traded, stale, ready } = useTradeEffect(outlook.data, trade.teams, ids);
  // Not built yet, or no games left: nothing to show.
  if (outlook.error instanceof ApiError && outlook.error.status === 404) return null;
  if (outlook.error || (ready && !effects)) return <p className="muted small">Playoff chances are not available right now.</p>;
  const named = (list: number[]) => list.map((id) => players.get(id)?.last_name ?? String(id)).join(", ");
  const missing = outlook.data ? named(notCounted(outlook.data, ids.flat())) : "";
  const sitting = outlook.data ? named(notPlaying(outlook.data, ids.flat())) : "";
  return (
    <div className="po" aria-busy={!effects || stale}>
      <h3>Chance to make the playoffs</h3>
      {effects ? (
        <div className={`po-teams ${stale ? "po-stale" : ""}`} aria-live="polite">
          {effects.map((e, i) => <Team key={trade.teams[i]} name={names[i]} effect={e} traded={traded} />)}
        </div>
      ) : (
        <p className="muted">Playing the rest of the season…</p>
      )}
      {missing && <p className="muted small">Not counted, because not on an NHL roster now: {missing}.</p>}
      {sitting && <p className="muted small">Not in the last lineup, so losing him does not count against his old team: {sitting}.</p>}
      {outlook.data && <p className="muted small">Standings and lineups as of {new Date(outlook.data.built_at).toLocaleDateString("en-US", { month: "long", day: "numeric" })}.</p>}
    </div>
  );
}
