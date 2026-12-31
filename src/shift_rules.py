from abc import ABC, abstractmethod


class Rule(ABC):

    @abstractmethod
    def smi(self, rozpis, skupina, sloty):
        """Vrátí True, pokud lze na další slot přiřadit danou `skupina` lékařů bez porušení pravidla."""
        pass

    def over(self, lekari, dny, smeny):
        """Ověří platnost parametrů pravidla při načítání zadání (vyhodí ValueError při chybě)."""
        pass

    def dostupny(self, lekar, slot):
        """Vrátí False, pokud toto pravidlo lékaři předem zakazuje sloužit v daném slotu."""
        return True

    def kontrola_predem(self, volni, sloty, pocty):
        """Rychlá kontrola před spuštěním výpočtu – při neřešitelnosti vrátí český důvod, jinak None."""
        pass


class OneShiftPerDay(Rule):
    """Lékař může sloužit nejvýše jednu směnu za den (nemůže mít denní i noční v tentýž den)."""

    def kontrola_predem(self, volni, sloty, pocty):
        # Pro každý den sečte potřebné pozice (den + noc) a porovná s počtem unikátních dostupných lékařů
        for den in dict.fromkeys(d for d, _ in sloty):
            indexy = [i for i, (d, _) in enumerate(sloty) if d == den]
            k_dispozici = set().union(*(volni[i] for i in indexy))
            potreba = sum(pocty[i] for i in indexy)
            if len(k_dispozici) < potreba:
                return f"{den}: dostupných lékařů: {len(k_dispozici)}, potřeba {potreba}"

    def smi(self, rozpis, skupina, sloty):
        den = sloty[len(rozpis)][0]
        # Zjistí všechny lékaře, kteří už v tento den slouží, a ověří prázdný průnik
        dnes = {l for g, (d, _) in zip(rozpis, sloty) if d == den for l in g}
        return dnes.isdisjoint(skupina)


class NoDayAfterNight(Rule):
    """Lékař po noční směně nesmí hned následující den nastoupit na denní směnu."""

    def smi(self, rozpis, skupina, sloty):
        i = len(rozpis)
        # Kontroluje se jen přechod z noční směny na následující denní směnu
        po_nocni = i > 0 and sloty[i - 1][1] == "noc" and sloty[i][1] == "den"
        # Průnik set(rozpis[-1]) & set(skupina) musí být prázdný
        return not (po_nocni and set(rozpis[-1]) & set(skupina))


class Unavailable(Rule):
    """Lékař nemůže sloužit v zadaných dnech a/nebo směnách (None = platí pro všechny)."""

    def __init__(self, lekar, dny=None, smena=None):
        self.lekar = lekar
        self.dny = dny
        self.smena = smena

    def over(self, lekari, dny, smeny):
        if self.lekar not in lekari:
            raise ValueError(f"lékař {self.lekar!r} není v seznamu lékařů")
        for den in self.dny or []:
            if den not in dny:
                raise ValueError(f"den {den!r} není v seznamu dnů")
        if self.smena is not None and self.smena not in smeny:
            raise ValueError(f"směna {self.smena!r} není v seznamu směn")

    def dostupny(self, lekar, slot):
        den, smena = slot
        if lekar != self.lekar:
            return True
        if self.dny is not None and den not in self.dny:
            return True
        return self.smena is not None and smena != self.smena

    def smi(self, rozpis, skupina, sloty):
        return all(self.dostupny(l, sloty[len(rozpis)]) for l in skupina)


