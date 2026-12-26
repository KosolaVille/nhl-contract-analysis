"""The preview of a player's link in a chat or on social media: a picture in his team's
colour and the page tags that point to it.

nginx puts the tags into the player page's HTML (services/frontend/nginx.conf). Everything
here comes from the player's card row; no photos or logos, and nothing is fetched."""

import json
from decimal import ROUND_HALF_UP, Decimal
from functools import lru_cache
from hashlib import sha256
from html import escape
from io import BytesIO
from pathlib import Path
from typing import NamedTuple

from PIL import Image, ImageDraw, ImageFont

SITE = "https://fairpuck.com"
SIZE = (1200, 630)
HERE = Path(__file__).parent
#: team -> primary and secondary, as in services/frontend/src/data/teams.json (a test compares)
TEAM_COLORS: dict[str, list[str]] = json.loads((HERE / "team_colors.json").read_text())
NAVY, WHITE = "#07111f", "#ffffff"
#: A gap to the cap hit under this reads as "about the same", as in payVerdict.ts.
CLOSE = 500_000
#: Raise it when the drawing changes, so that apps fetch the picture again.
DESIGN = 1


class Share(NamedTuple):
    player_id: int
    first_name: str
    last_name: str
    team: str | None
    position: str
    paid: int
    worth: int
    surplus: int


def from_card(row: dict) -> Share | None:
    """The preview of a card row; None without a contract and a value to show."""
    if row["cap_hit"] is None or row["value"] is None or row["surplus"] is None:
        return None
    return Share(
        row["player_id"],
        row["first_name"],
        row["last_name"],
        row["current_team_abbrev"],
        row["position"],
        round(row["cap_hit"]),
        round(row["value"]),
        round(row["surplus"]),
    )


def money(amount: int) -> str:
    """ "$12.5M", as moneyShort() in format.ts."""
    a = abs(amount)
    if a == 0:
        return "$0"
    if (a + 500) // 1000 < 1000:
        return f"${(a + 500) // 1000}K"
    # Halves round up from the float, as toFixed() does, so the picture and the page agree.
    millions = Decimal(a / 1_000_000).quantize(Decimal("0.1"), ROUND_HALF_UP)
    return f"${millions}".removesuffix(".0") + "M"


def exact(amount: int) -> str:
    """ "$21.75M", as money() in format.ts: the page's own cap hit and value."""
    if abs(amount) < 1_000_000:
        return f"${(amount + 500) // 1000}K"
    millions = Decimal(amount / 1_000_000).quantize(Decimal("0.001"), ROUND_HALF_UP)
    return f"${str(millions).rstrip('0').rstrip('.')}M"


def verdict(surplus: int) -> str:
    """The player page's headline, as payVerdict() in payVerdict.ts."""
    if abs(surplus) < CLOSE:
        return "Paid about what he is worth"
    return f"Paid {money(surplus)} {'less' if surplus > 0 else 'more'} than he is worth"


def _luminance(color: str) -> float:
    r, g, b = (
        c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
        for c in (int(color[i : i + 2], 16) / 255 for i in (1, 3, 5))
    )
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a: str, b: str) -> float:
    lo, hi = sorted((_luminance(a), _luminance(b)))
    return (hi + 0.05) / (lo + 0.05)


def paint(team: str | None) -> tuple[str, str]:
    """The team's colour and the text colour that reads on it, as teamPaint() in teamInfo.ts."""
    if team not in TEAM_COLORS:
        return "#13294a", WHITE
    primary, secondary = TEAM_COLORS[team]
    if contrast(primary, WHITE) >= 4.5:
        return primary, WHITE
    return primary, secondary if contrast(primary, secondary) >= 4.5 else NAVY


def _mix(top: str, under: str, share: float) -> tuple[int, ...]:
    return tuple(
        round(int(top[i : i + 2], 16) * share + int(under[i : i + 2], 16) * (1 - share))
        for i in (1, 3, 5)
    )


@lru_cache(maxsize=64)
def _font(size: int, weight: str = "Bold") -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(HERE / "fonts" / f"BarlowCondensed-{weight}.ttf", size)


