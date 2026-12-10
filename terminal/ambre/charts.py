"""Rendu en mode texte : chandeliers japonais et courbes en braille.

Tout est dessiné avec des caractères Unicode et renvoyé sous forme de
``rich.text.Text`` ; aucun backend graphique n'est nécessaire, ce qui permet au
même rendu de fonctionner dans un terminal et dans le navigateur
(``textual serve``).
"""

from __future__ import annotations

import math
from typing import Callable, Sequence

import numpy as np
import pandas as pd
from rich.text import Text

AMBER = "#FFB000"
AMBER_DIM = "#8A6000"
GRID = "#3D2A00"
UP = "#00C46A"
DOWN = "#FF453A"
UP_DIM = "#0A6B3E"
DOWN_DIM = "#8A2A24"
WHITE = "#F2F2F2"
BLUE = "#4DA3FF"

MOIS = ["janv", "févr", "mars", "avr", "mai", "juin",
        "juil", "août", "sept", "oct", "nov", "déc"]

_EIGHTHS = " ▁▂▃▄▅▆▇█"
# (dx, dy) -> bit du point braille
_BRAILLE_BITS = {
    (0, 0): 0x01, (0, 1): 0x02, (0, 2): 0x04, (0, 3): 0x40,
    (1, 0): 0x08, (1, 1): 0x10, (1, 2): 0x20, (1, 3): 0x80,
}


def fmt_price(p: float) -> str:
    """Format compact d'un prix, adapté à son ordre de grandeur."""
    if p is None or not math.isfinite(p):
        return "n/d"
    a = abs(p)
    if a >= 10000:
        return f"{p:,.0f}"
    if a >= 1:
        return f"{p:,.2f}"
    return f"{p:.4f}"


def fmt_big(v: float, digits: int = 2) -> str:
    """Grand nombre abrégé : 1.23T, 456.7B, 12.3M."""
    if v is None or not math.isfinite(v):
        return "n/d"
    a = abs(v)
    for limit, suffix in ((1e12, "T"), (1e9, "B"), (1e6, "M"), (1e3, "K")):
        if a >= limit:
            return f"{v / limit:,.{digits}f}{suffix}"
    return f"{v:,.0f}"


def _emit(chars: list[list[str]], styles: list[list[str | None]]) -> Text:
    """Assemble une grille (caractères + styles) en ``Text`` en fusionnant les runs."""
    out = Text(no_wrap=True, overflow="crop")
    for r, (row_c, row_s) in enumerate(zip(chars, styles)):
        if r:
            out.append("\n")
        run, run_style = [], row_s[0] if row_s else None
        for ch, st in zip(row_c, row_s):
            if st != run_style:
                out.append("".join(run), style=run_style)
                run, run_style = [], st
            run.append(ch)
        out.append("".join(run), style=run_style)
    return out


# Demi-cellules d'une bougie : (haut, bas) avec N = vide, W = mèche, B = corps.
_CANDLE_BLOCK = {("B", "B"): "█", ("B", "W"): "▀", ("B", "N"): "▀", ("W", "B"): "▄", ("N", "B"): "▄",
                 ("W", "W"): "│", ("W", "N"): "╵", ("N", "W"): "╷"}
_CANDLE_THIN = {("B", "B"): "┃", ("B", "W"): "╿", ("B", "N"): "╹", ("W", "B"): "╽", ("N", "B"): "╻",
                ("W", "W"): "│", ("W", "N"): "╵", ("N", "W"): "╷"}


def change_bar(value: float, full_scale: float = 1.0, half: int = 4) -> tuple[str, str]:
    """Barre de variation centrée : (partie baisse, partie hausse), ``half`` cellules chacune.

    Trait épais horizontal dont la longueur est proportionnelle à ``value``
    (``full_scale`` remplit un côté), au demi-caractère près.
    """
    if value is None or not math.isfinite(value) or value == 0:
        return " " * half, " " * half
    steps = min(half * 2, max(1, round(abs(value) / full_scale * half * 2)))  # en demi-cellules
    full, odd = divmod(steps, 2)
    if value > 0:
        return " " * half, ("━" * full + ("╸" if odd else "")).ljust(half)
    return (("╺" if odd else "") + "━" * full).rjust(half), " " * half


def _line_path(put: Callable[[int, int, str, str | None], None], rows: Sequence[int | None], color: str) -> None:
    """Trace une ligne continue (─ ╭ ╮ ╰ ╯ │) passant par une rangée par colonne."""
    prev: int | None = None
    for x, r in enumerate(rows):
        if r is None:
            prev = None
            continue
        if prev is None or prev == r:
            put(r, x, "─", color)
        elif r < prev:  # la courbe monte
            put(prev, x, "╯", color)
            put(r, x, "╭", color)
            for y in range(r + 1, prev):
                put(y, x, "│", color)
        else:  # la courbe descend
            put(prev, x, "╮", color)
            put(r, x, "╰", color)
            for y in range(prev + 1, r):
                put(y, x, "│", color)
        prev = r


