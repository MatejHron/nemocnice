import csv
import json
import os
import shutil
import sys
import time
from collections import Counter
from datetime import datetime
from itertools import combinations
from multiprocessing import Array, Event, Process, Queue, Value, cpu_count
from pathlib import Path
from threading import Timer

from bodovani import Bodovani
from pravidla import REGISTR, JednaSluzbaDenne, PoNocniNeDenni
from vystup import ukaz_nejlepsi, ukaz_rozpis, zapis_rozpis
from zaznam import zaloz_log, zavri_log

CESTA_ZADANI = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).parent.parent / "zadani.json"
KROKU = 1000
INTERVAL_LOGU = 5
VZOREK = 1000
SILA_PREFERENCE = 5


class Zadani:
    def __init__(self, cesta):
        with open(cesta, encoding="utf-8-sig") as soubor:
            data = json.load(soubor)
        self.lekari = data["lekari"]
        if len(set(self.lekari)) != len(self.lekari):
            raise ValueError("lékař je v seznamu dvakrát")
        self.smeny = data["smeny"]
        if self.smeny not in (["den", "noc"], ["den"], ["noc"]):
            raise ValueError('smeny musí být ["den", "noc"], ["den"] nebo ["noc"]')
        self.dny, self.vybery = self.kalendar(data["dny"], data.get("tydny", 1))
        self.sloty = [(den, smena) for den in self.dny for smena in self.smeny]
        if not self.lekari or not self.sloty:
            raise ValueError("chybí lékaři, dny nebo směny")
        self.pocet = data.get("pocet_lekaru", 1)
        if not isinstance(self.pocet, int) or not 1 <= self.pocet <= len(self.lekari):
            raise ValueError("pocet_lekaru musí být celé číslo od 1 do počtu lékařů")
        self.pocty = self.pocty_na_sloty(data.get("vyjimky_poctu", []))
        self.poradi = self.poradi_lekaru(data.get("preference", {}))
        self.vyrovnavat = data.get("vyrovnavat_sluzby", False)
        self.bodovani = None
        if "bodovani" in data:
            self.bodovani = Bodovani(data["bodovani"], self.lekari, len(self.smeny), self.sloty,
                                     data.get("preference", {}))
        self.pravidla = [
            self.vytvor_pravidlo(i, zapis) for i, zapis in enumerate(data["pravidla"], 1)
        ]
        self.bez_ochrany = data.get("bez_ochrany_odpocinku") is True
        if not self.bez_ochrany:
            for trida in (JednaSluzbaDenne, PoNocniNeDenni):
                if not any(isinstance(p, trida) for p in self.pravidla):
                    self.pravidla.append(trida())
        self.neresitelne = self.zkontroluj_predem()

    def kalendar(self, nazvy, tydny):
        if not isinstance(tydny, int) or tydny < 1:
            raise ValueError("tydny musí být celé číslo od 1")
        dny, vybery = [], {}
        for tyden in range(1, tydny + 1):
            for nazev in nazvy:
                den = nazev if tydny == 1 else f"{nazev}{tyden}"
                dny.append(den)
                for klic in {den, nazev, f"T{tyden}"}:
                    vybery.setdefault(klic, []).append(den)
        return dny, vybery

    def rozbal_dny(self, vyber):
        if not isinstance(vyber, list):
            raise ValueError("dny musí být seznam, například [\"Po\", \"T2\"]")
        return [den for polozka in vyber for den in self.vybery.get(polozka, [polozka])]

    def pocty_na_sloty(self, vyjimky):
        pocty = [self.pocet] * len(self.sloty)
        for vyjimka in vyjimky:
            if not isinstance(vyjimka, dict):
                raise ValueError("každá výjimka počtu musí být objekt")
            dny = set(self.rozbal_dny(vyjimka.get("dny", self.dny)))
            smena, pocet = vyjimka.get("smena"), vyjimka["pocet"]
            if dny - set(self.dny) or smena not in [None, *self.smeny]:
                raise ValueError(f"výjimka počtu má neznámý den nebo směnu: {vyjimka}")
            if not isinstance(pocet, int) or not 1 <= pocet <= len(self.lekari):
                raise ValueError("pocet ve výjimce musí být od 1 do počtu lékařů")
            for i, (den, s) in enumerate(self.sloty):
                if den in dny and smena in (None, s):
                    pocty[i] = pocet
        return pocty

    def poradi_lekaru(self, preference):
        for lekar, smena in preference.items():
            if lekar not in self.lekari or smena not in self.smeny:
                raise ValueError(f"neznámá preference: {lekar} {smena}")

        def vaha(lekar, smena):
            if lekar not in preference:
                return 1
            return 0 if preference[lekar] == smena else 2

        self.vahy = {s: {l: vaha(l, s) for l in self.lekari} for s in self.smeny}
        return {s: sorted(self.lekari, key=self.vahy[s].get) for s in self.smeny}

    def kandidati(self, rozpis):
        smena = self.sloty[len(rozpis)][1]
        if not self.vyrovnavat:
            return self.poradi[smena]
        sluzby = Counter(l for skupina in rozpis for l in skupina)
        vahy = self.vahy[smena]
        return sorted(self.lekari, key=lambda l: sluzby[l] + SILA_PREFERENCE * vahy[l])

    def zkontroluj_predem(self):
        volni = [{l for l in self.lekari if all(p.dostupny(l, slot) for p in self.pravidla)}
                 for slot in self.sloty]
        for slot, v, pocet in zip(self.sloty, volni, self.pocty):
            if len(v) < pocet:
                return f"{slot[0]} {slot[1]}: k dispozici {len(v)} lékařů, potřeba {pocet}"
        for pravidlo in self.pravidla:
            zprava = pravidlo.kontrola_predem(volni, self.sloty, self.pocty)
            if zprava:
                return zprava

    def vytvor_pravidlo(self, cislo, zapis):
        if not isinstance(zapis, dict) or zapis.get("typ") not in REGISTR:
            raise ValueError(f"pravidlo č. {cislo}: chybí nebo je neznámý \"typ\" "
                             f"(možnosti: {', '.join(REGISTR)})")
        parametry = {k: v for k, v in zapis.items() if k != "typ"}
        try:
            if parametry.get("dny") is not None:
                parametry["dny"] = self.rozbal_dny(parametry["dny"])
            pravidlo = REGISTR[zapis["typ"]](**parametry)
            pravidlo.over(self.lekari, self.dny, self.smeny)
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
        for skupina in combinations(self.kandidati(rozpis), self.pocty[len(rozpis)]):
            if all(p.smi(rozpis, skupina, self.sloty) for p in self.pravidla):
                rozpis.append(skupina)
                yield from self.hledej(rozpis, delka, kontrola)
                rozpis.pop()


