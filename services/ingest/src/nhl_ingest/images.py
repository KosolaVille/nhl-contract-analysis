"""Photos for the player cards: `nhl-ingest images`.

1. NHL action shot (assets.nhle.com/mugs/actionshots/1296x729/{id}.jpg). NHL answers every
   id with an image, but players without an action shot get a wide photo of a team's arena.
   A placeholder is spotted by its bytes: the same SHA-1 for two or more players, or a hash
   already known to be a placeholder.
2. Otherwise a freely licensed Wikimedia Commons photo, found through Wikidata (P3522 =
   NHL.com player ID). A file is used only if its title or description names the player and
   it does not show several players; the card credits its author and licence.

The parsing and the rules are pure functions; WebImageSource does the HTTP.
"""

from __future__ import annotations

import hashlib
import html
import logging
import re
import time
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from typing import Any, Protocol

import httpx
import psycopg

from nhl_ingest import repository as repo

log = logging.getLogger("nhl.ingest.images")

ACTION_SHOT_URL = "https://assets.nhle.com/mugs/actionshots/1296x729/{player_id}.jpg"
WIKIDATA_SPARQL = "https://query.wikidata.org/sparql"
COMMONS_API = "https://commons.wikimedia.org/w/api.php"
NHL_ID_PROPERTY = "P3522"  # Wikidata: NHL.com player ID
THUMB_WIDTH = 900
USER_AGENT = "nhl-contract-analysis/0.1 (portfolio project; card photos)"


# ------------------------------------------------------------------ pure rules
def sha1(data: bytes) -> str:
    return hashlib.sha1(data).hexdigest()


def placeholder_hashes(hashes: dict[int, str | None], known: set[str]) -> set[str]:
    """Hashes that are placeholders: already known, or served for two or more players."""
    counts = Counter(h for h in hashes.values() if h)
    return set(known) | {h for h, n in counts.items() if n >= 2}


def action_status(h: str | None, placeholders: set[str]) -> str:
    if h is None:
        return "missing"
    return "placeholder" if h in placeholders else "real"


def sparql_for(player_ids: list[int]) -> str:
    values = " ".join(f'"{i}"' for i in player_ids)
    return (
        f"SELECT ?id ?img WHERE {{ VALUES ?id {{ {values} }} "
        f"?p wdt:{NHL_ID_PROPERTY} ?id ; wdt:P18 ?img }}"
    )


def parse_wikidata(data: dict[str, Any]) -> dict[int, str]:
    """SPARQL JSON -> {player_id: Commons file name}. With several images, the first by name."""
    out: dict[int, str] = {}
    for b in data.get("results", {}).get("bindings", []):
        try:
            pid = int(b["id"]["value"])
            url = b["img"]["value"]
        except (KeyError, ValueError):
            continue
        # http://commons.wikimedia.org/wiki/Special:FilePath/Some%20File.jpg
        name = httpx.URL(url).path.rsplit("/", 1)[-1]
        out[pid] = min(out.get(pid, name), name)  # stable when Wikidata lists several
    return out


def plain(text: str | None) -> str:
    """Text of an HTML metadata field."""
    if not text:
        return ""
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]*>", " ", text))).strip()


@dataclass(frozen=True)
class CommonsPhoto:
    file: str
    url: str
    page_url: str
    author: str
    license: str
    description: str


def parse_commons(data: dict[str, Any]) -> CommonsPhoto | None:
    """Commons imageinfo (iiprop=url|extmetadata, iiurlwidth) -> the photo, or None."""
    pages = data.get("query", {}).get("pages", {})
    for page in pages.values():
        info = (page.get("imageinfo") or [None])[0]
        if not info:
            continue
        meta = info.get("extmetadata", {})
        return CommonsPhoto(
            file=page.get("title", "").removeprefix("File:"),
            url=info.get("thumburl") or info.get("url", ""),
            page_url=info.get("descriptionurl", ""),
            author=plain(meta.get("Artist", {}).get("value")) or "Unknown author",
            license=plain(meta.get("LicenseShortName", {}).get("value")),
            description=plain(meta.get("ImageDescription", {}).get("value")),
        )
    return None


_FREE = re.compile(r"^(cc[ -]?by(-sa)?( \d\.\d)?( [a-z]{2})?|cc0( 1\.0)?|public domain)$", re.I)


def free_license(name: str) -> bool:
    """CC BY, CC BY-SA (any version or port), CC0 or public domain. Not NC/ND or unknown."""
    return bool(_FREE.match(name.strip()))


_LETTERS = str.maketrans(
    {"ø": "o", "Ø": "O", "ł": "l", "Ł": "L", "đ": "d", "Đ": "D", "æ": "ae", "ß": "ss"}
)


def _norm(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.translate(_LETTERS))
    text = "".join(c for c in text if not unicodedata.combining(c))
    return " " + re.sub(r"[^a-z0-9]+", " ", text.lower()).strip() + " "


