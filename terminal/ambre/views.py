"""Mise en forme Rich des écrans du terminal (tableaux, fiches, aide)."""

from __future__ import annotations

import math
from typing import Any

import pandas as pd
from rich.console import Group, RenderableType
from rich.constrain import Constrain
from rich.rule import Rule
from rich.table import Table
from rich.text import Text

from .backtest import BacktestResult
from .charts import AMBER, AMBER_DIM, BLUE, DOWN, GRID, UP, WHITE, braille_lines, change_bar, fmt_big, fmt_price
from .commands import GLOBAL_FUNCS, TICKER_FUNCS
from .market import JOURS

BOLD = f"bold {AMBER}"


def _ok(v: Any) -> bool:
    return isinstance(v, (int, float)) and math.isfinite(v)


def tone(v: float) -> str:
    if not _ok(v) or v == 0:
        return AMBER
    return UP if v > 0 else DOWN


def pct(v: float, digits: int = 2) -> Text:
    if not _ok(v):
        return Text("n/d", style=AMBER_DIM)
    return Text(f"{v:+.{digits}f}%", style=tone(v))


def section(title: str) -> Rule:
    """Titre de section : libellé en gras suivi d'un filet fin sur toute la largeur."""
    return Rule(Text(title, style=BOLD), align="left", style=GRID)


def _grid(*ratios_or_none: int | None) -> Table:
    t = Table.grid(expand=True, padding=(0, 1))
    for r in ratios_or_none:
        t.add_column(ratio=r) if r else t.add_column()
    return t


# --------------------------------------------------------------------------- MONDE

def _bar(value: float, full_scale: float = 1.0) -> Text:
    """Barre de variation : rouge à gauche de l'axe, verte à droite."""
    down, up = change_bar(value if _ok(value) else float("nan"), full_scale)
    t = Text(down, style=DOWN)
    t.append("│", style=GRID)
    t.append(up, style=UP)
    return t


def world_view(data: dict[str, Any], wide: bool = False) -> RenderableType:
    def table() -> Table:
        t = Table.grid(expand=True, padding=(0, 1))
        t.add_column(ratio=1, no_wrap=True, overflow="ellipsis")
        t.add_column(justify="right", no_wrap=True, width=10)
        if wide:
            t.add_column(justify="right", no_wrap=True, width=10)
        t.add_column(justify="right", no_wrap=True, width=8)
        t.add_column(no_wrap=True, width=9)
        return t

    def row(t: Table, name: str, last: Text | str, chg: Text | str, p: Text | str, bar: Text | str = "") -> None:
        t.add_row(*([Text(name, style=AMBER), last] + ([chg] if wide else []) + [p, bar]))

    parts: list[RenderableType] = []
    head = table()
    row(head, "", Text("DERNIER", style=AMBER_DIM), Text("VAR.", style=AMBER_DIM), Text("VAR. %", style=AMBER_DIM),
        Text("-1% │ +1%", style=AMBER_DIM))
    parts.append(head)

    for title, rows in data["sections"]:
        t = table()
        for r in rows:
            chg = Text(f"{r['chg']:+,.2f}" if _ok(r["chg"]) else "", style=tone(r["chg"]))
            fx = title == "DEVISES" and _ok(r["last"]) and r["last"] < 10
            row(t, r["name"], Text(f"{r['last']:.4f}" if fx else fmt_price(r["last"]), style=BOLD), chg,
                pct(r["pct"]), _bar(r["pct"]))
        parts += [section(title), t]

    t = table()
    for r in data["yields"]:
        bp = r["chg_bp"]
        chg = Text(f"{bp:+.1f} pb", style=tone(bp)) if _ok(bp) else Text(r["src"], style=AMBER_DIM)
        last = Text(f"{r['last']:.3f}%" if _ok(r["last"]) else "n/d", style=BOLD)
        row(t, r["name"], last, Text(r["src"], style=AMBER_DIM) if wide else "", chg, _bar(bp, 10.0))
    parts += [section("TAUX SOUVERAINS · barre ±10 pb"), t]

    t = table()
    for r in data["crypto"]:
        chg = Text(f"{r['chg']:+,.2f}" if _ok(r["chg"]) else "", style=tone(r["chg"]))
        row(t, f"{r['name']} {r['symbol'].split('/')[0]}", Text(fmt_price(r["last"]), style=BOLD), chg, pct(r["pct"]),
            _bar(r["pct"], 5.0))
    parts += [section("CRYPTO · BINANCE · 24 h · barre ±5 %"), t]

    for err in data["errors"]:
        parts.append(Text(f"! {err}", style=DOWN))
    # En grand (WEI), on borne la largeur : les chiffres restent près des libellés
    return Constrain(Group(*parts), 84) if wide else Group(*parts)