def worker(zadani, cislo, ulohy, pocty, bezi, stop, zbyva, slozka):
    log = zaloz_log(slozka / f"worker_{cislo}.log")
    log.info("worker %s spuštěn", cislo)
    try:
        prohledej(log, zadani, cislo, ulohy, pocty, bezi, stop, zbyva, slozka)
    except Exception:
        log.exception("worker %s spadl", cislo)
        raise
    finally:
        log.info("worker %s končí, nalezeno %s", cislo, pocty[cislo])
        zavri_log(log)


def prohledej(log, zadani, cislo, ulohy, pocty, bezi, stop, zbyva, slozka):
    celkem = 0
    posledni_zapis = time.monotonic()
    uzly = 0
    nejlepsi = None
    zastavit = False

    def kontrola():
        nonlocal uzly, zastavit, posledni_zapis
        uzly += 1
        if uzly % KROKU == 0:
            pocty[cislo] = celkem
            if not bezi.is_set():
                log.info("pozastaven, uzlů %s, rozpisů %s", uzly, celkem)
                bezi.wait()
                log.info("pokračuje")
            zastavit = stop.is_set()
            if time.monotonic() - posledni_zapis >= INTERVAL_LOGU:
                log.info("průběh: uzlů %s, rozpisů %s", uzly, celkem)
                posledni_zapis = time.monotonic()
        return zastavit

    cesta = slozka / f"worker_{cislo}.csv"
    with open(cesta, "w", newline="", encoding="utf-8-sig") as soubor:
        zapis = csv.writer(soubor, delimiter=";")
        zapis.writerow([f"{den} {smena}" for den, smena in zadani.sloty])
        for cislo_ulohy, zacatek in iter(ulohy.get, None):
            popis = " | ".join("+".join(skupina) for skupina in zacatek)
            log.info("úloha %s začíná: %s", cislo_ulohy, popis)
            for reseni in zadani.hledej(zacatek, len(zadani.sloty), kontrola):
                if zbyva is not None:
                    with zbyva.get_lock():
                        if zbyva.value == 0:
                            pocty[cislo] = celkem
                            log.info("dosažen limit během úlohy %s", cislo_ulohy)
                            return
                        zbyva.value -= 1
                celkem += 1
                if zbyva is not None or celkem <= VZOREK:
                    zapis.writerow(["+".join(skupina) for skupina in reseni])
                if zadani.bodovani:
                    body = zadani.bodovani.body(reseni)
                    if nejlepsi is None or body < nejlepsi:
                        nejlepsi = body
                        zapis_rozpis(slozka / f"nejlepsi_{cislo}.csv", zadani, reseni)
            pocty[cislo] = celkem
            vysledek = "přerušena" if stop.is_set() else "hotová"
            log.info("úloha %s %s, rozpisů celkem %s", cislo_ulohy, vysledek, celkem)
            if stop.is_set():
                break


