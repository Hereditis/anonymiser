"""Couche de données — sources gratuites uniquement.

* Actions, indices, contrats à terme, devises : Yahoo Finance via OpenBB (sans clé)
* Crypto : Binance via ccxt (sans clé)
* Documents réglementaires : SEC EDGAR via OpenBB (sans clé)
* Macro : FRED via OpenBB (clé gratuite, variable ``FRED_API_KEY``)
* Banques centrales : Fed, BCE et FMI via OpenBB (sans clé)
* Calendrier économique : Nasdaq (sans clé)

Toutes les fonctions sont bloquantes : l'interface les appelle depuis des
threads de travail. Un petit cache à durée de vie limitée évite de solliciter
inutilement les fournisseurs.
"""

from __future__ import annotations

import logging
import math
import os
import threading
import time
import warnings
from datetime import date, datetime, timedelta, timezone
from typing import Any, Callable

import pandas as pd

warnings.filterwarnings("ignore")
logging.getLogger("yfinance").setLevel(logging.CRITICAL)

_obb = None
_obb_lock = threading.RLock()
_cache: dict[Any, tuple[float, Any]] = {}
_cache_lock = threading.Lock()

WORLD_SECTIONS: list[tuple[str, list[tuple[str, str]]]] = [
    ("INDICES", [
        ("^GSPC", "S&P 500"), ("^DJI", "Dow Jones"), ("^IXIC", "Nasdaq Comp."),
        ("^RUT", "Russell 2000"), ("^VIX", "VIX"), ("^STOXX50E", "Euro Stoxx 50"),
        ("^GDAXI", "DAX"), ("^FCHI", "CAC 40"), ("^FTSE", "FTSE 100"),
        ("^N225", "Nikkei 225"), ("^HSI", "Hang Seng"), ("000001.SS", "Shanghai Comp."),
    ]),
    ("CONTRATS À TERME", [
        ("ES=F", "S&P 500 E-mini"), ("NQ=F", "Nasdaq 100 E-mini"), ("YM=F", "Dow E-mini"),
        ("CL=F", "Pétrole WTI"), ("BZ=F", "Brent"), ("GC=F", "Or"),
    ]),
    ("DEVISES", [
        ("EURUSD=X", "EUR/USD"), ("GBPUSD=X", "GBP/USD"), ("USDJPY=X", "USD/JPY"),
        ("USDCHF=X", "USD/CHF"), ("DX-Y.NYB", "Indice dollar"),
    ]),
]
YIELD_SYMBOLS = [("^TNX", "États-Unis 10 ans"), ("^TYX", "États-Unis 30 ans")]
CRYPTO_PAIRS = [("BTC/USDT", "Bitcoin"), ("ETH/USDT", "Ethereum")]
FRED_SERIES = [
    ("DFF", "Taux des fonds fédéraux", "%"),
    ("DGS2", "Treasury 2 ans", "%"),
    ("DGS10", "Treasury 10 ans", "%"),
    ("T10Y2Y", "Pente 10 ans - 2 ans", "pt"),
    ("UNRATE", "Taux de chômage", "%"),
    ("CPIAUCSL", "IPC (indice)", ""),
    ("GDPC1", "PIB réel (Md$ 2017)", ""),
]


class DataError(Exception):
    """Erreur de données présentable à l'utilisateur."""


def _import_openbb():
    """Importe OpenBB, y compris depuis un fil d'exécution secondaire.

    Au premier import après une installation, OpenBB régénère son paquet
    statique et installe pour cela un gestionnaire SIGTERM ; or Python refuse
    ``signal.signal`` hors du fil principal (« signal only works in main
    thread »). L'interface chargeant OpenBB en arrière-plan, on tolère ce refus
    le temps de l'import : la génération se déroule alors normalement.
    """
    if threading.current_thread() is threading.main_thread():
        from openbb import obb as _o

        return _o

    import signal

    original = signal.signal

    def tolerant(signum, handler):  # type: ignore[no-untyped-def]
        try:
            return original(signum, handler)
        except ValueError:
            return signal.getsignal(signum)

    signal.signal = tolerant  # type: ignore[assignment]
    try:
        from openbb import obb as _o
    finally:
        signal.signal = original  # type: ignore[assignment]
    return _o


