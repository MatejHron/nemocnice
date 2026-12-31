import json
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from config import Config
from editor_karta import KartaLekare
from editor_oddeleni import OddeleniZalozka, TYDEN
from solver import Solver


class Editor:
    """Okno pro grafickou úpravu zadání nemocnice (levý seznam lékařů + dvě záložky)."""

    def __init__(self, rodic, cesta, po_ulozeni):
        self.cesta = Path(cesta)
        self.slozka_vychozi = self.cesta.parent
        # Callback z hlavního GUI, který se zavolá po uložení (načte uložený soubor v hlavním okně)
        self.po_ulozeni = po_ulozeni
        # Vedlejší okno nad hlavním GUI (v Tkinteru smí být jen jedno hlavní tk.Tk())
        self.okno = tk.Toplevel(rodic)
        self.okno.title(f"Úprava zadání – {self.cesta.name}")
        # Klávesová zkratka Ctrl+S pro rychlé uložení
        self.okno.bind("<Control-s>", lambda _: self.uloz_primo())
        self.okno.geometry("1060x760")
        self.okno.minsize(940, 640)

        self.vytvor_levy_panel()
        # Notebook zajišťuje přepínání mezi záložkami Karta lékaře a Oddělení a období
        self.zalozky = ttk.Notebook(self.okno)
        self.zalozky.pack(side="left", fill="both", expand=True, padx=(0, 8), pady=8)

        # Tkinter neumí scrollovat samotný Frame, proto je karta vložená do Canvasu s posuvníkem
        karta_obal = ttk.Frame(self.zalozky)
        self.karta_canvas = tk.Canvas(karta_obal, highlightthickness=0)
        karta_scroll = ttk.Scrollbar(karta_obal, orient="vertical", command=self.karta_canvas.yview)
        karta_ramec = ttk.Frame(self.karta_canvas, padding=10)
        karta_okno = self.karta_canvas.create_window((0, 0), window=karta_ramec, anchor="nw")
        self.karta_canvas.configure(yscrollcommand=karta_scroll.set)
        # Při změně obsahu karty přepočítá oblast, přes kterou jde scrollovat
        karta_ramec.bind("<Configure>",
                         lambda _: self.karta_canvas.configure(scrollregion=self.karta_canvas.bbox("all")))
        # Při změně velikosti okna roztáhne vnitřní rámec přesně na šířku Canvasu
        self.karta_canvas.bind("<Configure>",
                               lambda e: self.karta_canvas.itemconfigure(karta_okno, width=e.width))
        # Kolečko myši scrolluje kartu jen tehdy, když je kurzor nad ní; při opuštění/zavření se odpojí
        self.karta_canvas.bind("<Enter>", lambda _: self.okno.bind_all("<MouseWheel>", self.posun_koleckem))
        self.karta_canvas.bind("<Leave>", lambda _: self.okno.unbind_all("<MouseWheel>"))
        self.okno.bind("<Destroy>", lambda e: self.okno.unbind_all("<MouseWheel>") if e.widget is self.okno else None)
        self.karta_canvas.pack(side="left", fill="both", expand=True)
        karta_scroll.pack(side="right", fill="y")

        oddeleni_ramec = ttk.Frame(self.zalozky, padding=10)
        self.karta = KartaLekare(karta_ramec, self)
        self.oddeleni = OddeleniZalozka(oddeleni_ramec, self)
        self.zalozky.add(karta_obal, text="Karta lékaře")
        self.zalozky.add(oddeleni_ramec, text="Oddělení a období")
        # Při přepnutí záložky uloží rozpracovanou kartu a aktualizuje data pro druhou záložku
        self.zalozky.bind("<<NotebookTabChanged>>", lambda _: self.po_prepnuti_zalozky())

        self.nacti()

    def vytvor_levy_panel(self):
        """Sestaví levý panel se seznamem lékařů, přidáním/odebráním a tlačítky pro uložení."""
        levy = ttk.Frame(self.okno, padding=8)
        levy.pack(side="left", fill="y")
        ttk.Label(levy, text="Lékaři").pack(anchor="w")
        seznam_ramec = ttk.Frame(levy)
        seznam_ramec.pack(fill="both", expand=True)
        # exportselection=False drží modré označení lékaře i po kliknutí do jiného textového pole
        self.seznam_lekaru = tk.Listbox(seznam_ramec, width=28, exportselection=False)
        posuvnik = ttk.Scrollbar(seznam_ramec, command=self.seznam_lekaru.yview)
        self.seznam_lekaru.configure(yscrollcommand=posuvnik.set)
        self.seznam_lekaru.pack(side="left", fill="both", expand=True)
        posuvnik.pack(side="right", fill="y")
        # Reaguje na kliknutí na jiného lékaře v seznamu
        self.seznam_lekaru.bind("<<ListboxSelect>>", lambda _: self.vyber_lekare())

        ttk.Label(levy, text="Jméno nového lékaře:").pack(anchor="w", pady=(8, 0))
        self.nove_jmeno = tk.StringVar()
        pole = ttk.Entry(levy, textvariable=self.nove_jmeno)
        pole.pack(fill="x", pady=2)
        # Umožní přidat lékaře i stiskem Enter místo kliknutí na tlačítko
        pole.bind("<Return>", lambda _: self.pridej_lekare())
        ttk.Button(levy, text="+ Přidat lékaře", command=self.pridej_lekare).pack(fill="x")
        ttk.Button(levy, text="Odebrat vybraného", command=self.odeber_lekare).pack(fill="x", pady=(2, 12))
        ttk.Button(levy, text="Nové prázdné zadání", command=self.potvrd_nove).pack(fill="x")
        ttk.Button(levy, text="Uložit a zavřít", command=self.uloz_primo).pack(fill="x", pady=2)
        ttk.Button(levy, text="Uložit jako…", command=self.vyber_a_uloz).pack(fill="x")

    def posun_koleckem(self, udalost):
        """Posune kartu lékaře kolečkem myši (na Windows je jeden krok delta = 120)."""
        # Pojistka, kdyby událost přišla těsně po zavření okna editoru
        if self.karta_canvas.winfo_exists():
            self.karta_canvas.yview_scroll(-1 * (udalost.delta // 120), "units")

    def po_prepnuti_zalozky(self):
        """Při přepnutí na záložku Oddělení potichu uloží kartu a obnoví seznam atestací."""
        if self.karta.lekar and self.zalozky.index("current") == 1:
            self.karta.uloz(tise=True)
            self.oddeleni.obnov_pozadavky()

    def nacti(self):
        """Načte JSON zadání, ověří ho přes Config a naplní všechny prvky editoru."""
        try:
            with open(self.cesta, encoding="utf-8-sig") as soubor:
                self.data = json.load(soubor)
            # Ověří platnost zadání a získá rozbalené sloty a počty lékařů
            config = Config(self.cesta)
        except (OSError, ValueError, KeyError, TypeError) as chyba:
            messagebox.showerror("Zadání nejde načíst", str(chyba), parent=self.okno)
            self.nove()
            return
        # Zjistí počty lékařů zvlášť pro všední den/víkend a denní/noční směnu
        pocty = {}
        for (den, smena), pocet in zip(config.sloty, config.pocty):
            # Odstraní číslo týdne na konci názvu dne (např. "So2" -> "So")
            vikend = den.rstrip("0123456789") in ("So", "Ne")
            pocty.setdefault((smena, vikend), pocet)
        self.zobraz_vse(pocty)

    def nove(self):
        """Přepne editor na nové prázdné zadání (bez přiřazeného souboru)."""
        # None znamená, že "Uložit a zavřít" otevře dialog "Uložit jako…"
        self.cesta = None
        self.okno.title("Úprava zadání – nové")
        self.data = {"lekari": [], "dny": list(TYDEN), "smeny": ["den", "noc"], "pravidla": []}
        self.zobraz_vse({})

    def zobraz_vse(self, pocty):
        """Naplní obě záložky i levý seznam lékařů a vybere prvního lékaře."""
        self.karta.lekar = None
        self.oddeleni.zobraz(pocty)
        self.obnov_seznam_lekaru()
        if self.data["lekari"]:
            self.seznam_lekaru.selection_set(0)
            self.karta.zobraz(self.data["lekari"][0])
        else:
            self.karta.zobraz_prazdnou()

    def potvrd_nove(self):
        """Zeptá se uživatele, než zahodí rozpracované zadání."""
        if messagebox.askyesno("Nové zadání", "Zahodit rozpracované zadání a začít od nuly?",parent=self.okno):
            self.nove()

    def obnov_seznam_lekaru(self):
        """Překreslí levý seznam lékařů včetně jejich atestací a zachová aktuální výběr."""
        self.seznam_lekaru.delete(0, "end")
        atestace = self.data.get("atestace", {})
        for lekar in self.data["lekari"]:
            ma = [nazev for nazev, lide in atestace.items() if lekar in lide]
            self.seznam_lekaru.insert("end", f"{lekar} ({', '.join(ma)})" if ma else lekar)
        # Udrží zvýraznění a posuvník na právě otevřeném lékaři
        if self.karta.lekar in self.data["lekari"]:
            idx = self.data["lekari"].index(self.karta.lekar)
            self.seznam_lekaru.selection_set(idx)
            self.seznam_lekaru.activate(idx)
            self.seznam_lekaru.see(idx)

    def vyber_lekare(self):
        """Přepne kartu na lékaře vybraného v levém seznamu (předtím uloží předchozí kartu)."""
        vybrano = self.seznam_lekaru.curselection()
        if not vybrano:
            return
        novy = self.data["lekari"][vybrano[0]]
        if novy == self.karta.lekar:
            return
        # Pokud má předchozí karta chybu, vrátí výběr v seznamu zpět na původního lékaře
        if self.karta.lekar and not self.karta.uloz():
            self.seznam_lekaru.selection_clear(0, "end")
            self.seznam_lekaru.selection_set(self.data["lekari"].index(self.karta.lekar))
            return
        self.karta.zobraz(novy)
        self.obnov_seznam_lekaru()
        self.zalozky.select(0)

    def pridej_lekare(self):
        """Ověří jméno nového lékaře, přidá ho do zadání a rovnou otevře jeho kartu."""
        jmeno = self.nove_jmeno.get().strip()
        if not jmeno:
            messagebox.showerror("Chyba", "Zadejte jméno lékaře.", parent=self.okno)
            return
        if jmeno in self.data["lekari"]:
            messagebox.showerror("Chyba", f"Lékař {jmeno} už v seznamu je.", parent=self.okno)
            return
        # Znaky + a ; slouží v CSV jako oddělovače lékařů a sloupců, proto nesmí být ve jméně
        if "+" in jmeno or ";" in jmeno:
            messagebox.showerror("Chyba", "Jméno lékaře nesmí obsahovat znak + ani ;.", parent=self.okno)
            return
        if self.karta.lekar and not self.karta.uloz():
            return
        self.data["lekari"] = self.data["lekari"] + [jmeno]
        self.nove_jmeno.set("")
        self.karta.lekar = jmeno
        self.obnov_seznam_lekaru()
        self.karta.zobraz(jmeno)
        self.zalozky.select(0)

    def odeber_lekare(self):
        """Odebere vybraného lékaře ze seznamu a vyčistí všechny odkazy na něj (atestace, pravidla, preference)."""
        vybrano = self.seznam_lekaru.curselection()
        if not vybrano:
            return
        jmeno = self.data["lekari"][vybrano[0]]
        if not messagebox.askyesno("Odebrat", f"Odebrat lékaře {jmeno} i všechna jeho nastavení?",
                                   parent=self.okno):
            return
        if self.karta.lekar and self.karta.lekar != jmeno:
            self.karta.uloz(tise=True)
        if self.karta.lekar == jmeno:
            self.karta.lekar = None
        # Vymaže lékaře ze všech atestací a odstraní atestace, ve kterých už nikdo nezbyl
        atestace = {nazev: [l for l in lide if l != jmeno]
                    for nazev, lide in self.data.get("atestace", {}).items()}
        self.data["atestace"] = {nazev: lide for nazev, lide in atestace.items() if lide}
        self.data["lekari"] = [l for l in self.data["lekari"] if l != jmeno]
        # Odstraní pravidla odkazující na smazaného lékaře nebo na zaniklou atestaci
        self.data["pravidla"] = [
            p for p in self.data["pravidla"]
            if p.get("lekar") != jmeno and jmeno not in p.get("lekari", []) + p.get("partneri", [])
            and p.get("atestace", "") in ["", *self.data["atestace"]]
        ]
        self.data.get("preference", {}).pop(jmeno, None)
        self.oddeleni.obnov_pozadavky()
        if self.data["lekari"]:
            dalsi = self.karta.lekar if self.karta.lekar in self.data["lekari"] else self.data["lekari"][0]
            self.karta.lekar = dalsi
            self.obnov_seznam_lekaru()
            self.karta.zobraz(dalsi)
        else:
            self.obnov_seznam_lekaru()
            self.karta.zobraz_prazdnou()

    def sestav(self):
        """Vrátí kompletní slovník zadání včetně aktuálních hodnot ze záložky Oddělení."""
        data = dict(self.data)
        self.oddeleni.zapis_do_dat(data)
        return data

    def uloz_primo(self):
        """Uloží do aktuálního souboru, nebo otevře 'Uložit jako…' u nového zadání."""
        if not self.karta.uloz():
            return
        if self.cesta is None:
            self.vyber_a_uloz()
        else:
            self.uloz(self.cesta)

    def vyber_a_uloz(self):
        """Otevře dialog pro výběr cílového JSON souboru a zadání uloží."""
        if not self.karta.uloz():
            return
        slozka = self.cesta.parent if self.cesta else self.slozka_vychozi
        jmeno = self.cesta.name if self.cesta else "nove_zadani.json"
        cesta = filedialog.asksaveasfilename(parent=self.okno, defaultextension=".json",
                                             filetypes=[("Zadání JSON", "*.json")],
                                             initialdir=slozka, initialfile=jmeno)
        if cesta:
            self.uloz(Path(cesta))

    def uloz(self, cesta):
        """Bezpečně uloží zadání přes dočasný .tmp soubor až po ověření v Config a Solveru."""
        zkouska = cesta.with_suffix(".tmp")
        try:
            data = self.sestav()
            # Zápis nejprve do .tmp souboru, aby se při chybě nepoškodilo původní zadání
            zkouska.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
            # Ověří, že zadání projde validací a zjistí případnou neřešitelnost
            problem = Solver(Config(zkouska)).zkontroluj_predem()
            # Atomické nahrazení cílového souboru teprve po úspěšné kontrole
            zkouska.replace(cesta)
        except (OSError, ValueError, KeyError, TypeError) as chyba:
            # Uklidí nepovedený dočasný soubor
            zkouska.unlink(missing_ok=True)
            messagebox.showerror("Zadání nejde uložit", str(chyba), parent=self.okno)
            return
        if problem:
            messagebox.showwarning("Uloženo, ale rozpis neexistuje", problem, parent=self.okno)
        self.po_ulozeni(cesta)
        self.okno.destroy()