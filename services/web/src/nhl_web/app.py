"""Streamlit front end.

The UI never touches the database: everything goes through the REST API, so the UI
can be replaced (e.g. with React) without changing the backend.
"""

from __future__ import annotations

import os

import httpx
import pandas as pd
import streamlit as st

API_URL = os.environ.get("API_URL", "http://localhost:8000")

st.set_page_config(page_title="NHL Contract Analysis", page_icon="🏒", layout="wide")


@st.cache_data(ttl=300)
def api(path: str, **params) -> list | dict:
    resp = httpx.get(
        f"{API_URL}{path}", params={k: v for k, v in params.items() if v is not None}, timeout=15
    )
    resp.raise_for_status()
    return resp.json()


def page_standings() -> None:
    st.header("Standings")
    rows = api("/api/v1/standings")
    if not rows:
        st.info("No data yet. Run the ingest: `docker compose run --rm ingest`")
        return
    df = pd.DataFrame(rows)
    st.caption(f"Snapshot {df['snapshot_date'].iloc[0]}")
    conf = st.radio(
        "Conference", ["All", *sorted(df["conference"].dropna().unique())], horizontal=True
    )
    if conf != "All":
        df = df[df["conference"] == conf]
    st.dataframe(
        df[
            [
                "name",
                "division",
                "games_played",
                "wins",
                "losses",
                "ot_losses",
                "points",
                "goals_for",
                "goals_against",
            ]
        ],
        hide_index=True,
        use_container_width=True,
    )


def page_rosters() -> None:
    st.header("Rosters")
    teams = api("/api/v1/teams")
    if not teams:
        st.info("No teams yet. Run the ingest first.")
        return
    names = {t["name"]: t["team_abbrev"] for t in teams}
    team = st.selectbox("Team", list(names))
    roster = api(f"/api/v1/teams/{names[team]}/roster")
    df = pd.DataFrame(roster)
    if df.empty:
        st.info("No roster data for this team.")
        return
    st.dataframe(
        df[["sweater_number", "first_name", "last_name", "position", "birth_date"]],
        hide_index=True,
        use_container_width=True,
    )


def page_player() -> None:
    st.header("Player")
    q = st.text_input("Search by name", placeholder="e.g. Matthews")
    if not q:
        return
    hits = api("/api/v1/players", q=q, limit=25)
    if not hits:
        st.warning("No players found.")
        return
    label = {
        f"{h['first_name']} {h['last_name']} ({h['current_team_abbrev'] or '-'})": h for h in hits
    }
    choice = label[st.selectbox("Player", list(label))]
    pid = choice["player_id"]

    col1, col2 = st.columns([1, 3])
    with col1:
        if choice.get("headshot_url"):
            st.image(choice["headshot_url"], width=160)
    with col2:
        p = api(f"/api/v1/players/{pid}")
        st.subheader(f"{p['first_name']} {p['last_name']}")
        st.write(
            f"{p['position']} · {p['current_team_abbrev'] or '-'} · born {p['birth_date']} "
            f"{p['birth_city'] or ''} {p['birth_country'] or ''}"
        )

    stats = api(f"/api/v1/players/{pid}/stats")
    if stats["skater"]:
        df = pd.DataFrame(stats["skater"])
        reg = df[df["game_type"] == 2]
        st.dataframe(
            reg.drop(columns=["game_type", "league"]), hide_index=True, use_container_width=True
        )
        if not reg.empty:
            st.line_chart(reg.groupby("season_id")["points"].sum())
    if stats["goalie"]:
        st.dataframe(pd.DataFrame(stats["goalie"]), hide_index=True, use_container_width=True)

    contracts = api(f"/api/v1/players/{pid}/contracts")
    st.subheader("Contracts")
    if contracts:
        st.dataframe(pd.DataFrame(contracts), hide_index=True, use_container_width=True)
    else:
        st.caption("No approved contracts yet (contract data service is in progress).")


def page_ops() -> None:
    st.header("Ingest runs")
    st.json(api("/health"))
    runs = api("/api/v1/ingest/runs")
    st.dataframe(pd.DataFrame(runs), hide_index=True, use_container_width=True)


PAGES = {
    "Standings": page_standings,
    "Rosters": page_rosters,
    "Player": page_player,
    "Ingest runs": page_ops,
}

with st.sidebar:
    st.title("🏒 NHL Contract Analysis")
    page = st.radio("Page", list(PAGES))
    st.caption("Data: NHL web API (api-web.nhle.com), unofficial. Personal, non-commercial use.")
    st.caption("Advanced stats courtesy of [MoneyPuck.com](https://moneypuck.com).")

try:
    PAGES[page]()
except httpx.HTTPError as exc:
    st.error(f"API not reachable at {API_URL}: {exc}")
