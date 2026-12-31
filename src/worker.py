import csv
import heapq
import time

from logger import zaloz_log, zavri_log
from output import zapis_rozpis
from solver import Solver

# Kontrola pauzy/stopu a zápis do sdíleného pole probíhá každých 1 000 uzlů
KROKU = 1000
# Průběžný zápis stavu do logu každých 5 sekund
INTERVAL_LOGU = 5
# Kolik nejlepších rozpisů si každý worker drží v paměti pro zápis do worker_i.csv
VZOREK = 1000


class Worker:
    """Pracovní proces (Worker) – bere podúlohy z fronty, hledá rozpisy přes Solver a ukládá Top 1 000."""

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
        # Halda (heapq) pro udržení až 1 000 nejlepších rozpisů v paměti
        self.top = []
        self.zastavit = False

    def run(self):
        """Vstupní bod procesu: založí vlastní log, spustí prohledávání a v případě pádu zaloguje traceback."""
        self.log = zaloz_log(self.slozka / f"worker_{self.cislo}.log")
        self.log.info("worker %s spuštěn", self.cislo)
        try:
            self.prohledej()
        except Exception:
            # Zaloguje kompletní traceback a výjimku pošle dál, aby proces skončil s nenulovým exitcode
            self.log.exception("worker %s spadl", self.cislo)
            raise
        finally:
            self.log.info("worker %s končí, nalezeno %s", self.cislo, self.pocty[self.cislo])
            zavri_log(self.log)

    def prohledej(self):
        """Čte podúlohy z fronty až do zarážky None, hledá řešení a v bloku finally vždy zapíše Top 1 000."""
        # time.monotonic() je časovač vhodný na měření intervalů (neovlivní ho změna systémového času)
        self.posledni_zapis = time.monotonic()
        solver = Solver(self.config)
        try:
            # iter(self.ulohy.get, None) volá get() pořád dokola, dokud z fronty nevytáhne None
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
            # Zapíše nejlepší nalezené rozpisy do CSV i při předčasném ukončení (limit, timeout, stop)
            self.zapis_top()

    def kontrola(self):
        """Callback volaný ze Solveru: obsluhuje pauzu, průběžný log a vrací True, když má výpočet skončit."""
        self.uzly += 1
        if self.uzly % KROKU == 0:
            self.pocty[self.cislo] = self.celkem
            # Pokud je zapnutá pauza (bezi je smazaný), proces zde uspí a čeká na resume()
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
        """V režimu limit N atomicky pod zámkem odečte 1 ze sdíleného počítadla self.zbyva."""
        if self.zbyva is None:
            return True
        # Zámek zabrání souběhu (race condition), aby dva workery nepřekročily celkový limit N
        with self.zbyva.get_lock():
            if self.zbyva.value == 0:
                self.pocty[self.cislo] = self.celkem
                return False
            self.zbyva.value -= 1
            # Jakmile je limit vyčerpán, zastaví všechny ostatní workery
            if self.zbyva.value == 0:
                self.stop.set()
        return True

    def uloz(self, reseni):
        """Oboduje nalezený rozpis, uloží průběžně nejlepší do CSV a udržuje haldu Top 1 000 v paměti."""
        self.celkem += 1
        if self.config.bodovani:
            body = self.config.bodovani.body(reseni)
            # Menší počet trestných bodů = lepší rozpis
            if self.nejlepsi is None or body < self.nejlepsi:
                self.nejlepsi = body
                zapis_rozpis(self.slozka / f"nejlepsi_{self.cislo}.csv", self.config, reseni)
            # heapq je min-heap; uložením -body je na vrcholu self.top[0] vždy NEJHORŠÍ rozpis z Top 1 000
            if len(self.top) < VZOREK:
                heapq.heappush(self.top, (-body, self.celkem, reseni))
            elif -body > self.top[0][0]:
                # Nový rozpis je lepší než nejhorší v Top 1 000 -> nahradí ho v čase O(log N)
                heapq.heapreplace(self.top, (-body, self.celkem, reseni))
        elif len(self.top) < VZOREK:
            self.top.append((0, self.celkem, reseni))

    def zapis_top(self):
        """Seřadí Top 1 000 rozpisů od nejlepšího a zapíše je do souboru worker_i.csv."""
        cesta = self.slozka / f"worker_{self.cislo}.csv"
        # -polozka[0] vrátí původní trestné body (vzestupně = nejlepší první), polozka[1] je pořadí nálezu
        serazene = sorted(self.top, key=lambda polozka: (-polozka[0], polozka[1]))
        with open(cesta, "w", newline="", encoding="utf-8-sig") as soubor:
            zapis = csv.writer(soubor, delimiter=";")
            zapis.writerow([f"{den} {smena}" for den, smena in self.config.sloty])
            for _, _, reseni in serazene:
                zapis.writerow(["+".join(skupina) for skupina in reseni])