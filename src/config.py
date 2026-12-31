import json

from calendar_slots import ShiftCalendar
from shift_rules import REGISTR, MaxConsecutiveDays, MaxShiftsPerWeek, NoDayAfterNight, OneShiftPerDay, zkontroluj_lekare
from scoring import Scoring

# Výchozí limity odpočinku, pokud je uživatel v JSONu neupraví ani nevypne (null)
VYCHOZI_MAX_SLUZEB_TYDNE = 4
VYCHOZI_MAX_DNI_PO_SOBE = 3


class Config:
    """Načte a ověří zadání nemocnice z JSON souboru a připraví objekty pravidel, kalendáře a bodování."""

    def __init__(self, cesta):
        # utf-8-sig zvládne běžné UTF-8 i soubory uložené s BOM
        with open(cesta, encoding="utf-8-sig") as soubor:
            data = json.load(soubor)
        self.lekari = data["lekari"]
        # Množina odstraní duplicity
        if len(set(self.lekari)) != len(self.lekari):
            raise ValueError("lékař je v seznamu dvakrát")
        self.atestace = data.get("atestace", {})
        if not isinstance(self.atestace, dict):
            raise ValueError('atestace musí být objekt, například {"chirurgie": ["Adam"]}')
        # Ověří, že všechny lékaře uvedené u atestací opravdu známe v seznamu self.lekari
        for jmena in self.atestace.values():
            zkontroluj_lekare(jmena, self.lekari)
        # Sestaví kalendář dnů a směn (buď podle týdnů, nebo pro konkrétní kalendářní měsíc)
        self.kalendar = ShiftCalendar(data["dny"], data["smeny"], data.get("tydny", 1),
                                      data.get("mesic"), data.get("od_dne", 1))
        self.smeny, self.dny, self.sloty = self.kalendar.smeny, self.kalendar.dny, self.kalendar.sloty
        if not self.lekari or not self.sloty:
            raise ValueError("chybí lékaři, dny nebo směny")
        pocet = data.get("pocet_lekaru", 1)
        if not isinstance(pocet, int) or not 1 <= pocet <= len(self.lekari):
            raise ValueError("pocet_lekaru musí být celé číslo od 1 do počtu lékařů")
        # Připraví seznam požadovaných počtů lékařů pro každý jednotlivý slot (včetně výjimek)
        self.pocty = self.kalendar.pocty_na_sloty(pocet, data.get("vyjimky_poctu", []), len(self.lekari))
        self.nacti_preference(data.get("preference", {}))
        # Výchozí True: solver při prohledávání upřednostňuje lékaře s méně dosavadními službami
        self.vyrovnavat = data.get("vyrovnavat_sluzby", True)
        vahy = data.get("bodovani", {})
        self.bodovani = None
        # Bodování je zapnuté vždy, pokud ho uživatel v JSONu výslovně nevypne
        if vahy is not False:
            self.bodovani = Scoring(vahy, self.lekari, len(self.smeny), self.sloty,
                                    data.get("preference", {}))
        # Převede všechny slovníky z JSONu na konkrétní objekty pravidel
        self.pravidla = [
            self.vytvor_pravidlo(i, zapis) for i, zapis in enumerate(data["pravidla"], 1)
        ]
        # Doplní automatickou ochranu odpočinku (pokud není vypnutá)
        self.pridej_ochranu(data)

    def nacti_preference(self, preference):
        """Převede nezávazná přání směn na váhy (0 = chce, 1 = jedno mu to je, 2 = nechce) a výchozí pořadí."""
        for lekar, smena in preference.items():
            if lekar not in self.lekari or smena not in self.smeny:
                raise ValueError(f"neznámá preference: {lekar} {smena}")

        def vaha(lekar, smena):
            # Menší číslo = vyšší priorita při výběru lékaře na danou směnu
            if lekar not in preference:
                return 1
            return 0 if preference[lekar] == smena else 2

        self.vahy = {s: {l: vaha(l, s) for l in self.lekari} for s in self.smeny}
        # Předpočítané pořadí lékařů pro každou směnu (použije se, když je vyrovnavat == False)
        self.poradi = {s: sorted(self.lekari, key=self.vahy[s].get) for s in self.smeny}

    def pridej_ochranu(self, data):
        """Automaticky přidá pravidla zákonného odpočinku a výchozí limity (týdenní a dnů po sobě)."""
        self.bez_ochrany = data.get("bez_ochrany_odpocinku") is True
        if not self.bez_ochrany:
            # Přidá 1 službu denně a zákaz denní po noční, pokud už v zadání nejsou
            for trida in (OneShiftPerDay, NoDayAfterNight):
                if not any(isinstance(p, trida) for p in self.pravidla):
                    self.pravidla.append(trida())
        self.max_tydne = data.get("max_sluzeb_tydne", VYCHOZI_MAX_SLUZEB_TYDNE)
        if self.max_tydne is not None and (not isinstance(self.max_tydne, int) or self.max_tydne < 1):
            raise ValueError("max_sluzeb_tydne musí být celé číslo od 1, nebo null")
        if self.bez_ochrany:
            self.max_tydne = None
        if self.max_tydne is not None:
            # Každému slotu přiřadí číslo jeho týdne, aby pravidlo mohlo počítat služby v rámci týdne
            tydny_slotu = [self.kalendar.tyden[den] for den, _ in self.sloty]
            self.pravidla.append(MaxShiftsPerWeek(self.max_tydne, tydny_slotu))
        self.max_po_sobe = None if self.bez_ochrany else data.get("max_dni_po_sobe", VYCHOZI_MAX_DNI_PO_SOBE)
        if self.max_po_sobe is not None:
            if not isinstance(self.max_po_sobe, int) or self.max_po_sobe < 1:
                raise ValueError("max_dni_po_sobe musí být celé číslo od 1, nebo null")
            # Přidá limit dnů po sobě pro každého lékaře zvlášť
            for lekar in self.lekari:
                self.pravidla.append(MaxConsecutiveDays(lekar, self.max_po_sobe))

    def vytvor_pravidlo(self, cislo, zapis):
        """Z jednoho záznamu v JSON vytvoří konkrétní objekt pravidla z REGISTR a ověří jeho parametry."""
        if not isinstance(zapis, dict) or zapis.get("typ") not in REGISTR:
            raise ValueError(f"pravidlo č. {cislo}: chybí nebo je neznámý \"typ\" "
                             f"(možnosti: {', '.join(REGISTR)})")
        # Oddělí parametry pravidla od klíče "typ", aby se daly předat jako **parametry konstruktoru
        parametry = {k: v for k, v in zapis.items() if k != "typ"}
        try:
            # U pravidla min_atestace nahradí název atestace skutečným seznamem lékařů s touto atestací
            if "atestace" in parametry:
                nazev = parametry.pop("atestace")
                if nazev not in self.atestace:
                    raise ValueError(f"neznámá atestace {nazev!r}")
                parametry["lekari"] = self.atestace[nazev]
            # Rozbalí zkratky dnů (např. "T2", "Po") na konkrétní dny kalendáře
            if parametry.get("dny") is not None:
                parametry["dny"] = self.kalendar.rozbal_dny(parametry["dny"])
            # Vytvoří instanci třídy podle názvu typu (vzor Strategy) a ověří její hodnoty
            pravidlo = REGISTR[zapis["typ"]](**parametry)
            pravidlo.over(self.lekari, self.dny, self.smeny)
        except TypeError:
            # Nastane, pokud JSON obsahuje neznámý parametr nebo chybí povinný argument konstruktoru
            raise ValueError(f"pravidlo č. {cislo} ({zapis['typ']}): špatné parametry {sorted(parametry)}")
        except ValueError as chyba:
            raise ValueError(f"pravidlo č. {cislo} ({zapis['typ']}): {chyba}")
        return pravidlo