def _fitted(text: str, size: int, width: int) -> ImageFont.FreeTypeFont:
    """The font at `size`, or smaller when the text would not fit the width."""
    length = _font(size).getlength(text)
    return _font(size if length <= width else int(size * width / length))


@lru_cache(maxsize=128)
def picture(s: Share) -> bytes:
    """The 1200x630 PNG."""
    bg, ink = paint(s.team)
    img = Image.new("RGB", SIZE, bg)
    d = ImageDraw.Draw(img)
    left, right = 64, SIZE[0] - 64
    if s.team:  # the big team letters behind the text, as on the player page
        d.text((right + 30, 410), s.team, _mix(ink, bg, 0.05), _font(520), "rs")

    place = {"C": "Center", "L": "Left wing", "R": "Right wing", "D": "Defense", "G": "Goalie"}
    d.text(
        (left, 88),
        " · ".join(x for x in (s.team, place.get(s.position)) if x),
        ink,
        _font(38, "SemiBold"),
        "ls",
    )
    d.text((left, 158), s.first_name.upper(), ink, _fitted(s.first_name.upper(), 66, 700), "ls")
    last = s.last_name.upper()
    d.text((left - 4, 296), last, ink, _fitted(last, 172, right - left), "ls")
    d.text((left, 376), verdict(s.surplus), ink, _font(58), "ls")

    # Two bars on one scale, the numbers at the right edge.
    start, end = left + 130, right - 160
    longest = max(s.paid, s.worth, 1)
    bars = (("Paid", s.paid, _mix(ink, bg, 0.65)), ("Worth", s.worth, ink))
    for y, (label, amount, fill) in zip((410, 480), bars, strict=True):
        d.text((left, y + 45), label, ink, _font(44), "ls")
        d.rectangle((start, y, start + (end - start) * max(amount, 0) / longest, y + 56), fill)
        d.text((right, y + 45), exact(amount), ink, _font(44), "rs")

    d.text((left, 592), "Per season, by our contract value model", ink, _font(30, "SemiBold"), "ls")
    name = "FAIRPUCK.COM"
    d.text((right, 594), name, ink, _font(42), "rs")
    _logo(img, round(right - _font(42).getlength(name)) - 74, 548, 58, ink)
    out = BytesIO()
    img.save(out, "PNG")
    return out.getvalue()


def _logo(img: Image.Image, x: int, y: int, size: int, ink: str) -> None:
    """The scales of favicon.svg in one colour, drawn large and scaled down for smooth edges."""
    k = 8
    mark = Image.new("L", (64 * k, 64 * k))
    d = ImageDraw.Draw(mark)
    d.rounded_rectangle((4 * k, 33 * k, 60 * k, 39 * k), 3 * k, 255)
    d.polygon([(32 * k, 39 * k), (43 * k, 58 * k), (21 * k, 58 * k)], 255)
    d.rounded_rectangle((5 * k, 18 * k, 29 * k, 31 * k), 5 * k, 255)
    d.ellipse((35.5 * k, 8.5 * k, 60.5 * k, 33.5 * k), outline=255, width=5 * k)
    img.paste(ink, (x, y), mark.resize((size, size), Image.Resampling.LANCZOS))


def tags(s: Share) -> str:
    """The page's preview tags. The picture's address changes with its content, because apps
    keep a picture for as long as its address stays the same."""
    version = sha256(repr((DESIGN, *s)).encode()).hexdigest()[:10]
    name = f"{s.first_name} {s.last_name}"
    page = f"{SITE}/players/{s.player_id}"
    title = f"{name}: {verdict(s.surplus)[0].lower()}{verdict(s.surplus)[1:]}"
    about = f"Cap hit {exact(s.paid)}, worth {exact(s.worth)} a season by our model."
    rows = {
        "og:title": title,
        "og:description": about,
        "og:url": page,
        "og:image": f"{SITE}/api/v1/share/players/{s.player_id}.png?v={version}",
        "og:image:alt": f"{title}. {about}",
    }
    return "\n".join(f'<meta property="{k}" content="{escape(v)}" />' for k, v in rows.items())
