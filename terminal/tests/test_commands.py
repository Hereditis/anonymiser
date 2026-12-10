from datetime import datetime

import pytest

from ambre.commands import CommandError, parse
from ambre.market import NY, is_trading_day, us_market_status


def test_ticker_functions():
    assert (parse("NVDA GP").ticker, parse("NVDA GP").func) == ("NVDA", "GP")
    assert parse("nvda des").func == "DES"
    assert parse("NVDA US Equity GP <GO>").func == "GP"
    assert parse("NVDA").func == "GP"
    assert parse("BTC/USDT GP").ticker == "BTC/USDT"
    assert parse("FA", active="AAPL").ticker == "AAPL"


def test_global_functions():
    assert parse("WEI").func == "WEI"
    assert parse("ECO US").args == {"country": "US"}
    assert parse("") is None


def test_backtest_command():
    cmd = parse("BT NVDA SMA 50 200")
    assert (cmd.func, cmd.ticker, cmd.args) == ("BT", "NVDA", {"kind": "SMA", "fast": 50, "slow": 200})
    assert parse("BT NVDA").args == {"kind": "SMA", "fast": 50, "slow": 200}
    assert parse("BT EMA 20 100", active="MSFT").ticker == "MSFT"


@pytest.mark.parametrize("text", ["NVDA XX", "BT", "BT NVDA SMA 200 50", "GP", "FRED"])
def test_invalid_commands(text):
    with pytest.raises(CommandError):
        parse(text)


def test_market_hours():
    assert us_market_status(datetime(2026, 12, 10, 10, 0, tzinfo=NY))[0] is True   # jeudi, en séance
    assert us_market_status(datetime(2026, 12, 10, 8, 0, tzinfo=NY))[0] is False   # avant l'ouverture
    assert us_market_status(datetime(2026, 12, 12, 11, 0, tzinfo=NY))[0] is False  # samedi
    assert us_market_status(datetime(2026, 12, 25, 11, 0, tzinfo=NY))[0] is False  # Noël
    assert not is_trading_day(datetime(2026, 4, 3).date())    # Vendredi saint
    assert not is_trading_day(datetime(2026, 7, 3).date())    # 4 juillet un samedi : observé le vendredi
    assert not is_trading_day(datetime(2026, 11, 26).date())  # Thanksgiving