# --------------------------------------------------------------------------- DES

def des_view(symbol: str, p: dict[str, Any], m: dict[str, Any]) -> RenderableType:
    head = Text()
    head.append(f"{p.get('name', symbol)}", style=f"bold {WHITE}")
    head.append(f"   {symbol} · {p.get('stock_exchange', '')} · {p.get('currency', '')}\n", style=AMBER_DIM)
    head.append(f"{p.get('sector', 'n/d')} › {p.get('industry_category', 'n/d')}", style=AMBER)

    facts = _grid(None, 1, None, 1)

    def add(k1: str, v1: Any, k2: str = "", v2: Any = "") -> None:
        facts.add_row(Text(k1, style=AMBER_DIM), Text(str(v1), style=BOLD),
                      Text(k2, style=AMBER_DIM), Text(str(v2), style=BOLD))

    def ratio(key: str, mult: float = 1.0, suffix: str = "", digits: int = 2) -> str:
        v = m.get(key)
        return f"{v * mult:,.{digits}f}{suffix}" if _ok(v) else "n/d"

    cap = m.get("market_cap", p.get("market_cap"))
    add("Capitalisation", fmt_big(float(cap)) if _ok(cap) else "n/d", "Valeur d'entreprise",
        fmt_big(float(m["enterprise_value"])) if _ok(m.get("enterprise_value")) else "n/d")
    add("PER", ratio("pe_ratio"), "PER prévisionnel", ratio("forward_pe"))
    add("VE / EBITDA", ratio("enterprise_to_ebitda"), "Cours / actif net", ratio("price_to_book"))
    add("Marge brute", ratio("gross_margin", 100, " %", 1), "Marge opérationnelle", ratio("operating_margin", 100, " %", 1))
    add("Marge nette", ratio("profit_margin", 100, " %", 1), "ROE", ratio("return_on_equity", 100, " %", 1))
    add("Croissance CA", ratio("revenue_growth", 100, " %", 1), "Bêta", ratio("beta"))
    add("Dette / fonds propres", ratio("debt_to_equity", 1, " %", 1), "Perf. 1 an", ratio("price_return_1y", 100, " %", 1))
    emp = p.get("employees")
    add("Effectifs", f"{int(emp):,}" if _ok(emp) else "n/d", "Siège",
        ", ".join(str(x) for x in (p.get("hq_address_city"), p.get("hq_state"), p.get("hq_country")) if x))
    add("Site", p.get("company_url", "n/d"), "Téléphone", p.get("business_phone_no", "n/d"))

    desc = Text(str(p.get("long_description", "Description indisponible.")), style=AMBER)
    return Group(head, Text(), section("CHIFFRES CLÉS"), facts, Text(), section("ACTIVITÉ"), desc,
                 Text("\nSource : Yahoo Finance via OpenBB", style=AMBER_DIM))


# --------------------------------------------------------------------------- FA

_FA_ROWS = {
    "income": ("COMPTE DE RÉSULTAT", [
        ("Chiffre d'affaires", ("total_revenue", "operating_revenue")),
        ("Marge brute", ("gross_profit",)),
        ("R&D", ("research_and_development_expense",)),
        ("Résultat opérationnel", ("operating_income",)),
        ("EBITDA normalisé", ("normalized_ebitda", "ebitda")),
        ("Résultat avant impôt", ("total_pre_tax_income",)),
        ("Résultat net", ("net_income",)),
        ("BPA dilué", ("diluted_earnings_per_share", "diluted_eps")),
    ]),
    "balance": ("BILAN", [
        ("Trésorerie et placements", ("cash_cash_equivalents_and_short_term_investments", "cash_and_cash_equivalents")),
        ("Actif courant", ("total_current_assets",)),
        ("Total actif", ("total_assets",)),
        ("Passif courant", ("current_liabilities", "total_current_liabilities")),
        ("Dette totale", ("total_debt",)),
        ("Capitaux propres", ("total_common_equity", "common_stock_equity", "stockholders_equity", "total_equity_non_controlling_interests")),
    ]),
    "cash": ("FLUX DE TRÉSORERIE", [
        ("Flux d'exploitation", ("operating_cash_flow",)),
        ("Investissements (capex)", ("capital_expenditure",)),
        ("Flux de trésorerie disponible", ("free_cash_flow",)),
        ("Rachats d'actions", ("repurchase_of_capital_stock",)),
        ("Dividendes versés", ("cash_dividends_paid",)),
    ]),
}


