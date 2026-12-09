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
