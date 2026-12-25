class ShiftCalendar:
    def __init__(self, nazvy, smeny, tydny):
        if smeny not in (["den", "noc"], ["den"], ["noc"]):
            raise ValueError('smeny musí být ["den", "noc"], ["den"] nebo ["noc"]')
        if not isinstance(tydny, int) or tydny < 1:
            raise ValueError("tydny musí být celé číslo od 1")
        self.smeny = smeny
        self.dny, self.vybery = [], {}
        for tyden in range(1, tydny + 1):
            for nazev in nazvy:
                den = nazev if tydny == 1 else f"{nazev}{tyden}"
                self.dny.append(den)
                for klic in {den, nazev, f"T{tyden}"}:
                    self.vybery.setdefault(klic, []).append(den)
        self.sloty = [(den, smena) for den in self.dny for smena in smeny]

    def rozbal_dny(self, vyber):
        if not isinstance(vyber, list):
            raise ValueError("dny musí být seznam, například [\"Po\", \"T2\"]")
        return [den for polozka in vyber for den in self.vybery.get(polozka, [polozka])]

    def pocty_na_sloty(self, vychozi, vyjimky, nejvic):
        pocty = [vychozi] * len(self.sloty)
        for vyjimka in vyjimky:
            if not isinstance(vyjimka, dict):
                raise ValueError("každá výjimka počtu musí být objekt")
            dny = set(self.rozbal_dny(vyjimka.get("dny", self.dny)))
            smena, pocet = vyjimka.get("smena"), vyjimka["pocet"]
            if dny - set(self.dny) or smena not in [None, *self.smeny]:
                raise ValueError(f"výjimka počtu má neznámý den nebo směnu: {vyjimka}")
            if not isinstance(pocet, int) or not 1 <= pocet <= nejvic:
                raise ValueError("pocet ve výjimce musí být od 1 do počtu lékařů")
            for i, (den, s) in enumerate(self.sloty):
                if den in dny and smena in (None, s):
                    pocty[i] = pocet
        return pocty
