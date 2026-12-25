import csv


def zapis_rozpis(cesta, zadani, rozpis):
    with open(cesta, "w", encoding="utf-8-sig", newline="") as soubor:
        zapis = csv.writer(soubor, delimiter=";")
        zapis.writerow([f"{den} {smena}" for den, smena in zadani.sloty])
        zapis.writerow(["+".join(skupina) for skupina in rozpis])


def nacti_rozpisy(slozka, vzor):
    rozpisy = []
    for cesta in sorted(slozka.glob(vzor)):
        with open(cesta, encoding="utf-8-sig", newline="") as soubor:
            radky = csv.reader(soubor, delimiter=";")
            next(radky, None)
            rozpisy.extend([tuple(bunka.split("+")) for bunka in radek] for radek in radky)
    return rozpisy


def tabulka(rozpis, zadani):
    radky = [["Den", *zadani.smeny]]
    skupiny = iter(rozpis)
    for den in zadani.dny:
        radky.append([den, *(", ".join(next(skupiny)) for _ in zadani.smeny)])
    return radky


def vypis(rozpis, zadani, cesta):
    radky = tabulka(rozpis, zadani)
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
    rozpisy = nacti_rozpisy(slozka, "worker_*.csv")
    if not 1 <= cislo <= len(rozpisy):
        print(f"Rozpis č. {cislo} není, uložených rozpisů je {len(rozpisy)}.")
        return
    vypis(rozpisy[cislo - 1], zadani, slozka / f"rozpis_{cislo}.csv")


def ukaz_nejlepsi(slozka, zadani):
    if not zadani.bodovani:
        print('Bodování není zapnuté, přidej do zadání "bodovani": {}.')
        return
    rozpisy = nacti_rozpisy(slozka, "nejlepsi_*.csv")
    if not rozpisy:
        print("Zatím nebyl nalezen žádný rozpis.")
        return
    vypis(min(rozpisy, key=zadani.bodovani.body), zadani, slozka / "rozpis_nejlepsi.csv")