def names_player(text: str, first_name: str, last_name: str) -> bool:
    """The full name side by side ("Trevor van Riemsdyk", "VincentTrocheck"), so the first and
    last names of two different people do not add up to a match. Nicknames do not match."""
    t, first, last = _norm(text), _norm(first_name).strip(), _norm(last_name).strip()
    if f" {first} {last} " in t or f" {last} {first} " in t:
        return True
    return f"{first}{last}".replace(" ", "") in t.replace(" ", "")


_SEVERAL = re.compile(r" (and|und|ja|och|vs|versus) | & ", re.I)


def rejection(photo: CommonsPhoto, first_name: str, last_name: str) -> str | None:
    """Why the photo should not go on the player's card, or None if it can."""
    if not photo.url:
        return "no image URL"
    if not free_license(photo.license):
        return f"licence not free: {photo.license or 'none'}"
    # The full name, so a brother's photo (Quinn vs Jack Hughes) is not taken for the player.
    title = photo.file.rsplit(".", 1)[0]
    if not (
        names_player(title, first_name, last_name)
        or names_player(photo.description, first_name, last_name)
    ):
        return "file does not name the player"
    if _SEVERAL.search(f" {photo.file.rsplit('.', 1)[0]} "):
        return "photo shows several players"
    return None


# ------------------------------------------------------------------ sources
class ImageSource(Protocol):
    def action_shot(self, player_id: int) -> bytes | None: ...
    def wikidata_files(self, player_ids: list[int]) -> dict[int, str]: ...
    def commons_photo(self, file: str) -> CommonsPhoto | None: ...


RETRYABLE = {429, 500, 502, 503, 504}


def retry_after(value: str | None, now: datetime | None = None) -> float:
    """Seconds from a Retry-After header: delta-seconds or an HTTP date; 0 if unreadable."""
    if not value:
        return 0.0
    try:
        return max(0.0, float(value))
    except ValueError:
        pass
    try:
        when = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return 0.0
    return max(0.0, (when - (now or datetime.now(UTC))).total_seconds())


class WebImageSource:
    """Polite HTTP: separate pacing per host, retries on 429/5xx honouring Retry-After."""

    def __init__(self, http: httpx.Client | None = None, max_retries: int = 5):
        self._http = http or httpx.Client(
            timeout=30.0, follow_redirects=True, headers={"User-Agent": USER_AGENT}
        )
        self._last: dict[str, float] = {}
        self._max_retries = max_retries

    def _get(self, url: str, interval: float, **kw: Any) -> httpx.Response:
        host = httpx.URL(url).host
        for attempt in range(self._max_retries):
            wait = interval - (time.monotonic() - self._last.get(host, 0.0))
            if wait > 0:
                time.sleep(wait)
            self._last[host] = time.monotonic()
            last = attempt == self._max_retries - 1
            try:
                resp = self._http.get(url, **kw)
            except httpx.TransportError:
                if last:
                    raise
                time.sleep(5.0 * 2**attempt)
                continue
            if resp.status_code not in RETRYABLE or last:
                return resp
            delay = retry_after(resp.headers.get("Retry-After")) or 5.0 * 2**attempt
            log.warning("%s from %s, waiting %.0f s", resp.status_code, host, delay)
            time.sleep(min(delay, 120))
        raise AssertionError("unreachable")

    def action_shot(self, player_id: int) -> bytes | None:
        """The image bytes; None when NHL has no image at all (404 or not an image).
        Other failures raise, so the player is checked again on the next run."""
        resp = self._get(ACTION_SHOT_URL.format(player_id=player_id), 0.2)
        if resp.status_code == 404:
            return None
        resp.raise_for_status()
        if not resp.headers.get("content-type", "").startswith("image/"):
            return None
        return resp.content

    def wikidata_files(self, player_ids: list[int]) -> dict[int, str]:
        resp = self._get(
            WIKIDATA_SPARQL,
            1.0,
            params={"query": sparql_for(player_ids), "format": "json"},
            headers={"Accept": "application/sparql-results+json"},
        )
        resp.raise_for_status()
        return parse_wikidata(resp.json())

    def commons_photo(self, file: str) -> CommonsPhoto | None:
        resp = self._get(
            COMMONS_API,
            3.0,
            params={
                "action": "query",
                "titles": f"File:{file}",
                "prop": "imageinfo",
                "iiprop": "url|extmetadata",
                "iiurlwidth": str(THUMB_WIDTH),
                "format": "json",
            },
        )
        resp.raise_for_status()
        return parse_commons(resp.json())

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> WebImageSource:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()


# ------------------------------------------------------------------ the run
@dataclass
class ImageResult:
    run_id: int
    status: str = "running"
    stats: Counter = field(default_factory=Counter)
    errors: list[str] = field(default_factory=list)