def fa_view(symbol: str, fin: dict[str, pd.DataFrame], m: dict[str, Any]) -> RenderableType:
    parts: list[RenderableType] = []
    for key, (title, rows) in _FA_ROWS.items():
        df = fin.get(key)
        if df is None or df.empty:
            continue
        t = Table.grid(expand=True, padding=(0, 2))
        t.add_column(ratio=2, no_wrap=True)
        periods = [pd.to_datetime(x) for x in df["period_ending"]]
        for _ in periods:
            t.add_column(justify="right", ratio=1, no_wrap=True)
        t.add_column(justify="right", no_wrap=True)
        t.add_row(section(title), *[Text(f"ex. {d:%m/%Y}", style=AMBER_DIM) for d in periods],
                  Text("var. N/N-1", style=AMBER_DIM))
        for label, candidates in rows:
            col = next((c for c in candidates if c in df.columns and df[c].notna().any()), None)
            if col is None:
                continue
            vals = [float(v) if pd.notna(v) else float("nan") for v in df[col]]
            small = max((abs(v) for v in vals if math.isfinite(v)), default=0) < 1000
            cells = [Text(f"{v:,.2f}" if small else fmt_big(v), style=BOLD) if math.isfinite(v)
                     else Text("n/d", style=AMBER_DIM) for v in vals]
            growth = (vals[0] / vals[1] - 1) * 100 if len(vals) > 1 and _ok(vals[1]) and vals[1] > 0 and _ok(vals[0]) else float("nan")
            t.add_row(Text(label, style=AMBER), *cells, pct(growth, 1))
        parts += [t, Text()]

    ratios = _grid(None, 1, None, 1, None, 1)
    items = [("PER", "pe_ratio", 1, ""), ("PER prév.", "forward_pe", 1, ""), ("PEG", "peg_ratio", 1, ""),
             ("VE/EBITDA", "enterprise_to_ebitda", 1, ""), ("VE/CA", "enterprise_to_revenue", 1, ""),
             ("Cours/actif net", "price_to_book", 1, ""), ("Marge brute", "gross_margin", 100, " %"),
             ("Marge op.", "operating_margin", 100, " %"), ("Marge nette", "profit_margin", 100, " %"),
             ("ROE", "return_on_equity", 100, " %"), ("ROA", "return_on_assets", 100, " %"),
             ("Liquidité générale", "current_ratio", 1, "")]
    cells: list[Text] = []
    for label, key, mult, suffix in items:
        v = m.get(key)
        cells += [Text(label, style=AMBER_DIM), Text(f"{v * mult:,.2f}{suffix}" if _ok(v) else "n/d", style=BOLD)]
    for i in range(0, len(cells), 6):
        ratios.add_row(*cells[i:i + 6])
    parts += [section("RATIOS"), ratios,
              Text(f"\n{symbol} · exercices annuels · devise de publication · source : Yahoo Finance via OpenBB",
                   style=AMBER_DIM)]
    return Group(*parts)


# --------------------------------------------------------------------------- actualités

