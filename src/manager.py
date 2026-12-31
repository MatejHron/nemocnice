import os
import shutil
from datetime import datetime
from multiprocessing import Array, Event, Process, Queue, Value, cpu_count
from pathlib import Path
from threading import Timer

from logger import zaloz_log, zavri_log
from solver import Solver
from worker import Worker


class SearchManager:
    """Řídicí třída – spouští a ovládá worker procesy, rozděluje úlohy a hlídá timeout/limit."""

    def __init__(self, config, cesta, limit=None, timeout=None, procesu=None):
        self.config = config
        # Sdílené 64bitové číslo ("q") se zámkem: kolik řešení ještě zbývá najít celkem napříč všemi workery
        self.zbyva = None if limit is None else Value("q", limit)
        self.vyprsel = False
        self.zastaveno = False
        # Unikátní název složky (čas s mikrosekundami + PID) zabrání kolizi při běhu 2 instancí najednou
        jmeno = f"{datetime.now():%Y%m%d_%H%M%S_%f}_{os.getpid()}"
        self.slozka = Path(__file__).parent.parent / "vysledky" / jmeno
        self.slozka.mkdir(parents=True)
        print(f"Výsledky: {self.slozka}")
        # Uloží kopii zadání ke konkrétnímu běhu, aby bylo vždy jasné, z čeho výsledky vznikly
        shutil.copy(cesta, self.slozka / "zadani.json")
        self.log = zaloz_log(self.slozka / "hlavni.log")
        pocet = procesu or cpu_count()
        # IPC fronta, přes kterou Master předává počáteční podúlohy workerům
        self.ulohy = Queue()
        # Sdílené pole 64bitových čísel – každý worker zapisuje svůj počet nalezených řešení na svůj index
        self.pocty = Array("q", pocet)
        # Event pro pauzu/pokračování: nastavený (set) = workery běží, smazaný (clear) = workery čekají
        self.bezi = Event()
        self.bezi.set()
        # Event pro ukončení výpočtu (dosažení limitu, timeout nebo zastavení uživatelem)
        self.stop = Event()
        # Vytvoří N samostatných procesů
        self.procesy = [
            Process(target=Worker(config, i, self.ulohy, self.pocty, self.bezi, self.stop,
                                  self.zbyva, self.slozka).run, daemon=True)
            for i in range(pocet)
        ]
        self.log.info("start: zadání %s, limit %s, timeout %s, procesů %s",
                      cesta.name, limit, timeout, pocet)
        for p in self.procesy:
            p.start()
        # Rozdělí začátek prohledávání
        ukoly = Solver(config).zacatky(20 * pocet)
        self.log.info("práce rozdělena na %s úloh", len(ukoly))
        for ukol in enumerate(ukoly, 1):
            self.ulohy.put(ukol)
        # Pro každý proces vloží na konec fronty None
        for _ in self.procesy:
            self.ulohy.put(None)
        self.casovac = None
        if timeout is not None:
            # Časovač na pozadí po X sekundách automaticky zavolá self.vyprseni
            self.casovac = Timer(timeout, self.vyprseni)
            self.casovac.daemon = True
            self.casovac.start()

    def pracuje(self):
        """Vrátí True, pokud ještě běží alespoň jeden worker proces."""
        return any(p.is_alive() for p in self.procesy)

    def vyprseni(self):
        """Zavolá se po vypršení timeoutu – zastaví všechny workery."""
        if self.pracuje():
            self.vyprsel = True
            self.log.info("vypršel timeout")
            self.stop.set()
            # Probudí případně pozastavené workery, aby si všimli self.stop a čistě skončili
            self.bezi.set()

    def pauza(self):
        """Pozastaví všechny workery (zablokují se na self.bezi.wait())."""
        self.log.info("pauza")
        self.bezi.clear()

    def resume(self):
        """Obnoví pozastavené workery."""
        self.log.info("resume")
        self.bezi.set()

    def zastav(self):
        """Zastaví výpočet na žádost uživatele a zruší případný časovač."""
        if self.casovac:
            self.casovac.cancel()
        self.zastaveno = True
        self.log.info("zastaveno uživatelem")
        self.stop.set()
        # Probudí workery i z pauzy, aby mohli dopsat výsledky a skončit
        self.bezi.set()

    def stav(self):
        """Vypíše aktuální stav výpočtu a jednotlivých workerů do konzole."""
        if not self.pracuje():
            # exitcode == 0 znamená, že worker skončil bez chyby
            ok = all(p.exitcode == 0 for p in self.procesy)
            if not ok:
                self.log.error("některý worker spadl, kódy ukončení: %s",
                               [p.exitcode for p in self.procesy])
            popis = "hotovo" if ok else "CHYBA workeru, výsledek není úplný"
            if ok and self.vyprsel:
                popis = "ukončeno timeoutem"
            elif ok and self.zbyva is not None and self.zbyva.value == 0:
                popis = "dosažen limit"
            elif ok and self.zastaveno:
                popis = "zastaveno"
        else:
            popis = "běží" if self.bezi.is_set() else "pozastaveno"
        print(f"Stav: {popis}, nalezeno: {sum(self.pocty)}")
        for i, p in enumerate(self.procesy):
            if not p.is_alive():
                cinnost = "skončil"
            else:
                cinnost = "počítá" if self.bezi.is_set() else "pozastaven"
            print(f"  worker {i}: {cinnost}, nalezeno {self.pocty[i]}")

    def ukonci(self):
        """Čistě ukončí všechny workery (s časem na dopsání dat), případně je ukončí násilím, a zavře log."""
        if self.casovac:
            self.casovac.cancel()
        self.stop.set()
        self.bezi.set()
        # Nečeká na vyprázdnění nevybraných položek ve frontě, aby se hlavní proces nezasekl při ukončení
        self.ulohy.cancel_join_thread()
        for i, p in enumerate(self.procesy):
            # Dá workeru 2 sekundy na dopsání CSV a logu; pokud nereaguje, ukončí ho násilím
            p.join(timeout=2)
            if p.is_alive():
                self.log.warning("worker %s neskončil včas, ukončuji násilím", i)
                p.terminate()
                p.join()
        self.log.info("konec výpočtu: nalezeno %s, kódy ukončení %s",
                      sum(self.pocty), [p.exitcode for p in self.procesy])
        zavri_log(self.log)