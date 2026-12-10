"""Point d'entrée : `python terminal.py` ou `textual serve terminal.py`.

Une commande passée en argument est exécutée au démarrage :
    python terminal.py NVDA GP
"""

from ambre.app import AmbreTerminal, main

app = AmbreTerminal()

if __name__ == "__main__":
    main()
