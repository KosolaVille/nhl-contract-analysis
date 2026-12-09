import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { getJson, type PlayerSummary } from "../api";

export function PlayerSearch() {
  const [q, setQ] = useState("");
  const [hits, setHits] = useState<PlayerSummary[]>([]);

  useEffect(() => {
    if (q.trim().length < 2) {
      setHits([]);
      return;
    }
    const t = setTimeout(() => {
      getJson<PlayerSummary[]>("/players", { q: q.trim(), limit: 8 }).then(setHits, () => setHits([]));
    }, 200);
    return () => clearTimeout(t);
  }, [q]);

  return (
    <div className="search">
      <input
        type="search"
        placeholder="Search a player, e.g. Kaprizov"
        value={q}
        onChange={(e) => setQ(e.target.value)}
        aria-label="Search players"
      />
      {hits.length > 0 && (
        <ul className="search-results">
          {hits.map((p) => (
            <li key={p.player_id}>
              <Link to={`/players/${p.player_id}`} onClick={() => setQ("")}>
                {p.headshot_url && <img src={p.headshot_url} alt="" />}
                <span>{p.first_name} {p.last_name}</span>
                <span className="muted">{p.position} · {p.current_team_abbrev ?? "–"}</span>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
