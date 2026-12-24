import csv
import json
import os
import sys
from datetime import datetime
from itertools import combinations
from multiprocessing import Array, Event, Process, Queue, Value, cpu_count
from pathlib import Path
from threading import Timer

from pravidla import REGISTR

CESTA_ZADANI = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).parent.parent / "zadani.json"
KROKU = 20000
VZOREK = 1000


class Zadani:
    def __init__(self, cesta):
        with open(cesta, encoding="utf-8-sig") as soubor:
            data = json.load(soubor)
        self.lekari = data["lekari"]
        if len(set(self.lekari)) != len(self.lekari):
            raise ValueError("lékař je v seznamu dvakrát")
        self.sloty = [(den, smena) for den in data["dny"] for smena in data["smeny"]]
        if not self.lekari or not self.sloty:
            raise ValueError("chybí lékaři, dny nebo směny")
        self.pocet = data.get("pocet_lekaru", 1)
        if not isinstance(self.pocet, int) or not 1 <= self.pocet <= len(self.lekari):
            raise ValueError("pocet_lekaru musí být celé číslo od 1 do počtu lékařů")
        self.pravidla = [
            self.vytvor_pravidlo(i, zapis, data) for i, zapis in enumerate(data["pravidla"], 1)
        ]
        self.neresitelne = self.zkontroluj_predem()

    def zkontroluj_predem(self):
        volni = [{l for l in self.lekari if all(p.dostupny(l, slot) for p in self.pravidla)}
                 for slot in self.sloty]
        for slot, v in zip(self.sloty, volni):
            if len(v) < self.pocet:
                return f"{slot[0]} {slot[1]}: k dispozici {len(v)} lékařů, potřeba {self.pocet}"
        for pravidlo in self.pravidla:
            zprava = pravidlo.kontrola_predem(volni, self.sloty, self.pocet)
            if zprava:
                return zprava

    def vytvor_pravidlo(self, cislo, zapis, data):
        if not isinstance(zapis, dict) or zapis.get("typ") not in REGISTR:
            raise ValueError(f"pravidlo č. {cislo}: chybí nebo je neznámý \"typ\" "
                             f"(možnosti: {', '.join(REGISTR)})")
        parametry = {k: v for k, v in zapis.items() if k != "typ"}
        try:
            pravidlo = REGISTR[zapis["typ"]](**parametry)
            pravidlo.over(self.lekari, data["dny"], data["smeny"])
        except TypeError:
            raise ValueError(f"pravidlo č. {cislo} ({zapis['typ']}): špatné parametry {sorted(parametry)}")
        except ValueError as chyba:
            raise ValueError(f"pravidlo č. {cislo} ({zapis['typ']}): {chyba}")
        return pravidlo

    def zacatky(self, minimum):
        delka = 1
        while True:
            ukoly = list(self.hledej([], delka))
            if len(ukoly) >= minimum or delka == len(self.sloty) or not ukoly:
                return ukoly
            delka += 1

    def hledej(self, rozpis, delka, kontrola=None):
        if kontrola and kontrola():
            return
        if len(rozpis) == delka:
            yield list(rozpis)
            return
        for skupina in combinations(self.lekari, self.pocet):
            if all(p.smi(rozpis, skupina, self.sloty) for p in self.pravidla):
                rozpis.append(skupina)
                yield from self.hledej(rozpis, delka, kontrola)
                rozpis.pop()


def worker(zadani, cislo, ulohy, pocty, bezi, stop, zbyva, slozka):
    celkem = 0
    uzly = 0

    def kontrola():
        nonlocal uzly
        uzly += 1
        if uzly % KROKU == 0:
            pocty[cislo] = celkem
            bezi.wait()
            return stop.is_set()
        return False

    cesta = slozka / f"worker_{cislo}.csv"
    with open(cesta, "w", newline="", encoding="utf-8-sig") as soubor:
        zapis = csv.writer(soubor, delimiter=";")
        zapis.writerow([f"{den} {smena}" for den, smena in zadani.sloty])
        for zacatek in iter(ulohy.get, None):
            for reseni in zadani.hledej(zacatek, len(zadani.sloty), kontrola):
                if zbyva is not None:
                    with zbyva.get_lock():
                        if zbyva.value == 0:
                            pocty[cislo] = celkem
                            return
                        zbyva.value -= 1
                celkem += 1
                if zbyva is not None or celkem <= VZOREK:
                    zapis.writerow(["+".join(skupina) for skupina in reseni])
            if stop.is_set():
                break
            pocty[cislo] = celkem


