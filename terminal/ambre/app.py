"""Application Textual : terminal de marchés à fond noir et texte ambre."""

from __future__ import annotations

import sys
import time
from datetime import datetime
from functools import partial
from typing import Any, Callable

import pandas as pd
from rich.console import RenderableType
from rich.text import Text
from textual import events, on
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.theme import Theme
from textual.widget import Widget
from textual.widgets import ContentSwitcher, Input, Label, Static
from textual.worker import get_current_worker

from . import data, views
from .backtest import BacktestResult, moving_average, run_backtest
from .charts import AMBER, AMBER_DIM, BLUE, DOWN, UP, WHITE, candlestick
from .commands import Command, CommandError, parse
from .market import NY, us_market_status

AMBRE_THEME = Theme(
    name="ambre",
    primary=AMBER,
    secondary=AMBER_DIM,
    accent=AMBER,
    foreground=AMBER,
    background="#000000",
    surface="#000000",
    panel="#000000",
    success=UP,
    warning=AMBER,
    error=DOWN,
    dark=True,
)


class Panel(Vertical):
    """Conteneur bordé, agrandissable avec la commande MAX."""

    ALLOW_MAXIMIZE = True


class CandleChart(Widget):
    """Chandeliers journaliers ; se redessine à la taille du panneau."""

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.df: pd.DataFrame | None = None
        self.overlays: list[tuple[str, pd.Series, str]] = []

    def set_data(self, df: pd.DataFrame, overlays: list[tuple[str, pd.Series, str]]) -> None:
        self.df, self.overlays = df, overlays
        self.refresh()

    def render(self) -> RenderableType:
        if self.df is None:
            return Text("")
        return candlestick(self.df, self.size.width, self.size.height, self.overlays)


class ChartHead(Widget):
    """Bandeau du graphique ; son contenu s'ajuste à la largeur disponible."""

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.args: tuple[str, pd.DataFrame, dict[str, pd.Series]] | None = None

    def set_data(self, sym: str, df: pd.DataFrame, ma: dict[str, pd.Series]) -> None:
        self.args = (sym, df, ma)
        self.refresh()

    def render(self) -> RenderableType:
        if self.args is None:
            return Text("")
        return views.chart_header(*self.args, width=self.size.width)


class BacktestView(Widget):
    """Statistiques et courbe de capital du dernier backtest."""

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.result: BacktestResult | None = None
        self.message: Text | None = None

    def show(self, result: BacktestResult | None = None, message: Text | None = None) -> None:
        self.result, self.message = result, message
        self._set_wrap()
        self.refresh(layout=True)

    def on_mount(self) -> None:
        self._set_wrap()

    def _set_wrap(self) -> None:
        # Le tableau et la courbe sont dessinés au caractère près (pas de retour
        # à la ligne) ; les messages et le texte d'accueil, eux, doivent se replier.
        self.styles.text_wrap = "nowrap" if self.result is not None and self.message is None else "wrap"

    def render(self) -> RenderableType:
        if self.message is not None:
            return self.message
        if self.result is None:
            return views.backtest_hint()
        return views.backtest_text(self.result, self.size.width, self.size.height)


class CommandInput(Input):
    """Ligne de commande avec historique (flèches haut / bas)."""

    BINDINGS = [Binding("up", "history(-1)", show=False), Binding("down", "history(1)", show=False)]

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.history: list[str] = []
        self.cursor_in_history = 0

    def remember(self, text: str) -> None:
        if text and (not self.history or self.history[-1] != text):
            self.history.append(text)
        self.cursor_in_history = len(self.history)

    def action_history(self, step: int) -> None:
        if not self.history:
            return
        self.cursor_in_history = min(len(self.history), max(0, self.cursor_in_history + step))
        self.value = self.history[self.cursor_in_history] if self.cursor_in_history < len(self.history) else ""
        self.cursor_position = len(self.value)