class ShiftCount(Rule):
    """Omezuje minimální a/nebo maximální počet služeb lékaře (celkem, v konkrétních dnech nebo směnách)."""

    def __init__(self, lekar, min_sluzeb=None, max_sluzeb=None, dny=None, smena=None):
        self.dny = dny
        self.smena = smena
        self.lekar = lekar
        self.min_sluzeb = min_sluzeb
        self.max_sluzeb = max_sluzeb

    def over(self, lekari, dny, smeny):
        if self.lekar not in lekari:
            raise ValueError(f"lékař {self.lekar!r} není v seznamu lékařů")
        meze = [m for m in (self.min_sluzeb, self.max_sluzeb) if m is not None]
        if not meze or any(not isinstance(m, int) or m < 0 for m in meze):
            raise ValueError("uveď min_sluzeb a/nebo max_sluzeb jako celé číslo od 0")
        if len(meze) == 2 and self.min_sluzeb > self.max_sluzeb:
            raise ValueError("min_sluzeb je větší než max_sluzeb")
        for den in self.dny or []:
            if den not in dny:
                raise ValueError(f"den {den!r} není v seznamu dnů")
        if self.smena is not None and self.smena not in smeny:
            raise ValueError(f"směna {self.smena!r} není v seznamu směn")

    def pocita_se(self, slot):
        """Vrátí True, pokud daný slot spadá do sledovaných dnů a směn tohoto pravidla."""
        den, smena = slot
        return (self.dny is None or den in self.dny) and self.smena in (None, smena)

    def smi(self, rozpis, skupina, sloty):
        # Spočítá dosavadní služby včetně právě zkoušené směny
        po = sum(self.lekar in g and self.pocita_se(s) for g, s in zip(rozpis, sloty))
        po += self.lekar in skupina and self.pocita_se(sloty[len(rozpis)])
        # Kolik sledovaných slotů ještě zbývá do konce období (pro včasné prořezání u min_sluzeb)
        zbyva = sum(map(self.pocita_se, sloty[len(rozpis) + 1:]))
        if self.max_sluzeb is not None and po > self.max_sluzeb:
            return False
        return self.min_sluzeb is None or po + zbyva >= self.min_sluzeb


def zkontroluj_lekare(jmena, lekari):
    """Pomocná validace: ověří, že `jmena` je neprázdný seznam existujících lékařů."""
    if not isinstance(jmena, list) or not jmena:
        raise ValueError("očekává se neprázdný seznam jmen lékařů")
    for jmeno in jmena:
        if jmeno not in lekari:
            raise ValueError(f"lékař {jmeno!r} není v seznamu lékařů")


class MinFromGroup(Rule):
    """Na každé sledované směně musí být alespoň `min_lekaru` ze zadané skupiny (používá se i pro atestace)."""

    def __init__(self, lekari, min_lekaru=1, dny=None, smena=None):
        self.lekari = lekari
        self.min_lekaru = min_lekaru
        self.dny = dny
        self.smena = smena

    def over(self, lekari, dny, smeny):
        zkontroluj_lekare(self.lekari, lekari)
        if not isinstance(self.min_lekaru, int) or self.min_lekaru < 1:
            raise ValueError("min_lekaru musí být celé číslo od 1")
        for den in self.dny or []:
            if den not in dny:
                raise ValueError(f"den {den!r} není v seznamu dnů")
        if self.smena is not None and self.smena not in smeny:
            raise ValueError(f"směna {self.smena!r} není v seznamu směn")

    def plati(self, slot):
        den, smena = slot
        return (self.dny is None or den in self.dny) and self.smena in (None, smena)

    def kontrola_predem(self, volni, sloty, pocty):
        # Ověří, že v každém sledovaném slotu je dostupných alespoň min_lekaru (a že se vůbec vejdou do poctu)
        for slot, lekari, pocet in zip(sloty, volni, pocty):
            k_dispozici = min(len(lekari & set(self.lekari)), pocet)
            if self.plati(slot) and k_dispozici < self.min_lekaru:
                return (f"{slot[0]} {slot[1]}: ze skupiny {', '.join(self.lekari)} lze obsadit "
                        f"{k_dispozici} míst, potřeba {self.min_lekaru}")

    def smi(self, rozpis, skupina, sloty):
        if not self.plati(sloty[len(rozpis)]):
            return True
        return len(set(skupina) & set(self.lekari)) >= self.min_lekaru


class RequiredPartner(Rule):
    """Lékař smí sloužit pouze tehdy, když je s ním na směně alespoň jeden z určených partnerů."""

    def __init__(self, lekar, partneri):
        self.lekar = lekar
        self.partneri = partneri

    def over(self, lekari, dny, smeny):
        zkontroluj_lekare([self.lekar], lekari)
        zkontroluj_lekare(self.partneri, lekari)

    def smi(self, rozpis, skupina, sloty):
        return self.lekar not in skupina or not set(self.partneri).isdisjoint(skupina)


class ForbiddenTogether(Rule):
    """Vybraní lékaři nesmí být spolu na jedné směně (volitelně jen ve vybrané dny)."""

    def __init__(self, lekari, dny=None):
        self.lekari = lekari
        self.dny = dny

    def over(self, lekari, dny, smeny):
        zkontroluj_lekare(self.lekari, lekari)
        if len(set(self.lekari)) < 2:
            raise ValueError("nesmi_spolu vyžaduje aspoň dva různé lékaře")
        for den in self.dny or []:
            if den not in dny:
                raise ValueError(f"den {den!r} není v seznamu dnů")

    def smi(self, rozpis, skupina, sloty):
        if self.dny is not None and sloty[len(rozpis)][0] not in self.dny:
            return True
        # Ze zakázané skupiny smí být na jedné směně nejvýš 1 lékař
        return len(set(self.lekari) & set(skupina)) < 2


