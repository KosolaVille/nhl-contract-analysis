import { useState } from "react";
import { accentColor } from "../data/teamInfo";

/** Team logo, or the abbreviation in team colours if the image is missing or fails. */
export function TeamLogo({ abbrev, url, className = "team-logo" }: { abbrev: string; url: string | null; className?: string }) {
  const [failed, setFailed] = useState(false);
  if (!url || failed) {
    return (
      <span className={`${className} team-logo-fallback`} style={{ color: accentColor(abbrev) }} aria-hidden="true">
        {abbrev}
      </span>
    );
  }
  return <img className={className} src={url} alt="" loading="lazy" onError={() => setFailed(true)} />;
}
