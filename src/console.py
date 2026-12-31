from config import Config
from manager import SearchManager
from output import ukaz_nejlepsi, ukaz_rozpis
from solver import Solver

NAPOVEDA = "Příkazy: start [limit N | timeout X], stav, ukaz [číslo], nejlepsi, pauza, resume, restart, konec"


class Console:
    """Řídí spouštění, načítání zadání a ovládání výpočtu (používá ji konzole i GUI)."""

    def __init__(self, cesta):
        self.cesta = cesta      # cesta k aktuálnímu JSON zadání
        self.vypocet = None     # běžící nebo dokončený SearchManager (před startem None)
        self.nastaveni = {}     # zapamatovaný režim (limit/timeout) pro případný restart
        self.procesu = None     # počet procesů (None = výchozí cpu_count)

    def run(self):
        """Hlavní interaktivní smyčka konzolové verze."""
        print(NAPOVEDA)
        while True:
            try:
                # Rozdělí vstup na první slovo (prikaz) a zbytek (parametry); prázdný Enter dá [""] místo chyby
                prikaz, *parametry = input("> ").lower().split() or [""]
            except (EOFError, KeyboardInterrupt):
                # Při Ctrl+C nebo ukončení vstupu čistě skončíme smyčku místo pádu
                prikaz, parametry = "konec", []
            if prikaz == "konec":
                break
            self.proved(prikaz, parametry)
        # Před ukončením programu vždy zastavíme a uklidíme všechny pracovní procesy
        if self.vypocet:
            self.vypocet.ukonci()

    def proved(self, prikaz, parametry):
        """Rozpozná zadaný příkaz a zavolá odpovídající akci."""
        if prikaz == "start" and self.vypocet is None:
            self.start(parametry)
        elif prikaz == "start":
            print("Výpočet už existuje, použij restart.")
        elif self.vypocet is None:
            # Všechny další příkazy vyžadují existující výpočet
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
        """Načte JSON, spustí předběžnou kontrolu řešitelnosti a vrátí Config (nebo None při chybě)."""
        try:
            config = Config(self.cesta)
            problem = Solver(config).zkontroluj_predem()
        except (OSError, ValueError, KeyError, TypeError) as chyba:
            print(f"Chyba v {self.cesta.name}: {type(chyba).__name__}: {chyba}")
            return None
        # Pokud předběžná kontrola zjistí, že rozpis nemůže existovat, procesy se vůbec nespouští
        if problem:
            print(f"Rozpis neexistuje, výpočet se nespustí. {problem}")
            return None
        if config.bez_ochrany:
            print("POZOR: ochrana odpočinku je vypnutá, rozpisy mohou porušovat zákon.")
        elif config.max_tydne is None:
            print("POZOR: týdenní limit služeb je vypnutý, rozpisy mohou porušovat zákon.")
        return config

    def start(self, parametry):
        """Zpracuje režim (bez omezení / limit N / timeout X) a spustí SearchManager."""
        try:
            self.nastaveni = {}
            if parametry:
                # Pokud uživatel nezadal přesně 2 parametry, rozbalení samo vyhodí ValueError
                rezim, hodnota = parametry
                if rezim not in ("limit", "timeout") or int(hodnota) <= 0:
                    raise ValueError
                self.nastaveni[rezim] = int(hodnota)
        except ValueError:
            print("Použití: start, start limit 100, start timeout 10")
            return
        config = self.nacti()
        if config:
            # **self.nastaveni předá buď nic, limit=N, nebo timeout=X
            self.vypocet = SearchManager(config, self.cesta, procesu=self.procesu, **self.nastaveni)

    def restart(self):
        """Znovu načte zadání, ukončí starý výpočet a spustí nový se stejným režimem."""
        # Nové zadání načítáme PŘED ukončením starého
        config = self.nacti()
        if config:
            self.vypocet.log.info("restart")
            self.vypocet.ukonci()
            self.vypocet = SearchManager(config, self.cesta, procesu=self.procesu, **self.nastaveni)

    def ukaz(self, parametry):
        """Zobrazí v konzoli i-tý uložený rozpis (výchozí 1.) po skončení výpočtu."""
        if self.vypocet.pracuje():
            print("Rozpis jde zobrazit až po skončení výpočtu (počkej, nebo použij start limit N).")
        elif parametry and not parametry[0].isdecimal():
            print("Použití: ukaz nebo ukaz 3")
        else:
            cislo = int(parametry[0]) if parametry else 1
            ukaz_rozpis(self.vypocet.slozka, self.vypocet.config, cislo)

    def nejlepsi(self):
        """Zobrazí nejlepší nalezený rozpis (lze i během pauzy nebo po skončení)."""
        if self.vypocet.bezi.is_set() and self.vypocet.pracuje():
            print("Nejdřív zadej pauza, nebo počkej na konec výpočtu.")
        else:
            ukaz_nejlepsi(self.vypocet.slozka, self.vypocet.config)