from calendar import monthrange
from datetime import date, timedelta

# Pořadí odpovídá date.weekday(): 0 = pondělí, 6 = neděle
TYDEN = ["Po", "Ut", "St", "Ct", "Pa", "So", "Ne"]


class ShiftCalendar:
    """Sestaví seznam plánovaných dnů, směn a počtů lékařů pro zadané období."""

    def __init__(self, nazvy, smeny, tydny, mesic=None, od_dne=1):
        if smeny not in (["den", "noc"], ["den"], ["noc"]):
            raise ValueError('smeny musí být ["den", "noc"], ["den"] nebo ["noc"]')
        if not isinstance(tydny, int) or tydny < 1:
            raise ValueError("tydny musí být celé číslo od 1")
        # Duplicitní den v zadání by vytvořil dvojité sloty se stejným názvem
        if len(set(nazvy)) != len(nazvy):
            raise ValueError("den je v seznamu dvakrát")
        self.smeny = smeny
        self.dny, self.vybery = [], {}   # vybery převádí zkratky ("Po", "T2") na konkrétní dny
        self.tyden, self.datum = {}, {}  # den -> číslo týdne; den -> reálné datum (jen u měsíce)
        if mesic:
            rok, cislo = map(int, mesic.split("-"))
            prvni = date(rok, cislo, od_dne)
            # Pondělí prvního týdne – podle něj se počítají kalendářní týdny T1, T2...
            pondeli = prvni - timedelta(prvni.weekday())
            # monthrange(...)[1] vrátí skutečný počet dnů v měsíci (28–31 včetně přestupných let)
            for d in range(od_dne, monthrange(rok, cislo)[1] + 1):
                datum = date(rok, cislo, d)
                nazev = TYDEN[datum.weekday()]
                if nazev in nazvy:
                    tyden = (datum - pondeli).days // 7 + 1
                    self.datum[f"{nazev}{tyden}"] = datum
                    self.pridej(f"{nazev}{tyden}", nazev, tyden)
        else:
            for tyden in range(1, tydny + 1):
                for nazev in nazvy:
                    # Při 1 týdnu stačí "Po", při více týdnech rozlišujeme "Po1", "Po2"...
                    self.pridej(nazev if tydny == 1 else f"{nazev}{tyden}", nazev, tyden)
        # Seřazený seznam všech směn k obsazení: [("Po", "den"), ("Po", "noc"), ...]
        self.sloty = [(den, smena) for den in self.dny for smena in smeny]

    def pridej(self, den, nazev, tyden):
        """Přidá den do kalendáře a zaregistruje ho pod zkratkami (den, název dne, T<týden>)."""
        self.dny.append(den)
        self.tyden[den] = tyden
        # Množina {} zabrání zdvojení, když je den == nazev (při 1 týdnu)
        for klic in {den, nazev, f"T{tyden}"}:
            self.vybery.setdefault(klic, []).append(den)

    def rozbal_dny(self, vyber):
        """Převede seznam zkratek (např. ["Po", "T2"]) na konkrétní dny v kalendáři."""
        if not isinstance(vyber, list):
            raise ValueError("dny musí být seznam, například [\"Po\", \"T2\"]")
        # Neznámou položku ponechá beze změny, aby ji zachytila následná validace pravidla
        return [den for polozka in vyber for den in self.vybery.get(polozka, [polozka])]

    def pocty_na_sloty(self, vychozi, vyjimky, nejvic):
        """Vrátí seznam požadovaných počtů lékařů pro každý slot (výchozí + výjimky)."""
        pocty = [vychozi] * len(self.sloty)
        for vyjimka in vyjimky:
            if not isinstance(vyjimka, dict):
                raise ValueError("každá výjimka počtu musí být objekt")
            # Bez klíče "dny" platí výjimka pro všechny dny v kalendáři
            dny = set(self.rozbal_dny(vyjimka.get("dny", self.dny)))
            smena, pocet = vyjimka.get("smena"), vyjimka["pocet"]
            # Rozdíl množin odhalí neznámý den zadaný ve výjimce
            if dny - set(self.dny) or smena not in [None, *self.smeny]:
                raise ValueError(f"výjimka počtu má neznámý den nebo směnu: {vyjimka}")
            if not isinstance(pocet, int) or not 1 <= pocet <= nejvic:
                raise ValueError("pocet ve výjimce musí být od 1 do počtu lékařů")
            for i, (den, s) in enumerate(self.sloty):
                # smena == None znamená, že výjimka platí pro denní i noční směnu
                if den in dny and smena in (None, s):
                    pocty[i] = pocet
        return pocty