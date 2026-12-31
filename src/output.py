import csv
import os
from pathlib import Path


def zapis_rozpis(cesta, zadani, rozpis):
    """Atomicky zapíše jeden rozpis do CSV přes .tmp soubor (používá se pro nejlepsi_i.csv)."""
    cesta = Path(cesta)
    docasna = cesta.with_suffix(".tmp")
    # utf-8-sig přidá BOM pro správnou diakritiku v Excelu; newline="" brání zdvojeným řádkům na Windows
    with open(docasna, "w", encoding="utf-8-sig", newline="") as soubor:
        zapis = csv.writer(soubor, delimiter=";")
        zapis.writerow([f"{den} {smena}" for den, smena in zadani.sloty])
        # Více lékařů na jedné směně spojí znakem "+" (proto jména nesmí obsahovat + ani ;)
        zapis.writerow(["+".join(skupina) for skupina in rozpis])
    # Atomické přejmenování zajistí, že nikdo nepřečte napůl zapsaný soubor
    os.replace(docasna, cesta)

def nacti_rozpisy(slozka, vzor, nejvic=None):
    """Načte rozpisy ze všech CSV souborů odpovídajících vzoru (např. worker_*.csv) v dané složce."""
    rozpisy = []
    for cesta in sorted(slozka.glob(vzor)):
        with open(cesta, encoding="utf-8-sig", newline="") as soubor:
            radky = csv.reader(soubor, delimiter=";")
            # Přeskočí první řádek (hlavičku s názvy směn)
            next(radky, None)
            for radek in radky:
                # Rozdělí každou buňku podle "+" zpět na n-tici lékařů
                rozpisy.append([tuple(bunka.split("+")) for bunka in radek])
                if nejvic and len(rozpisy) >= nejvic:
                    return rozpisy
    return rozpisy


def tabulka(rozpis, zadani):
    """Převede plochý seznam směn na 2D tabulku: první řádek hlavička, další řádky jednotlivé dny."""
    radky = [["Den", *zadani.smeny]]
    skupiny = iter(rozpis)
    for den in zadani.dny:
        # Pro každý den vezme z iterátoru tolik směn, kolik jich má zadání (1 nebo 2)
        radky.append([den, *(", ".join(next(skupiny)) for _ in zadani.smeny)])
    return radky


def vypis(rozpis, zadani, cesta):
    """Vypíše zarovnanou tabulku rozpisu, počty služeb a bodování do konzole a uloží rozpis do CSV."""
    radky = tabulka(rozpis, zadani)
    # Zjistí šířku nejdelšího textu v každém sloupci pro zarovnání v konzoli
    sirky = [max(len(radek[i]) for radek in radky) for i in range(len(radky[0]))]
    for radek in radky:
        print(" | ".join(text.ljust(sirka) for text, sirka in zip(radek, sirky)))

    sluzby = [lekar for skupina in rozpis for lekar in skupina]
    print("Počet služeb: " + ", ".join(f"{l} {sluzby.count(l)}" for l in zadani.lekari))
    if zadani.bodovani:
        print(f"Trestné body: {zadani.bodovani.body(rozpis)}")
        for nazev, pocet in zadani.bodovani.rozbor(rozpis).items():
            print(f"  {nazev}: {pocet} × {zadani.bodovani.vahy[nazev]}")

    with open(cesta, "w", encoding="utf-8-sig", newline="") as soubor:
        csv.writer(soubor, delimiter=";").writerows(radky)
    print(f"Uloženo do: {cesta}")


def ukaz_rozpis(slozka, zadani, cislo):
    """Vypíše konkrétní rozpis podle pořadového čísla (příkaz `ukaz` v konzoli)."""
    rozpisy = nacti_rozpisy(slozka, "worker_*.csv")
    if not 1 <= cislo <= len(rozpisy):
        print(f"Rozpis č. {cislo} není, uložených rozpisů je {len(rozpisy)}.")
        return
    vypis(rozpisy[cislo - 1], zadani, slozka / f"rozpis_{cislo}.csv")


def ukaz_nejlepsi(slozka, zadani):
    """Vybere nejlepší rozpis napříč všemi workery ze souborů nejlepsi_*.csv a vypíše ho."""
    if not zadani.bodovani:
        print('Bodování není zapnuté, přidej do zadání "bodovani": {}.')
        return
    rozpisy = nacti_rozpisy(slozka, "nejlepsi_*.csv")
    if not rozpisy:
        print("Zatím nebyl nalezen žádný rozpis.")
        return
    # Porovná průběžně nejlepší rozpisy od všech workerů a vybere ten s nejnižším počtem trestných bodů
    vypis(min(rozpisy, key=zadani.bodovani.body), zadani, slozka / "rozpis_nejlepsi.csv")

def uloz_excel_csv(cesta, rozpis, zadani, nazev_dne):
    """Exportuje celý rozpis do CSV pro Excel (včetně čitelných dat a souhrnu služeb dole)."""
    # Přeskočí původní hlavičku z tabulka() a nahradí ji českými názvy sloupců
    _, *radky = tabulka(rozpis, zadani)
    hlavicka = ["Den"] + [{"den": "Denní služba", "noc": "Noční služba"}[s] for s in zadani.smeny]
    jmena = [l for skupina in rozpis for l in skupina]
    with open(cesta, "w", encoding="utf-8-sig", newline="") as soubor:
        zapis = csv.writer(soubor, delimiter=";")
        zapis.writerow(hlavicka)
        for den, *bunky in radky:
            zapis.writerow([nazev_dne(den), *bunky])
        zapis.writerow([])
        zapis.writerow(["Lékař", "Počet služeb"])
        for l in zadani.lekari:
            zapis.writerow([l, jmena.count(l)])

def uloz_pro_lekare(slozka, rozpis, zadani, nazev_dne, nazev="rozpis"):
    """Vytvoří podsložku a do ní uloží samostatný CSV soubor se službami pro každého lékaře zvlášť."""
    nazvy_smen = {"den": "Denní služba", "noc": "Noční služba"}
    cil = Path(slozka) / f"rozpisy_lekaru_{nazev}"
    cil.mkdir(parents=True, exist_ok=True)
    for lekar in zadani.lekari:
        # Vybere jen ty směny, na kterých tento konkrétní lékař slouží
        radky = [
            [nazev_dne(den), nazvy_smen[smena]]
            for (den, smena), skupina in zip(zadani.sloty, rozpis)
            if lekar in skupina
        ]
        # Odstraní znaky zakázané v názvech souborů na Windows, aby zápis nespadl
        bezpecne = "".join(c for c in lekar if c not in r'\/:*?"<>|') or "lekar"
        with open(cil / f"sluzby_{bezpecne}.csv", "w", encoding="utf-8-sig", newline="") as soubor:
            zapis = csv.writer(soubor, delimiter=";")
            zapis.writerow(["Lékař", lekar])
            zapis.writerow(["Celkem služeb", len(radky)])
            zapis.writerow([])
            zapis.writerow(["Den", "Směna"])
            zapis.writerows(radky)
    return cil