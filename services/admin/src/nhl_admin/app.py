"""Admin page: review agent-collected contracts and approve or reject them.

Runs separately from the public UI, with the owner database role, and only binds to
localhost in docker-compose. Login: ADMIN_PASSWORD (at least 12 characters) from .env.
"""

from __future__ import annotations

import os

import pandas as pd
import streamlit as st
from nhl_contracts import review
from nhl_core.config import get_settings
from nhl_core.db import connect

from nhl_admin.auth import check_password, password_configured
from nhl_admin.queue import approve_many, pending_items

st.set_page_config(page_title="NHL Contracts Admin", page_icon="🔐", layout="wide")

EXPECTED = os.environ.get("ADMIN_PASSWORD")
REVIEWER = os.environ.get("ADMIN_USER", "admin")


def login() -> bool:
    if st.session_state.get("authed"):
        return True
    if not password_configured(EXPECTED):
        st.error("Set ADMIN_PASSWORD (12+ characters) in .env and restart the admin service.")
        return False
    with st.form("login"):
        pw = st.text_input("Password", type="password")
        if st.form_submit_button("Sign in"):
            if check_password(pw, EXPECTED):
                st.session_state["authed"] = True
                st.rerun()
            st.error("Wrong password.")
    return False


def money(v: float) -> str:
    return f"${v / 1e6:,.3f}M"


def season(s: int) -> str:
    y = s // 10000
    return f"{y}-{str(y + 1)[-2:]}"


def main() -> None:
    st.title("Contract review queue")
    if not login():
        return

    with connect(get_settings().database_url) as conn:
        items = pending_items(conn)
        teams = sorted({i.team for i in items if i.team})
        team = st.sidebar.selectbox("Team", ["All", *teams])
        if team != "All":
            items = [i for i in items if i.team == team]
        st.sidebar.caption(f"Signed in as {REVIEWER}")

        if not items:
            st.success("Nothing to review.")
            return

        df = pd.DataFrame(
            [
                {
                    "id": i.review_item_id,
                    "player": i.player_name,
                    "team": i.team,
                    "cap hit": money(i.cap_hit),
                    "term": f"{i.length_years} y from {season(i.start_season)}",
                    "status": i.signing_status,
                    "confidence": i.confidence,
                    "errors": len(i.errors),
                    "warnings": len(i.warnings),
                }
                for i in items
            ]
        )
        st.dataframe(df, hide_index=True, use_container_width=True)

        st.subheader("Bulk approve")
        st.caption(
            "Uses the team filter on the left. Proposals with validation errors are never bulk-approved."
        )
        high = [i.review_item_id for i in items if i.approvable and i.confidence == "high"]
        medium = [i.review_item_id for i in items if i.approvable and i.confidence != "high"]
        c1, c2 = st.columns(2)
        with c1:
            st.write(f"**{len(high)}** high confidence, no errors.")
            if high and st.button(f"Approve {len(high)} high", type="primary"):
                _bulk(conn, high, "bulk: high confidence")
        with c2:
            st.write(f"**{len(medium)}** medium confidence, no errors.")
            checked = st.checkbox("I have checked these medium proposals", key="medium-checked")
            if medium and st.button(f"Approve {len(medium)} medium", disabled=not checked):
                _bulk(conn, medium, "bulk: medium confidence, checked by reviewer")

        st.subheader("One by one")
        for i in items:
            label = f"#{i.review_item_id} {i.player_name} - {money(i.cap_hit)} x {i.length_years} ({i.confidence})"
            with st.expander(label):
                if i.confidence_reason:
                    st.caption(f"Why {i.confidence}: {i.confidence_reason}")
                for e in i.errors:
                    st.error(e)
                for w in i.warnings:
                    st.warning(w)
                if i.clause_notes:
                    st.info(i.clause_notes)
                for s in i.sources:
                    st.markdown(
                        f"- [{s.get('title') or s.get('url')}]({s.get('url')}) ({s.get('publisher')})"
                    )
                note = st.text_input("Note", key=f"note-{i.review_item_id}")
                c1, c2 = st.columns(2)
                if c1.button("Approve", key=f"a-{i.review_item_id}", disabled=not i.approvable):
                    try:
                        review.approve(conn, i.review_item_id, REVIEWER, note or None)
                        st.rerun()
                    except review.ReviewError as exc:
                        st.error(str(exc))
                if c2.button("Reject", key=f"r-{i.review_item_id}"):
                    review.reject(conn, i.review_item_id, REVIEWER, note or None)
                    st.rerun()


main()


def _bulk(conn, ids: list[int], note: str) -> None:
    done, failed = approve_many(conn, ids, REVIEWER, note)
    st.success(f"Approved {len(done)}.")
    for item_id, msg in failed.items():
        st.error(f"#{item_id}: {msg}")
    st.rerun()