class MaxConsecutiveDays(Rule):
    """Lékař smí sloužit nejvýše `max_dni` dnů po sobě (celkem nebo jen danou směnu)."""

    def __init__(self, lekar, max_dni, smena=None):
        self.lekar = lekar
        self.max_dni = max_dni
        self.smena = smena

    def over(self, lekari, dny, smeny):
        zkontroluj_lekare([self.lekar], lekari)
        if not isinstance(self.max_dni, int) or self.max_dni < 1:
            raise ValueError("max_dni musí být celé číslo od 1")
        if self.smena is not None and self.smena not in smeny:
            raise ValueError(f"směna {self.smena!r} není v seznamu směn")

    def smi(self, rozpis, skupina, sloty):
        i = len(rozpis)
        den, smena = sloty[i]
        if self.lekar not in skupina or self.smena not in (None, smena):
            return True
        # Zjistí počet směn za den (1 nebo 2) a index začátku aktuálního dne
        pocet_na_den = [d for d, _ in sloty].count(den)
        zacatek = i - [d for d, _ in sloty[:i]].count(den)
        # Jde pozpátku po předchozích dnech a počítá souvislou řadu pracovních dnů
        rada = 1
        blok = zacatek - pocet_na_den
        while blok >= 0 and rada <= self.max_dni:
            slouzil = any(self.lekar in g for g, (_, s) in zip(rozpis[blok:blok + pocet_na_den],
                                                              sloty[blok:blok + pocet_na_den])
                          if self.smena in (None, s))
            if not slouzil:
                break
            rada += 1
            blok -= pocet_na_den
        return rada <= self.max_dni


class MaxShiftsPerWeek(Rule):
    """Automatický týdenní limit: každý lékař smí mít v jednom kalendářním týdnu nejvýše `max_sluzeb` služeb."""

    def __init__(self, max_sluzeb, tydny_slotu):
        self.max_sluzeb = max_sluzeb
        self.tydny_slotu = tydny_slotu
        # Pro každý slot předpočítá index prvního slotu jeho týdne (rychlý výřez v smi())
        self.zacatky = [tydny_slotu.index(t) for t in tydny_slotu]

    def kontrola_predem(self, volni, sloty, pocty):
        # Spočítá maximální týdenní kapacitu všech lékařů a porovná ji s potřebou týdne
        for tyden in dict.fromkeys(self.tydny_slotu):
            indexy = [i for i, t in enumerate(self.tydny_slotu) if t == tyden]
            dny_lekare = {}
            for i in indexy:
                for lekar in volni[i]:
                    dny_lekare.setdefault(lekar, set()).add(sloty[i][0])
            kapacita = sum(min(self.max_sluzeb, len(dny)) for dny in dny_lekare.values())
            potreba = sum(pocty[i] for i in indexy)
            if kapacita < potreba:
                return (f"{tyden}. týden: lékaři zvládnou nejvýš {kapacita} služeb, "
                        f"potřeba je {potreba} (limit {self.max_sluzeb} týdně na lékaře)")

    def smi(self, rozpis, skupina, sloty):
        # Vezme jen dosavadní směny z aktuálního týdne a ověří, že žádný lékař ze skupiny ještě nedosáhl limitu
        tento_tyden = rozpis[self.zacatky[len(rozpis)]:]
        return all(sum(lekar in g for g in tento_tyden) < self.max_sluzeb for lekar in skupina)


# Registr pro vytváření pravidel podle klíče "typ" z JSON souboru (používá Config.vytvor_pravidlo)
REGISTR = {
    "jedna_sluzba_denne": OneShiftPerDay,
    "po_nocni_ne_denni": NoDayAfterNight,
    "nedostupny": Unavailable,
    "pocet_sluzeb": ShiftCount,
    "min_ze_skupiny": MinFromGroup,
    "min_atestace": MinFromGroup,
    "povinny_partner": RequiredPartner,
    "nesmi_spolu": ForbiddenTogether,
    "max_po_sobe": MaxConsecutiveDays,
}