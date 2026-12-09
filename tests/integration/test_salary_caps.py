from __future__ import annotations

import psycopg


def test_every_season_since_2015_has_a_cap(make_database):
    url = make_database()
    with psycopg.connect(url) as conn:
        rows = conn.execute(
            """SELECT season_id, salary_cap_upper, league_min_salary FROM core.season
                WHERE season_id BETWEEN 20152016 AND 20272028 ORDER BY season_id"""
        ).fetchall()
    assert [r[0] for r in rows] == [y * 10000 + y + 1 for y in range(2015, 2028)]
    assert all(r[1] is not None and r[2] is not None for r in rows)
    caps = [r[1] for r in rows]
    assert caps == sorted(caps)  # the cap never went down in this period
    assert dict((r[0], r[1]) for r in rows)[20202021] == 81500000
