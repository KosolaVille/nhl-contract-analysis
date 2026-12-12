import { useState } from "react";
import { accentColor } from "../data/teamInfo";

/** The NHL's logo made for dark backgrounds (`_dark.svg`), when the URL follows the CDN's naming. */
export function darkLogoUrl(url: string): string | null {
  return /_light\.svg$/.test(url) ? url.replace(/_light\.svg$/, "_dark.svg") : null;
}

/**
 * Team logo, or the abbreviation in team colours if the image is missing or fails.
 * `onDark` asks for the dark-background variant (dark emblems such as TBL vanish on the
 * navy tables otherwise) and falls back to the usual logo if that file fails.
 */
export function TeamLogo({
  abbrev,
  url,
  className = "team-logo",
  onDark = false,
}: {
  abbrev: string;
  url: string | null;
  className?: string;
  onDark?: boolean;
}) {
  const candidates = url ? [onDark ? darkLogoUrl(url) : null, url].filter((u): u is string => !!u) : [];
  const [failed, setFailed] = useState<string[]>([]);
  const src = candidates.find((u) => !failed.includes(u));
  if (!src) {
    return (
      <span className={`${className} team-logo-fallback`} style={{ color: accentColor(abbrev) }} aria-hidden="true">
        {abbrev}
      </span>
    );
  }
  return <img key={src} className={className} src={src} alt="" loading="lazy" onError={() => setFailed((f) => [...f, src])} />;
}
