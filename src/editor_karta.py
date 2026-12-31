import tkinter as tk
from tkinter import messagebox, ttk

from editor_oddeleni import DNY_POPIS, TYDEN

VYCHOZI_ATESTACE = ["chirurgie", "intenzivní medicína", "anesteziologie"]
BARVA_VOLNO = "#d4edda"
BARVA_BLOK = "#f8d7da"


def zkomprimuj_dny(dny_set, kal):
    tydny = list(dict.fromkeys(kal.tyden.values()))
    if len(tydny) <= 1:
        return [d for d in kal.dny if d in dny_set]
    vysledek = []
    for t in tydny:
        dny_tydne = kal.vybery[f"T{t}"]
        if all(d in dny_set for d in dny_tydne):
            vysledek.append(f"T{t}")
        else:
            vysledek.extend(d for d in dny_tydne if d in dny_set)
    return vysledek


def rozbal_nedostupnost(lekar, pravidla, kal):
    blokovane = set()
    platne = set(kal.dny)
    for p in pravidla:
        if p.get("typ") != "nedostupny" or p.get("lekar") != lekar:
            continue
        dny = [d for d in kal.rozbal_dny(p["dny"]) if d in platne] if p.get("dny") is not None else kal.dny
        smeny = [p["smena"]] if p.get("smena") is not None else kal.smeny
        for d in dny:
            for s in smeny:
                if s in kal.smeny:
                    blokovane.add((d, s))
    return blokovane


def zabal_nedostupnost(lekar, blokovane, kal):
    if not blokovane:
        return []
    zbytek = set(blokovane)
    pravidla = []
    if kal.dny and all((d, s) in zbytek for d in kal.dny for s in kal.smeny):
        return [{"typ": "nedostupny", "lekar": lekar}]
    for s in kal.smeny:
        if kal.dny and all((d, s) in zbytek for d in kal.dny):
            pravidla.append({"typ": "nedostupny", "lekar": lekar, "smena": s})
            zbytek -= {(d, s) for d in kal.dny}
    cele = {d for d in kal.dny if all((d, s) in zbytek for s in kal.smeny)}
    if cele:
        pravidla.append({"typ": "nedostupny", "lekar": lekar, "dny": zkomprimuj_dny(cele, kal)})
        zbytek -= {(d, s) for d in cele for s in kal.smeny}
    for s in kal.smeny:
        dny_s = {d for d in kal.dny if (d, s) in zbytek}
        if dny_s:
            pravidla.append({"typ": "nedostupny", "lekar": lekar,
                             "dny": zkomprimuj_dny(dny_s, kal), "smena": s})
    return pravidla


def cti_volitelne_cislo(text, nazev, minimum=0):
    text = text.strip()
    if not text:
        return None
    if not text.isdecimal() or int(text) < minimum:
        raise ValueError(f"{nazev}: zadejte celé číslo od {minimum} (nebo nechte prázdné).")
    return int(text)


