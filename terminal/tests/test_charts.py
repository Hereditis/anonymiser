import threading

import numpy as np
import pandas as pd
import pytest

from ambre import data
from ambre.charts import candlestick, change_bar


def _bars(n: int = 300) -> pd.DataFrame:
    rng = np.random.default_rng(7)
    close = 100 * np.exp(np.cumsum(rng.normal(0, 0.02, n)))
    open_ = np.r_[close[0], close[:-1]]
    return pd.DataFrame(
        {"open": open_, "high": np.maximum(open_, close) * 1.01, "low": np.minimum(open_, close) * 0.99,
         "close": close, "volume": rng.integers(1_000, 9_000, n).astype(float)},
        index=pd.bdate_range("2025-01-01", periods=n),
    )


@pytest.mark.parametrize("width,pitch", [(120, 1), (240, 2)])
def test_candlestick_fills_the_requested_grid(width, pitch):
    df = _bars()
    ma = df["close"].rolling(50).mean()
    text = candlestick(df, width, 30, [("MM50", ma, "#F2F2F2")])
    lines = text.plain.split("\n")
    assert len(lines) == 30
    assert all(len(line) == width for line in lines)
    body = "█" if pitch == 2 else "┃"
    assert body in text.plain  # bougies pleines en large, fines sinon
    assert "─" in text.plain  # moyenne mobile en trait continu
    assert "◄" in text.plain  # étiquette du dernier cours
    if pitch == 2:  # une colonne vide sépare deux bougies
        plot = [line[: width - 10] for line in lines[:25]]  # hors axe, volume et dates
        cols = [x for line in plot for x, ch in enumerate(line) if ch in "█▀▄"]
        assert cols and all(x % 2 == 0 for x in cols)


def test_change_bar_grows_away_from_the_axis():
    assert change_bar(0.0) == ("    ", "    ")
    assert change_bar(float("nan")) == ("    ", "    ")
    assert change_bar(0.5) == ("    ", "━━  ")
    assert change_bar(-0.5) == ("  ━━", "    ")
    assert change_bar(0.01) == ("    ", "╸   ")  # toute variation non nulle reste visible
    assert change_bar(9.0) == ("    ", "━━━━")  # plafonnée
    assert change_bar(-25.0, full_scale=10.0) == ("━━━━", "    ")


def test_openbb_import_tolerates_signal_setup_in_worker_thread(monkeypatch):
    """OpenBB pose un gestionnaire SIGTERM quand il se reconstruit au premier
    import ; hors du fil principal, Python le refuse. L'import ne doit pas échouer."""
    import signal
    import sys
    import types

    fake = types.ModuleType("openbb")

    def fake_getattr(name):
        if name == "obb":
            signal.signal(signal.SIGTERM, signal.getsignal(signal.SIGTERM))  # lève ValueError hors fil principal
            return "obb-ok"
        raise AttributeError(name)

    fake.__getattr__ = fake_getattr  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "openbb", fake)
    original = signal.signal
    result: dict[str, object] = {}

    def worker():
        try:
            result["value"] = data._import_openbb()
        except Exception as exc:  # noqa: BLE001
            result["error"] = exc

    t = threading.Thread(target=worker)
    t.start()
    t.join()
    assert result == {"value": "obb-ok"}
    assert signal.signal is original  # la fonction d'origine est rétablie
