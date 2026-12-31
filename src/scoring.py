from collections import Counter

# Výchozí váhy trestných bodů (menší součet = lepší rozpis; nejvyšší váhu má rovnoměrnost služeb)
VYCHOZI_VAHY = {"preference": 1, "rozdil_sluzeb": 5, "dny_po_sobe": 2}
# Do 3 pracovních dnů v kuse bez postihu, každý další den po sobě přidá trestný bod
MAX_DNI_BEZ_TRESTU = 3


class Scoring:
    """Hodnotí kvalitu platného rozpisu trestnými body (méně bodů = lepší rozpis)."""

    def __init__(self, vahy, lekari, pocet_smen, sloty, preference):
        # Rozdíl množin odhalí neznámý klíč; hodnoty musí být nezáporná celá čísla
        if (not isinstance(vahy, dict) or set(vahy) - set(VYCHOZI_VAHY)
                or any(not isinstance(v, int) or v < 0 for v in vahy.values())):
            raise ValueError(f"bodovani: povolené váhy (celá čísla od 0) jsou {', '.join(VYCHOZI_VAHY)}")
        # Doplní neuvedené váhy z výchozího slovníku
        self.vahy = {**VYCHOZI_VAHY, **vahy}
        self.lekari = lekari
        self.pocet_smen = pocet_smen
        self.sloty = sloty
        self.preference = preference

    def rozbor(self, rozpis):
        """Spočítá jednotlivé složky kvality: porušené preference, rozdíl služeb a dlouhé řady dnů."""
        n = self.pocet_smen
        # Spočítá, kolikrát dostal lékař jinou směnu, než si přál (True = 1, False = 0)
        proti_preferenci = sum(
            lekar in self.preference and self.preference[lekar] != smena
            for skupina, (_, smena) in zip(rozpis, self.sloty)
            for lekar in skupina
        )
        # Spočítá služby všech lékařů včetně těch, kteří mají 0 služeb (důležité pro min(pocty))
        sluzby = Counter(lekar for skupina in rozpis for lekar in skupina)
        pocty = [sluzby[lekar] for lekar in self.lekari]
        # Sloučí směny jednoho dne (např. den+noc po krocích n=2) do jedné množiny sloužících lékařů
        dny = [set().union(*rozpis[i:i + n]) for i in range(0, len(rozpis), n)]
        dny_po_sobe = 0
        for lekar in self.lekari:
            rada = 0
            for den in dny:
                # Zvyšuje délku nepřetržité řady dnů; volný den ji vynuluje
                rada = rada + 1 if lekar in den else 0
                dny_po_sobe += rada > MAX_DNI_BEZ_TRESTU
        return {
            "preference": proti_preferenci,
            "rozdil_sluzeb": max(pocty) - min(pocty),
            "dny_po_sobe": dny_po_sobe,
        }

    def body(self, rozpis):
        """Vrátí celkové trestné skóre rozpisu jako vážený součet složek z rozbor()."""
        return sum(self.vahy[nazev] * pocet for nazev, pocet in self.rozbor(rozpis).items())