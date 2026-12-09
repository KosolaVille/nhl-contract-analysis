import { useRef, type CSSProperties, type MouseEvent } from "react";
import { createPortal } from "react-dom";
import { useNavigate } from "react-router-dom";
import { getCached, getJson, useApi, type Team, type TeamCap, type TeamGrade } from "../api";
import { GradeBadge } from "./GradeBadge";
import { accentColor, TEAM_INFO } from "../data/teamInfo";
import { money } from "../format";
import { ordinal, type TeamStanding } from "../standings";
import { withViewTransition } from "../viewTransition";
import { TeamLogo } from "./TeamLogo";

const CARD_WIDTH = 330;

interface Props {
  abbrev: string;
  team: Team | undefined;
  standing: TeamStanding | undefined;
  /** Marker centre relative to the map stage, in px. */
  x: number;
  y: number;
  /** The stage's top-left corner in page coordinates. */
  originX: number;
  originY: number;
  stageWidth: number;
  onClose: () => void;
}

/** The "3D speech bubble": a card that pops out of a map marker and tilts with the mouse. */
export function TeamBubble({ abbrev, team, standing, x, y, originX, originY, stageWidth, onClose }: Props) {
  const navigate = useNavigate();
  const cardRef = useRef<HTMLDivElement>(null);
  const cap = useApi(`cap:${abbrev}`, () => getJson<TeamCap>(`/teams/${abbrev}/cap`));
  const grades = useApi("grades", () => getCached<TeamGrade[]>("/teams/grades"));
  const grade = grades.data?.find((g) => g.team_abbrev === abbrev);
  const info = TEAM_INFO[abbrev];
  const accent = accentColor(abbrev);

  const above = y > 300;
  const left = Math.max(8, Math.min(stageWidth - CARD_WIDTH - 8, x - CARD_WIDTH / 2));
  const arrowX = Math.max(24, Math.min(CARD_WIDTH - 24, x - left));

  function tilt(e: MouseEvent<HTMLDivElement>) {
    const el = cardRef.current;
    if (!el) return;
    const r = el.getBoundingClientRect();
    const px = (e.clientX - r.left) / r.width - 0.5;
    const py = (e.clientY - r.top) / r.height - 0.5;
    el.style.setProperty("--ry", `${px * 14}deg`);
    el.style.setProperty("--rx", `${-py * 12}deg`);
    el.style.setProperty("--gx", `${(px + 0.5) * 100}%`);
    el.style.setProperty("--gy", `${(py + 0.5) * 100}%`);
  }
  function untilt() {
    cardRef.current?.style.setProperty("--ry", "0deg");
    cardRef.current?.style.setProperty("--rx", "0deg");
  }

  function openTeam() {
    withViewTransition(() => navigate(`/teams/${abbrev}`));
  }

  const contracts = cap.data?.contracts ?? [];
  const top3 = [...contracts].sort((a, b) => Number(b.cap_hit) - Number(a.cap_hit)).slice(0, 3);
  const upper = Number(cap.data?.salary_cap_upper ?? 0);
  const committed = Number(cap.data?.committed ?? 0);
  const usedPct = upper ? Math.min(100, (committed / upper) * 100) : 0;

  const style = {
    left: originX + left,
    top: originY + (above ? y - 34 : y + 30),
    width: CARD_WIDTH,
    "--team": accent,
    "--team-2": info?.secondary ?? accent,
    "--arrow-x": `${arrowX}px`,
  } as CSSProperties;

  return createPortal(
    <div
      className={above ? "bubble bubble-above" : "bubble bubble-below"}
      style={style}
      role="dialog"
      aria-label={team?.name ?? abbrev}
      onMouseMove={tilt}
      onMouseLeave={untilt}
    >
      <div className="bubble-pop">
      <div className="bubble-card" ref={cardRef} style={{ viewTransitionName: "team-hero" } as CSSProperties}>
        <div className="bubble-sheen" aria-hidden="true" />
        <button className="bubble-close" onClick={onClose} aria-label="Close">×</button>
        <header className="bubble-head">
          <TeamLogo abbrev={abbrev} url={team?.logo_url ?? null} className="bubble-logo" />
          <div className="bubble-title">
            <h3>{team?.name ?? abbrev}</h3>
            <p className="muted">
              {team?.division ?? "–"} Division
              {standing && <> · {ordinal(standing.divisionRank)}</>}
            </p>
          </div>
          {grade && <GradeBadge grade={grade.grade} title={`Contract grade, #${grade.rank} of ${grades.data?.length}`} />}
        </header>

        {standing && (
          <dl className="bubble-stats">
            <div><dt>GP</dt><dd>{standing.games_played ?? "–"}</dd></div>
            <div><dt>Record</dt><dd>{standing.wins ?? 0}-{standing.losses ?? 0}-{standing.ot_losses ?? 0}</dd></div>
            <div><dt>Points</dt><dd className="strong">{standing.points ?? "–"}</dd></div>
          </dl>
        )}

        <div className="bubble-cap">
          {cap.loading && <p className="muted">Loading cap…</p>}
          {cap.data && contracts.length === 0 && (
            <p className="muted"><span className="badge badge-pending">Contracts in review</span></p>
          )}
          {cap.data && contracts.length > 0 && (
            <>
              <div className="bubble-cap-label">
                <span>Cap committed</span>
                <span className="num">{money(committed)} / {money(upper)}</span>
              </div>
              <div className="capbar"><div className="capbar-used" style={{ width: `${usedPct}%` }} /></div>
              <ol className="bubble-top">
                {top3.map((c) => (
                  <li key={c.contract_id}>
                    <span>{c.first_name} {c.last_name}</span>
                    <span className="num">{money(c.cap_hit)}</span>
                  </li>
                ))}
              </ol>
            </>
          )}
        </div>

        <button className="bubble-open" onClick={openTeam}>Open team page →</button>
      </div>
      </div>
    </div>,
    document.body,
  );
}