class Vypocet:
    def __init__(self, zadani, limit=None, timeout=None):
        self.zbyva = None if limit is None else Value("q", limit)
        self.vyprsel = False
        jmeno = f"{datetime.now():%Y%m%d_%H%M%S_%f}_{os.getpid()}"
        self.slozka = Path(__file__).parent.parent / "vysledky" / jmeno
        self.slozka.mkdir(parents=True)
        print(f"Výsledky: {self.slozka}")
        pocet = cpu_count()
        self.ulohy = Queue()
        self.pocty = Array("q", pocet)
        self.bezi = Event()
        self.bezi.set()
        self.stop = Event()
        self.procesy = [
            Process(target=worker, daemon=True,
                    args=(zadani, i, self.ulohy, self.pocty, self.bezi, self.stop, self.zbyva, self.slozka))
            for i in range(pocet)
        ]
        for p in self.procesy:
            p.start()
        for zacatek in zadani.zacatky(20 * pocet):
            self.ulohy.put(zacatek)
        for _ in self.procesy:
            self.ulohy.put(None)
        self.casovac = None
        if timeout is not None:
            self.casovac = Timer(timeout, self.vyprseni)
            self.casovac.daemon = True
            self.casovac.start()

    def vyprseni(self):
        if any(p.is_alive() for p in self.procesy):
            self.vyprsel = True
            self.stop.set()
            self.bezi.set()

    def stav(self):
        if not any(p.is_alive() for p in self.procesy):
            ok = all(p.exitcode == 0 for p in self.procesy)
            popis = "hotovo" if ok else "CHYBA workeru, výsledek není úplný"
            if ok and self.vyprsel:
                popis = "ukončeno timeoutem"
            elif ok and self.zbyva is not None and self.zbyva.value == 0:
                popis = "dosažen limit"
        else:
            popis = "běží" if self.bezi.is_set() else "pozastaveno"
        print(f"Stav: {popis}, nalezeno: {sum(self.pocty)}")
        for i, p in enumerate(self.procesy):
            zije = "aktivní" if p.is_alive() else "skončil"
            print(f"  worker {i}: {self.pocty[i]} ({zije})")

    def ukonci(self):
        if self.casovac:
            self.casovac.cancel()
        self.stop.set()
        self.bezi.set()
        self.ulohy.cancel_join_thread()
        for p in self.procesy:
            p.join(timeout=2)
            if p.is_alive():
                p.terminate()


def nacti():
    try:
        zadani = Zadani(CESTA_ZADANI)
    except (OSError, ValueError, KeyError, TypeError) as chyba:
        print(f"Chyba v {CESTA_ZADANI.name}: {type(chyba).__name__}: {chyba}")
        return None
    if zadani.neresitelne:
        print(f"Rozpis neexistuje, výpočet se nespustí. {zadani.neresitelne}")
        return None
    return zadani


if __name__ == "__main__":
    vypocet = None
    nastaveni = {}
    print("Příkazy: start [limit N | timeout X], stav, pauza, resume, restart, konec")
    while True:
        try:
            prikaz, *parametry = input("> ").lower().split() or [""]
        except (EOFError, KeyboardInterrupt):
            prikaz, parametry = "konec", []
        if prikaz == "konec":
            break
        elif prikaz == "start" and vypocet is None:
            try:
                nastaveni = {}
                if parametry:
                    rezim, hodnota = parametry
                    if rezim not in ("limit", "timeout") or int(hodnota) <= 0:
                        raise ValueError
                    nastaveni[rezim] = int(hodnota)
            except ValueError:
                print("Použití: start, start limit 100, start timeout 10")
                continue
            zadani = nacti()
            if zadani:
                vypocet = Vypocet(zadani, **nastaveni)
        elif prikaz == "start":
            print("Výpočet už existuje, použij restart.")
        elif vypocet is None:
            print("Nejdřív zadej start.")
        elif prikaz == "stav":
            vypocet.stav()
        elif prikaz == "pauza":
            vypocet.bezi.clear()
        elif prikaz == "resume":
            vypocet.bezi.set()
        elif prikaz == "restart":
            zadani = nacti()
            if zadani:
                vypocet.ukonci()
                vypocet = Vypocet(zadani, **nastaveni)
        else:
            print("Neznámý příkaz.")
    if vypocet:
        vypocet.ukonci()