def obb():
    """Import paresseux d'OpenBB (le premier import prend plusieurs secondes)."""
    global _obb
    with _obb_lock:
        if _obb is None:
            _o = _import_openbb()

            key = os.environ.get("FRED_API_KEY")
            if key:
                _o.user.credentials.fred_api_key = key
            _obb = _o
        return _obb


def cached(key: Any, ttl: float, fn: Callable[[], Any]) -> Any:
    now = time.time()
    with _cache_lock:
        hit = _cache.get(key)
        if hit and now - hit[0] < ttl:
            return hit[1]
    value = fn()
    with _cache_lock:
        _cache[key] = (now, value)
    return value


def _call(fn: Callable[[], Any], retries: int = 1) -> Any:
    """Appel OpenBB sérialisé, avec une nouvelle tentative en cas d'échec transitoire."""
    last: Exception | None = None
    for attempt in range(retries + 1):
        try:
            with _obb_lock:
                return fn()
        except Exception as exc:  # noqa: BLE001 - les fournisseurs lèvent de tout
            last = exc
            time.sleep(0.6 * (attempt + 1))
    message = " ".join(str(last).split())
    if "[Empty]" in message:
        message = "aucune donnée pour ce symbole"
    raise DataError(message[:220] or type(last).__name__)


def _num(x: Any) -> float:
    try:
        v = float(x)
        return v if math.isfinite(v) else float("nan")
    except (TypeError, ValueError):
        return float("nan")


# --------------------------------------------------------------------------- crypto

_binance = None
_binance_lock = threading.Lock()


def binance():
    """Client ccxt Binance (données publiques). Bascule sur le miroir officiel de
    données de marché si l'API principale est inaccessible depuis ce réseau."""
    global _binance
    with _binance_lock:
        if _binance is not None:
            return _binance
        import ccxt

        def build(public_url: str | None):
            ex = ccxt.binance({"enableRateLimit": True, "timeout": 15000})
            proxy = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy")
            if proxy:
                ex.https_proxy = proxy
            ex.options["fetchCurrencies"] = False
            ex.options["fetchMarkets"] = {"types": ["spot"]}
            if public_url:
                ex.urls["api"]["public"] = public_url
            ex.load_markets()
            return ex

        try:
            _binance = build(None)
        except Exception:  # noqa: BLE001 - HTTP 451 (zone restreinte), DNS, etc.
            _binance = build("https://data-api.binance.vision/api/v3")
        return _binance


def is_crypto(symbol: str) -> bool:
    return "/" in symbol


def crypto_tickers() -> dict[str, dict[str, float]]:
    def fetch():
        tickers = binance().fetch_tickers([p for p, _ in CRYPTO_PAIRS])
        return {
            pair: {"last": _num(t.get("last")), "pct": _num(t.get("percentage")),
                   "chg": _num(t.get("change"))}
            for pair, t in tickers.items()
        }

    return cached("crypto_tickers", 20, fetch)


def _crypto_history(symbol: str, years: int) -> pd.DataFrame:
    ex = binance()
    since = int((datetime.now(timezone.utc) - timedelta(days=365 * years + 5)).timestamp() * 1000)
    rows: list[list[float]] = []
    while True:
        batch = ex.fetch_ohlcv(symbol, "1d", since=since, limit=1000)
        if not batch:
            break
        rows.extend(batch)
        if len(batch) < 1000:
            break
        since = batch[-1][0] + 86_400_000
    if not rows:
        raise DataError(f"aucune donnée Binance pour {symbol}")
    df = pd.DataFrame(rows, columns=["ts", "open", "high", "low", "close", "volume"])
    df.index = pd.to_datetime(df.pop("ts"), unit="ms")
    return df[~df.index.duplicated()].sort_index()


# --------------------------------------------------------------------------- cours