class AmbreTerminal(App[None]):
    """Terminal de marchés : MONDE, GRAPHIQUE, ACTUALITÉS, BACKTEST."""

    TITLE = "AMBRE · terminal de marchés"
    CSS_PATH = "terminal.tcss"
    ENABLE_COMMAND_PALETTE = False
    BINDINGS = [
        Binding("escape", "home", "Ligne de commande", show=False),
        Binding("ctrl+q", "quit", "Quitter", show=False, priority=True),
    ]

    def __init__(self, startup: str | None = None) -> None:
        super().__init__()
        self.startup = startup
        self.active: str | None = None
        self.main_cmd: Command | None = None  # dernière fonction affichée dans le panneau principal
        self.message = "Initialisation…"
        self.message_style = AMBER

    # ------------------------------------------------------------------ mise en page

    def compose(self) -> ComposeResult:
        with Horizontal(id="cmdbar"):
            yield Label("AMBRE ❯", id="prompt")
            yield CommandInput(placeholder="NVDA GP puis Entrée  ·  HELP pour la liste des commandes", id="cmd",
                               select_on_focus=False)
        with Horizontal(id="body"):
            with Panel(id="p-world", classes="panel"):
                with VerticalScroll():
                    yield Static(Text("Chargement des marchés…", style=AMBER_DIM), id="world")
            with Vertical(id="right"):
                with Panel(id="p-main", classes="panel"):
                    yield ChartHead(id="main-head")
                    with ContentSwitcher(initial="docwrap", id="switch"):
                        yield CandleChart(id="chart")
                        with VerticalScroll(id="docwrap"):
                            yield Static(views.help_view(), id="doc")
                with Horizontal(id="bottom"):
                    with Panel(id="p-news", classes="panel"):
                        with VerticalScroll():
                            yield Static(Text("Les derniers titres du ticker actif s'affichent ici.", style=AMBER_DIM), id="news")
                    with Panel(id="p-bt", classes="panel"):
                        yield BacktestView(id="bt")
        with Horizontal(id="status"):
            yield Static(id="st-market")
            yield Static(id="st-msg")
            yield Static(id="st-clock")

    def on_mount(self) -> None:
        self.register_theme(AMBRE_THEME)
        self.theme = "ambre"
        self.query_one("#p-world").border_title = "MONDE · WEI"
        self.query_one("#p-main").border_title = "GRAPHIQUE · GP · tapez NVDA GP"
        self.query_one("#p-news").border_title = "ACTUALITÉS · CN"
        self.query_one("#p-bt").border_title = "BACKTEST · BT"
        self.query_one("#main-head").display = False
        self.query_one("#cmd", CommandInput).focus()
        self._tick()
        self.set_interval(1, self._tick)
        self.set_interval(60, self._refresh_live)
        self.run_worker(self._warm_up, thread=True, group="world")

    # ------------------------------------------------------------------ barre d'état

    def _tick(self) -> None:
        is_open, label = us_market_status()
        market = Text(no_wrap=True, overflow="ellipsis")
        market.append(" ● ", style=UP if is_open else DOWN)
        market.append("MARCHÉ US ", style=f"bold {AMBER}")
        market.append(label, style=f"bold {UP}" if is_open else AMBER)
        self.query_one("#st-market", Static).update(market)

        msg = Text(self.message, style=self.message_style, no_wrap=True, overflow="ellipsis")
        self.query_one("#st-msg", Static).update(msg)

        now = datetime.now().astimezone()
        clock = Text(no_wrap=True)
        if self.active:
            clock.append(f"{self.active}  ", style=f"bold {WHITE}")
        clock.append(f"NY {now.astimezone(NY):%H:%M:%S}  ", style=AMBER)
        clock.append(f"{now:%H:%M:%S} {now:%Z}  {now:%d/%m/%Y} ", style=f"bold {AMBER}")
        self.query_one("#st-clock", Static).update(clock)

    def say(self, message: str, style: str = AMBER) -> None:
        self.message, self.message_style = message, style
        self._tick()

    # ------------------------------------------------------------------ commandes

    @on(Input.Submitted, "#cmd")
    def _submitted(self, event: Input.Submitted) -> None:
        text = event.value.strip()
        box = self.query_one("#cmd", CommandInput)
        box.remember(text)
        box.value = ""
        self.execute(text)

    def on_key(self, event: events.Key) -> None:
        """Comme sur un vrai terminal : toute frappe va à la ligne de commande,
        même après un clic dans un panneau."""
        box = self.query_one("#cmd", CommandInput)
        if self.focused is box:
            return
        if event.is_printable and event.character:
            box.focus()
            box.insert_text_at_cursor(event.character)
            event.stop()
        elif event.key == "enter":
            box.focus()
            event.stop()

    def action_home(self) -> None:
        self.screen.minimize()
        self.query_one("#cmd", CommandInput).focus()

    def execute(self, text: str) -> None:
        try:
            cmd = parse(text, self.active)
        except CommandError as exc:
            self.say(f"✗ {exc}", DOWN)
            return
        if cmd is None:
            return
        if cmd.func == "QUIT":
            self.exit()
        elif cmd.func == "HELP":
            self.main_cmd = cmd
            self.show_doc("AIDE", views.help_view(), "liste complète des commandes")
            self.say("Aide affichée")
        elif cmd.func == "MAX":
            self._maximize(cmd.args["panel"])
        elif cmd.func == "BT":
            self.say(f"Backtest {cmd.ticker} {cmd.args['kind']} {cmd.args['fast']}/{cmd.args['slow']} en cours…")
            self.query_one("#bt", BacktestView).show(
                message=Text("Calcul du backtest… (le premier lancement compile vectorbt)", style=AMBER_DIM))
            self.run_worker(partial(self._job_backtest, cmd), thread=True, group="bt", exclusive=True)
        elif cmd.func == "WEI":
            self.main_cmd = cmd
            self.say("Chargement des marchés mondiaux…")
            self.run_worker(partial(self._job_world, True), thread=True, group="world", exclusive=True)
        else:
            self.main_cmd = cmd
            label = f"{cmd.ticker} {cmd.func}" if cmd.ticker else cmd.func
            self.say(f"Chargement {label}…")
            if cmd.ticker:
                self._set_active(cmd.ticker, load_news=cmd.func != "CN")
            self.run_worker(partial(self._job_main, cmd), thread=True, group="main", exclusive=True)

    def _maximize(self, panel: str | None) -> None:
        self.screen.minimize()
        if panel:
            self.screen.maximize(self.query_one(f"#p-{panel}"))
            self.say("Panneau agrandi — Échap ou MAX pour revenir")
        self.query_one("#cmd", CommandInput).focus()

    def _set_active(self, ticker: str, load_news: bool = True) -> None:
        changed = ticker != self.active
        self.active = ticker
        self.query_one("#p-news").border_title = f"ACTUALITÉS · {ticker} CN"
        if changed and load_news:
            self.run_worker(partial(self._job_news, ticker, False), thread=True, group="news", exclusive=True)

    # ------------------------------------------------------------------ travaux en arrière-plan

    def _ui(self, fn: Callable[..., Any], *args: Any) -> None:
        """Planifie une mise à jour d'interface, sauf si le travail a été remplacé."""
        if not get_current_worker().is_cancelled:
            self.call_from_thread(fn, *args)

    def _warm_up(self) -> None:
        self._ui(self.say, "Chargement d'OpenBB…")
        started = time.time()
        try:
            data.obb()
        except Exception as exc:  # noqa: BLE001
            self._ui(self.say, f"✗ OpenBB : {exc}", DOWN)
            return
        self._ui(self.say, f"Prêt · OpenBB chargé en {time.time() - started:.0f} s · tapez NVDA GP")
        if self.startup:
            self._ui(self.execute, self.startup)
        self._job_world(False)

    def _job_world(self, to_main: bool) -> None:
        try:
            snapshot = data.world()
        except Exception as exc:  # noqa: BLE001
            self._ui(self.say, f"✗ MONDE : {exc}", DOWN)
            return
        self._ui(self._show_world, snapshot, to_main)

    def _job_news(self, ticker: str, to_main: bool) -> None:
        try:
            items = data.news(ticker)
        except data.DataError as exc:
            self._ui(self._show_news, ticker, [], to_main, str(exc))
            return
        self._ui(self._show_news, ticker, items, to_main, None)

    def _job_main(self, cmd: Command, quiet: bool = False) -> None:
        """Charge et affiche une fonction ; ``quiet`` (actualisation automatique)
        laisse intact le message de la barre d'état."""
        sym = cmd.ticker or ""
        try:
            if cmd.func == "GP":
                df = data.history(sym)
                ma = {"MM50": moving_average_safe(df, 50), "MM200": moving_average_safe(df, 200)}
                self._ui(self._show_chart, sym, df, ma)
            elif cmd.func == "DES":
                self._ui(self.show_doc, f"{sym} DES", views.des_view(sym, data.profile(sym), data.metrics(sym)),
                         "description de l'entreprise")
            elif cmd.func == "FA":
                self._ui(self.show_doc, f"{sym} FA", views.fa_view(sym, data.financials(sym), data.metrics(sym)),
                         "données financières")
            elif cmd.func == "CN":
                self._job_news(sym, True)
                return
            elif cmd.func == "CF":
                self._ui(self.show_doc, f"{sym} CF", views.filings_view(sym, data.filings(sym)), "dépôts SEC EDGAR")
            elif cmd.func == "ECO":
                events = data.economic_calendar()
                fred = data.fred_dashboard() if data.fred_key() else None
                self._ui(self.show_doc, "ECO", views.eco_view(events, fred, cmd.args.get("country")),
                         "calendrier économique")
            elif cmd.func == "CB":
                self._ui(self.show_doc, "CB", views.cb_view(data.central_banks()), "banques centrales")
            elif cmd.func == "FRED":
                series = data.fred_series(cmd.args["series"])
                size = self.query_one("#switch").size
                self._ui(self.show_doc, f"FRED {cmd.args['series']}",
                         views.fred_view(cmd.args["series"], series, size.width - 2, size.height - 1), "série macro")
        except data.DataError as exc:
            self._ui(self.say, f"✗ {cmd.ticker or cmd.func} : {exc}", DOWN)
            return
        except Exception as exc:  # noqa: BLE001 - on n'abat jamais l'interface pour une erreur de données
            self._ui(self.say, f"✗ {cmd.ticker or cmd.func} : {type(exc).__name__} {exc}"[:200], DOWN)
            return
        if not quiet:
            self._ui(self.say, f"{cmd.ticker + ' ' if cmd.ticker else ''}{cmd.func} · {datetime.now():%H:%M:%S}")

    def _job_backtest(self, cmd: Command) -> None:
        sym = cmd.ticker or ""
        try:
            df = data.history(sym, years=12)
            result = run_backtest(df, sym, cmd.args["kind"], cmd.args["fast"], cmd.args["slow"],
                                  year_days=365 if data.is_crypto(sym) else 252)
        except (data.DataError, ValueError) as exc:
            self._ui(self._show_backtest, None, f"✗ BT {sym} : {exc}")
            return
        except Exception as exc:  # noqa: BLE001
            self._ui(self._show_backtest, None, f"✗ BT {sym} : {type(exc).__name__} {exc}"[:200])
            return
        self._ui(self._show_backtest, result, None)

    def _refresh_live(self) -> None:
        """Toutes les 60 s : panneau MONDE, et graphique si c'est lui qui est affiché."""
        self.run_worker(partial(self._job_world, self.main_cmd is not None and self.main_cmd.func == "WEI"),
                        thread=True, group="world", exclusive=True)
        if self.main_cmd is not None and self.main_cmd.func == "GP":
            self.run_worker(partial(self._job_main, self.main_cmd, True), thread=True, group="main", exclusive=True)

    # ------------------------------------------------------------------ affichage

    def show_doc(self, title: str, body: RenderableType, subtitle: str = "") -> None:
        self.query_one("#p-main").border_title = f"{title} · {subtitle}" if subtitle else title
        self.query_one("#main-head").display = False
        self.query_one("#doc", Static).update(body)
        self.query_one("#switch", ContentSwitcher).current = "docwrap"
        self.query_one("#docwrap", VerticalScroll).scroll_home(animate=False)

    def _show_chart(self, sym: str, df: pd.DataFrame, ma: dict[str, pd.Series]) -> None:
        self.query_one("#p-main").border_title = f"GRAPHIQUE · {sym} GP · journalier"
        head = self.query_one("#main-head", ChartHead)
        head.display = True
        head.set_data(sym, df, ma)
        overlays = [(name, s, color) for (name, s), color in zip(ma.items(), (WHITE, BLUE))]
        self.query_one("#chart", CandleChart).set_data(df, overlays)
        self.query_one("#switch", ContentSwitcher).current = "chart"

    def _show_world(self, snapshot: dict[str, Any], to_main: bool) -> None:
        self.query_one("#world", Static).update(views.world_view(snapshot))
        self.query_one("#p-world").border_subtitle = f"màj {snapshot['asof']:%H:%M:%S} · toutes les 60 s"
        if to_main and self.main_cmd is not None and self.main_cmd.func == "WEI":
            self.show_doc("WEI", views.world_view(snapshot, wide=True), "indices boursiers mondiaux")
            self.say(f"WEI · {datetime.now():%H:%M:%S}")

    def _show_news(self, ticker: str, items: list[dict[str, Any]], to_main: bool, error: str | None) -> None:
        if error:
            body: RenderableType = Text(f"✗ {error}", style=DOWN)
        else:
            body = views.news_view(items[:25])
        if ticker == self.active:
            self.query_one("#news", Static).update(body)
        if to_main:
            self.show_doc(f"{ticker} CN", views.news_view(items, full=True) if not error else body,
                          "actualités de l'entreprise")
            self.say(f"✗ {ticker} CN : {error}" if error else f"{ticker} CN · {len(items)} titres", DOWN if error else AMBER)

    def _show_backtest(self, result: BacktestResult | None, error: str | None) -> None:
        view = self.query_one("#bt", BacktestView)
        if error or result is None:
            view.show(message=Text(error or "erreur", style=DOWN))
            self.say(error or "erreur", DOWN)
            return
        self.query_one("#p-bt").border_title = f"BACKTEST · {result.symbol} {result.rule_label}"
        view.show(result=result)
        oos = result.stats["oos"]
        self.say(f"BT {result.symbol} {result.rule_label} · hors échantillon : TCAC {oos['rule'].cagr:+.1%} "
                 f"contre {oos['bh'].cagr:+.1%} en achat-conservation")


def moving_average_safe(df: pd.DataFrame, window: int) -> pd.Series:
    """Moyenne mobile simple pour le graphique (pandas : évite de charger vectorbt)."""
    return df["close"].rolling(window).mean()


def main() -> None:
    startup = " ".join(sys.argv[1:]).strip() or None
    AmbreTerminal(startup=startup).run()


if __name__ == "__main__":
    main()
