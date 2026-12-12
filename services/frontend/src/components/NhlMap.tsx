import { useEffect, useMemo, useRef, useState } from "react";
import { getCached, useApi, type Standing, type Team } from "../api";
import {
  coastPath,
  countryBorderPath,
  landPath,
  MAP_HEIGHT,
  MAP_WIDTH,
  MARKER_SIZE,
  regionBorderPath,
  teamPositions,
} from "../data/mapData";
import { accentColor, DIVISIONS } from "../data/teamInfo";
import { withDivisionRanks } from "../standings";
import { TeamBubble } from "./TeamBubble";
import { TeamLogo } from "./TeamLogo";

interface Selected {
  abbrev: string;
  /** Marker centre relative to the map stage, in px. */
  x: number;
  y: number;
  originX: number;
  originY: number;
}

/** North America with every NHL team; clicking a team opens a detail bubble. */
export function NhlMap() {
  const teams = useApi("teams", () => getCached<Team[]>("/teams"));
  const standings = useApi("standings", () => getCached<Standing[]>("/standings"));
  const ranks = useMemo(() => withDivisionRanks(standings.data ?? []), [standings.data]);
  const byAbbrev = useMemo(() => new Map((teams.data ?? []).map((t) => [t.team_abbrev, t])), [teams.data]);

  const [division, setDivision] = useState<string | null>(null);
  const [hovered, setHovered] = useState<{ abbrev: string; x: number; y: number } | null>(null);
  const [selected, setSelected] = useState<Selected | null>(null);
  const stageRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!selected) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setSelected(null);
    const onResize = () => setSelected(null);
    const onPointer = (e: PointerEvent) => {
      const target = e.target as Element;
      if (!target.closest(".bubble, .map-marker, .map-team-btn")) setSelected(null);
    };
    window.addEventListener("keydown", onKey);
    window.addEventListener("resize", onResize);
    document.addEventListener("pointerdown", onPointer);
    return () => {
      window.removeEventListener("keydown", onKey);
      window.removeEventListener("resize", onResize);
      document.removeEventListener("pointerdown", onPointer);
    };
  }, [selected]);

  /** Tooltip lives in the flat stage, not the tilted plane, so the map cannot cover it. */
  function hover(abbrev: string, el: HTMLElement) {
    const stage = stageRef.current!.getBoundingClientRect();
    const r = el.getBoundingClientRect();
    setHovered({ abbrev, x: r.left + r.width / 2 - stage.left, y: r.top - stage.top });
  }
  const unhover = (abbrev: string) => setHovered((h) => (h?.abbrev === abbrev ? null : h));

  function open(abbrev: string, el: HTMLElement) {
    if (selected?.abbrev === abbrev) return setSelected(null);
    const stage = stageRef.current!.getBoundingClientRect();
    const r = el.getBoundingClientRect();
    setSelected({
      abbrev,
      x: r.left + r.width / 2 - stage.left,
      y: r.top + r.height / 2 - stage.top,
      originX: stage.left + window.scrollX,
      originY: stage.top + window.scrollY,
    });
  }

  const divisionOf = (abbrev: string) => byAbbrev.get(abbrev)?.division ?? null;
  const dimmed = (abbrev: string) => division !== null && divisionOf(abbrev) !== division;
  const entries = Object.entries(teamPositions);
  // Phones: the map markers are too small and crowded to tap (Gemini QA 0002 #4), so the
  // teams of the chosen division are also listed as full-size buttons under the map.
  const gridTeams = entries
    .map(([abbrev]) => abbrev)
    .filter((abbrev) => !dimmed(abbrev))
    .sort((a, b) => (byAbbrev.get(a)?.name ?? a).localeCompare(byAbbrev.get(b)?.name ?? b));

  return (
    <section className="map-section" aria-label="NHL teams on a map">
      <div className="division-filter" role="group" aria-label="Highlight a division on the map">
        <span className="division-label">Map division</span>
        <button className={division === null ? "chip active" : "chip"} onClick={() => setDivision(null)}>
          All teams
        </button>
        {DIVISIONS.map((d) => (
          <button
            key={d}
            className={division === d ? "chip active" : "chip"}
            aria-pressed={division === d}
            onClick={() => setDivision(division === d ? null : d)}
          >
            {d}
          </button>
        ))}
      </div>

      <div className="map-stage" ref={stageRef}>
        <div className="map-plane">
          <svg viewBox={`0 0 ${MAP_WIDTH} ${MAP_HEIGHT}`} className="map-svg" aria-hidden="true">
            <defs>
              <radialGradient id="map-glow" cx="55%" cy="45%" r="65%">
                <stop offset="0%" stopColor="#1b3a63" />
                <stop offset="100%" stopColor="#0f213b" />
              </radialGradient>
            </defs>
            <path d={landPath} className="map-land" fill="url(#map-glow)" />
            <path d={regionBorderPath} className="map-region-border" />
            <path d={countryBorderPath} className="map-country-border" />
            <path d={coastPath} className="map-coast" />
            {entries.map(([abbrev, { anchor, marker }]) => {
              const moved = Math.hypot(anchor[0] - marker[0], anchor[1] - marker[1]) > MARKER_SIZE / 2;
              return (
                <g key={abbrev} className={dimmed(abbrev) ? "map-anchor dim" : "map-anchor"}>
                  {moved && <line x1={anchor[0]} y1={anchor[1]} x2={marker[0]} y2={marker[1]} />}
                  <circle cx={anchor[0]} cy={anchor[1]} r={moved ? 2.5 : 0} fill={accentColor(abbrev)} />
                </g>
              );
            })}
          </svg>

          {entries.map(([abbrev, { marker }]) => {
            const team = byAbbrev.get(abbrev);
            const classes = ["map-marker"];
            if (dimmed(abbrev)) classes.push("dim");
            if (selected?.abbrev === abbrev) classes.push("selected");
            return (
              <button
                key={abbrev}
                className={classes.join(" ")}
                style={{
                  left: `${(marker[0] / MAP_WIDTH) * 100}%`,
                  top: `${(marker[1] / MAP_HEIGHT) * 100}%`,
                  ["--team" as string]: accentColor(abbrev),
                }}
                aria-label={team?.name ?? abbrev}
                onMouseEnter={(e) => hover(abbrev, e.currentTarget)}
                onMouseLeave={() => unhover(abbrev)}
                onFocus={(e) => hover(abbrev, e.currentTarget)}
                onBlur={() => unhover(abbrev)}
                onClick={(e) => open(abbrev, e.currentTarget)}
              >
                <span className="map-marker-face">
                  <TeamLogo abbrev={abbrev} url={team?.logo_url ?? null} />
                </span>
              </button>
            );
          })}
        </div>

        {hovered && selected?.abbrev !== hovered.abbrev && (
          <span className="map-tooltip" style={{ left: hovered.x, top: hovered.y }} role="tooltip">
            {byAbbrev.get(hovered.abbrev)?.name ?? hovered.abbrev}
          </span>
        )}

        {selected && (
          <TeamBubble
            key={selected.abbrev}
            abbrev={selected.abbrev}
            team={byAbbrev.get(selected.abbrev)}
            standing={ranks.get(selected.abbrev)}
            x={selected.x}
            y={selected.y}
            originX={selected.originX}
            originY={selected.originY}
            stageWidth={stageRef.current?.clientWidth ?? 0}
            onClose={() => setSelected(null)}
          />
        )}
      </div>

      <div className="map-team-grid" role="group" aria-label={division ? `${division} division teams` : "All teams"}>
        {gridTeams.map((abbrev) => (
          <button
            key={abbrev}
            type="button"
            className={selected?.abbrev === abbrev ? "map-team-btn selected" : "map-team-btn"}
            style={{ ["--team" as string]: accentColor(abbrev) }}
            aria-pressed={selected?.abbrev === abbrev}
            aria-label={byAbbrev.get(abbrev)?.name ?? abbrev}
            onClick={(e) => open(abbrev, e.currentTarget)}
          >
            <TeamLogo abbrev={abbrev} url={byAbbrev.get(abbrev)?.logo_url ?? null} className="map-team-logo" />
            <span>{abbrev}</span>
          </button>
        ))}
      </div>
    </section>
  );
}
