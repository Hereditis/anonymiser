"""Horaires du marché actions américain (NYSE / Nasdaq), jours fériés inclus."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

NY = ZoneInfo("America/New_York")
OPEN, CLOSE = time(9, 30), time(16, 0)
JOURS = ["lun.", "mar.", "mer.", "jeu.", "ven.", "sam.", "dim."]


def _easter(year: int) -> date:
    """Dimanche de Pâques (algorithme de Butcher-Meeus)."""
    a, b, c = year % 19, year // 100, year % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month = (h + l - 7 * m + 114) // 31
    day = (h + l - 7 * m + 114) % 31 + 1
    return date(year, month, day)


def _nth_weekday(year: int, month: int, weekday: int, n: int) -> date:
    d = date(year, month, 1)
    d += timedelta(days=(weekday - d.weekday()) % 7)
    return d + timedelta(weeks=n - 1)


def _last_weekday(year: int, month: int, weekday: int) -> date:
    d = date(year, month + 1, 1) - timedelta(days=1) if month < 12 else date(year, 12, 31)
    return d - timedelta(days=(d.weekday() - weekday) % 7)


def _observed(d: date) -> date:
    """Férié tombant un samedi : observé le vendredi ; un dimanche : le lundi."""
    if d.weekday() == 5:
        return d - timedelta(days=1)
    if d.weekday() == 6:
        return d + timedelta(days=1)
    return d


def nyse_holidays(year: int) -> set[date]:
    days = {
        _observed(date(year, 1, 1)),               # Jour de l'an
        _nth_weekday(year, 1, 0, 3),               # Martin Luther King Jr.
        _nth_weekday(year, 2, 0, 3),               # Presidents' Day
        _easter(year) - timedelta(days=2),         # Vendredi saint
        _last_weekday(year, 5, 0),                 # Memorial Day
        _observed(date(year, 6, 19)),              # Juneteenth
        _observed(date(year, 7, 4)),               # Independence Day
        _nth_weekday(year, 9, 0, 1),               # Labor Day
        _nth_weekday(year, 11, 3, 4),              # Thanksgiving
        _observed(date(year, 12, 25)),             # Noël
    }
    # Le 1er janvier tombant un samedi n'est pas observé le vendredi 31 décembre.
    if date(year, 1, 1).weekday() == 5:
        days.discard(date(year - 1, 12, 31))
    return days


def is_trading_day(d: date) -> bool:
    return d.weekday() < 5 and d not in nyse_holidays(d.year)


def _fmt_delta(delta: timedelta) -> str:
    minutes = int(delta.total_seconds() // 60)
    h, m = divmod(minutes, 60)
    if h >= 24:
        return f"{h // 24} j {h % 24:02d} h"
    return f"{h} h {m:02d}"


def us_market_status(now: datetime | None = None) -> tuple[bool, str]:
    """Renvoie (ouvert ?, libellé) pour la séance régulière 9 h 30 – 16 h 00 (New York).

    Les séances écourtées (veille de fête) ne sont pas prises en compte.
    """
    now = (now or datetime.now(tz=NY)).astimezone(NY)
    today = now.date()
    if is_trading_day(today) and OPEN <= now.time() < CLOSE:
        close_dt = datetime.combine(today, CLOSE, tzinfo=NY)
        return True, f"OUVERT · clôture dans {_fmt_delta(close_dt - now)}"
    nxt = today if (is_trading_day(today) and now.time() < OPEN) else today + timedelta(days=1)
    while not is_trading_day(nxt):
        nxt += timedelta(days=1)
    open_dt = datetime.combine(nxt, OPEN, tzinfo=NY)
    reason = "férié" if (today.weekday() < 5 and not is_trading_day(today)) else ""
    extra = f" ({reason})" if reason else ""
    return False, (
        f"FERMÉ{extra} · ouverture {JOURS[nxt.weekday()]} 09:30 NY, dans {_fmt_delta(open_dt - now)}"
    )