def candlestick(
    df: pd.DataFrame,
    width: int,
    height: int,
    overlays: Sequence[tuple[str, pd.Series, str]] = (),
    pitch: int | None = None,
) -> Text:
    """Chandeliers journaliers avec moyennes mobiles et volume.

    ``df`` : colonnes open/high/low/close(/volume), index chronologique.
    ``overlays`` : (nom, série alignée sur l'index de ``df``, couleur).
    ``pitch`` : colonnes par séance. À 2 (panneau large), chaque bougie est un
    bloc plein suivi d'un espace ; à 1, les bougies sont fines (┃ pour le
    corps, │ pour les mèches) afin de rester distinctes côte à côte. Par
    défaut : 2 dès qu'au moins 90 séances tiennent dans la largeur.
    """
    axis_w = 10
    plot_w = max(8, width - axis_w)
    if pitch is None:
        pitch = 2 if plot_w // 2 >= 90 else 1
    glyphs = _CANDLE_BLOCK if pitch > 1 else _CANDLE_THIN
    has_vol = "volume" in df.columns and float(np.nan_to_num(df["volume"].to_numpy(float)).max()) > 0
    vol_h = 4 if (height >= 18 and has_vol) else 0
    plot_h = max(4, height - 1 - vol_h)

    n = min(len(df), plot_w // pitch)
    d = df.iloc[-n:]
    o, h, l, c = (d[k].to_numpy(float) for k in ("open", "high", "low", "close"))
    ov = [(name, s.reindex(d.index).to_numpy(float), color) for name, s, color in overlays]

    lo, hi = float(np.nanmin(l)), float(np.nanmax(h))
    for _, v, _ in ov:
        if np.isfinite(v).any():
            lo, hi = min(lo, float(np.nanmin(v))), max(hi, float(np.nanmax(v)))
    pad = (hi - lo) * 0.03 or max(abs(hi) * 0.01, 1e-9)
    lo, hi = lo - pad, hi + pad
    span = hi - lo

    total_h = plot_h + vol_h + 1
    chars = [[" "] * width for _ in range(total_h)]
    styles: list[list[str | None]] = [[None] * width for _ in range(total_h)]

    def put(r: int, x: int, ch: str, st: str | None) -> None:
        if 0 <= r < total_h and 0 <= x < width:
            chars[r][x] = ch
            styles[r][x] = st

    def write(r: int, x: int, s: str, st: str | None) -> None:
        for i, ch in enumerate(s):
            put(r, x + i, ch, st)

    S = plot_h * 2  # demi-lignes (corps des bougies)

    def ysub(p: float) -> int:
        return min(S - 1, max(0, int((hi - p) / span * S)))

    def yrow(p: float) -> int:
        return min(plot_h - 1, max(0, int((hi - p) / span * plot_h)))

    # Grille horizontale + graduations de prix
    n_ticks = max(2, plot_h // 5)
    tick_rows = sorted({round(i * (plot_h - 1) / n_ticks) for i in range(n_ticks + 1)})
    for r in tick_rows:
        for x in range(0, plot_w, 2):
            put(r, x, "·", GRID)
        price = hi - (r + 0.5) / plot_h * span
        write(r, plot_w, f" {fmt_price(price):>8}", AMBER_DIM)

    # Ligne pointillée du dernier cours
    last = float(c[-1])
    last_up = c[-1] >= o[-1]
    last_row = ysub(last) // 2
    for x in range(plot_w):
        put(last_row, x, "╌", UP_DIM if last_up else DOWN_DIM)

    # Moyennes mobiles : lignes continues, dessinées avant les bougies qui passent par-dessus
    cols = n * pitch
    line_cells: set[tuple[int, int]] = set()

    def put_line(r: int, x: int, ch: str, st: str | None) -> None:
        # Croisement de deux moyennes : on ne coupe pas la première ligne
        if (r, x) in line_cells and {chars[r][x], ch} == {"│", "─"}:
            ch = "┼"
        line_cells.add((r, x))
        put(r, x, ch, st)

    for _, v, color in ov:
        ok = np.isfinite(v)
        if not ok.any():
            continue
        xs = np.arange(n)[ok] * pitch
        first = int(xs[0])
        interp = np.interp(np.arange(cols), xs, v[ok])
        _line_path(put_line, [yrow(float(interp[x])) if x >= first else None for x in range(cols)], color)

    # Bougies
    for i in range(n):
        if not all(math.isfinite(z) for z in (o[i], h[i], l[i], c[i])):
            continue
        x = i * pitch
        color = UP if c[i] >= o[i] else DOWN
        b0, b1 = ysub(max(o[i], c[i])), ysub(min(o[i], c[i]))
        w0, w1 = ysub(h[i]), ysub(l[i])
        for r in range(w0 // 2, w1 // 2 + 1):
            halves = tuple(
                "B" if b0 <= y <= b1 else "W" if w0 <= y <= w1 else "N" for y in (2 * r, 2 * r + 1)
            )
            ch = glyphs.get(halves)  # type: ignore[arg-type]
            if ch:
                put(r, x, ch, color)

    # Étiquette du dernier cours sur l'axe
    write(last_row, plot_w, f"◄{fmt_price(last):>8} ", f"bold #000000 on {UP if last_up else DOWN}")

    # Volume
    if vol_h:
        vol = np.nan_to_num(d["volume"].to_numpy(float))
        vmax = float(vol.max()) or 1.0
        for i in range(n):
            level = int(round(vol[i] / vmax * vol_h * 8))
            color = UP_DIM if c[i] >= o[i] else DOWN_DIM
            for k_from_top in range(vol_h):
                k = vol_h - 1 - k_from_top  # rang depuis le bas
                cell = min(8, max(0, level - k * 8))
                if cell:
                    put(plot_h + k_from_top, i * pitch, _EIGHTHS[cell], color)
        write(plot_h, plot_w, f" VOL {fmt_big(vmax, 0)}"[:axis_w], AMBER_DIM)

    # Axe des dates : un repère à chaque changement de mois
    axis_row = plot_h + vol_h
    next_free = 0
    idx = pd.DatetimeIndex(d.index)
    for i in range(n):
        if i and idx[i].month == idx[i - 1].month:
            continue
        if i == 0 and idx[0].day > 7:
            continue
        x = i * pitch
        label = str(idx[i].year) if idx[i].month == 1 else MOIS[idx[i].month - 1]
        if x >= next_free and x + len(label) < plot_w:
            write(axis_row, x, "╵" + label, AMBER_DIM)
            next_free = x + len(label) + 2

    return _emit(chars, styles)


def braille_lines(
    series: Sequence[tuple[np.ndarray, str]],
    width: int,
    height: int,
    *,
    log: bool = False,
    vline: float | None = None,
    fmt: Callable[[float], str] = fmt_price,
    axis_w: int = 9,
) -> Text:
    """Courbes superposées en braille (résolution 2x4 points par caractère).

    ``series`` : (valeurs, couleur), toutes de même longueur ; la dernière
    série dessinée passe au-dessus. ``vline`` : fraction [0, 1] de l'axe des x
    où tracer un séparateur vertical (frontière in-sample / hors échantillon).
    """
    plot_w = max(4, width - axis_w)
    height = max(2, height)
    tr = (lambda a: np.log(np.maximum(a, 1e-12))) if log else (lambda a: a)
    data = [(tr(np.asarray(v, dtype=float)), color) for v, color in series]
    finite = np.concatenate([v[np.isfinite(v)] for v, _ in data]) if data else np.array([])
    if finite.size == 0:
        return Text("pas de données", style=AMBER_DIM)
    lo, hi = float(finite.min()), float(finite.max())
    if hi - lo < 1e-12:
        lo, hi = lo - 1.0, hi + 1.0
    span = hi - lo

    W, H = plot_w * 2, height * 4
    bits = [[0] * plot_w for _ in range(height)]
    colors: list[list[str | None]] = [[None] * plot_w for _ in range(height)]

    for v, color in data:
        n = len(v)
        prev = None
        for X in range(W):
            i = round(X * (n - 1) / (W - 1)) if W > 1 else 0
            if not math.isfinite(v[i]):
                prev = None
                continue
            Y = min(H - 1, max(0, int(round((hi - v[i]) / span * (H - 1)))))
            y0, y1 = (Y, Y) if prev is None else (min(prev, Y), max(prev, Y))
            for yy in range(y0, y1 + 1):
                bits[yy // 4][X // 2] |= _BRAILLE_BITS[(X % 2, yy % 4)]
                colors[yy // 4][X // 2] = color
            prev = Y

    chars = [[" "] * width for _ in range(height)]
    styles: list[list[str | None]] = [[None] * width for _ in range(height)]
    vcol = None if vline is None else min(plot_w - 1, max(0, int(vline * plot_w)))
    for r in range(height):
        for x in range(plot_w):
            if bits[r][x]:
                chars[r][x] = chr(0x2800 + bits[r][x])
                styles[r][x] = colors[r][x]
            elif x == vcol:
                chars[r][x] = "┊"
                styles[r][x] = AMBER_DIM

    inv = (lambda a: math.exp(a)) if log else (lambda a: a)
    for r in sorted({0, height // 2, height - 1}):
        value = inv(hi - (r + 0.5) / height * span)
        label = f" {fmt(value):>{axis_w - 1}}"[:axis_w]
        for i, ch in enumerate(label):
            chars[r][plot_w + i] = ch
            styles[r][plot_w + i] = AMBER_DIM

    return _emit(chars, styles)
