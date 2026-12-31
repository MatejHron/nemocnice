from config import Config
from manager import SearchManager
from output import ukaz_nejlepsi, ukaz_rozpis
from solver import Solver

NAPOVEDA = "Příkazy: start [limit N | timeout X], stav, ukaz [číslo], nejlepsi, pauza, resume, restart, konec"


class Console:
    def __init__(self, cesta):
        self.cesta = cesta
        self.vypocet = None
        self.nastaveni = {}
        self.procesu = None

    def run(self):
        print(NAPOVEDA)
        while True:
            try:
                prikaz, *parametry = input("> ").lower().split() or [""]
            except (EOFError, KeyboardInterrupt):
                prikaz, parametry = "konec", []
            if prikaz == "konec":
                break
            self.proved(prikaz, parametry)
        if self.vypocet:
            self.vypocet.ukonci()

    def proved(self, prikaz, parametry):
        if prikaz == "start" and self.vypocet is None:
            self.start(parametry)
        elif prikaz == "start":
            print("Výpočet už existuje, použij restart.")
        elif self.vypocet is None:
            print("Nejdřív zadej start.")
        elif prikaz == "stav":
            self.vypocet.stav()
        elif prikaz == "ukaz":
            self.ukaz(parametry)
        elif prikaz == "nejlepsi":
            self.nejlepsi()
        elif prikaz == "pauza":
            self.vypocet.pauza()
        elif prikaz == "resume":
            self.vypocet.resume()
        elif prikaz == "restart":
            self.restart()
        else:
            print("Neznámý příkaz.")

    def nacti(self):
        try:
            config = Config(self.cesta)
            problem = Solver(config).zkontroluj_predem()
        except (OSError, ValueError, KeyError, TypeError) as chyba:
            print(f"Chyba v {self.cesta.name}: {type(chyba).__name__}: {chyba}")
            return None
        if problem:
            print(f"Rozpis neexistuje, výpočet se nespustí. {problem}")
            return None
        if config.bez_ochrany:
            print("POZOR: ochrana odpočinku je vypnutá, rozpisy mohou porušovat zákon.")
        elif config.max_tydne is None:
            print("POZOR: týdenní limit služeb je vypnutý, rozpisy mohou porušovat zákon.")
        return config

    def start(self, parametry):
        try:
            self.nastaveni = {}
            if parametry:
                rezim, hodnota = parametry
                if rezim not in ("limit", "timeout") or int(hodnota) <= 0:
                    raise ValueError
                self.nastaveni[rezim] = int(hodnota)
        except ValueError:
            print("Použití: start, start limit 100, start timeout 10")
            return
        config = self.nacti()
        if config:
            self.vypocet = SearchManager(config, self.cesta, procesu=self.procesu, **self.nastaveni)

    def restart(self):
        config = self.nacti()
        if config:
            self.vypocet.log.info("restart")
            self.vypocet.ukonci()
            self.vypocet = SearchManager(config, self.cesta, procesu=self.procesu, **self.nastaveni)

    def ukaz(self, parametry):
        if self.vypocet.pracuje():
            print("Rozpis jde zobrazit až po skončení výpočtu (počkej, nebo použij start limit N).")
        elif parametry and not parametry[0].isdecimal():
            print("Použití: ukaz nebo ukaz 3")
        else:
            cislo = int(parametry[0]) if parametry else 1
            ukaz_rozpis(self.vypocet.slozka, self.vypocet.config, cislo)

    def nejlepsi(self):
        if self.vypocet.bezi.is_set() and self.vypocet.pracuje():
            print("Nejdřív zadej pauza, nebo počkej na konec výpočtu.")
        else:
            ukaz_nejlepsi(self.vypocet.slozka, self.vypocet.config)