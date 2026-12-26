import type { CSSProperties } from "react";
import raw from "./teams.json";

export interface TeamInfo {
  city: string;
  arena: string;
  lat: number;
  lon: number;
  primary: string;
  secondary: string;
}

export const TEAM_INFO: Record<string, TeamInfo> = raw;

export const DIVISIONS = ["Atlantic", "Metropolitan", "Central", "Pacific"] as const;

function luminance(hex: string): number {
  const [r, g, b] = [1, 3, 5].map((i) => {
    const c = parseInt(hex.slice(i, i + 2), 16) / 255;
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

/** The team colour that stays visible on the dark theme: primary unless it is too dark. */
export function accentColor(abbrev: string): string {
  const t = TEAM_INFO[abbrev];
  if (!t) return "#7fd3ff";
  if (luminance(t.primary) >= 0.06) return t.primary;
  if (luminance(t.secondary) >= 0.06) return t.secondary;
  return "#7fd3ff";
}

/** WCAG contrast of two colours, 1 to 21. */
export function contrast(a: string, b: string): number {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
}

/** A surface painted in the team's own colour, and the text colour that reads on it (at least 4.5:1). */
export function teamPaint(abbrev: string | null | undefined): { paint: string; ink: string } {
  const t = abbrev ? TEAM_INFO[abbrev] : undefined;
  if (!t) return { paint: "#13294a", ink: "#ffffff" };
  if (contrast(t.primary, "#ffffff") >= 4.5) return { paint: t.primary, ink: "#ffffff" };
  // A bright colour takes the club's own dark one when that reads well, else the site's darkest navy.
  return { paint: t.primary, ink: contrast(t.primary, t.secondary) >= 4.5 ? t.secondary : "#07111f" };
}

/** The same as CSS variables, for a `.paint` element. */
export function paintStyle(abbrev: string | null | undefined): CSSProperties {
  const { paint, ink } = teamPaint(abbrev);
  return { "--paint": paint, "--ink": ink } as CSSProperties;
}

/** Perceived distance of two colours (CIE76), black to white is 100. */
export function colorDistance(a: string, b: string): number {
  const lab = (hex: string) => {
    const [r, g, bl] = [1, 3, 5].map((i) => {
      const c = parseInt(hex.slice(i, i + 2), 16) / 255;
      return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
    });
    const f = (t: number) => (t > 0.008856 ? Math.cbrt(t) : 7.787 * t + 16 / 116);
    const x = f((0.4124 * r + 0.3576 * g + 0.1805 * bl) / 0.95047);
    const y = f(0.2126 * r + 0.7152 * g + 0.0722 * bl);
    const z = f((0.0193 * r + 0.1192 * g + 0.9505 * bl) / 1.08883);
    return [116 * y - 16, 500 * (x - y), 200 * (y - z)];
  };
  const [p, q] = [lab(a), lab(b)];
  return Math.hypot(p[0] - q[0], p[1] - q[1], p[2] - q[2]);
}

/** CIE76 overstates the gap between strong reds: #CC0000 and #A6192E are 34 apart and still look alike. */
export const MIN_GAME_DISTANCE = 35;
/** Enough on large painted areas that carry names: orange against red passes, two reds do not. */
export const MIN_LARGE_DISTANCE = 30;

const NAVY = "#07111f"; // the page itself
const inkOn = (paint: string) => (contrast(paint, "#ffffff") >= 4.5 ? "#ffffff" : NAVY);

/** Two teams side by side, like jerseys: the home team keeps its colour and the visitor changes when they clash.
    Each comes with the text colour that reads on it. */
export function gameColors(away: string, home: string, minDistance = MIN_GAME_DISTANCE) {
  const h = teamPaint(home);
  const second = TEAM_INFO[away]?.secondary;
  const options = [
    teamPaint(away),
    ...[second, "#eaf4ff", "#2f6fb0"].flatMap((c) => (c && contrast(c, NAVY) >= 1.5 ? [{ paint: c, ink: inkOn(c) }] : [])),
  ];
  return { away: options.find((o) => colorDistance(o.paint, h.paint) >= minDistance) ?? options[options.length - 1], home: h };
}
