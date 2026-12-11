import { useEffect, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { getJson, type PlayerSummary } from "../api";

/**
 * Player search with a dropdown of matches. Arrow keys move through the matches and Enter opens one.
 * The compact variant lives in the top bar and is focused with the "/" key from anywhere on the page.
 */
export function PlayerSearch({
  compact = false,
  onSelect,
  placeholder,
  id,
}: {
  compact?: boolean;
  /** Pick a player instead of opening the player page (the compare page). */
  onSelect?: (p: PlayerSummary) => void;
  placeholder?: string;
  id?: string;
}) {
  const [q, setQ] = useState("");
  const [hits, setHits] = useState<PlayerSummary[]>([]);
  const [active, setActive] = useState(-1);
  const [open, setOpen] = useState(false);
  // The query the current hits belong to; differs from q while a search is in flight.
  const [searched, setSearched] = useState("");
  const input = useRef<HTMLInputElement>(null);
  const navigate = useNavigate();
  const picker = Boolean(onSelect);

  useEffect(() => {
    if (q.trim().length < 2) {
      setHits([]);
      setSearched("");
      return;
    }
    let alive = true;
    const t = setTimeout(() => {
      getJson<PlayerSummary[]>("/players", { q: q.trim(), limit: 8 }).then(
        (h) => {
          if (!alive) return;
          setHits(h);
          setActive(-1);
          setSearched(q.trim());
        },
        () => {
          if (!alive) return;
          setHits([]);
          setSearched(q.trim());
        },
      );
    }, 200);
    return () => {
      alive = false;
      clearTimeout(t);
    };
  }, [q]);

  useEffect(() => {
    if (picker) return; // a picker leaves "/" to the site search
    const onKey = (e: KeyboardEvent) => {
      const el = e.target as HTMLElement;
      if (e.key !== "/" || e.metaKey || e.ctrlKey || e.altKey || e.isComposing) return;
      if (el.closest("input, textarea, select, [contenteditable='true']")) return;
      // Hidden (e.g. inside the closed phone menu): leave the key alone.
      if (!input.current || input.current.offsetParent === null) return;
      e.preventDefault();
      input.current.focus();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [picker]);

  const close = () => {
    setSearched("");
    setQ("");
    setHits([]);
    setActive(-1);
  };

  const listId = id ?? (compact ? "search-results-top" : "search-results");
  const showList = open && hits.length > 0;
  const noHits = open && q.trim().length >= 2 && searched === q.trim() && hits.length === 0;

  const onKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === "ArrowDown" && showList) {
      e.preventDefault();
      setActive((a) => (a + 1) % hits.length);
    } else if (e.key === "ArrowUp" && showList) {
      e.preventDefault();
      setActive((a) => (a <= 0 ? hits.length - 1 : a - 1));
    } else if (e.key === "Enter" && showList) {
      e.preventDefault();
      const hit = hits[Math.max(active, 0)];
      if (onSelect) onSelect(hit);
      else navigate(`/players/${hit.player_id}`);
      close();
      input.current?.blur();
    } else if (e.key === "Escape") {
      close();
      input.current?.blur();
    }
  };

  return (
    <div className={`search ${compact ? "search-compact" : ""}`}>
      <svg className="search-icon" viewBox="0 0 20 20" width="16" height="16" aria-hidden="true">
        <circle cx="8.5" cy="8.5" r="5.5" fill="none" stroke="currentColor" strokeWidth="2" />
        <path d="m13 13 4.5 4.5" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
      </svg>
      <input
        ref={input}
        type="search"
        placeholder={placeholder ?? (compact ? "Search players" : "Search a player, e.g. Kaprizov")}
        value={q}
        onChange={(e) => setQ(e.target.value)}
        onKeyDown={onKeyDown}
        onFocus={() => setOpen(true)}
        onBlur={() => setOpen(false)}
        aria-label="Search players"
        role="combobox"
        aria-expanded={showList}
        aria-controls={showList ? listId : undefined}
        aria-autocomplete="list"
        aria-activedescendant={active >= 0 ? `${listId}-${active}` : undefined}
        autoComplete="off"
      />
      {compact && !q && <kbd className="search-kbd" aria-hidden="true">/</kbd>}
      {noHits && (
        <div className="search-results search-empty" role="status">
          No players found for “{q.trim()}”
        </div>
      )}
      {showList && (
        // mousedown would blur the input and close the list before the click lands
        <ul className="search-results" id={listId} role="listbox" onMouseDown={(e) => e.preventDefault()}>
          {hits.map((p, i) => (
            <li key={p.player_id} id={`${listId}-${i}`} role="option" aria-selected={i === active}>
              <Link
                to={`/players/${p.player_id}`}
                onClick={(e) => {
                  if (onSelect) {
                    e.preventDefault();
                    onSelect(p);
                  }
                  close();
                }}
                className={i === active ? "active" : undefined}>
                {p.headshot_url ? <img src={p.headshot_url} alt="" /> : <span className="search-avatar">{(p.first_name[0] ?? "") + (p.last_name[0] ?? "")}</span>}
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
