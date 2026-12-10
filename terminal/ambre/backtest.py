"""Backtest d'une règle de croisement de moyennes mobiles contre l'achat-conservation.

Règles appliquées, sans exception :

* **Exécution sur la barre suivante** : le signal est calculé sur la clôture
  de la séance *t* et l'ordre est exécuté à l'ouverture de la séance *t+1*.
* **Coûts** : frais de 0,1 % **et** slippage de 0,1 % sur chaque transaction
  (achat comme vente), pour la règle comme pour l'achat-conservation.
* **Hors échantillon** : les 30 % de données les plus récentes sont mis de
  côté. Les statistiques sont publiées séparément pour l'in-sample (70 %) et
  le hors-échantillon (30 %) ; chaque segment repart d'un capital neuf.

Les moyennes mobiles sont causales (elles n'utilisent que le passé) : les
calculer sur tout l'historique n'introduit aucun biais d'anticipation.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

FEES = 0.001
SLIPPAGE = 0.001
OOS_FRACTION = 0.30
YEARS = 10
INIT_CASH = 10_000.0


@dataclass
class Stats:
    total_return: float
    cagr: float
    max_drawdown: float
    sharpe: float
    trades: int


@dataclass
class BacktestResult:
    symbol: str
    kind: str
    fast: int
    slow: int
    start: pd.Timestamp
    end: pd.Timestamp
    split: pd.Timestamp  # première séance du hors-échantillon
    bars: int
    fees: float
    slippage: float
    year_days: int
    equity_rule: pd.Series  # capital normalisé à 1.0, sur toute la fenêtre
    equity_bh: pd.Series
    # stats[segment][série] avec segment ∈ {is, oos, full}, série ∈ {rule, bh}
    stats: dict[str, dict[str, Stats]] = field(default_factory=dict)

    @property
    def split_fraction(self) -> float:
        return float((self.equity_rule.index < self.split).mean())

    @property
    def rule_label(self) -> str:
        return f"{self.kind} {self.fast}/{self.slow}"


def moving_average(close: pd.Series, window: int, kind: str = "SMA") -> pd.Series:
    """Moyenne mobile simple ou exponentielle (via vectorbt)."""
    import vectorbt as vbt

    return vbt.MA.run(close, window, ewm=(kind.upper() == "EMA")).ma


def _portfolio(seg: pd.DataFrame, entries: pd.Series, exits: pd.Series, year_days: int):
    import vectorbt as vbt

    vbt.settings.returns["year_freq"] = f"{year_days} days"
    return vbt.Portfolio.from_signals(
        close=seg["close"],
        entries=entries,
        exits=exits,
        price=seg["open"],  # exécution à l'ouverture de la barre courante…
        fees=FEES,
        slippage=SLIPPAGE,
        init_cash=INIT_CASH,
        freq="1D",
    )


def _stats(pf) -> Stats:
    def num(x) -> float:
        x = float(x)
        return x if np.isfinite(x) else float("nan")

    return Stats(
        total_return=num(pf.total_return()),
        cagr=num(pf.annualized_return()),
        max_drawdown=num(pf.max_drawdown()),
        sharpe=num(pf.sharpe_ratio()),
        trades=int(pf.trades.count()),
    )


def run_backtest(
    df: pd.DataFrame,
    symbol: str,
    kind: str = "SMA",
    fast: int = 50,
    slow: int = 200,
    years: int = YEARS,
    year_days: int = 252,
) -> BacktestResult:
    """Lance le backtest sur les ``years`` dernières années de ``df``.

    ``df`` doit contenir open/close avec un ``DatetimeIndex`` croissant, et
    idéalement plus de ``years`` années pour amorcer la moyenne lente.
    """
    if fast >= slow:
        raise ValueError("la moyenne rapide doit être plus courte que la lente")
    df = df[["open", "close"]].dropna().sort_index()
    if len(df) < slow + 30:
        raise ValueError(f"historique insuffisant ({len(df)} séances) pour une moyenne à {slow} jours")

    fast_ma = moving_average(df["close"], fast, kind)
    slow_ma = moving_average(df["close"], slow, kind)
    # État souhaité à la clôture de t : investi si rapide > lente.
    state = (fast_ma > slow_ma) & fast_ma.notna() & slow_ma.notna()
    # … décalé d'une barre : la décision prise à la clôture de t est exécutée en t+1.
    entries_all = state.shift(1, fill_value=False).astype(bool)
    exits_all = (~state).shift(1, fill_value=False).astype(bool)

    start = df.index[-1] - pd.DateOffset(years=years)
    win = df[df.index >= start]
    if len(win) < 60:
        raise ValueError("fenêtre de backtest trop courte")
    cut = int(len(win) * (1 - OOS_FRACTION))
    segments = {"is": win.iloc[:cut], "oos": win.iloc[cut:], "full": win}

    result = BacktestResult(
        symbol=symbol, kind=kind.upper(), fast=fast, slow=slow,
        start=win.index[0], end=win.index[-1], split=win.index[cut],
        bars=len(win), fees=FEES, slippage=SLIPPAGE, year_days=year_days,
        equity_rule=pd.Series(dtype=float), equity_bh=pd.Series(dtype=float),
    )
    for name, seg in segments.items():
        rule = _portfolio(seg, entries_all.reindex(seg.index), exits_all.reindex(seg.index), year_days)
        hold_entries = pd.Series(False, index=seg.index)
        hold_entries.iloc[0] = True
        hold = _portfolio(seg, hold_entries, pd.Series(False, index=seg.index), year_days)
        result.stats[name] = {"rule": _stats(rule), "bh": _stats(hold)}
        if name == "full":
            result.equity_rule = rule.value() / INIT_CASH
            result.equity_bh = hold.value() / INIT_CASH
    return result