def run_image_check(
    conn: psycopg.Connection,
    source: ImageSource,
    refresh: bool = False,
    max_age: timedelta = timedelta(days=30),
    mark_placeholders: tuple[str, ...] = (),
) -> ImageResult:
    """Check photos for current players not checked within max_age (all with refresh).
    mark_placeholders: SHA-1s to treat as placeholders from now on (a team's arena photo that
    only one player gets cannot be spotted by repetition)."""
    for h in mark_placeholders:
        conn.execute(
            "INSERT INTO core.action_shot_placeholder (sha1) VALUES (%s) ON CONFLICT DO NOTHING",
            (h.lower(),),
        )
    result = ImageResult(run_id=repo.start_run(conn, "player_images", {"refresh": refresh}))
    players = conn.execute(
        """
        SELECT p.player_id, p.first_name, p.last_name, i.action_sha1, i.action_status,
               i.checked_at IS NULL OR i.checked_at < now() - %s AS due
          FROM core.player p
          LEFT JOIN core.player_image i USING (player_id)
         WHERE p.current_team_abbrev IS NOT NULL
         ORDER BY p.player_id
        """,
        (max_age,),
    ).fetchall()
    todo = [p for p in players if refresh or p["due"]]
    hashes: dict[int, str | None] = {p["player_id"]: p["action_sha1"] for p in players}

    errored: set[int] = set()
    for p in todo:
        try:
            body = source.action_shot(p["player_id"])
        except Exception as exc:  # noqa: BLE001
            result.errors.append(f"action shot {p['player_id']}: {exc}")
            errored.add(p["player_id"])
            continue  # keep what an earlier run found; due again next time
        hashes[p["player_id"]] = sha1(body) if body else None
    result.stats["checked"] = len(todo)

    known = {r["sha1"] for r in conn.execute("SELECT sha1 FROM core.action_shot_placeholder")}
    placeholders = placeholder_hashes(hashes, known)
    for h in placeholders - known:
        conn.execute(
            "INSERT INTO core.action_shot_placeholder (sha1) VALUES (%s) ON CONFLICT DO NOTHING",
            (h,),
        )

    # Players to look up on Commons: the ones checked now without a real action shot, and
    # earlier ones whose "real" shot has since turned out to be a placeholder.
    status = {pid: action_status(h, placeholders) for pid, h in hashes.items()}
    demoted = {
        p["player_id"]
        for p in players
        if p["action_status"] == "real" and status[p["player_id"]] != "real"
    }
    todo_ids = {p["player_id"] for p in todo} | demoted
    need = sorted(pid for pid in todo_ids if status[pid] != "real")

    files: dict[int, str] = {}
    for i in range(0, len(need), 100):
        try:
            files |= source.wikidata_files(need[i : i + 100])
        except Exception as exc:  # noqa: BLE001
            result.errors.append(f"wikidata batch {i}: {exc}")
            errored.update(need[i : i + 100])

    names = {p["player_id"]: (p["first_name"], p["last_name"]) for p in players}
    for pid in sorted(todo_ids):
        st = status[pid]
        photo, why, failed = None, None, pid in errored
        if st != "real" and pid in files:
            try:
                photo = source.commons_photo(files[pid])
            except Exception as exc:  # noqa: BLE001
                result.errors.append(f"commons {files[pid]}: {exc}")
                failed = True  # due again on the next run
            why = rejection(photo, *names[pid]) if photo else "no Commons metadata"
            if why:
                log.info("not using %s for %s: %s", files[pid], pid, why)
                photo = None
                result.stats["commons_rejected"] += 1
            else:
                result.stats["commons"] += 1
        result.stats[st] += 1
        conn.execute(
            """
            INSERT INTO core.player_image (player_id, action_sha1, action_status, commons_file,
                   commons_url, commons_page_url, commons_author, commons_license,
                   commons_rejected, checked_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, now() - %s)
            ON CONFLICT (player_id) DO UPDATE SET
                action_sha1 = EXCLUDED.action_sha1, action_status = EXCLUDED.action_status,
                commons_file = EXCLUDED.commons_file, commons_url = EXCLUDED.commons_url,
                commons_page_url = EXCLUDED.commons_page_url,
                commons_author = EXCLUDED.commons_author,
                commons_license = EXCLUDED.commons_license,
                commons_rejected = EXCLUDED.commons_rejected, checked_at = EXCLUDED.checked_at
            """,
            (
                pid,
                hashes[pid],
                st,
                photo.file if photo else files.get(pid) if why else None,
                photo.url if photo else None,
                photo.page_url if photo else None,
                photo.author if photo else None,
                photo.license if photo else None,
                why,
                max_age if failed else timedelta(0),
            ),
        )
    conn.commit()
    result.status = "partial" if result.errors else "success"
    repo.finish_run(
        conn,
        result.run_id,
        result.status,
        dict(result.stats),
        "; ".join(result.errors[:20]) or None,
    )
    log.info("images: %s", dict(result.stats))
    return result
