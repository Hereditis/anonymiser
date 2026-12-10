# AMBRE — terminal de marchés en Python

Terminal de marchés en mode texte : fond noir, texte ambre `#FFB000`, ligne de
commande en haut, panneaux MONDE, GRAPHIQUE, ACTUALITÉS et BACKTEST, barre
d'état avec l'horloge et l'état du marché américain. Construit avec
[Textual](https://github.com/Textualize/textual), les données d'
[OpenBB](https://github.com/OpenBB-finance/OpenBB), les backtests de
[vectorbt](https://github.com/polakowo/vectorbt) et [ccxt](https://github.com/ccxt/ccxt).

## Installation

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

OpenBB 5 ne livre plus Yahoo Finance par défaut : `requirements.txt` ajoute
l'extension `openbb-yfinance`.

## Lancement

```bash
python terminal.py              # dans le terminal
python terminal.py NVDA GP      # exécute une commande au démarrage
textual serve terminal.py       # dans le navigateur : http://localhost:8000
```

Dans le navigateur, la taille du texte se règle par l'URL : `http://localhost:8000/?fontsize=14`.

Au tout premier lancement après l'installation, OpenBB génère son paquet
(« Chargement d'OpenBB… », environ une minute) ; les lancements suivants
prennent une vingtaine de secondes.

Le graphique s'adapte à la largeur : bougies pleines espacées quand au moins
90 séances tiennent à raison de deux colonnes chacune, bougies fines sinon.
Les moyennes mobiles sont des traits continus, une ligne pointillée marque le
dernier cours. Dans le panneau MONDE, la barre à droite de chaque ligne
représente la variation du jour (échelle ±1 %, ±10 pb pour les taux, ±5 % pour
la crypto).

![NVDA GP et BT NVDA SMA 50 200 dans le navigateur](docs/capture-navigateur-NVDA-GP.png)

## Commandes

| Commande | Effet |
| --- | --- |
| `NVDA GP` | graphique de prix : chandeliers journaliers, moyennes mobiles 50 et 200 jours, volume |
| `NVDA DES` | description de l'entreprise |
| `NVDA FA` | données financières : compte de résultat, bilan, flux de trésorerie, ratios |
| `NVDA CN` | actualités de l'entreprise |
| `NVDA CF` | documents déposés à la SEC (EDGAR) |
| `WEI` | indices boursiers mondiaux, contrats à terme, devises, taux, crypto |
| `ECO` | calendrier économique (`ECO US` pour un pays) et macro FRED si la clé est définie |
| `CB` | banques centrales : Fed, BCE, FMI |
| `BT NVDA SMA 50 200` | backtest de la règle sur 10 ans contre l'achat-conservation (`EMA` accepté) |
| `FRED DGS10` | série macro FRED (clé requise) |
| `BTC/USDT GP` | crypto : paire Binance ; `^GSPC GP`, `EURUSD=X GP`, `ES=F GP` : symboles Yahoo |
| `MAX GRAPH` | agrandit un panneau (`MONDE`, `GRAPH`, `NEWS`, `BT`) ; `Échap` pour revenir |
| `HELP`, `QUIT` | aide, quitter (`Ctrl+Q`) |

Une fonction seule (`GP`, `DES`, `FA`, `CN`, `CF`) s'applique au titre actif.
`NVDA US Equity GP <GO>` est accepté. Flèches haut / bas : historique.

## Règles de backtest

- Signal calculé à la clôture, **exécution à l'ouverture de la barre suivante**.
- **Frais de 0,1 % et slippage de 0,1 %** sur chaque transaction, y compris pour l'achat-conservation.
- Les **30 % de données les plus récentes** sont réservés au test hors
  échantillon ; les statistiques (TCAC, drawdown maximal, Sharpe) sont publiées
  séparément pour l'in-sample, le hors-échantillon et les 10 ans complets.
- Sharpe annualisé sans taux sans risque (252 séances, 365 jours pour la crypto).

`tests/test_backtest.py` compare le moteur vectorbt à une réimplémentation
indépendante en boucle et vérifie l'absence d'anticipation.

## Données (gratuites)

| Domaine | Source | Clé |
| --- | --- | --- |
| Actions, indices, contrats à terme, devises, actualités | Yahoo Finance via OpenBB | non |
| Crypto | Binance via ccxt | non |
| Documents réglementaires | SEC EDGAR via OpenBB | non |
| Banques centrales | Fed, BCE, FMI via OpenBB | non |
| Calendrier économique | Nasdaq | non |
| Macro | FRED via OpenBB | `FRED_API_KEY` (gratuite) |

Clé FRED : <https://fred.stlouisfed.org/docs/api/api_key.html>, puis
`export FRED_API_KEY=...` avant de lancer le terminal.

## Tests

```bash
PYTHONPATH=. python -m pytest tests -q
```

Outil d'information ; rien ici n'est un conseil en investissement.
