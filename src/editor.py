import json
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from config import Config
from editor_karta import KartaLekare
from editor_oddeleni import OddeleniZalozka, TYDEN
from solver import Solver


class Editor:
    def __init__(self, rodic, cesta, po_ulozeni):
        self.cesta = Path(cesta)
        self.slozka_vychozi = self.cesta.parent
        self.po_ulozeni = po_ulozeni
        self.okno = tk.Toplevel(rodic)
        self.okno.title(f"Úprava zadání – {self.cesta.name}")
        self.okno.bind("<Control-s>", lambda _: self.uloz_primo())
        self.okno.geometry("1060x760")
        self.okno.minsize(940, 640)

        self.vytvor_levy_panel()
        self.zalozky = ttk.Notebook(self.okno)
        self.zalozky.pack(side="left", fill="both", expand=True, padx=(0, 8), pady=8)

        karta_obal = ttk.Frame(self.zalozky)
        self.karta_canvas = tk.Canvas(karta_obal, highlightthickness=0)
        karta_scroll = ttk.Scrollbar(karta_obal, orient="vertical", command=self.karta_canvas.yview)
        karta_ramec = ttk.Frame(self.karta_canvas, padding=10)
        karta_okno = self.karta_canvas.create_window((0, 0), window=karta_ramec, anchor="nw")
        self.karta_canvas.configure(yscrollcommand=karta_scroll.set)
        karta_ramec.bind("<Configure>",
                         lambda _: self.karta_canvas.configure(scrollregion=self.karta_canvas.bbox("all")))
        self.karta_canvas.bind("<Configure>",
                               lambda e: self.karta_canvas.itemconfigure(karta_okno, width=e.width))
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
        self.zalozky.bind("<<NotebookTabChanged>>", lambda _: self.po_prepnuti_zalozky())

        self.nacti()

    def vytvor_levy_panel(self):
        levy = ttk.Frame(self.okno, padding=8)
        levy.pack(side="left", fill="y")
        ttk.Label(levy, text="Lékaři").pack(anchor="w")
        seznam_ramec = ttk.Frame(levy)
        seznam_ramec.pack(fill="both", expand=True)
        self.seznam_lekaru = tk.Listbox(seznam_ramec, width=28, exportselection=False)
        posuvnik = ttk.Scrollbar(seznam_ramec, command=self.seznam_lekaru.yview)
        self.seznam_lekaru.configure(yscrollcommand=posuvnik.set)
        self.seznam_lekaru.pack(side="left", fill="both", expand=True)
        posuvnik.pack(side="right", fill="y")
        self.seznam_lekaru.bind("<<ListboxSelect>>", lambda _: self.vyber_lekare())

        ttk.Label(levy, text="Jméno nového lékaře:").pack(anchor="w", pady=(8, 0))
        self.nove_jmeno = tk.StringVar()
        pole = ttk.Entry(levy, textvariable=self.nove_jmeno)
        pole.pack(fill="x", pady=2)
        pole.bind("<Return>", lambda _: self.pridej_lekare())
        ttk.Button(levy, text="+ Přidat lékaře", command=self.pridej_lekare).pack(fill="x")
        ttk.Button(levy, text="Odebrat vybraného", command=self.odeber_lekare).pack(fill="x", pady=(2, 12))
        ttk.Button(levy, text="Nové prázdné zadání", command=self.potvrd_nove).pack(fill="x")
        ttk.Button(levy, text="Uložit a zavřít", command=self.uloz_primo).pack(fill="x", pady=2)
        ttk.Button(levy, text="Uložit jako…", command=self.vyber_a_uloz).pack(fill="x")

    def posun_koleckem(self, udalost):
        if self.karta_canvas.winfo_exists():
            self.karta_canvas.yview_scroll(-1 * (udalost.delta // 120), "units")

    def po_prepnuti_zalozky(self):
        if self.karta.lekar and self.zalozky.index("current") == 1:
            self.karta.uloz(tise=True)
            self.oddeleni.obnov_pozadavky()

    def nacti(self):
        try:
            with open(self.cesta, encoding="utf-8-sig") as soubor:
                self.data = json.load(soubor)
            config = Config(self.cesta)
        except (OSError, ValueError, KeyError, TypeError) as chyba:
            messagebox.showerror("Zadání nejde načíst", str(chyba), parent=self.okno)
            self.nove()
            return
        pocty = {}
        for (den, smena), pocet in zip(config.sloty, config.pocty):
            vikend = den.rstrip("0123456789") in ("So", "Ne")
            pocty.setdefault((smena, vikend), pocet)
        self.zobraz_vse(pocty)

    def nove(self):
        self.cesta = None
        self.okno.title("Úprava zadání – nové")
        self.data = {"lekari": [], "dny": list(TYDEN), "smeny": ["den", "noc"], "pravidla": []}
        self.zobraz_vse({})

    def zobraz_vse(self, pocty):
        self.karta.lekar = None
        self.oddeleni.zobraz(pocty)
        self.obnov_seznam_lekaru()
        if self.data["lekari"]:
            self.seznam_lekaru.selection_set(0)
            self.karta.zobraz(self.data["lekari"][0])
        else:
            self.karta.zobraz_prazdnou()

    def potvrd_nove(self):
        if messagebox.askyesno("Nové zadání", "Zahodit rozpracované zadání a začít od nuly?",
                               parent=self.okno):
            self.nove()

    def obnov_seznam_lekaru(self):
        self.seznam_lekaru.delete(0, "end")
        atestace = self.data.get("atestace", {})
        for lekar in self.data["lekari"]:
            ma = [nazev for nazev, lide in atestace.items() if lekar in lide]
            self.seznam_lekaru.insert("end", f"{lekar} ({', '.join(ma)})" if ma else lekar)
        if self.karta.lekar in self.data["lekari"]:
            idx = self.data["lekari"].index(self.karta.lekar)
            self.seznam_lekaru.selection_set(idx)
            self.seznam_lekaru.activate(idx)
            self.seznam_lekaru.see(idx)

    def vyber_lekare(self):
        vybrano = self.seznam_lekaru.curselection()
        if not vybrano:
            return
        novy = self.data["lekari"][vybrano[0]]
        if novy == self.karta.lekar:
            return
        if self.karta.lekar and not self.karta.uloz():
            self.seznam_lekaru.selection_clear(0, "end")
            self.seznam_lekaru.selection_set(self.data["lekari"].index(self.karta.lekar))
            return
        self.karta.zobraz(novy)
        self.obnov_seznam_lekaru()
        self.zalozky.select(0)

    def pridej_lekare(self):
        jmeno = self.nove_jmeno.get().strip()
        if not jmeno:
            messagebox.showerror("Chyba", "Zadejte jméno lékaře.", parent=self.okno)
            return
        if jmeno in self.data["lekari"]:
            messagebox.showerror("Chyba", f"Lékař {jmeno} už v seznamu je.", parent=self.okno)
            return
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
        atestace = {nazev: [l for l in lide if l != jmeno]
                    for nazev, lide in self.data.get("atestace", {}).items()}
        self.data["atestace"] = {nazev: lide for nazev, lide in atestace.items() if lide}
        self.data["lekari"] = [l for l in self.data["lekari"] if l != jmeno]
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
        data = dict(self.data)
        self.oddeleni.zapis_do_dat(data)
        return data

    def uloz_primo(self):
        if not self.karta.uloz():
            return
        if self.cesta is None:
            self.vyber_a_uloz()
        else:
            self.uloz(self.cesta)

    def vyber_a_uloz(self):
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
        zkouska = cesta.with_suffix(".tmp")
        try:
            data = self.sestav()
            zkouska.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
            problem = Solver(Config(zkouska)).zkontroluj_predem()
            zkouska.replace(cesta)
        except (OSError, ValueError, KeyError, TypeError) as chyba:
            zkouska.unlink(missing_ok=True)
            messagebox.showerror("Zadání nejde uložit", str(chyba), parent=self.okno)
            return
        if problem:
            messagebox.showwarning("Uloženo, ale rozpis neexistuje", problem, parent=self.okno)
        self.po_ulozeni(cesta)
        self.okno.destroy()