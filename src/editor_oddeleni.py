import tkinter as tk
from calendar import monthrange
from datetime import date
from tkinter import messagebox, ttk

from calendar_slots import ShiftCalendar
from config import VYCHOZI_MAX_DNI_PO_SOBE, VYCHOZI_MAX_SLUZEB_TYDNE

# Klíče dnů v JSONu jsou bez diakritiky; DNY_POPIS je převádí na hezké popisky pro GUI
TYDEN = ["Po", "Ut", "St", "Ct", "Pa", "So", "Ne"]
DNY_POPIS = {"Po": "Po", "Ut": "Út", "St": "St", "Ct": "Čt", "Pa": "Pá", "So": "So", "Ne": "Ne"}
# Čtyři skupiny obsazení: klíč je (směna, je_víkend)
SKUPINY_POCTU = {("den", False): "denní Po–Pá", ("noc", False): "noční Po–Pá",
                 ("den", True): "denní So–Ne", ("noc", True): "noční So–Ne"}


class OddeleniZalozka:
    """Záložka 'Oddělení a období' v editoru – délka období, aktivní dny, počty lékařů a požadované atestace."""

    def __init__(self, ramec, editor):
        self.ramec = ramec
        self.editor = editor

    def vybrany_mesic(self):
        """Vrátí vybraný měsíc ('RRRR-MM'), nebo prázdný řetězec v režimu počtu týdnů."""
        return self.mesic.get() if self.rezim_obdobi.get() == "mesic" else ""

    def aktivni_dny(self):
        """Vrátí seznam zaškrtnutých dnů v týdnu (např. ['Po', 'Ut', ..., 'Ne'])."""
        return [d for d, v in self.dny.items() if v.get()]

    def aktualni_kalendar(self):
        """Sestaví ShiftCalendar podle aktuálně naklikaných hodnot na záložce (pro mřížku karty lékaře)."""
        dny = self.aktivni_dny()
        smeny = self.editor.data.get("smeny", ["den", "noc"])
        mesic = self.vybrany_mesic()
        if mesic:
            od = int(self.od_dne.get()) if self.od_dne.get().isdecimal() else 1
            try:
                return ShiftCalendar(dny, smeny, 1, mesic, od)
            except ValueError:
                # Pojistka během psaní neplatného dne – vrátí bezpečný 1týdenní kalendář
                return ShiftCalendar(dny, smeny, 1)
        tydny = int(self.tydny.get()) if self.tydny.get().isdecimal() and int(self.tydny.get()) >= 1 else 1
        return ShiftCalendar(dny, smeny, tydny)

    def obnov_obdobi(self, prekreslit_kartu=True):
        """Přepne dostupnost polí podle režimu (týdny vs. měsíc), spočítá rozsah dat a překreslí kartu lékaře."""
        # Před změnou období potichu uloží aktuální kartu, aby se neztratily rozpracované změny
        if prekreslit_kartu and self.editor.karta.lekar:
            self.editor.karta.uloz(tise=True)
        je_mesic = self.rezim_obdobi.get() == "mesic"
        # Zašedne políčka, která do vybraného režimu nepatří
        self.pole_tydny.configure(state="disabled" if je_mesic else "normal")
        self.pole_mesic.configure(state="readonly" if je_mesic else "disabled")
        self.pole_od_dne.configure(state="normal" if je_mesic else "disabled")
        if je_mesic:
            if not self.mesic.get():
                self.mesic.set(self.mesice[0])
            rok, cislo = map(int, self.mesic.get().split("-"))
            # Zjistí skutečný počet dnů v měsíci (28–31)
            konec = monthrange(rok, cislo)[1]
            self.pole_od_dne.configure(to=konec)
            od = int(self.od_dne.get()) if self.od_dne.get().isdecimal() else 1
            if not 1 <= od <= konec:
                od = min(max(od, 1), konec)
                self.od_dne.set(str(od))
            # Sestaví čitelný popisek rozsahu, např. "Út 1. 12. – Čt 31. 12. (31 dnů)"
            prvni = date(rok, cislo, od)
            posledni = date(rok, cislo, konec)
            d1 = DNY_POPIS[TYDEN[prvni.weekday()]]
            d2 = DNY_POPIS[TYDEN[posledni.weekday()]]
            self.rozsah_mesice.configure(
                text=f"{d1} {prvni.day}. {prvni.month}. – {d2} {posledni.day}. {posledni.month}. ({konec - od + 1} dnů)"
            )
        else:
            self.rozsah_mesice.configure(text="")
        # Překreslí mřížku na kartě lékaře, aby odpovídala novému období/dnům
        if prekreslit_kartu and self.editor.karta.lekar:
            self.editor.karta.zobraz(self.editor.karta.lekar)

    def zobraz(self, pocty):
        """Znovu vykreslí celý obsah záložky Oddělení a období."""
        for prvek in self.ramec.winfo_children():
            prvek.destroy()
        self.vytvor_obdobi()
        self.vytvor_obsazeni(pocty)
        self.vytvor_pozadavky()
        self.obnov_obdobi(prekreslit_kartu=False)
        self.obnov_pozadavky()

    def vytvor_obdobi(self):
        """Vykreslí výběr období (počet týdnů nebo kalendářní měsíc) a zaškrtávátka dnů v týdnu."""
        data = self.editor.data
        obdobi = ttk.LabelFrame(self.ramec, text="Období a pracovní dny", padding=8)
        obdobi.pack(fill="x", pady=(0, 8))
        # Vygeneruje nabídku 24 měsíců dopředu od dnešního měsíce (formát "RRRR-MM")
        dnes = date.today()
        self.mesice = [f"{dnes.year + (dnes.month + i - 1) // 12}-{(dnes.month + i - 1) % 12 + 1:02}"
                       for i in range(24)]
        # Pokud načtené zadání používá starší/vzdálenější měsíc, přidá ho na začátek nabídky
        uloz_mesic = data.get("mesic")
        if uloz_mesic and uloz_mesic not in self.mesice:
            self.mesice = [uloz_mesic, *self.mesice]

        self.rezim_obdobi = tk.StringVar(value="mesic" if uloz_mesic else "tydny")
        self.tydny = tk.StringVar(value=str(data.get("tydny", 1)))
        self.mesic = tk.StringVar(value=uloz_mesic or self.mesice[0])
        self.od_dne = tk.StringVar(value=str(data.get("od_dne", 1)))

        ttk.Radiobutton(obdobi, text="Počet týdnů", value="tydny",
                        variable=self.rezim_obdobi, command=self.obnov_obdobi).grid(row=0, column=0, sticky="w")
        self.pole_tydny = ttk.Spinbox(obdobi, textvariable=self.tydny, from_=1, to=12, width=5,
                                      command=self.obnov_obdobi)
        self.pole_tydny.grid(row=0, column=1, sticky="w", padx=6)
        self.pole_tydny.bind("<FocusOut>", lambda _: self.obnov_obdobi())

        ttk.Radiobutton(obdobi, text="Konkrétní měsíc", value="mesic",
                        variable=self.rezim_obdobi, command=self.obnov_obdobi).grid(row=1, column=0, sticky="w")
        self.pole_mesic = ttk.Combobox(obdobi, textvariable=self.mesic, values=self.mesice,
                                       state="readonly", width=9)
        self.pole_mesic.grid(row=1, column=1, sticky="w", padx=6)
        self.pole_mesic.bind("<<ComboboxSelected>>", lambda _: self.obnov_obdobi())

        ttk.Label(obdobi, text="    Začít od dne").grid(row=2, column=0, sticky="w")
        self.pole_od_dne = ttk.Spinbox(obdobi, textvariable=self.od_dne, from_=1, to=31, width=5,
                                       command=self.obnov_obdobi)
        self.pole_od_dne.grid(row=2, column=1, sticky="w", padx=6)
        self.pole_od_dne.bind("<FocusOut>", lambda _: self.obnov_obdobi())

        self.rozsah_mesice = ttk.Label(obdobi)
        self.rozsah_mesice.grid(row=2, column=2, sticky="w", padx=(12, 0))

        ramec_dnu = ttk.Frame(obdobi)
        ramec_dnu.grid(row=3, column=0, columnspan=3, sticky="w", pady=(8, 0))
        self.dny = {}
        # Uloží původní dny, aby při ukládání poznal, zda uživatel dny změnil
        self.puvodni_dny = list(data["dny"])
        for i, den in enumerate(dict.fromkeys(TYDEN + data["dny"])):
            self.dny[den] = tk.BooleanVar(value=den in data["dny"])
            ttk.Checkbutton(ramec_dnu, text=DNY_POPIS.get(den, den), variable=self.dny[den],
                            command=self.obnov_obdobi).grid(row=0, column=i, sticky="w", padx=(0, 6))

    def vytvor_obsazeni(self, pocty):
        """Vykreslí počty lékařů na směnách (Po–Pá / So–Ne) a uchová výchozí limity odpočinku z JSONu."""
        data = self.editor.data
        smeny_ram = ttk.LabelFrame(self.ramec, text="Obsazení směn", padding=8)
        smeny_ram.pack(fill="x", pady=(0, 8))
        self.pocty = {}
        for radek, (klic, text) in enumerate(SKUPINY_POCTU.items()):
            self.pocty[klic] = tk.StringVar(value=str(pocty.get(klic, data.get("pocet_lekaru", 1))))
            ttk.Label(smeny_ram, text=f"Lékařů – {text}:").grid(row=radek, column=0, sticky="w")
            ttk.Spinbox(smeny_ram, textvariable=self.pocty[klic], from_=1, to=20,
                        width=5).grid(row=radek, column=1, sticky="w", padx=6)
        # Uloží původní počty, aby se při bezezměnovém uložení nepřepsaly případné ruční výjimky z JSONu
        self.puvodni_pocty = {klic: v.get() for klic, v in self.pocty.items()}

        # Uchovává limity odpočinku načtené z JSONu, aby se při uložení z editoru zachovaly
        vypnuto = data.get("bez_ochrany_odpocinku") is True
        tydne = None if vypnuto else data.get("max_sluzeb_tydne", VYCHOZI_MAX_SLUZEB_TYDNE)
        self.max_tydne = tk.StringVar(value="" if tydne is None else str(tydne))

        po_sobe = None if vypnuto else data.get("max_dni_po_sobe", VYCHOZI_MAX_DNI_PO_SOBE)
        self.max_po_sobe = tk.StringVar(value="" if po_sobe is None else str(po_sobe))


    def vytvor_pozadavky(self):
        """Vykreslí seznam požadovaných atestací na směně a ovládání pro jejich přidání/odebrání."""
        poz_ram = ttk.LabelFrame(self.ramec, text="Požadované atestace na směně", padding=8)
        poz_ram.pack(fill="both", expand=True)
        self.seznam_pozadavku = tk.Listbox(poz_ram, height=6, exportselection=False)
        self.seznam_pozadavku.pack(fill="x")
        ttk.Button(poz_ram, text="Odebrat vybraný požadavek", command=self.odeber_pozadavek).pack(anchor="w", pady=4)
        pridat = ttk.Frame(poz_ram)
        pridat.pack(fill="x", pady=(4, 0))
        self.poz_atestace = tk.StringVar()
        self.poz_pocet = tk.StringVar(value="1")
        self.poz_smena = tk.StringVar(value="obě")
        ttk.Label(pridat, text="Atestace:").pack(side="left")
        self.pole_poz_atestace = ttk.Combobox(pridat, textvariable=self.poz_atestace, state="readonly", width=22)
        self.pole_poz_atestace.pack(side="left", padx=(4, 10))
        ttk.Label(pridat, text="Nejméně lékařů:").pack(side="left")
        ttk.Spinbox(pridat, textvariable=self.poz_pocet, from_=1, to=10, width=4).pack(side="left", padx=(4, 10))
        ttk.Label(pridat, text="Směna:").pack(side="left")
        ttk.Combobox(pridat, textvariable=self.poz_smena, values=["obě", "den", "noc"],
                     state="readonly", width=6).pack(side="left", padx=(4, 10))
        ttk.Button(pridat, text="+ Přidat", command=self.pridej_pozadavek).pack(side="left")

    def obnov_pozadavky(self):
        """Obnoví nabídku atestací a seznam pravidel min_atestace / min_ze_skupiny."""
        atestace = list(self.editor.data.get("atestace", {}))
        self.pole_poz_atestace.configure(values=atestace)
        if self.poz_atestace.get() not in atestace:
            self.poz_atestace.set(atestace[0] if atestace else "")
        self.seznam_pozadavku.delete(0, "end")
        # Ukládá skutečné indexy v data["pravidla"], aby šlo vybraný požadavek přesně smazat
        self.poz_indexy = []
        for idx, p in enumerate(self.editor.data["pravidla"]):
            if p.get("typ") in ("min_atestace", "min_ze_skupiny"):
                self.poz_indexy.append(idx)
                kdo = f"atestace {p['atestace']}" if "atestace" in p else ", ".join(p.get("lekari", []))
                smena = f", směna: {p['smena']}" if p.get("smena") else ""
                self.seznam_pozadavku.insert("end", f"{kdo} — nejméně lékařů: {p.get('min_lekaru', 1)}{smena}")

    def pridej_pozadavek(self):
        """Přidá nové pravidlo min_atestace do zadání."""
        nazev = self.poz_atestace.get().strip()
        if not nazev:
            messagebox.showerror("Chyba", "Nejprve zaškrtněte atestaci alespoň jednomu lékaři na jeho kartě.",
                                 parent=self.editor.okno)
            return
        if not self.poz_pocet.get().isdecimal() or int(self.poz_pocet.get()) < 1:
            messagebox.showerror("Chyba", "Nejméně lékařů musí být kladné celé číslo.", parent=self.editor.okno)
            return
        pravidlo = {"typ": "min_atestace", "atestace": nazev, "min_lekaru": int(self.poz_pocet.get())}
        if self.poz_smena.get() != "obě":
            pravidlo["smena"] = self.poz_smena.get()
        self.editor.data["pravidla"].append(pravidlo)
        self.obnov_pozadavky()

    def odeber_pozadavek(self):
        """Smaže označený požadavek na atestaci ze seznamu pravidel."""
        vybrano = self.seznam_pozadavku.curselection()
        if not vybrano:
            return
        del self.editor.data["pravidla"][self.poz_indexy[vybrano[0]]]
        self.obnov_pozadavky()

    def zapis_do_dat(self, data):
        """Zapíše období, počty lékařů a limity do slovníku data a vyčistí pravidla od zaniklých dnů."""
        data["dny"] = self.aktivni_dny()
        mesic = self.vybrany_mesic()
        # V režimu měsíce uloží mesic + od_dne a smaže tydny; v režimu týdnů naopak
        if mesic:
            if not self.od_dne.get().isdecimal():
                raise ValueError("Den začátku musí být číslo.")
            data.pop("tydny", None)
            data["mesic"], data["od_dne"] = mesic, int(self.od_dne.get())
        else:
            if not self.tydny.get().isdecimal() or int(self.tydny.get()) < 1:
                raise ValueError("Počet týdnů musí být kladné číslo.")
            if int(self.tydny.get()) > 1 or "tydny" in data:
                data["tydny"] = int(self.tydny.get())
            data.pop("mesic", None)
            data.pop("od_dne", None)
        # Přepočítá pocet_lekaru a vyjimky_poctu jen tehdy, když uživatel počty nebo dny změnil
        pocty = {klic: v.get() for klic, v in self.pocty.items()}
        if pocty != self.puvodni_pocty or data["dny"] != self.puvodni_dny:
            if not all(p.isdecimal() and int(p) > 0 for p in pocty.values()):
                raise ValueError("Počty lékařů na směně musí být kladná čísla.")
            # Výchozí počet bere z první směny ve všední den; ostatní odlišné hodnoty uloží jako výjimky
            zaklad = int(pocty[data["smeny"][0], False])
            data["pocet_lekaru"] = zaklad
            vikend = [d for d in data["dny"] if d in ("So", "Ne")]
            vsedni = [d for d in data["dny"] if d not in ("So", "Ne")]
            data["vyjimky_poctu"] = [
                {"dny": vikend if je_vikend else vsedni, "smena": smena, "pocet": int(pocet)}
                for (smena, je_vikend), pocet in pocty.items()
                if smena in data["smeny"] and int(pocet) != zaklad and (vikend if je_vikend else vsedni)
            ]
        tydne = self.max_tydne.get().strip()
        if tydne and not tydne.isdecimal():
            raise ValueError("Max služeb týdně musí být číslo, nebo prázdné.")
        data["max_sluzeb_tydne"] = int(tydne) if tydne else None
        po_sobe = self.max_po_sobe.get().strip()
        if po_sobe and not po_sobe.isdecimal():
            raise ValueError("Max dnů po sobě musí být číslo, nebo prázdné.")
        data["max_dni_po_sobe"] = int(po_sobe) if po_sobe else None
        # Vyčistí pravidla od dnů, které už po zkrácení období nebo odškrtnutí dne v kalendáři neexistují
        kal = self.aktualni_kalendar()
        platne_dny = set(kal.dny)
        vycistena = []
        for p in data["pravidla"]:
            if p.get("dny") is None:
                vycistena.append(p)
                continue
            dny = [d for d in p["dny"] if any(x in platne_dny for x in kal.rozbal_dny([d]))]
            if dny:
                vycistena.append({**p, "dny": dny})
        data["pravidla"] = vycistena