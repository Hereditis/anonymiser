"""Analyse de la ligne de commande, à la manière d'un terminal Bloomberg.

``<TICKER> <FONCTION>`` pour les fonctions liées à un titre (``NVDA GP``),
ou une fonction globale seule (``WEI``, ``ECO``…).
"""

from __future__ import annotations

from dataclasses import dataclass, field

TICKER_FUNCS = {
    "GP": "graphique de prix : chandeliers journaliers, MM50 et MM200",
    "DES": "description de l'entreprise",
    "FA": "données financières (résultat, bilan, flux, ratios)",
    "CN": "actualités de l'entreprise",
    "CF": "documents déposés à la SEC (EDGAR)",
}
GLOBAL_FUNCS = {
    "WEI": "indices boursiers mondiaux",
    "ECO": "calendrier économique (+ macro FRED si clé) — ECO US pour filtrer un pays",
    "CB": "banques centrales : Fed, BCE, FMI",
    "BT": "backtest — BT NVDA SMA 50 200 (ou EMA), 10 ans, contre achat-conservation",
    "FRED": "série macro FRED — FRED DGS10 (clé gratuite requise)",
    "MAX": "agrandir un panneau — MAX MONDE | GRAPH | NEWS | BT   (Échap pour revenir)",
    "HELP": "cette aide",
    "QUIT": "quitter",
}
ALIASES = {"?": "HELP", "AIDE": "HELP", "H": "HELP", "EXIT": "QUIT", "Q": "QUIT",
           "N": "CN", "NEWS": "CN", "G": "GP", "CHART": "GP", "EDGAR": "CF", "MIN": "MAX"}
# Suffixes de « clé jaune » Bloomberg tolérés et ignorés : NVDA US EQUITY GP <GO>
_NOISE = {"US", "EQUITY", "INDEX", "CURNCY", "COMDTY", "<GO>", "GO"}
PANELS = {"MONDE": "world", "WEI": "world", "GRAPH": "main", "GRAPHIQUE": "main", "GP": "main",
          "NEWS": "news", "ACTU": "news", "ACTUALITES": "news", "ACTUALITÉS": "news", "CN": "news",
          "BT": "bt", "BACKTEST": "bt"}


class CommandError(ValueError):
    pass


@dataclass
class Command:
    func: str
    ticker: str | None = None
    args: dict = field(default_factory=dict)


def parse(text: str, active: str | None = None) -> Command | None:
    """Transforme une ligne saisie en ``Command``. Lève ``CommandError`` si invalide."""
    tokens = text.upper().split()
    if not tokens:
        return None
    head = ALIASES.get(tokens[0], tokens[0])

    if head == "BT":
        return _parse_bt(tokens[1:], active)
    if head == "FRED":
        if len(tokens) < 2:
            raise CommandError("usage : FRED <SÉRIE>, par exemple FRED DGS10")
        return Command("FRED", args={"series": tokens[1]})
    if head == "MAX":
        if len(tokens) < 2 or tokens[0] == "MIN":
            return Command("MAX", args={"panel": None})
        if tokens[1] not in PANELS:
            raise CommandError("usage : MAX MONDE | GRAPH | NEWS | BT")
        return Command("MAX", args={"panel": PANELS[tokens[1]]})
    if head == "ECO":
        return Command("ECO", args={"country": " ".join(tokens[1:]) or None})
    if head in GLOBAL_FUNCS:
        return Command(head)
    if head in TICKER_FUNCS:  # fonction seule : s'applique au titre actif
        if not active:
            raise CommandError(f"aucun titre actif — tapez par exemple NVDA {head}")
        return Command(head, ticker=active)

    tokens = [tokens[0]] + [t for t in tokens[1:] if t not in _NOISE]
    ticker = tokens[0]
    func = ALIASES.get(tokens[1], tokens[1]) if len(tokens) > 1 else "GP"
    if func not in TICKER_FUNCS:
        raise CommandError(f"fonction inconnue : {func} — tapez HELP")
    return Command(func, ticker=ticker)


def _parse_bt(rest: list[str], active: str | None) -> Command:
    usage = "usage : BT <TICKER> SMA <rapide> <lente>, par exemple BT NVDA SMA 50 200"
    ticker = active
    if rest and rest[0] not in ("SMA", "EMA") and not rest[0].isdigit():
        ticker, rest = rest[0], rest[1:]
    if not ticker:
        raise CommandError(usage)
    kind = "SMA"
    if rest and rest[0] in ("SMA", "EMA"):
        kind, rest = rest[0], rest[1:]
    try:
        fast = int(rest[0]) if rest else 50
        slow = int(rest[1]) if len(rest) > 1 else 200
    except ValueError:
        raise CommandError(usage) from None
    if not 1 <= fast < slow <= 400:
        raise CommandError("il faut 1 ≤ rapide < lente ≤ 400")
    return Command("BT", ticker=ticker, args={"kind": kind, "fast": fast, "slow": slow})
