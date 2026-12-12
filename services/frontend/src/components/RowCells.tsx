import { useState } from "react";
import { Link } from "react-router-dom";
import { getCached, useApi, type Team } from "../api";
import { TeamLogo } from "./TeamLogo";

/** Small round headshot, or initials when the player has no photo or it fails to load. */
export function Avatar({ url, first, last }: { url: string | null; first: string; last: string }) {
  const [failed, setFailed] = useState<string | null>(null);
  if (url && failed !== url) return <img className="row-avatar" src={url} alt="" loading="lazy" onError={() => setFailed(url)} />;
  return <span className="row-avatar row-avatar-empty" aria-hidden="true">{(first[0] ?? "") + (last[0] ?? "")}</span>;
}

/** Team abbreviation with its logo, linking to the team page. */
export function TeamCellLink({ abbrev }: { abbrev: string | null }) {
  const teams = useApi("teams", () => getCached<Team[]>("/teams"));
  if (!abbrev) return <>–</>;
  const url = teams.data?.find((t) => t.team_abbrev === abbrev)?.logo_url ?? null;
  return (
    <Link to={`/teams/${abbrev}`} className="row-team" aria-label={abbrev} title={abbrev}>
      <TeamLogo abbrev={abbrev} url={url} className="row-team-logo" onDark />
      <span className="row-team-abbrev">{abbrev}</span>
    </Link>
  );
}

/** Rank number; the top three get a podium chip. */
export function RankCell({ rank }: { rank: number }) {
  return (
    <td className="num muted hide-sm rank-cell">
      {rank <= 3 ? <span className={`rank-chip rank-${rank}`}>{rank}</span> : rank}
    </td>
  );
}
