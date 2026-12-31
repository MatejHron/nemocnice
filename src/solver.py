from collections import Counter
from itertools import combinations

SILA_PREFERENCE = 1


class Solver:
    def __init__(self, config):
        self.config = config

    def kandidati(self, rozpis):
        smena = self.config.sloty[len(rozpis)][1]
        if not self.config.vyrovnavat:
            return self.config.poradi[smena]
        sluzby = Counter(l for skupina in rozpis for l in skupina)
        vahy = self.config.vahy[smena]
        return sorted(self.config.lekari, key=lambda l: sluzby[l] + SILA_PREFERENCE * vahy[l])

    def hledej(self, rozpis, delka, kontrola=None):
        if kontrola and kontrola():
            return
        if len(rozpis) == delka:
            yield list(rozpis)
            return
        for skupina in combinations(self.kandidati(rozpis), self.config.pocty[len(rozpis)]):
            if all(p.smi(rozpis, skupina, self.config.sloty) for p in self.config.pravidla):
                rozpis.append(skupina)
                yield from self.hledej(rozpis, delka, kontrola)
                rozpis.pop()

    def zacatky(self, minimum, max_delka=4):
        limit = min(max_delka, len(self.config.sloty))
        delka = 1
        while True:
            ukoly = list(self.hledej([], delka))
            if len(ukoly) >= minimum or delka >= limit or not ukoly:
                return ukoly
            delka += 1

    def zkontroluj_predem(self):
        config = self.config
        volni = [{l for l in config.lekari if all(p.dostupny(l, slot) for p in config.pravidla)}
                 for slot in config.sloty]
        for slot, v, pocet in zip(config.sloty, volni, config.pocty):
            if len(v) < pocet:
                return f"{slot[0]} {slot[1]}: dostupných lékařů: {len(v)}, potřeba {pocet}"
        for pravidlo in config.pravidla:
            zprava = pravidlo.kontrola_predem(volni, config.sloty, config.pocty)
            if zprava:
                return zprava