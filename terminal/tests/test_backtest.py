"""Vérifie les trois règles du backtest sur des données synthétiques (sans réseau)."""

import numpy as np
import pandas as pd
import pytest

from ambre.backtest import FEES, OOS_FRACTION, SLIPPAGE, run_backtest


def make_prices(closes, opens=None):
    idx = pd.bdate_range("2015-01-01", periods=len(closes))
    closes = np.asarray(closes, dtype=float)
    opens = closes if opens is None else np.asarray(opens, dtype=float)
    return pd.DataFrame({"open": opens, "close": closes}, index=idx)


def reference_equity(df, fast, slow, start):
    """Réimplémentation indépendante, en boucle pure, de la règle et de ses coûts."""
    close, open_ = df["close"], df["open"]
    state = (close.rolling(fast).mean() > close.rolling(slow).mean()).shift(1, fill_value=False)
    win = df.index[df.index >= start]
    cash, shares, out = 1.0, 0.0, []
    for day in win:
        want = bool(state.loc[day])
        if want and shares == 0.0:
            price = open_.loc[day] * (1 + SLIPPAGE)
            shares = cash / (price * (1 + FEES))
            cash = 0.0
        elif not want and shares > 0.0:
            price = open_.loc[day] * (1 - SLIPPAGE)
            cash = shares * price * (1 - FEES)
            shares = 0.0
        out.append(cash + shares * close.loc[day])
    return pd.Series(out, index=win)


@pytest.fixture(scope="module")
def random_walk():
    rng = np.random.default_rng(7)
    n = 252 * 12
    closes = 100 * np.exp(np.cumsum(rng.normal(0.0004, 0.015, n)))
    opens = np.r_[closes[0], closes[:-1]] * np.exp(rng.normal(0, 0.004, n))
    return make_prices(closes, opens)


def test_matches_independent_implementation(random_walk):
    res = run_backtest(random_walk, "TEST", "SMA", 20, 60)
    ref = reference_equity(random_walk, 20, 60, res.start)
    assert res.stats["full"]["rule"].trades > 5
    np.testing.assert_allclose(res.equity_rule.to_numpy(), ref.to_numpy(), rtol=1e-9)


def test_execution_is_on_next_bar_open():
    # Plat à 100, puis saut à 200 dès la clôture du jour J : le croisement est connu
    # à la clôture de J, l'achat doit donc se faire à l'ouverture de J+1 (200), pas à 100.
    n, jump = 600, 400
    closes = np.r_[np.full(jump, 100.0), np.full(n - jump, 200.0)]
    opens = np.r_[np.full(jump + 1, 100.0), np.full(n - jump - 1, 200.0)]
    df = make_prices(closes, opens)
    res = run_backtest(df, "TEST", "SMA", 2, 10, years=1)
    # Achat à 200 (un achat à 100, avec anticipation, doublerait le capital), revente à 200
    # quand la moyenne lente rattrape la rapide : il ne reste que les coûts d'un aller-retour.
    expected = (1 - SLIPPAGE) * (1 - FEES) / ((1 + SLIPPAGE) * (1 + FEES))
    assert res.stats["full"]["rule"].trades == 1
    assert res.equity_rule.max() <= 1.0
    assert res.equity_rule.iloc[-1] == pytest.approx(expected, rel=1e-9)


def test_costs_are_charged_on_buy_and_hold_too():
    df = make_prices(np.full(800, 50.0))
    res = run_backtest(df, "TEST", "SMA", 5, 20, years=2)
    assert res.equity_bh.iloc[-1] == pytest.approx(1 / ((1 + SLIPPAGE) * (1 + FEES)), rel=1e-9)
    assert FEES == 0.001 and SLIPPAGE == 0.001


def test_out_of_sample_is_the_most_recent_30_percent(random_walk):
    res = run_backtest(random_walk, "TEST", "SMA", 20, 60)
    window = random_walk[random_walk.index >= res.start]
    cut = int(len(window) * (1 - OOS_FRACTION))
    assert res.split == window.index[cut]
    assert res.split_fraction == pytest.approx(0.70, abs=0.001)
    # Les statistiques hors échantillon ne dépendent que des séances postérieures à la coupure.
    oos_only = reference_equity(random_walk, 20, 60, res.split)
    assert res.stats["oos"]["rule"].total_return == pytest.approx(oos_only.iloc[-1] - 1, rel=1e-9)


def test_rejects_bad_parameters(random_walk):
    with pytest.raises(ValueError):
        run_backtest(random_walk, "TEST", "SMA", 200, 50)
    with pytest.raises(ValueError):
        run_backtest(random_walk.iloc[:100], "TEST", "SMA", 50, 200)
