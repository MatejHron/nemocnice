from collections import Counter
from itertools import combinations

SILA_PREFERENCE = 1


class Solver:
    """Vyhledávač rozpisů pomocí rekurzivního backtrackingu a předběžné kontroly řešitelnosti."""

    def __init__(self, config):
        self.config = config

    def kandidati(self, rozpis):
        """Vrátí seznam lékařů seřazený podle toho, koho zkusit na další směnu nejdříve."""
        # Zjistí typ následující směny ("den" nebo "noc")
        smena = self.config.sloty[len(rozpis)][1]
        if not self.config.vyrovnavat:
            return self.config.poradi[smena]
        # Spočítá, kolik služeb už má každý lékař v dosavadním rozpisu
        sluzby = Counter(l for skupina in rozpis for l in skupina)
        vahy = self.config.vahy[smena]
        # Nejdřív zkouší lékaře s nejméně službami (a z nich ty, kteří tuto směnu preferují)
        return sorted(self.config.lekari, key=lambda l: sluzby[l] + SILA_PREFERENCE * vahy[l])

    def hledej(self, rozpis, delka, kontrola=None):
        """Rekurzivně po jednom vrací všechny platné rozpisy o zadaném počtu směn."""
        # Umožní výpočet pozastavit nebo předčasně ukončit (limit, timeout, stop)
        if kontrola and kontrola():
            return
        # Základní případ rekurze: rozpis má požadovanou délku -> vrátí jeho KOPII (list), protože rozpis se dál mění
        if len(rozpis) == delka:
            yield list(rozpis)
            return
        # Zkouší všechny kombinace N lékařů na aktuální směnu (nezáleží na pořadí v rámci jedné směny)
        for skupina in combinations(self.kandidati(rozpis), self.config.pocty[len(rozpis)]):
            # pokračuje do hloubky jen tehdy, když vyhovují všechna pravidla
            if all(p.smi(rozpis, skupina, self.config.sloty) for p in self.config.pravidla):
                rozpis.append(skupina)
                yield from self.hledej(rozpis, delka, kontrola)
                # Backtrack: odebere poslední krok, aby mohl zkusit další kombinaci
                rozpis.pop()

    def zacatky(self, minimum, max_delka=4):
        """Rozdělí začátek stromu prohledávání na podúlohy pro paralelní workery."""
        limit = min(max_delka, len(self.config.sloty))
        delka = 1
        while True:
            # Vygeneruje všechny platné začátky rozpisu o délce `delka`
            ukoly = list(self.hledej([], delka))
            if len(ukoly) >= minimum or delka >= limit or not ukoly:
                return ukoly
            delka += 1

    def zkontroluj_predem(self):
        """Rychlá kontrola před startem výpočtu: odhalí očividně neřešitelná zadání a vrátí důvod (nebo None)."""
        config = self.config
        # Pro každý slot zjistí množinu lékařů, kteří v něm mohou sloužit
        volni = [{l for l in config.lekari if all(p.dostupny(l, slot) for p in config.pravidla)}
                 for slot in config.sloty]
        # Kontrola, že v žádném slotu není méně dostupných lékařů než požadovaný počet
        for slot, v, pocet in zip(config.sloty, volni, config.pocty):
            if len(v) < pocet:
                return f"{slot[0]} {slot[1]}: dostupných lékařů: {len(v)}, potřeba {pocet}"
        # Nechá každé pravidlo provést vlastní předběžnou kontrolu (např. atestace, denní součet v R5X)
        for pravidlo in config.pravidla:
            zprava = pravidlo.kontrola_predem(volni, config.sloty, config.pocty)
            if zprava:
                return zprava