def history(symbol: str, years: int = 11) -> pd.DataFrame:
    """Barres journalières open/high/low/close/volume, index ``DatetimeIndex``."""

    def fetch() -> pd.DataFrame:
        if is_crypto(symbol):
            try:
                return _crypto_history(symbol, years)
            except DataError:
                raise
            except Exception as exc:  # noqa: BLE001
                raise DataError(f"Binance : {' '.join(str(exc).split())[:160]}") from exc
        start = (date.today() - timedelta(days=365 * years + 5)).isoformat()
        df = _call(lambda: obb().yfinance.equity.price.historical(symbol, start_date=start).to_df())
        if df is None or df.empty:
            raise DataError(f"aucun historique pour {symbol}")
        df.index = pd.to_datetime(df.index)
        cols = [c for c in ("open", "high", "low", "close", "volume") if c in df.columns]
        return df[cols].dropna(subset=["close"]).sort_index()

    return cached(("history", symbol, years), 60, fetch)


def _recent_closes(symbols: list[str], sessions: int = 6) -> dict[str, list[float]]:
    """Dernières clôtures (la dernière peut être le cours en séance) de chaque symbole."""
    start = (date.today() - timedelta(days=sessions * 2)).isoformat()
    df = _call(lambda: obb().yfinance.equity.price.historical(",".join(symbols), start_date=start).to_df())
    out: dict[str, list[float]] = {}
    if "symbol" not in df.columns:
        df = df.assign(symbol=symbols[0])
    for sym, g in df.groupby("symbol"):
        closes = g["close"].dropna()
        if len(closes):
            out[str(sym)] = [float(x) for x in closes.iloc[-sessions:]]
    return out


def _last_prev(closes: list[float] | None) -> tuple[float, float]:
    if not closes:
        return float("nan"), float("nan")
    return closes[-1], (closes[-2] if len(closes) > 1 else float("nan"))


def _sovereign_yields() -> list[dict[str, Any]]:
    """Taux souverains hors Yahoo : Fed (H.15) et BCE (courbe AAA zone euro)."""
    rows: list[dict[str, Any]] = []
    try:
        tr = _call(lambda: obb().federal_reserve.treasury_rates().to_df())
        last, prev = tr.iloc[-1], tr.iloc[-2]
        rows.append({"name": "États-Unis 2 ans", "last": last["year_2"] * 100,
                     "chg_bp": (last["year_2"] - prev["year_2"]) * 1e4, "src": "Fed H.15"})
    except Exception:  # noqa: BLE001
        pass
    try:
        yc = _call(lambda: obb().ecb.yield_curve().to_df())
        for mat, name in (("year_10", "Zone euro 10 ans"), ("year_2", "Zone euro 2 ans")):
            rate = yc.loc[yc["maturity"] == mat, "rate"]
            if len(rate):
                rows.append({"name": name, "last": float(rate.iloc[-1]) * 100,
                             "chg_bp": float("nan"), "src": "BCE"})
    except Exception:  # noqa: BLE001
        pass
    return rows


def world() -> dict[str, Any]:
    """Instantané des marchés mondiaux pour le panneau MONDE."""
    symbols = [s for _, items in WORLD_SECTIONS for s, _ in items] + [s for s, _ in YIELD_SYMBOLS]
    errors: list[str] = []
    try:
        quotes = cached("world_quotes", 45, lambda: _recent_closes(symbols))
    except DataError as exc:
        quotes = {}
        errors.append(f"Yahoo : {exc}")

    sections: list[tuple[str, list[dict[str, Any]]]] = []
    for title, items in WORLD_SECTIONS:
        rows = []
        for sym, name in items:
            last, prev = _last_prev(quotes.get(sym))
            rows.append({"symbol": sym, "name": name, "last": last, "chg": last - prev,
                         "pct": (last / prev - 1) * 100 if prev else float("nan")})
        sections.append((title, rows))

    yields = []
    for sym, name in YIELD_SYMBOLS:
        last, prev = _last_prev(quotes.get(sym))
        yields.append({"name": name, "last": last, "chg_bp": (last - prev) * 100, "src": "Yahoo"})
    yields += cached("sovereign", 3600, _sovereign_yields)
    order = ["États-Unis 2 ans", "États-Unis 10 ans", "États-Unis 30 ans",
             "Zone euro 2 ans", "Zone euro 10 ans"]
    yields.sort(key=lambda r: order.index(r["name"]) if r["name"] in order else 99)

    crypto = []
    try:
        tickers = crypto_tickers()
        for pair, name in CRYPTO_PAIRS:
            t = tickers.get(pair, {})
            crypto.append({"symbol": pair, "name": name, "last": t.get("last", float("nan")),
                           "chg": t.get("chg", float("nan")), "pct": t.get("pct", float("nan"))})
    except Exception as exc:  # noqa: BLE001
        errors.append(f"Binance : {' '.join(str(exc).split())[:80]}")

    return {"sections": sections, "yields": yields, "crypto": crypto,
            "errors": errors, "asof": datetime.now()}