class Vypocet:
    def __init__(self, zadani, limit=None, timeout=None):
        self.zadani = zadani
        self.zbyva = None if limit is None else Value("q", limit)
        self.vyprsel = False
        jmeno = f"{datetime.now():%Y%m%d_%H%M%S_%f}_{os.getpid()}"
        self.slozka = Path(__file__).parent.parent / "vysledky" / jmeno
        self.slozka.mkdir(parents=True)
        print(f"Výsledky: {self.slozka}")
        shutil.copy(CESTA_ZADANI, self.slozka / "zadani.json")
        self.log = zaloz_log(self.slozka / "hlavni.log")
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
        self.log.info("start: zadání %s, limit %s, timeout %s, procesů %s",
                      CESTA_ZADANI.name, limit, timeout, pocet)
        for p in self.procesy:
            p.start()
        ukoly = zadani.zacatky(20 * pocet)
        self.log.info("práce rozdělena na %s úloh", len(ukoly))
        for ukol in enumerate(ukoly, 1):
            self.ulohy.put(ukol)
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
            self.log.info("vypršel timeout")
            self.stop.set()
            self.bezi.set()

    def pauza(self):
        self.log.info("pauza")
        self.bezi.clear()

    def resume(self):
        self.log.info("resume")
        self.bezi.set()

    def stav(self):
        if not any(p.is_alive() for p in self.procesy):
            ok = all(p.exitcode == 0 for p in self.procesy)
            if not ok:
                self.log.error("některý worker spadl, kódy ukončení: %s",
                               [p.exitcode for p in self.procesy])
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
        for i, p in enumerate(self.procesy):
            p.join(timeout=2)
            if p.is_alive():
                self.log.warning("worker %s neskončil včas, ukončuji násilím", i)
                p.terminate()
                p.join()
        self.log.info("konec výpočtu: nalezeno %s, kódy ukončení %s",
                      sum(self.pocty), [p.exitcode for p in self.procesy])
        zavri_log(self.log)


def nacti():
    try:
        zadani = Zadani(CESTA_ZADANI)
    except (OSError, ValueError, KeyError, TypeError) as chyba:
        print(f"Chyba v {CESTA_ZADANI.name}: {type(chyba).__name__}: {chyba}")
        return None
    if zadani.neresitelne:
        print(f"Rozpis neexistuje, výpočet se nespustí. {zadani.neresitelne}")
        return None
    if zadani.bez_ochrany:
        print("POZOR: ochrana odpočinku je vypnutá, rozpisy mohou porušovat zákon.")
    return zadani


if __name__ == "__main__":
    vypocet = None
    nastaveni = {}
    print("Příkazy: start [limit N | timeout X], stav, ukaz [číslo], nejlepsi, pauza, resume, restart, konec")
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
        elif prikaz == "ukaz":
            if any(p.is_alive() for p in vypocet.procesy):
                print("Rozpis jde zobrazit až po skončení výpočtu (počkej, nebo použij start limit N).")
            elif parametry and not parametry[0].isdecimal():
                print("Použití: ukaz nebo ukaz 3")
            else:
                ukaz_rozpis(vypocet.slozka, vypocet.zadani, int(parametry[0]) if parametry else 1)
        elif prikaz == "nejlepsi":
            if vypocet.bezi.is_set() and any(p.is_alive() for p in vypocet.procesy):
                print("Nejdřív zadej pauza, nebo počkej na konec výpočtu.")
            else:
                ukaz_nejlepsi(vypocet.slozka, vypocet.zadani)
        elif prikaz == "pauza":
            vypocet.pauza()
        elif prikaz == "resume":
            vypocet.resume()
        elif prikaz == "restart":
            zadani = nacti()
            if zadani:
                vypocet.log.info("restart")
                vypocet.ukonci()
                vypocet = Vypocet(zadani, **nastaveni)
        else:
            print("Neznámý příkaz.")
    if vypocet:
        vypocet.ukonci()