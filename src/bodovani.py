from collections import Counter

VYCHOZI_VAHY = {"preference": 1, "rozdil_sluzeb": 5, "dny_po_sobe": 2}
MAX_DNI_BEZ_TRESTU = 3


class Bodovani:
    def __init__(self, vahy, lekari, pocet_smen, sloty, preference):
        if (not isinstance(vahy, dict) or set(vahy) - set(VYCHOZI_VAHY)
                or any(not isinstance(v, int) or v < 0 for v in vahy.values())):
            raise ValueError(f"bodovani: povolené váhy (celá čísla od 0) jsou {', '.join(VYCHOZI_VAHY)}")
        self.vahy = {**VYCHOZI_VAHY, **vahy}
        self.lekari = lekari
        self.pocet_smen = pocet_smen
        self.sloty = sloty
        self.preference = preference

    def rozbor(self, rozpis):
        n = self.pocet_smen
        proti_preferenci = sum(
            lekar in self.preference and self.preference[lekar] != smena
            for skupina, (_, smena) in zip(rozpis, self.sloty)
            for lekar in skupina
        )
        sluzby = Counter(lekar for skupina in rozpis for lekar in skupina)
        pocty = [sluzby[lekar] for lekar in self.lekari]
        dny = [set().union(*rozpis[i:i + n]) for i in range(0, len(rozpis), n)]
        dny_po_sobe = 0
        for lekar in self.lekari:
            rada = 0
            for den in dny:
                rada = rada + 1 if lekar in den else 0
                dny_po_sobe += rada > MAX_DNI_BEZ_TRESTU
        return {
            "preference": proti_preferenci,
            "rozdil_sluzeb": max(pocty) - min(pocty),
            "dny_po_sobe": dny_po_sobe,
        }

    def body(self, rozpis):
        return sum(self.vahy[nazev] * pocet for nazev, pocet in self.rozbor(rozpis).items())