# --------------------------------------------------------------------------- société

def profile(symbol: str) -> dict[str, Any]:
    def fetch():
        # Yahoo refuse parfois la requête détaillée (jeton « crumb ») et ne renvoie
        # alors qu'une fiche vide : on réessaie au lieu de mettre ce résultat en cache.
        for attempt in range(4):
            res = _call(lambda: obb().yfinance.equity.profile(symbol).results, retries=2)
            if not res:
                raise DataError(f"pas de fiche pour {symbol}")
            fiche = {k: v for k, v in res[0].model_dump().items() if v is not None}
            if fiche.get("long_description") or fiche.get("sector"):
                return fiche
            time.sleep(1.5 * (attempt + 1))
        raise DataError("Yahoo n'a renvoyé qu'une fiche incomplète (limitation de débit) — réessayez dans un instant")

    return cached(("profile", symbol), 3600, fetch)


def metrics(symbol: str) -> dict[str, Any]:
    def fetch():
        res = _call(lambda: obb().yfinance.equity.fundamental.metrics(symbol).results, retries=2)
        return {k: v for k, v in res[0].model_dump().items() if v is not None} if res else {}

    return cached(("metrics", symbol), 3600, fetch)


def financials(symbol: str) -> dict[str, pd.DataFrame]:
    """Compte de résultat, bilan et flux de trésorerie annuels (4 exercices)."""

    def fetch():
        f = obb().yfinance.equity.fundamental
        out = {}
        for name in ("income", "balance", "cash"):
            df = _call(lambda n=name: getattr(f, n)(symbol, period="annual", limit=4).to_df(), retries=2)
            out[name] = df.sort_values("period_ending", ascending=False).reset_index(drop=True)
        return out

    return cached(("financials", symbol), 3600, fetch)


def news(symbol: str, limit: int = 30) -> list[dict[str, Any]]:
    # Les paires Binance (BTC/USDT) n'existent pas chez Yahoo : on interroge BTC-USD.
    source = f"{symbol.split('/')[0]}-USD" if is_crypto(symbol) else symbol

    def fetch():
        res = _call(lambda: obb().news.company(symbol=source, limit=limit, provider="yfinance").results)
        items = [r.model_dump() for r in res or []]
        for it in items:
            it["date"] = pd.to_datetime(it.get("date"), utc=True, errors="coerce")
        items.sort(key=lambda it: it["date"] if pd.notna(it["date"]) else pd.Timestamp(0, tz="UTC"),
                   reverse=True)
        return items

    return cached(("news", symbol), 120, fetch)


def filings(symbol: str, limit: int = 40) -> list[dict[str, Any]]:
    """Derniers documents déposés auprès de la SEC (EDGAR)."""

    def fetch():
        res = _call(lambda: obb().sec.company_filings(symbol, limit=limit).results)
        return [r.model_dump() for r in res or []]

    return cached(("filings", symbol), 900, fetch)


# --------------------------------------------------------------------------- macro

def fred_key() -> str | None:
    if os.environ.get("FRED_API_KEY"):
        return os.environ["FRED_API_KEY"]
    try:
        key = obb().user.credentials.fred_api_key
        return key.get_secret_value() if hasattr(key, "get_secret_value") else key
    except Exception:  # noqa: BLE001
        return None


