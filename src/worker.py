import csv
import heapq
import time

from logger import zaloz_log, zavri_log
from output import zapis_rozpis
from solver import Solver

KROKU = 1000
INTERVAL_LOGU = 5
VZOREK = 1000


class Worker:
    def __init__(self, config, cislo, ulohy, pocty, bezi, stop, zbyva, slozka):
        self.config = config
        self.cislo = cislo
        self.ulohy = ulohy
        self.pocty = pocty
        self.bezi = bezi
        self.stop = stop
        self.zbyva = zbyva
        self.slozka = slozka
        self.celkem = 0
        self.uzly = 0
        self.nejlepsi = None
        self.top = []
        self.zastavit = False

    def run(self):
        self.log = zaloz_log(self.slozka / f"worker_{self.cislo}.log")
        self.log.info("worker %s spuštěn", self.cislo)
        try:
            self.prohledej()
        except Exception:
            self.log.exception("worker %s spadl", self.cislo)
            raise
        finally:
            self.log.info("worker %s končí, nalezeno %s", self.cislo, self.pocty[self.cislo])
            zavri_log(self.log)

    def prohledej(self):
        self.posledni_zapis = time.monotonic()
        solver = Solver(self.config)
        try:
            for cislo_ulohy, zacatek in iter(self.ulohy.get, None):
                popis = " | ".join("+".join(skupina) for skupina in zacatek)
                self.log.info("úloha %s začíná: %s", cislo_ulohy, popis)
                for reseni in solver.hledej(zacatek, len(self.config.sloty), self.kontrola):
                    if not self.zaber_misto():
                        self.log.info("dosažen limit během úlohy %s", cislo_ulohy)
                        return
                    self.uloz(reseni)
                self.pocty[self.cislo] = self.celkem
                vysledek = "přerušena" if self.stop.is_set() else "hotová"
                self.log.info("úloha %s %s, rozpisů celkem %s", cislo_ulohy, vysledek, self.celkem)
                if self.stop.is_set():
                    break
        finally:
            self.zapis_top()

    def kontrola(self):
        self.uzly += 1
        if self.uzly % KROKU == 0:
            self.pocty[self.cislo] = self.celkem
            if not self.bezi.is_set():
                self.log.info("pozastaven, uzlů %s, rozpisů %s", self.uzly, self.celkem)
                self.bezi.wait()
                self.log.info("pokračuje")
            self.zastavit = self.stop.is_set()
            if time.monotonic() - self.posledni_zapis >= INTERVAL_LOGU:
                self.log.info("průběh: uzlů %s, rozpisů %s", self.uzly, self.celkem)
                self.posledni_zapis = time.monotonic()
        return self.zastavit

    def zaber_misto(self):
        if self.zbyva is None:
            return True
        with self.zbyva.get_lock():
            if self.zbyva.value == 0:
                self.pocty[self.cislo] = self.celkem
                return False
            self.zbyva.value -= 1
            if self.zbyva.value == 0:
                self.stop.set()
        return True

    def uloz(self, reseni):
        self.celkem += 1
        if self.config.bodovani:
            body = self.config.bodovani.body(reseni)
            if self.nejlepsi is None or body < self.nejlepsi:
                self.nejlepsi = body
                zapis_rozpis(self.slozka / f"nejlepsi_{self.cislo}.csv", self.config, reseni)
            if len(self.top) < VZOREK:
                heapq.heappush(self.top, (-body, self.celkem, reseni))
            elif -body > self.top[0][0]:
                heapq.heapreplace(self.top, (-body, self.celkem, reseni))
        elif len(self.top) < VZOREK:
            self.top.append((0, self.celkem, reseni))

    def zapis_top(self):
        cesta = self.slozka / f"worker_{self.cislo}.csv"
        serazene = sorted(self.top, key=lambda polozka: (-polozka[0], polozka[1]))
        with open(cesta, "w", newline="", encoding="utf-8-sig") as soubor:
            zapis = csv.writer(soubor, delimiter=";")
            zapis.writerow([f"{den} {smena}" for den, smena in self.config.sloty])
            for _, _, reseni in serazene:
                zapis.writerow(["+".join(skupina) for skupina in reseni])