class KartaLekare:
    def __init__(self, ramec, editor):
        self.ramec = ramec
        self.editor = editor
        self.lekar = None
        self.kalendar = None
        self.blokovane = set()
        self.tlacitka_mrizky = {}

    def zobraz_prazdnou(self):
        for prvek in self.ramec.winfo_children():
            prvek.destroy()
        self.lekar = None
        self.kalendar = None
        ttk.Label(self.ramec,
                  text="Přidejte prvního lékaře vlevo nebo vyberte lékaře ze seznamu.",
                  font=("", 10)).pack(anchor="w", pady=20)

    def zobraz(self, lekar):
        for prvek in self.ramec.winfo_children():
            prvek.destroy()
        self.lekar = lekar
        kal = self.editor.oddeleni.aktualni_kalendar()
        self.kalendar = kal

        ttk.Label(self.ramec, text=f"Karta lékaře: {lekar}",
                  font=("", 12, "bold")).pack(anchor="w", pady=(0, 6))
        self.vytvor_atestace(lekar)
        self.vytvor_mrizku(lekar, kal)
        self.vytvor_limity(lekar, kal)
        self.vytvor_vztahy(lekar)

    def vytvor_atestace(self, lekar):
        at_ram = ttk.LabelFrame(self.ramec, text="Atestace", padding=6)
        at_ram.pack(fill="x", pady=(0, 8))
        at_volby = ttk.Frame(at_ram)
        at_volby.pack(anchor="w")
        atestace = self.editor.data.get("atestace", {})
        moznosti = list(dict.fromkeys([*atestace, *VYCHOZI_ATESTACE]))
        self.atestace = {}
        for i, nazev in enumerate(moznosti):
            var = tk.BooleanVar(value=lekar in atestace.get(nazev, []))
            self.atestace[nazev] = var
            ttk.Checkbutton(at_volby, text=nazev, variable=var,
                            command=self.zmena_atestace).grid(row=i // 6, column=i % 6, sticky="w", padx=(0, 12))
        at_nova = ttk.Frame(at_ram)
        at_nova.pack(anchor="w", pady=(6, 0))
        ttk.Label(at_nova, text="Jiná atestace:").pack(side="left")
        self.nova_atestace = tk.StringVar()
        at_pole = ttk.Entry(at_nova, textvariable=self.nova_atestace, width=22)
        at_pole.pack(side="left", padx=4)
        at_pole.bind("<Return>", lambda _: self.pridej_novou_atestaci())
        ttk.Button(at_nova, text="+ Přidat", command=self.pridej_novou_atestaci).pack(side="left")

    def vytvor_mrizku(self, lekar, kal):
        mrizka_ram = ttk.LabelFrame(self.ramec,
                                    text="Kdy nemůže sloužit (zelená = může, červená = nemůže)", padding=6)
        mrizka_ram.pack(fill="x", pady=(0, 8))
        rychle = ttk.Frame(mrizka_ram)
        rychle.pack(fill="x", pady=(0, 6))
        ttk.Button(rychle, text="Vše volné", command=self.mrizka_vse_volne).pack(side="left", padx=(0, 4))
        ttk.Button(rychle, text="Bez víkendů", command=self.mrizka_bez_vikendu).pack(side="left", padx=(0, 4))
        if "noc" in kal.smeny:
            ttk.Button(rychle, text="Jen denní", command=lambda: self.mrizka_jen_smena("den")).pack(side="left", padx=(0, 4))
        if "den" in kal.smeny:
            ttk.Button(rychle, text="Jen noční", command=lambda: self.mrizka_jen_smena("noc")).pack(side="left", padx=(0, 4))
        ttk.Label(rychle, text="(kliknutím na den nebo týden změní celý sloupec nebo řádek)").pack(side="left", padx=(8, 0))
        self.blokovane = rozbal_nedostupnost(lekar, self.editor.data["pravidla"], kal)
        self.tlacitka_mrizky = {}
        tab = ttk.Frame(mrizka_ram)
        tab.pack(anchor="w")

        aktivni = self.editor.oddeleni.aktivni_dny()
        poradi_dnu = [d for d in dict.fromkeys(TYDEN + aktivni) if d in aktivni]
        for sloupec, zkratka in enumerate(poradi_dnu, 1):
            ttk.Button(tab, text=DNY_POPIS.get(zkratka, zkratka), width=6,
                       command=lambda z=zkratka: self.prepni_sloupec(z)).grid(row=0, column=sloupec, padx=2, pady=2)

        for radek, t in enumerate(dict.fromkeys(kal.tyden.values()), 1):
            dny_t = kal.vybery[f"T{t}"]
            if kal.datum:
                a, b = kal.datum[dny_t[0]], kal.datum[dny_t[-1]]
                popis_t = f"{a.day}. {a.month}." if a == b else f"{a.day}.–{b.day}. {a.month}."
            else:
                popis_t = f"{t}. týd."
            ttk.Button(tab, text=popis_t, width=10,
                       command=lambda ds=dny_t: self.prepni_skupinu(ds)).grid(row=radek, column=0, padx=(0, 4), pady=2)
            mapa_t = {d.rstrip("0123456789"): d for d in dny_t}
            for sloupec, zkratka in enumerate(poradi_dnu, 1):
                den = mapa_t.get(zkratka)
                if not den:
                    continue
                bunka = ttk.Frame(tab)
                bunka.grid(row=radek, column=sloupec, padx=2, pady=2)
                if kal.datum:
                    ttk.Label(bunka, text=f"{kal.datum[den].day}.", font=("", 8)).pack()
                tlac = ttk.Frame(bunka)
                tlac.pack()
                for s in kal.smeny:
                    btn = tk.Button(tlac, text="D" if s == "den" else "N", width=2, relief="solid", bd=1,
                                    command=lambda d=den, sm=s: self.prepni_slot(d, sm))
                    btn.pack(side="left", padx=1)
                    self.tlacitka_mrizky[(den, s)] = btn
        self.prekresli_mrizku()

    def vytvor_limity(self, lekar, kal):
        data = self.editor.data
        lim_ram = ttk.LabelFrame(self.ramec, text="Limity služeb a přání", padding=6)
        lim_ram.pack(fill="x", pady=(0, 8))

        self.prani = tk.StringVar(value=data.get("preference", {}).get(lekar, ""))
        ttk.Label(lim_ram, text="Přání směny (nezávazné):").grid(row=0, column=0, sticky="w")
        prani_f = ttk.Frame(lim_ram)
        prani_f.grid(row=0, column=1, sticky="w", padx=8)
        for hodnota, text in [("", "žádné"), ("den", "denní"), ("noc", "noční")]:
            ttk.Radiobutton(prani_f, text=text, value=hodnota, variable=self.prani).pack(side="left", padx=(0, 10))

        max_p = next((p for p in data["pravidla"]
                      if p.get("typ") == "max_po_sobe" and p.get("lekar") == lekar), None)
        self.max_dni = tk.StringVar(value=str(max_p["max_dni"]) if max_p else "")
        self.max_smena = tk.StringVar(value=(max_p.get("smena") or "jakákoli") if max_p else "jakákoli")
        ttk.Label(lim_ram, text="Nejvíce dnů po sobě:").grid(row=1, column=0, sticky="w",
                                                                                      pady=3)
        max_f = ttk.Frame(lim_ram)
        max_f.grid(row=1, column=1, sticky="w", padx=8)
        ttk.Entry(max_f, textvariable=self.max_dni, width=6).pack(side="left")
        ttk.Label(max_f, text="směna:").pack(side="left", padx=(10, 4))
        ttk.Combobox(max_f, textvariable=self.max_smena, values=["jakákoli", "den", "noc"],
                     state="readonly", width=9).pack(side="left")

        celk = next((p for p in data["pravidla"]
                     if p.get("typ") == "pocet_sluzeb" and p.get("lekar") == lekar and p.get("dny") is None), None)
        self.celk_min = tk.StringVar(
            value="" if not celk or celk.get("min_sluzeb") is None else str(celk["min_sluzeb"]))
        self.celk_max = tk.StringVar(
            value="" if not celk or celk.get("max_sluzeb") is None else str(celk["max_sluzeb"]))
        self.celk_smena = tk.StringVar(value=(celk.get("smena") or "obě") if celk else "obě")
        ttk.Label(lim_ram, text="Počet služeb celkem:").grid(row=2, column=0, sticky="w", pady=3)
        celk_f = ttk.Frame(lim_ram)
        celk_f.grid(row=2, column=1, sticky="w", padx=8)
        ttk.Label(celk_f, text="min").pack(side="left")
        ttk.Entry(celk_f, textvariable=self.celk_min, width=5).pack(side="left", padx=(4, 10))
        ttk.Label(celk_f, text="max").pack(side="left")
        ttk.Entry(celk_f, textvariable=self.celk_max, width=5).pack(side="left", padx=(4, 10))
        ttk.Combobox(celk_f, textvariable=self.celk_smena, values=["obě", "den", "noc"],
                     state="readonly", width=6).pack(side="left")

        tyd_klice = [f"T{t}" for t in dict.fromkeys(kal.tyden.values())]
        tyd_prav = [p for p in data["pravidla"]
                    if p.get("typ") == "pocet_sluzeb" and p.get("lekar") == lekar
                    and isinstance(p.get("dny"), list) and len(p["dny"]) == 1 and p["dny"][0] in tyd_klice]
        tyd_vz = tyd_prav[0] if tyd_prav and len(tyd_prav) == len(tyd_klice) else None
        self.tyd_min = tk.StringVar(
            value="" if not tyd_vz or tyd_vz.get("min_sluzeb") is None else str(tyd_vz["min_sluzeb"]))
        self.tyd_max = tk.StringVar(
            value="" if not tyd_vz or tyd_vz.get("max_sluzeb") is None else str(tyd_vz["max_sluzeb"]))
        self.tyd_smena = tk.StringVar(value=(tyd_vz.get("smena") or "obě") if tyd_vz else "obě")
        if len(tyd_klice) > 1:
            ttk.Label(lim_ram, text="Počet služeb týdně:").grid(row=3, column=0, sticky="w", pady=3)
            tyd_f = ttk.Frame(lim_ram)
            tyd_f.grid(row=3, column=1, sticky="w", padx=8)
            ttk.Label(tyd_f, text="min").pack(side="left")
            ttk.Entry(tyd_f, textvariable=self.tyd_min, width=5).pack(side="left", padx=(4, 10))
            ttk.Label(tyd_f, text="max").pack(side="left")
            ttk.Entry(tyd_f, textvariable=self.tyd_max, width=5).pack(side="left", padx=(4, 10))
            ttk.Combobox(tyd_f, textvariable=self.tyd_smena, values=["obě", "den", "noc"],
                         state="readonly", width=6).pack(side="left")

    def vytvor_vztahy(self, lekar):
        data = self.editor.data
        vzt_ram = ttk.LabelFrame(self.ramec, text="Vztahy s kolegy", padding=6)
        vzt_ram.pack(fill="x")
        kolegove = [l for l in data["lekari"] if l != lekar]

        part_p = next((p for p in data["pravidla"]
                       if p.get("typ") == "povinny_partner" and p.get("lekar") == lekar), None)
        vybrani_part = set(part_p["partneri"]) if part_p else set()
        ttk.Label(vzt_ram, text="Smí sloužit jen s některým z vybraných (nic = bez omezení):").pack(anchor="w")
        part_f = ttk.Frame(vzt_ram)
        part_f.pack(anchor="w", pady=(2, 8))
        self.partneri = {}
        for i, kolega in enumerate(kolegove):
            var = tk.BooleanVar(value=kolega in vybrani_part)
            self.partneri[kolega] = var
            ttk.Checkbutton(part_f, text=kolega, variable=var).grid(row=i // 8, column=i % 8, sticky="w", padx=(0, 10))
        if not kolegove:
            ttk.Label(part_f, text="(zatím žádní další lékaři)").pack(anchor="w")

        ttk.Label(vzt_ram, text="Nesmí sloužit společně s (platí oboustranně):").pack(anchor="w")
        self.seznam_nesmi = tk.Listbox(vzt_ram, height=4, exportselection=False)
        self.seznam_nesmi.pack(fill="x", pady=2)
        nesmi_ovl = ttk.Frame(vzt_ram)
        nesmi_ovl.pack(fill="x", pady=(2, 0))
        self.nesmi_kolega = tk.StringVar(value=kolegove[0] if kolegove else "")
        ttk.Combobox(nesmi_ovl, textvariable=self.nesmi_kolega, values=kolegove,
                     state="readonly", width=16).pack(side="left", padx=(0, 6))
        ttk.Button(nesmi_ovl, text="+ Přidat", command=self.pridej_nesmi_spolu).pack(side="left", padx=(0, 6))
        ttk.Button(nesmi_ovl, text="Odebrat vybrané", command=self.odeber_nesmi_spolu).pack(side="left")

        nesmi_dny_f = ttk.Frame(vzt_ram)
        nesmi_dny_f.pack(anchor="w", pady=(4, 0))
        ttk.Label(nesmi_dny_f, text="Platí ve dny (nic = všechny dny):").pack(side="left", padx=(0, 6))
        self.nesmi_dny = {}
        for d in self.editor.oddeleni.aktivni_dny():
            var = tk.BooleanVar()
            self.nesmi_dny[d] = var
            ttk.Checkbutton(nesmi_dny_f, text=DNY_POPIS.get(d, d), variable=var).pack(side="left", padx=(0, 4))
        ttk.Button(nesmi_dny_f, text="Po–Pá",
                   command=lambda: self.oznac_nesmi_dny({"Po", "Ut", "St", "Ct", "Pa"})).pack(side="left", padx=(8, 4))
        ttk.Button(nesmi_dny_f, text="So–Ne",
                   command=lambda: self.oznac_nesmi_dny({"So", "Ne"})).pack(side="left")
        self.obnov_nesmi_spolu()

    def prekresli_mrizku(self):
        for klic, btn in self.tlacitka_mrizky.items():
            btn.configure(bg=BARVA_BLOK if klic in self.blokovane else BARVA_VOLNO)

    def prepni_slot(self, den, smena):
        klic = (den, smena)
        self.blokovane.remove(klic) if klic in self.blokovane else self.blokovane.add(klic)
        self.prekresli_mrizku()

    def prepni_skupinu(self, dny):
        sloty = [(d, s) for d in dny for s in self.kalendar.smeny if (d, s) in self.tlacitka_mrizky]
        if sloty and all(k in self.blokovane for k in sloty):
            self.blokovane.difference_update(sloty)
        else:
            self.blokovane.update(sloty)
        self.prekresli_mrizku()

    def prepni_sloupec(self, zkratka):
        self.prepni_skupinu([d for d in self.kalendar.dny if d.rstrip("0123456789") == zkratka])

    def mrizka_vse_volne(self):
        self.blokovane.clear()
        self.prekresli_mrizku()

    def mrizka_bez_vikendu(self):
        self.prepni_skupinu([d for d in self.kalendar.dny if d.rstrip("0123456789") in ("So", "Ne")])

    def mrizka_jen_smena(self, povolena):
        zakazana = "noc" if povolena == "den" else "den"
        sloty = [(d, zakazana) for d in self.kalendar.dny if (d, zakazana) in self.tlacitka_mrizky]
        if sloty and all(k in self.blokovane for k in sloty):
            self.blokovane.difference_update(sloty)
        else:
            self.blokovane.update(sloty)
        self.prekresli_mrizku()

    def zmena_atestace(self):
        self.uloz_atestace(self.lekar)
        self.editor.obnov_seznam_lekaru()
        self.editor.oddeleni.obnov_pozadavky()

    def uloz_atestace(self, lekar):
        vybrane = {nazev for nazev, var in self.atestace.items() if var.get()}
        atestace = {}
        for nazev, lide in self.editor.data.get("atestace", {}).items():
            novi = [l for l in lide if l != lekar]
            if nazev in vybrane:
                novi.append(lekar)
            if novi:
                atestace[nazev] = novi
        for nazev in vybrane:
            if nazev not in atestace:
                atestace[nazev] = [lekar]
        if atestace:
            self.editor.data["atestace"] = atestace
        else:
            self.editor.data.pop("atestace", None)
        self.editor.data["pravidla"] = [
            p for p in self.editor.data["pravidla"]
            if p.get("atestace", "") in ["", *atestace]
        ]

    def pridej_novou_atestaci(self):
        nazev = self.nova_atestace.get().strip()
        if not nazev or not self.lekar:
            return
        self.uloz(tise=True)
        lide = self.editor.data.setdefault("atestace", {}).setdefault(nazev, [])
        if self.lekar not in lide:
            lide.append(self.lekar)
        self.editor.obnov_seznam_lekaru()
        self.editor.oddeleni.obnov_pozadavky()
        self.zobraz(self.lekar)

    def oznac_nesmi_dny(self, skupina):
        for d, var in self.nesmi_dny.items():
            var.set(d in skupina)

    def obnov_nesmi_spolu(self):
        self.seznam_nesmi.delete(0, "end")
        self.nesmi_indexy = []
        for idx, p in enumerate(self.editor.data["pravidla"]):
            if p.get("typ") == "nesmi_spolu" and self.lekar in p.get("lekari", []):
                self.nesmi_indexy.append(idx)
                ostatni = ", ".join(l for l in p["lekari"] if l != self.lekar)
                dny = p.get("dny")
                if not dny:
                    kdy = "vždy"
                elif set(dny) == {"Po", "Ut", "St", "Ct", "Pa"}:
                    kdy = "jen Po–Pá"
                elif set(dny) == {"So", "Ne"}:
                    kdy = "jen So–Ne"
                else:
                    kdy = ", ".join(DNY_POPIS.get(d, d) for d in dny)
                self.seznam_nesmi.insert("end", f"{ostatni} ({kdy})")

    def pridej_nesmi_spolu(self):
        kolega = self.nesmi_kolega.get().strip()
        if not kolega:
            return
        dvojice = [self.lekar, kolega]
        pravidlo = {"typ": "nesmi_spolu", "lekari": dvojice}
        vybrane = [d for d, v in self.nesmi_dny.items() if v.get()]
        if vybrane and len(vybrane) < len(self.nesmi_dny):
            pravidlo["dny"] = vybrane
        for p in self.editor.data["pravidla"]:
            if (p.get("typ") == "nesmi_spolu" and set(p.get("lekari", [])) == set(dvojice)
                    and p.get("dny") == pravidlo.get("dny")):
                return
        self.editor.data["pravidla"].append(pravidlo)
        self.oznac_nesmi_dny(set())
        self.obnov_nesmi_spolu()

    def odeber_nesmi_spolu(self):
        vybrano = self.seznam_nesmi.curselection()
        if not vybrano:
            return
        del self.editor.data["pravidla"][self.nesmi_indexy[vybrano[0]]]
        self.obnov_nesmi_spolu()

    def uloz(self, tise=False):
        lekar = self.lekar
        data = self.editor.data
        if not lekar or lekar not in data["lekari"] or not self.kalendar:
            return True
        kal = self.kalendar
        try:
            max_dni = cti_volitelne_cislo(self.max_dni.get(), "Nejvýš dnů po sobě", 1)
            celk_min = cti_volitelne_cislo(self.celk_min.get(), "Služeb za celé období (min)", 0)
            celk_max = cti_volitelne_cislo(self.celk_max.get(), "Služeb za celé období (max)", 0)
            tyd_min = cti_volitelne_cislo(self.tyd_min.get(), "Služeb každý týden (min)", 0)
            tyd_max = cti_volitelne_cislo(self.tyd_max.get(), "Služeb každý týden (max)", 0)
            if celk_min is not None and celk_max is not None and celk_min > celk_max:
                raise ValueError("Služeb za celé období: min nemůže být větší než max.")
            if tyd_min is not None and tyd_max is not None and tyd_min > tyd_max:
                raise ValueError("Služeb každý týden: min nemůže být větší než max.")
        except ValueError as chyba:
            if not tise:
                messagebox.showerror("Chyba na kartě lékaře", str(chyba), parent=self.editor.okno)
            return False

        self.uloz_atestace(lekar)
        prani = self.prani.get()
        if prani:
            data.setdefault("preference", {})[lekar] = prani
        elif "preference" in data:
            data["preference"].pop(lekar, None)

        tyd_klice = [f"T{t}" for t in dict.fromkeys(kal.tyden.values())]

        def je_spravovane(p):
            if p.get("lekar") != lekar:
                return False
            if p.get("typ") in ("nedostupny", "max_po_sobe", "povinny_partner"):
                return True
            if p.get("typ") == "pocet_sluzeb":
                d = p.get("dny")
                return d is None or (isinstance(d, list) and len(d) == 1 and d[0] in tyd_klice)
            return False

        nove = [p for p in data["pravidla"] if not je_spravovane(p)]
        nove.extend(zabal_nedostupnost(lekar, self.blokovane, kal))

        if max_dni is not None:
            p = {"typ": "max_po_sobe", "lekar": lekar, "max_dni": max_dni}
            if self.max_smena.get() != "jakákoli":
                p["smena"] = self.max_smena.get()
            nove.append(p)

        if celk_min is not None or celk_max is not None:
            p = {"typ": "pocet_sluzeb", "lekar": lekar}
            if celk_min is not None:
                p["min_sluzeb"] = celk_min
            if celk_max is not None:
                p["max_sluzeb"] = celk_max
            if self.celk_smena.get() != "obě":
                p["smena"] = self.celk_smena.get()
            nove.append(p)

        if len(tyd_klice) > 1 and (tyd_min is not None or tyd_max is not None):
            for t in tyd_klice:
                p = {"typ": "pocet_sluzeb", "lekar": lekar, "dny": [t]}
                if tyd_min is not None:
                    p["min_sluzeb"] = tyd_min
                if tyd_max is not None:
                    p["max_sluzeb"] = tyd_max
                if self.tyd_smena.get() != "obě":
                    p["smena"] = self.tyd_smena.get()
                nove.append(p)

        partneri = [k for k, v in self.partneri.items() if v.get()]
        if partneri:
            nove.append({"typ": "povinny_partner", "lekar": lekar, "partneri": partneri})

        data["pravidla"] = nove
        self.editor.obnov_seznam_lekaru()
        return True