def _ago(ts: pd.Timestamp) -> str:
    if pd.isna(ts):
        return ""
    delta = pd.Timestamp.now(tz="UTC") - ts
    minutes = int(delta.total_seconds() // 60)
    if minutes < 60:
        return f"{max(minutes, 0)} min"
    if minutes < 48 * 60:
        return f"{minutes // 60} h"
    return f"{minutes // 1440} j"


def news_view(items: list[dict[str, Any]], full: bool = False) -> RenderableType:
    """Titres en colonne, l'ancienneté à gauche ; la source (↗) ouvre l'article."""
    if not items:
        return Text("Aucun titre pour ce ticker.", style=AMBER_DIM)
    t = Table.grid(expand=True, padding=(0, 1))
    t.add_column(justify="right", no_wrap=True, width=6)
    t.add_column(ratio=1)
    for it in items:
        url = it.get("url") or ""
        body = Text(str(it.get("title", "")).strip(), style=BOLD)
        source = str(it.get("source") or "").strip()
        if source or url:
            body.append("  ")
            # la flèche reste collée au dernier mot pour ne jamais se retrouver seule à la ligne
            body.append(f"{source}↗" if url else source, style=f"{AMBER_DIM} link {url}" if url else AMBER_DIM)
        if full:
            summary = " ".join(str(it.get("summary") or "").split())
            if summary:
                body.append(f"\n{summary[:400]}", style=AMBER)
            body.append("\n")
        t.add_row(Text(_ago(it["date"]), style=AMBER_DIM), body)
    return t


# --------------------------------------------------------------------------- ECO / FRED / CB / CF

def eco_view(events: list[dict[str, Any]], fred_rows: list[dict[str, Any]] | None,
             country: str | None) -> RenderableType:
    aliases = {"US": "UNITED STATES", "USA": "UNITED STATES", "UK": "UNITED KINGDOM", "EU": "EURO ZONE",
               "EZ": "EURO ZONE", "JP": "JAPAN", "CN": "CHINA", "DE": "GERMANY", "FR": "FRANCE"}
    major = {"UNITED STATES", "EURO ZONE", "GERMANY", "FRANCE", "UNITED KINGDOM", "JAPAN", "CHINA", "CANADA", "ITALY"}
    wanted = aliases.get(country, country) if country else None
    rows = [e for e in events if (e["country"].upper() == wanted if wanted else e["country"].upper() in major)]

    t = Table.grid(expand=True, padding=(0, 1))
    t.add_column(no_wrap=True)
    t.add_column(no_wrap=True)
    t.add_column(no_wrap=True)
    t.add_column(ratio=1, no_wrap=True, overflow="ellipsis")
    for _ in range(3):
        t.add_column(justify="right", no_wrap=True)
    t.add_row(*[Text(h, style=AMBER_DIM) for h in ("DATE", "GMT", "PAYS", "ÉVÉNEMENT", "RÉEL", "CONSENSUS", "PRÉCÉDENT")])
    last_day = None
    for e in rows:
        day = f"{JOURS[e['date'].weekday()]} {e['date']:%d/%m}" if e["date"] != last_day else ""
        last_day = e["date"]
        t.add_row(Text(day, style=BOLD), Text(e["time"], style=AMBER_DIM), Text(e["country"][:14], style=AMBER),
                  Text(e["event"], style=BOLD), Text(e["actual"] or "–", style=WHITE),
                  Text(e["consensus"] or "–", style=AMBER), Text(e["previous"] or "–", style=AMBER_DIM))
    scope = wanted.title() if wanted else "grandes économies (ECO US, ECO JAPAN… pour filtrer)"
    parts: list[RenderableType] = [section(f"CALENDRIER ÉCONOMIQUE · {scope}"), t if rows else
                                   Text("Aucun événement sur la période.", style=AMBER_DIM),
                                   Text("Source : Nasdaq · heures GMT\n", style=AMBER_DIM)]

    parts.append(section("MACRO ÉTATS-UNIS · FRED"))
    if fred_rows is None:
        parts.append(Text(
            "Clé FRED absente. Elle est gratuite : fred.stlouisfed.org/docs/api/api_key.html\n"
            "Définissez la variable d'environnement FRED_API_KEY puis relancez le terminal.", style=AMBER))
    else:
        f = Table.grid(expand=True, padding=(0, 1))
        f.add_column(no_wrap=True)
        f.add_column(ratio=1, no_wrap=True)
        for _ in range(4):
            f.add_column(justify="right", no_wrap=True)
        f.add_row(*[Text(h, style=AMBER_DIM) for h in ("SÉRIE", "INDICATEUR", "DERNIER", "PRÉCÉDENT", "SUR 1 AN", "DATE")])
        for r in fred_rows:
            if "error" in r:
                f.add_row(Text(r["id"], style=BOLD), Text(r["name"], style=AMBER), Text(r["error"][:60], style=DOWN), "", "", "")
                continue
            f.add_row(Text(r["id"], style=BOLD), Text(r["name"], style=AMBER),
                      Text(f"{r['last']:,.2f}{r['unit']}", style=BOLD), Text(f"{r['prev']:,.2f}{r['unit']}", style=AMBER_DIM),
                      pct(r["yoy"], 1) if _ok(r["yoy"]) else Text(""), Text(f"{r['date']:%d/%m/%Y}", style=AMBER_DIM))
        parts.append(f)
    return Group(*parts)


def fred_view(series_id: str, s: pd.Series, width: int, height: int) -> RenderableType:
    head = Text()
    head.append(f"FRED {series_id}", style=f"bold {WHITE}")
    head.append(f"   dernier {s.iloc[-1]:,.3f} au {s.index[-1]:%d/%m/%Y} · {len(s)} observations depuis {s.index[0]:%m/%Y}",
                style=AMBER)
    chart = braille_lines([(s.to_numpy(float), AMBER)], width, max(6, height - 3))
    return Group(head, Text(), chart)


def cb_view(d: dict[str, Any]) -> RenderableType:
    parts: list[RenderableType] = []

    def kv(pairs: list[tuple[str, str]]) -> Table:
        t = Table.grid(padding=(0, 1))
        for _ in range(3):
            t.add_column(width=24, no_wrap=True)
            t.add_column(width=18, no_wrap=True)
        cells: list[Text] = []
        for k, v in pairs:
            cells += [Text(k, style=AMBER_DIM), Text(v, style=BOLD)]
        while len(cells) % 6:
            cells.append(Text(""))
        for i in range(0, len(cells), 6):
            t.add_row(*cells[i:i + 6])
        return t

    def p100(v: Any, digits: int = 2) -> str:
        return f"{float(v) * 100:.{digits}f} %" if _ok(v) else "n/d"

    parts.append(section("RÉSERVE FÉDÉRALE"))
    pairs: list[tuple[str, str]] = []
    if "effr" in d and len(d["effr"]):
        e = d["effr"].iloc[-1]
        pairs += [("Fourchette cible", f"{p100(e.get('target_range_lower'))} – {p100(e.get('target_range_upper'))}"),
                  ("Fed funds effectif", p100(e.get("rate"))), ("au", f"{pd.to_datetime(d['effr'].index[-1]):%d/%m/%Y}")]
    if "sofr" in d and len(d["sofr"]):
        pairs.append(("SOFR", p100(d["sofr"].iloc[-1].get("rate"))))
    if "treasury" in d and len(d["treasury"]):
        tr = d["treasury"].iloc[-1]
        for col, label in (("month_3", "Treasury 3 mois"), ("year_2", "Treasury 2 ans"), ("year_5", "Treasury 5 ans"),
                           ("year_10", "Treasury 10 ans"), ("year_30", "Treasury 30 ans")):
            pairs.append((label, p100(tr.get(col))))
        if _ok(tr.get("year_10")) and _ok(tr.get("year_2")):
            pairs.append(("Pente 2-10 ans", f"{(tr['year_10'] - tr['year_2']) * 1e4:+.0f} pb"))
    parts += [kv(pairs), Text("Sources : Fed de New York, Board of Governors (H.15)\n", style=AMBER_DIM)]

    parts.append(section("BANQUE CENTRALE EUROPÉENNE"))
    pairs = []
    if "ecb_rates" in d and len(d["ecb_rates"]):
        r = d["ecb_rates"].iloc[-1]
        pairs += [("Facilité de dépôt", f"{r['deposit_facility']:.2f} %"),
                  ("Refinancement", f"{r['main_refinancing']:.2f} %"),
                  ("Prêt marginal", f"{r['marginal_lending']:.2f} %")]
    if "estr" in d and len(d["estr"]):
        pairs.append(("€STR", p100(d["estr"].iloc[-1].get("rate"), 3)))
    if "ecb_curve" in d:
        yc = d["ecb_curve"]
        for mat, label in (("year_2", "AAA zone euro 2 ans"), ("year_10", "AAA zone euro 10 ans"), ("year_30", "AAA zone euro 30 ans")):
            rate = yc.loc[yc["maturity"] == mat, "rate"]
            if len(rate):
                pairs.append((label, p100(rate.iloc[-1])))
    parts += [kv(pairs), Text("Source : BCE (Data Portal)\n", style=AMBER_DIM)]

    parts.append(section("FMI · INFLATION (IPC, GLISSEMENT ANNUEL)"))
    if "imf_cpi" in d and len(d["imf_cpi"]):
        cpi = d["imf_cpi"].reset_index()
        t = Table.grid(padding=(0, 1))
        t.add_column(width=30, no_wrap=True, overflow="ellipsis")
        for _ in range(3):
            t.add_column(width=14, justify="right", no_wrap=True)
        t.add_row(*[Text(h, style=AMBER_DIM) for h in ("PAYS", "DERNIER", "IL Y A 6 MOIS", "MOIS")])
        for country, g in cpi.groupby("country"):
            g = g.sort_values("date")
            last = g.iloc[-1]
            six = g.iloc[-7]["value"] if len(g) >= 7 else float("nan")
            t.add_row(Text(str(country), style=AMBER), Text(p100(last["value"]), style=BOLD),
                      Text(p100(six), style=AMBER_DIM), Text(f"{pd.to_datetime(last['date']):%m/%Y}", style=AMBER_DIM))
        parts.append(t)
    parts.append(Text("Source : FMI (API SDMX)", style=AMBER_DIM))
    for err in d.get("errors", []):
        parts.append(Text(f"! {err}", style=DOWN))
    return Group(*parts)


def filings_view(symbol: str, items: list[dict[str, Any]]) -> RenderableType:
    t = Table.grid(expand=True, padding=(0, 1))
    t.add_column(no_wrap=True)
    t.add_column(no_wrap=True)
    t.add_column(ratio=1, no_wrap=True, overflow="ellipsis")
    t.add_column(no_wrap=True)
    t.add_row(*[Text(h, style=AMBER_DIM) for h in ("DÉPÔT", "TYPE", "DOCUMENT (cliquable)", "PÉRIODE")])
    for it in items:
        url = it.get("report_url") or it.get("filing_detail_url") or ""
        desc = it.get("primary_doc_description") or it.get("primary_doc") or ""
        t.add_row(Text(str(it.get("filing_date", "")), style=AMBER), Text(str(it.get("report_type", "")), style=f"bold {WHITE}"),
                  Text(str(desc), style=f"{AMBER} link {url}" if url else AMBER),
                  Text(str(it.get("report_date") or ""), style=AMBER_DIM))
    return Group(section(f"SEC EDGAR · {symbol} · {len(items)} DERNIERS DÉPÔTS"), t,
                 Text("\nSource : SEC EDGAR via OpenBB", style=AMBER_DIM))


def help_view() -> RenderableType:
    t = Table.grid(padding=(0, 2))
    t.add_column(no_wrap=True)
    t.add_column()
    t.add_row(section("FONCTIONS PAR TITRE"), Text("<TICKER> <FONCTION> puis Entrée", style=AMBER_DIM))
    for f, desc in TICKER_FUNCS.items():
        t.add_row(Text(f"NVDA {f}", style=f"bold {WHITE}"), Text(desc, style=AMBER))
    t.add_row(Text("BTC/USDT GP", style=f"bold {WHITE}"), Text("crypto : paire Binance, via ccxt", style=AMBER))
    t.add_row(Text("^GSPC GP · EURUSD=X GP · ES=F GP", style=f"bold {WHITE}"),
              Text("indices, devises, contrats à terme : symboles Yahoo", style=AMBER))
    t.add_row(Text(""), Text(""))
    t.add_row(section("FONCTIONS GLOBALES"), Text(""))
    examples = {"BT": "BT NVDA SMA 50 200", "FRED": "FRED DGS10", "MAX": "MAX GRAPH"}
    for f, desc in GLOBAL_FUNCS.items():
        t.add_row(Text(examples.get(f, f), style=f"bold {WHITE}"), Text(desc, style=AMBER))
    t.add_row(Text(""), Text(""))
    t.add_row(section("CLAVIER"), Text(""))
    for k, desc in (("Entrée", "exécuter la commande"), ("↑ / ↓", "historique des commandes"),
                    ("Échap", "revenir à la ligne de commande, rétablir les panneaux"), ("Ctrl+Q", "quitter")):
        t.add_row(Text(k, style=f"bold {WHITE}"), Text(desc, style=AMBER))
    note = Text(
        "\nUne fonction seule (GP, DES, FA, CN, CF) s'applique au titre actif. "
        "« NVDA US Equity GP <GO> » est accepté.\n"
        "Backtests : frais 0,1 % + slippage 0,1 % par transaction, exécution à l'ouverture de la barre suivante, "
        "30 % des données les plus récentes réservées au test hors échantillon.\n"
        "Données : Yahoo Finance, SEC EDGAR, Fed, BCE, FMI, FRED via OpenBB · Binance via ccxt. "
        "Outil d'information, pas un conseil en investissement.", style=AMBER_DIM)
    return Group(t, note)


# --------------------------------------------------------------------------- BACKTEST

def _fit(width: int, *candidates: str) -> str:
    """Première variante (de la plus détaillée à la plus courte) qui tient dans ``width``."""
    for c in candidates:
        if len(c) <= width:
            return c
    return candidates[-1][:max(0, width)]


def backtest_text(r: BacktestResult, width: int, height: int) -> Text:
    out = Text(no_wrap=True, overflow="crop")
    title = f"{r.symbol} · {r.rule_label}"
    period = f"{r.start:%d/%m/%Y} → {r.end:%d/%m/%Y}"
    out.append(title, style=f"bold {WHITE}")
    out.append(_fit(width - len(title),
                    f" contre achat-conservation · {period} · {r.bars} séances",
                    f" contre achat-conservation · {period}",
                    f" contre B&H · {period}", f" · {period}") + "\n", style=AMBER)
    costs = f"frais {r.fees:.1%} + slippage {r.slippage:.1%} par transaction"
    out.append(_fit(width, f"{costs} · exécution à l'ouverture de la barre suivante",
                    f"{costs} · exécution barre suivante", costs) + "\n", style=AMBER_DIM)

    # Trois blocs si la largeur le permet (colonnes resserrées au besoin), sinon
    # on retire les 10 ans complets : le hors-échantillon reste toujours visible.
    segs = [("is", "IN-SAMPLE 70 %"), ("oos", "HORS-ÉCH. 30 %"), ("full", "10 ANS")]
    lab, col = 14, 9
    if width < lab + len(segs) * (col * 2 + 2):
        lab, col = 13, 8
    if width < lab + len(segs) * (col * 2 + 2):
        segs = segs[:2]
    out.append(" " * lab)
    for key, title in segs:
        out.append(f"{title:^{col * 2 + 1}}", style=f"bold #000000 on {AMBER if key == 'oos' else AMBER_DIM}")
        out.append(" ")
    out.append("\n" + " " * lab)
    for _ in segs:
        out.append(f"{'RÈGLE':>{col}}", style=AMBER)
        out.append(f"{'B&H':>{col}}  ", style=WHITE)
    out.append("\n")

    def line(label: str, attr: str, fmt: str, better_high: bool = True, colored: bool = True) -> None:
        out.append(f"{label:<{lab}}", style=AMBER_DIM)
        for key, _ in segs:
            a, b = getattr(r.stats[key]["rule"], attr), getattr(r.stats[key]["bh"], attr)
            wins = _ok(a) and _ok(b) and ((a > b) if better_high else (a < b))
            sa = format(a, fmt) if _ok(a) else "n/d"
            sb = format(b, fmt) if _ok(b) else "n/d"
            out.append(f"{sa:>{col}}", style=(f"bold {UP}" if wins else f"bold {AMBER}") if colored else BOLD)
            out.append(f"{sb:>{col}}  ", style=WHITE)
        out.append("\n")

    line("TCAC", "cagr", "+.1%")
    line("DRAWDOWN MAX", "max_drawdown", "+.1%")  # négatif : le moins profond est le plus élevé
    line("SHARPE", "sharpe", ".2f")
    line("PERF. TOTALE", "total_return", "+.0%")
    line("TRADES", "trades", "d", colored=False)

    oos_rule, oos_bh = r.stats["oos"]["rule"], r.stats["oos"]["bh"]
    beats_sharpe = _ok(oos_rule.sharpe) and _ok(oos_bh.sharpe) and oos_rule.sharpe > oos_bh.sharpe
    beats_cagr = _ok(oos_rule.cagr) and _ok(oos_bh.cagr) and oos_rule.cagr > oos_bh.cagr
    if oos_rule.trades == 0:
        verdicts, style = ("aucune transaction hors échantillon : pas de conclusion possible",
                           "aucune transaction : pas de conclusion"), AMBER
    elif beats_sharpe and beats_cagr:
        verdicts, style = ("la règle BAT l'achat-conservation (TCAC et Sharpe)", "la règle BAT le B&H"), f"bold {UP}"
    elif beats_sharpe:
        verdicts, style = ("meilleur Sharpe mais TCAC inférieur à l'achat-conservation",
                           "meilleur Sharpe, TCAC inférieur au B&H"), AMBER
    elif beats_cagr:
        verdicts, style = ("meilleur TCAC mais Sharpe inférieur à l'achat-conservation",
                           "meilleur TCAC, Sharpe inférieur au B&H"), AMBER
    else:
        verdicts, style = ("la règle NE BAT PAS l'achat-conservation", "la règle NE BAT PAS le B&H"), f"bold {DOWN}"
    out.append("HORS ÉCHANTILLON ", style=f"bold #000000 on {AMBER}")
    out.append(" " + _fit(width - 18, *verdicts) + "\n", style=style)

    used = 10
    chart_h = height - used - 1
    if chart_h >= 3:
        chart = braille_lines(
            [(r.equity_bh.to_numpy(float), WHITE), (r.equity_rule.to_numpy(float), AMBER)],
            width, chart_h, log=True, vline=r.split_fraction, fmt=lambda v: f"×{v:,.2f}",
        )
        out.append_text(chart)
        out.append("\n")
    out.append("━ règle", style=AMBER)
    out.append("  ━ achat-conservation", style=WHITE)
    out.append(_fit(width - 29, f"  ┊ hors échantillon dès le {r.split:%d/%m/%Y} · échelle log",
                    f"  ┊ hors éch. dès le {r.split:%d/%m/%Y} · log", f"  ┊ {r.split:%d/%m/%Y}"), style=AMBER_DIM)
    return out


def backtest_hint() -> Text:
    """Texte d'accueil du panneau BACKTEST (affiché avec retour à la ligne automatique)."""
    t = Text()
    t.append("Aucun backtest lancé.\n\n", style=AMBER_DIM)
    t.append("BT NVDA SMA 50 200", style=f"bold {WHITE}")
    t.append(" puis Entrée\n\n", style=AMBER)
    t.append("Règle de croisement de moyennes mobiles contre achat-conservation sur 10 ans. "
             "Frais 0,1 % + slippage 0,1 % par transaction, exécution sur la barre suivante, "
             "30 % des données les plus récentes réservées au test hors échantillon.", style=AMBER_DIM)
    return t


def chart_header(symbol: str, df: pd.DataFrame, ma: dict[str, pd.Series], width: int = 10_000) -> Text:
    """Bandeau du graphique. Si la place manque, on retire d'abord le volume,
    puis le détail O/H/B/C, puis la date : les moyennes mobiles restent visibles."""
    last, prev = df.iloc[-1], (df.iloc[-2] if len(df) > 1 else df.iloc[-1])
    chg = float(last["close"] - prev["close"])
    p = chg / float(prev["close"]) * 100 if prev["close"] else float("nan")
    quote = f" {fmt_price(float(last['close']))} "
    move = f"{chg:+,.2f} ({p:+.2f}%)"
    day = f"  {pd.to_datetime(df.index[-1]):%d/%m/%Y}"
    ohlc = (f"  O {fmt_price(float(last['open']))}  H {fmt_price(float(last['high']))}"
            f"  B {fmt_price(float(last['low']))}  C {fmt_price(float(last['close']))}")
    vol = ""
    if "volume" in df.columns and _ok(float(last["volume"])) and last["volume"] > 0:
        vol = f"  Vol {fmt_big(float(last['volume']))}"
    legends = []
    for (name, s), color in zip(ma.items(), (WHITE, BLUE)):
        v = s.iloc[-1]
        legends.append((f"   ━ {name} {fmt_price(float(v)) if pd.notna(v) else 'n/d'}", color))
    fixed = len(symbol) + 2 + len(quote) + len(move) + sum(len(text) for text, _ in legends)
    detail = _fit(max(0, width - fixed), day + ohlc + vol, day + ohlc, day, "")

    t = Text(no_wrap=True, overflow="ellipsis")
    t.append(f" {symbol} ", style=f"bold #000000 on {AMBER}")
    t.append(quote, style=f"bold {WHITE}")
    t.append(move, style=f"bold {tone(chg)}")
    t.append(detail, style=AMBER)
    for text, color in legends:
        t.append(text, style=color)
    return t
