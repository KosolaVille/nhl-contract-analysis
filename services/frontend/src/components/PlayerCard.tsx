import { useEffect, useRef, useState, type CSSProperties, type PointerEvent } from "react";
import { Link } from "react-router-dom";
import { getCached, useApi, type PlayerCard as Card, type Team } from "../api";
import { frontStats, isGoalie, rarity, svPct } from "../cards";
import { TEAM_INFO, accentColor } from "../data/teamInfo";
import { age, money, num, positionName, season, signedMoney, toi } from "../format";
import { useCardImage } from "../playerImage";
import { TeamLogo } from "./TeamLogo";

const POS_SHORT: Record<string, string> = { C: "C", L: "LW", R: "RW", D: "D", G: "G" };

/**
 * A collectible-style player card. It tilts toward the pointer with a moving glare, and a click
 * (or Enter) flips it to the back: contract, model value and season/career lines.
 * `live` = the card the visitor is looking at; others stay still and skip the image lookup
 * until they are near (`load`).
 */
export function PlayerCard({
  card,
  live = true,
  load = true,
  flipped: flippedProp,
  onFlip,
}: {
  card: Card;
  live?: boolean;
  load?: boolean;
  flipped?: boolean;
  onFlip?: (f: boolean) => void;
}) {
  const [flippedState, setFlippedState] = useState(false);
  const flipped = flippedProp ?? flippedState;
  const setFlipped = (f: boolean) => (onFlip ? onFlip(f) : setFlippedState(f));
  const el = useRef<HTMLDivElement>(null);
  const teams = useApi("teams", () => getCached<Team[]>("/teams"));
  const team = teams.data?.find((t) => t.team_abbrev === card.current_team_abbrev);
  const abbrev = card.current_team_abbrev ?? "";
  const info = TEAM_INFO[abbrev];
  const img = useCardImage(card, load);
  const r = rarity(card.category);
  const [wide, setWide] = useState(false);
  useEffect(() => setWide(false), [img?.src]);

  const style = {
    "--team": accentColor(abbrev),
    "--team-1": info?.primary ?? "#16304f",
    "--team-2": info?.secondary ?? "#7fd3ff",
  } as CSSProperties;

  const onMove = (e: PointerEvent<HTMLDivElement>) => {
    if (!live || e.pointerType === "touch" || !el.current) return;
    const b = el.current.getBoundingClientRect();
    const x = (e.clientX - b.left) / b.width;
    const y = (e.clientY - b.top) / b.height;
    el.current.style.setProperty("--rx", `${(0.5 - y) * 16}deg`);
    el.current.style.setProperty("--ry", `${(x - 0.5) * 20}deg`);
    el.current.style.setProperty("--mx", `${x * 100}%`);
    el.current.style.setProperty("--my", `${y * 100}%`);
    el.current.style.setProperty("--glare", "1");
  };
  const onLeave = () => {
    if (!el.current) return;
    for (const p of ["--rx", "--ry"]) el.current.style.setProperty(p, "0deg");
    el.current.style.setProperty("--glare", "0");
  };

  const name = `${card.first_name} ${card.last_name}`;
  const goalie = isGoalie(card);

  return (
    <div
      ref={el}
      className={`pcard finish-${r} ${flipped ? "is-flipped" : ""} ${live ? "is-live" : ""}`}
      style={style}
      onPointerMove={onMove}
      onPointerLeave={onLeave}
    >
      {live && (
        <button type="button" className="pcard-flip visually-hidden" onClick={() => setFlipped(!flipped)}>
          Flip {name}'s card to the {flipped ? "front" : "back"}
        </button>
      )}
      <div className="pcard-inner" onClick={() => live && setFlipped(!flipped)}>
        {/* Front */}
        <div className="pcard-face pcard-front" aria-hidden={flipped}>
          <div className={`pcard-photo photo-${img?.kind ?? "loading"} ${wide ? "is-wide" : ""}`}>
            {team?.logo_url && <img className="pcard-watermark" src={team.logo_url} alt="" aria-hidden="true" />}
            <span className="pcard-stripes" aria-hidden="true" />
            {/* A wide photo (NHL action shots are 16:9) is shown whole, over a blurred copy that
                fills the card, so a player away from the centre is not cropped out. */}
            {img?.src && wide && <img className="pcard-img-fill" src={img.src} alt="" aria-hidden="true" draggable={false} />}
            {img?.src && (
              <img
                className="pcard-img"
                src={img.src}
                alt={name}
                loading="lazy"
                draggable={false}
                onError={() => setWide(false)}
                onLoad={(e) => setWide(img.kind !== "headshot" && e.currentTarget.naturalWidth > e.currentTarget.naturalHeight * 1.15)}
              />
            )}
            {img?.kind === "none" && <span className="pcard-initials" aria-hidden="true">{card.first_name[0]}{card.last_name[0]}</span>}
            <span className="pcard-number">{card.sweater_number ?? ""}</span>
            {team && <TeamLogo abbrev={abbrev} url={team.logo_url} className="pcard-logo" />}
            <span className="pcard-pos">{POS_SHORT[card.position ?? ""] ?? card.position}</span>
          </div>
          <div className="pcard-plate">
            <span className="pcard-first">{card.first_name}</span>
            <span className="pcard-last">{card.last_name}</span>
          </div>
          <dl className="pcard-stats">
            {frontStats(card).map(([k, v]) => (
              <div key={k}><dt>{k}</dt><dd>{v}</dd></div>
            ))}
          </dl>
          <div className="pcard-foot">
            <span><small>Cap hit</small> {card.cap_hit ? money(card.cap_hit) : "–"}</span>
            {card.category ? <span className="pcard-cat">{card.category}</span> : <span className="pcard-season">{season(card.season_id)}</span>}
          </div>
          <span className="pcard-glare" aria-hidden="true" />
          <span className="pcard-foil" aria-hidden="true" />
        </div>

        {/* Back */}
        <div className="pcard-face pcard-back" aria-hidden={!flipped}>
          <div className="pcard-back-head">
            <span className="pcard-back-num">{card.sweater_number ?? "–"}</span>
            <div>
              <strong>{name}</strong>
              <span>{positionName(card.position)} · {team?.name ?? abbrev}{age(card.birth_date) ? ` · Age ${age(card.birth_date)}` : ""}</span>
            </div>
          </div>
          <dl className="pcard-kv">
            <dt>Cap hit</dt><dd>{card.cap_hit ? money(card.cap_hit) : "No contract on file"}</dd>
            {card.end_season && <><dt>Signed through</dt><dd>{season(card.end_season)}{card.expiry_status ? ` (${card.expiry_status})` : ""}</dd></>}
            <dt>Model value</dt>
            <dd>{card.value ? `${money(card.value)} / season` : goalie ? "Goalie model soon" : "Not rated yet"}</dd>
            {card.surplus && <><dt>Surplus</dt><dd className={Number(card.surplus) >= 0 ? "pos" : "neg"}>{signedMoney(card.surplus)}</dd></>}
          </dl>
          <table className="pcard-lines">
            <thead>
              {goalie ? (
                <tr><th /><th>GP</th><th>W</th><th>SV%</th><th>GAA</th><th>SO</th></tr>
              ) : (
                <tr><th /><th>GP</th><th>G</th><th>A</th><th>P</th><th>TOI</th></tr>
              )}
            </thead>
            <tbody>
              {(["season", "career"] as const).map((k) => {
                const s = card[k];
                return goalie ? (
                  <tr key={k}>
                    <th>{k === "season" ? season(card.season_id) : "Career"}</th>
                    <td>{s.games_played ?? "–"}</td><td>{s.wins ?? "–"}</td><td>{svPct(s.save_pct)}</td>
                    <td>{s.goals_against_avg ? num(s.goals_against_avg) : "–"}</td><td>{s.shutouts ?? "–"}</td>
                  </tr>
                ) : (
                  <tr key={k}>
                    <th>{k === "season" ? season(card.season_id) : "Career"}</th>
                    <td>{s.games_played ?? "–"}</td><td>{s.goals ?? "–"}</td><td>{s.assists ?? "–"}</td>
                    <td>{s.points ?? "–"}</td><td>{s.toi_per_game_sec ? toi(s.toi_per_game_sec) : "–"}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
          <div className="pcard-back-links">
            <Link to={`/players/${card.player_id}`} tabIndex={flipped && live ? 0 : -1} onClick={(e) => e.stopPropagation()}>Player page</Link>
            <Link to={`/compare?ids=${card.player_id}`} tabIndex={flipped && live ? 0 : -1} onClick={(e) => e.stopPropagation()}>Compare</Link>
          </div>
          <p className="pcard-credit">
            {img?.kind === "commons" && img.credit ? (
              <>Photo: {img.credit.url ? <a href={img.credit.url} target="_blank" rel="noreferrer" tabIndex={flipped && live ? 0 : -1} onClick={(e) => e.stopPropagation()}>{img.credit.author}</a> : img.credit.author}{img.credit.license ? `, ${img.credit.license}` : ""}, via Wikimedia Commons</>
            ) : img?.kind === "action" || img?.kind === "headshot" ? (
              <>Photo: NHL</>
            ) : null}
          </p>
          <span className="pcard-glare" aria-hidden="true" />
        </div>
      </div>
    </div>
  );
}