def fred_series(series_id: str, years: int = 10) -> pd.Series:
    if not fred_key():
        raise DataError("clé FRED absente : définissez FRED_API_KEY (gratuite sur fred.stlouisfed.org)")

    def fetch():
        start = (date.today() - timedelta(days=365 * years)).isoformat()
        df = _call(lambda: obb().fred.economy.fred_series(series_id, start_date=start).to_df())
        if df is None or df.empty:
            raise DataError(f"série FRED introuvable : {series_id}")
        col = series_id if series_id in df.columns else df.select_dtypes("number").columns[0]
        s = df[col].dropna()
        s.index = pd.to_datetime(s.index)
        return s

    return cached(("fred", series_id, years), 3600, fetch)


def fred_dashboard() -> list[dict[str, Any]]:
    rows = []
    for sid, name, unit in FRED_SERIES:
        try:
            s = fred_series(sid, years=3)
            rows.append({"id": sid, "name": name, "unit": unit, "last": float(s.iloc[-1]),
                         "prev": float(s.iloc[-2]) if len(s) > 1 else float("nan"),
                         "date": s.index[-1],
                         "yoy": (float(s.iloc[-1] / s[s.index <= s.index[-1] - pd.DateOffset(years=1)].iloc[-1] - 1) * 100
                                 if sid in ("CPIAUCSL", "GDPC1") and (s.index <= s.index[-1] - pd.DateOffset(years=1)).any()
                                 else float("nan"))})
        except DataError as exc:
            rows.append({"id": sid, "name": name, "error": str(exc)})
    return rows


def _nasdaq_calendar_direct(day: date) -> list[dict[str, Any]]:
    import requests

    resp = requests.get(
        "https://api.nasdaq.com/api/calendar/economicevents",
        params={"date": day.isoformat()},
        headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"},
        timeout=15,
    )
    resp.raise_for_status()
    rows = ((resp.json().get("data") or {}).get("rows")) or []
    out = []
    for r in rows:
        out.append({
            "date": day, "time": (r.get("gmt") or "").strip(),
            "country": (r.get("country") or "").strip(), "event": (r.get("eventName") or "").strip(),
            "actual": (r.get("actual") or "").replace("&nbsp;", "").strip(),
            "consensus": (r.get("consensus") or "").replace("&nbsp;", "").strip(),
            "previous": (r.get("previous") or "").replace("&nbsp;", "").strip(),
        })
    return out


def economic_calendar(days: int = 4) -> list[dict[str, Any]]:
    """Calendrier économique des prochains jours (source : Nasdaq, sans clé)."""

    def fetch():
        events: list[dict[str, Any]] = []
        failures = 0
        day = date.today()
        fetched = 0
        while fetched < days:
            if day.weekday() < 5:
                try:
                    events += _nasdaq_calendar_direct(day)
                except Exception:  # noqa: BLE001
                    failures += 1
                fetched += 1
            day += timedelta(days=1)
        if not events and failures:
            raise DataError("calendrier Nasdaq inaccessible")
        return events

    return cached(("calendar", days), 900, fetch)


def central_banks() -> dict[str, Any]:
    """Taux directeurs et courbes : Fed, BCE ; inflation : FMI. Aucune clé requise."""

    def fetch():
        out: dict[str, Any] = {"errors": []}
        o = obb()

        def grab(key: str, fn: Callable[[], Any]) -> None:
            try:
                out[key] = _call(fn)
            except DataError as exc:
                out["errors"].append(f"{key} : {exc}")

        grab("effr", lambda: o.federal_reserve.ny.effr().to_df().tail(2))
        grab("sofr", lambda: o.federal_reserve.ny.sofr().to_df().tail(2))
        grab("treasury", lambda: o.federal_reserve.treasury_rates().to_df().tail(2))
        grab("ecb_rates", lambda: o.ecb.key_interest_rates().to_df().tail(1))
        grab("estr", lambda: o.ecb.euro_short_term_rate().to_df().tail(2))
        grab("ecb_curve", lambda: o.ecb.yield_curve().to_df())
        grab("imf_cpi", lambda: o.imf.cpi(country="USA,DEU,FRA,GBR,JPN,CHN", transform="yoy",
                                          start_date=(date.today() - timedelta(days=500)).isoformat()).to_df())
        return out

    return cached("central_banks", 1800, fetch)
