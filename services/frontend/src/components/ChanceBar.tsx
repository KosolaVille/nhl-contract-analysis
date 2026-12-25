import { accentColor } from "../data/teamInfo";
import { chances } from "../gameForecast";

/** Away team on the left, home team on the right, each as long as its chance to win. */
export function ChanceBar({ home, homeTeam, awayTeam }: { home: number; homeTeam: string; awayTeam: string }) {
  const pct = chances(home);
  return (
    <span className="gm-bar" role="img" aria-label={`${awayTeam} ${pct.away}%, ${homeTeam} ${pct.home}%`}>
      <span style={{ width: `${(1 - home) * 100}%`, background: accentColor(awayTeam) }} />
      <span style={{ width: `${home * 100}%`, background: accentColor(homeTeam) }} />
    </span>
  );
}
