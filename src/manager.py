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
    def __init__(self, config, cesta, limit=None, timeout=None, procesu=None):
        self.config = config
        self.zbyva = None if limit is None else Value("q", limit)
        self.vyprsel = False
        self.zastaveno = False
        jmeno = f"{datetime.now():%Y%m%d_%H%M%S_%f}_{os.getpid()}"
        self.slozka = Path(__file__).parent.parent / "vysledky" / jmeno
        self.slozka.mkdir(parents=True)
        print(f"Výsledky: {self.slozka}")
        shutil.copy(cesta, self.slozka / "zadani.json")
        self.log = zaloz_log(self.slozka / "hlavni.log")
        pocet = procesu or cpu_count()
        self.ulohy = Queue()
        self.pocty = Array("q", pocet)
        self.bezi = Event()
        self.bezi.set()
        self.stop = Event()
        self.procesy = [
            Process(target=Worker(config, i, self.ulohy, self.pocty, self.bezi, self.stop,
                                  self.zbyva, self.slozka).run, daemon=True)
            for i in range(pocet)
        ]
        self.log.info("start: zadání %s, limit %s, timeout %s, procesů %s",
                      cesta.name, limit, timeout, pocet)
        for p in self.procesy:
            p.start()
        ukoly = Solver(config).zacatky(20 * pocet)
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

    def pracuje(self):
        return any(p.is_alive() for p in self.procesy)

    def vyprseni(self):
        if self.pracuje():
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

    def zastav(self):
        if self.casovac:
            self.casovac.cancel()
        self.zastaveno = True
        self.log.info("zastaveno uživatelem")
        self.stop.set()
        self.bezi.set()

    def stav(self):
        if not self.pracuje():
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