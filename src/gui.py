import io
import tkinter as tk
from contextlib import redirect_stdout
from multiprocessing import cpu_count
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from config import Config
from console import Console
from editor import Editor
from output import nacti_rozpisy, tabulka, uloz_excel_csv, uloz_pro_lekare

# Maximální počet nejlepších rozpisů, mezi kterými lze v GUI listovat
MAX_LISTOVANI = 1000
# Dynamický horní limit procesů podle jader CPU (na Windows je nejvic 61 kvůli limitu OS)
MAX_PROCESU = min(cpu_count(), 61)
DNY = {"Po": "Pondělí", "Ut": "Úterý", "St": "Středa", "Ct": "Čtvrtek",
       "Pa": "Pátek", "So": "Sobota", "Ne": "Neděle"}


def cely_den(den):
    """Převede kód dne z kalendáře (např. 'Po2') na čitelný český název ('Pondělí (2. týden)')."""
    zkratka = den.rstrip("0123456789")
    tyden = den[len(zkratka):]
    nazev = DNY.get(zkratka, zkratka)
    return f"{nazev} ({tyden}. týden)" if tyden else nazev

class Gui:
    """Hlavní okno aplikace (Tkinter) – výběr zadání, režimu, ovládání výpočtu, tabulka rozpisu a exporty."""

    def __init__(self, okno, cesta):
        self.okno = okno
        # Znovu využívá logiku z Console (načtení, validace, spuštění SearchManageru)
        self.console = Console(cesta)
        self.rozpisy, self.index, self.hotovo, self.listovani = [], 0, True, False
        self.editor = None
        okno.title("Plánování služeb lékařů")
        okno.geometry("900x720")
        # Zachytí zavření okna křížkem, aby se čistě ukončily všechny běžící worker procesy
        okno.protocol("WM_DELETE_WINDOW", self.konec)

        # Krok 1: výběr a úprava zadání
        krok1 = self.ramec("1. Oddělení a lékaři")
        self.souhrn = ttk.Label(krok1)
        self.souhrn.pack(side="left")
        ttk.Button(krok1, text="Upravit…", command=self.uprav).pack(side="right")
        ttk.Button(krok1, text="Otevřít jiné…", command=self.otevri).pack(side="right", padx=4)

        # Krok 2: volba režimu vyhledávání a počtu procesů
        krok2 = self.ramec("2. Co chcete najít?")
        self.volba = tk.StringVar(value="nej")
        self.pocet = tk.StringVar(value="100")
        self.sekundy = tk.StringVar(value="60")
        self.vstupni_pole = {}
        for radek, (hodnota, text, pole) in enumerate([
                ("nej", "Nejlepší z tolika rozpisů:", self.pocet),
                ("cas", "Nejlepší, co se najde za tolik sekund:", self.sekundy),
                ("vse", "Spočítat všechny možnosti (může trvat velmi dlouho)", None)]):
            ttk.Radiobutton(krok2, text=text, value=hodnota, variable=self.volba,
                            command=self.obnov_volbu).grid(row=radek, column=0, sticky="w")
            if pole:
                vstup = ttk.Entry(krok2, textvariable=pole, width=8)
                vstup.grid(row=radek, column=1, padx=6)
                self.vstupni_pole[hodnota] = vstup
        self.procesu = tk.StringVar(value=str(MAX_PROCESU))
        ttk.Label(krok2, text=f"Počet procesů (1–{MAX_PROCESU}):").grid(row=0, column=2, padx=(60, 4))
        ttk.Spinbox(krok2, textvariable=self.procesu, from_=1, to=MAX_PROCESU, width=5).grid(row=0, column=3)

        # Krok 3: tlačítka pro spuštění, pauzu, zastavení a detail stavu procesů
        krok3 = self.ramec("3. Hledání")
        tlacitka = ttk.Frame(krok3)
        tlacitka.pack(fill="x")
        self.hledat = ttk.Button(tlacitka, text="▶ Hledat rozpisy", command=self.start)
        self.pauza = ttk.Button(tlacitka, text="Pozastavit", command=self.prepni_pauzu)
        self.zastav = ttk.Button(tlacitka, text="Zastavit", command=self.zastavit)
        self.podrobnosti = ttk.Button(tlacitka, text="Podrobnosti", command=self.ukaz_podrobnosti)
        for tlacitko in (self.hledat, self.pauza, self.zastav, self.podrobnosti):
            tlacitko.pack(side="left", padx=(0, 6))
        self.zprava = ttk.Label(krok3, wraplength=850, font=("", 11, "bold"))
        self.zprava.pack(anchor="w", pady=(8, 0))

        # Dolní část: tabulka s nalezeným rozpisem, listování a tlačítka pro export
        vysledek = self.ramec("Rozpis služeb", True)
        lista = ttk.Frame(vysledek)
        lista.pack(fill="x", pady=(0, 4))
        self.ktery = ttk.Label(lista)
        self.ktery.pack(side="left")
        self.ulozit = ttk.Button(lista, text="Export celého rozpisu", command=self.stahnout)
        self.pro_lekare = ttk.Button(lista, text="Export pro jednotlivé lékaře", command=self.stahnout_pro_lekare)
        self.dalsi = ttk.Button(lista, text="Zobrazit další rozpisy", command=self.ukaz_dalsi)
        self.predchozi = ttk.Button(lista, text="◀ Předchozí", command=lambda: self.listuj(-1))
        self.nasledujici = ttk.Button(lista, text="Další ▶", command=lambda: self.listuj(1))
        self.sluzby = ttk.Label(vysledek, wraplength=850)
        self.sluzby.pack(side="bottom", anchor="w", pady=(4, 0))
        self.tabulka = ttk.Treeview(vysledek, show="headings", columns=("den", "a", "b"))
        posuvnik = ttk.Scrollbar(vysledek, command=self.tabulka.yview)
        self.tabulka.configure(yscrollcommand=posuvnik.set)
        posuvnik.pack(side="right", fill="y")
        self.tabulka.pack(fill="both", expand=True)

        self.obnov_volbu()
        self.obnov_souhrn()
        # Spustí pravidelné sledování stavu výpočtu (každých 500 ms)
        self.sleduj()

    def ramec(self, nazev, roztahnout=False):
        """Pomocná metoda pro vytvoření pojmenovaného rámečku (LabelFrame)."""
        ramec = ttk.LabelFrame(self.okno, text=nazev, padding=8)
        ramec.pack(fill="both" if roztahnout else "x", expand=roztahnout, padx=8, pady=4)
        return ramec

    def obnov_volbu(self):
        """Povolí textové pole jen u aktuálně vybraného režimu vyhledávání."""
        aktivni = self.volba.get()
        for hodnota, vstup in self.vstupni_pole.items():
            vstup.configure(state="normal" if hodnota == aktivni else "disabled")

    def obnov_souhrn(self):
        """Zobrazí název aktuálního zadání a počet lékařů/dnů (nebo upozorní na chybu v souboru)."""
        try:
            config = Config(self.console.cesta)
            text = f"{self.console.cesta.stem}: lékařů: {len(config.lekari)}, dnů: {len(config.dny)}"
        except (OSError, ValueError, KeyError, TypeError):
            text = f"{self.console.cesta.name}: zadání má chybu, klikněte na Upravit."
        self.souhrn.configure(text=text)

    def pouzij(self, cesta):
        """Nastaví vybraný soubor jako aktivní zadání a obnoví souhrn."""
        self.console.cesta = Path(cesta)
        self.obnov_souhrn()

    def otevri(self):
        """Otevře dialog pro výběr jiného JSON souboru se zadáním."""
        cesta = filedialog.askopenfilename(filetypes=[("Zadání", "*.json")],
                                           initialdir=self.console.cesta.parent)
        if cesta:
            self.pouzij(cesta)

    def uprav(self):
        """Otevře okno editoru (pokud už existuje, jen ho přenese do popředí)."""
        if self.editor and self.editor.okno.winfo_exists():
            self.editor.okno.lift()
            return
        self.editor = Editor(self.okno, self.console.cesta, self.pouzij)

    def zachyt(self, akce):
        """Zachytí text vypsaný do stdout (print) při zavolání `akce` a vrátí ho jako řetězec."""
        vystup = io.StringIO()
        with redirect_stdout(vystup):
            akce()
        return vystup.getvalue().strip()

    def start(self):
        """Ověří zadané parametry, ukončí případný předchozí výpočet a spustí nové hledání."""
        volba = self.volba.get()
        pole = {"nej": self.pocet, "cas": self.sekundy}.get(volba)
        if pole and (not pole.get().isdecimal() or int(pole.get()) <= 0):
            messagebox.showerror("Chyba", "Zadejte kladné celé číslo.")
            return
        procesu = self.procesu.get()
        if not procesu.isdecimal() or not 1 <= int(procesu) <= MAX_PROCESU:
            messagebox.showerror("Chyba", f"Počet procesů musí být číslo od 1 do {MAX_PROCESU}.")
            return
        self.console.procesu = int(procesu)
        parametry = [] if volba == "vse" else ["limit" if volba == "nej" else "timeout", pole.get()]
        # Před novým spuštěním čistě ukončí případný předchozí výpočet
        if self.console.vypocet:
            self.console.vypocet.ukonci()
            self.console.vypocet = None
        self.rozpisy = []
        self.zobraz()
        self.zprava.configure(text="Připravuji hledání…")
        # Vynutí okamžité překreslení hlášky, než se spustí příprava workerů
        self.okno.update()
        hlaseni = self.zachyt(lambda: self.console.start(parametry))
        if self.console.vypocet:
            self.hotovo = False
        else:
            self.zprava.configure(text=hlaseni)

    def prepni_pauzu(self):
        """Přepíná mezi pozastavením a pokračováním běžícího výpočtu."""
        vypocet = self.console.vypocet
        vypocet.pauza() if vypocet.bezi.is_set() else vypocet.resume()

    def zastavit(self):
        """Pošle manažeru požadavek na zastavení výpočtu."""
        self.console.vypocet.zastav()

    def ukaz_podrobnosti(self):
        """Zobrazí dialog s podrobným stavem každého worker procesu."""
        messagebox.showinfo("Stav jednotlivých procesů", self.zachyt(self.console.vypocet.stav))

    def sleduj(self):
        """Každých 500 ms aktualizuje tlačítka a stav výpočtu; po dokončení načte a zobrazí výsledky."""
        vypocet = self.console.vypocet
        bezi = bool(vypocet) and vypocet.pracuje()
        self.hledat.configure(text="↻ Hledat znovu" if vypocet else "▶ Hledat rozpisy")
        self.pauza.configure(state="normal" if bezi else "disabled",
                             text="Pokračovat" if bezi and not vypocet.bezi.is_set() else "Pozastavit")
        self.zastav.configure(state="normal" if bezi else "disabled")
        self.podrobnosti.configure(state="normal" if vypocet else "disabled")
        if vypocet and not self.hotovo:
            # Formátování velkého čísla s mezerou jako oddělovačem tisíců (např. "4 066 278")
            nalezeno = f"{sum(vypocet.pocty):,}".replace(",", " ")
            if bezi:
                slovo = "Hledám…" if vypocet.bezi.is_set() else "Pozastaveno."
                self.zprava.configure(text=f"{slovo} Zatím nalezeno rozpisů: {nalezeno}")
            else:
                # Všechny workery skončily -> jednou vyhodnotí důvod konce, zaloguje ho a načte výsledky
                self.hotovo = True
                celkem = sum(vypocet.pocty)
                if any(p.exitcode != 0 for p in vypocet.procesy):
                    text = f"Při hledání nastala chyba, výsledek není úplný. Nalezeno: {nalezeno}"
                elif vypocet.zastaveno:
                    text = (f"Zastaveno. Nalezeno rozpisů: {nalezeno}."
                            if celkem else "Zastaveno. Zatím nebyl nalezen žádný rozpis.")
                elif vypocet.vyprsel:
                    text = (f"Vypršel časový limit. Nalezeno rozpisů: {nalezeno}."
                            if celkem else "Vypršel časový limit. Zatím nebyl nalezen žádný rozpis.")
                elif celkem == 0:
                    text = "Nenašel se žádný rozpis. Zkuste zmírnit pravidla nebo přidat lékaře."
                elif vypocet.zbyva is not None and vypocet.zbyva.value == 0:
                    text = f"Hotovo. Nalezeno rozpisů: {nalezeno}, níže je nejlepší."
                else:
                    text = f"Hotovo. Nalezeno celkem rozpisů: {nalezeno}."
                self.zprava.configure(text=text)
                vypocet.log.info("výsledek: %s", text)
                self.nacti_vysledky()
        # Naplánuje další kontrolu za 500 ms bez blokování GUI smyčky
        self.okno.after(500, self.sleduj)

    def nacti_vysledky(self):
        """Načte Top 1 000 rozpisů ze všech workerů, globálně je seřadí podle kvality a zobrazí nejlepší."""
        slozka, config = self.console.vypocet.slozka, self.console.vypocet.config
        rozpisy = nacti_rozpisy(slozka, "worker_*.csv") or nacti_rozpisy(slozka, "nejlepsi_*.csv")
        if config.bodovani:
            rozpisy.sort(key=config.bodovani.body)
        self.rozpisy = rozpisy[:MAX_LISTOVANI]
        self.index, self.listovani = 0, False
        self.zobraz()

    def ukaz_dalsi(self):
        """Zapne režim listování a přejde na druhý nejlepší rozpis."""
        self.listovani = True
        self.listuj(1)

    def listuj(self, krok):
        """Posune se na předchozí (-1) nebo další (+1) rozpis (cyklicky přes modulo)."""
        if self.rozpisy:
            self.index = (self.index + krok) % len(self.rozpisy)
            self.zobraz()

    def stahnout(self):
        """Uloží aktuálně zobrazený rozpis do jednoho CSV souboru pro Excel."""
        if not self.rozpisy:
            return
        cesta = filedialog.asksaveasfilename(
            parent=self.okno,
            defaultextension=".csv",
            filetypes=[("Tabulka pro Excel (CSV)", "*.csv")],
            initialfile=f"rozpis_{self.console.cesta.stem}.csv",
        )
        if not cesta:
            return
        config = self.console.vypocet.config
        try:
            uloz_excel_csv(cesta, self.rozpisy[self.index], config,
                           lambda den: self.nazev_dne(den, config))
        except OSError as chyba:
            messagebox.showerror("Chyba při ukládání", str(chyba), parent=self.okno)
            return
        messagebox.showinfo("Uloženo", f"Rozpis byl uložen do:\n{cesta}", parent=self.okno)

    def stahnout_pro_lekare(self):
        """Uloží do zvolené složky samostatný CSV soubor se službami pro každého lékaře."""
        if not self.rozpisy:
            return
        slozka = filedialog.askdirectory(parent=self.okno, title="Kam vytvořit složku s rozpisy lékařů?")
        if not slozka:
            return
        config = self.console.vypocet.config
        try:
            cil = uloz_pro_lekare(slozka, self.rozpisy[self.index], config,
                                  lambda den: self.nazev_dne(den, config),
                                  self.console.cesta.stem)
        except OSError as chyba:
            messagebox.showerror("Chyba při ukládání", str(chyba), parent=self.okno)
            return
        messagebox.showinfo("Uloženo",
                            f"Vytvořeno {len(config.lekari)} souborů ve složce:\n{cil}",
                            parent=self.okno)

    def zobraz(self):
        """Vykreslí aktuální rozpis do tabulky Treeview a aktualizuje lištu s tlačítky a počty služeb."""
        self.tabulka.delete(*self.tabulka.get_children())
        # Skryje tlačítka lišty a níže zobrazí jen ta, která dávají v aktuálním stavu smysl
        for tlacitko in (self.ulozit, self.pro_lekare, self.dalsi, self.predchozi, self.nasledujici):
            tlacitko.pack_forget()
        self.ktery.configure(text="")
        self.sluzby.configure(text="")
        if not self.rozpisy:
            return
        config = self.console.vypocet.config
        rozpis = self.rozpisy[self.index]
        _, *radky = tabulka(rozpis, config)
        nazvy = ["Den"] + [{"den": "Denní služba", "noc": "Noční služba"}[s] for s in config.smeny]
        self.tabulka.configure(columns=nazvy)
        for i, nazev in enumerate(nazvy):
            self.tabulka.heading(nazev, text=nazev)
            self.tabulka.column(nazev, width=180 if i == 0 else 320, stretch=True)
        for den, *bunky in radky:
            self.tabulka.insert("", "end", values=[self.nazev_dne(den, config), *bunky])
        self.ulozit.pack(side="right")
        self.pro_lekare.pack(side="right", padx=(0, 6))
        if not self.listovani:
            self.ktery.configure(text="Nejlepší nalezený rozpis" if config.bodovani else "Nalezený rozpis")
            if len(self.rozpisy) > 1:
                self.dalsi.pack(side="right", padx=(0, 6))
        else:
            self.ktery.configure(text=f"Rozpis {self.index + 1} z {len(self.rozpisy)}")
            self.nasledujici.pack(side="right", padx=(0, 6))
            self.predchozi.pack(side="right", padx=(0, 2))
        jmena = [l for skupina in rozpis for l in skupina]
        self.sluzby.configure(text="Počet služeb: " + ",  ".join(f"{l} {jmena.count(l)}" for l in config.lekari))

    def nazev_dne(self, den, config):
        """Vrátí formátovaný název dne (u měsíce s reálným datem, např. 'Úterý 1. 12.')."""
        datum = config.kalendar.datum.get(den)
        if not datum:
            return cely_den(den)
        return f"{DNY[den.rstrip('0123456789')]} {datum.day}. {datum.month}."

    def konec(self):
        """Při zavření okna čistě ukončí běžící výpočet (všechny procesy) a zavře GUI."""
        if self.console.vypocet:
            self.console.vypocet.ukonci()
        self.okno.destroy()


def spust():
    """Vytvoří hlavní okno Tkinteru a spustí hlavní událostní smyčku aplikace."""
    okno = tk.Tk()
    Gui(okno, Path(__file__).parent.parent / "zadani.json")
    okno.mainloop()