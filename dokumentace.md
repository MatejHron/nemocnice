# Plánování služeb lékařů

| | |
|---|---|
| **Autor** | Matěj Hron |
| **Email** | matej.h56@gmail.com|
| **Škola** | SPŠE Ječná, školní projekt |
| **Datum** | 30. 12. 2026|

## 1. Požadavky
**Funkční požadavky:**
- Zadání nemocnice: lékaři, atestace, období, počty lékařů na směnách a pravidla.
- Nastavení před startem: počet procesů a režim všechna řešení, nejlepší z n řešení a nejlepší z řešení nalezených za x sekund.
- Ovládání za běhu: start, stav procesů, pauza, resume, restart, zastavení a ukončení všech procesů.
- Logování.

**Technické požadavky:** 
- skutečný paralelismus 
- spuštění bez IDE

## 2. Architektura
Vzory: **Strategy** pravidla dědí z třídy `Rule` a **Master–Worker** (manager rozděluje práci workerům).

```mermaid
%%{init: {'flowchart': {'curve': 'linear'}}}%%
flowchart TD
    GUI["Gui (gui.py)"]
    ED["Editor (editor.py)"]
    KL["KartaLekare"]
    OD["OddeleniZalozka"]
    CON["Console (console.py)"]
    MGR["SearchManager (manager.py)"]
    WRK["Worker × N (worker.py)"]
    LOG["DiskLogger + output.py"]
    SOL["Solver (solver.py)"]
    CFG["Config (config.py)"]
    KAL["ShiftCalendar"]
    SCR["Scoring"]
    RUL["Rule (9 pravidel)"]

    GUI --> ED
    ED --> KL
    ED --> OD
    GUI --> CON
    CON --> MGR
    MGR -->|Queue, Event, Value, Array| WRK
    WRK --> LOG
    WRK --> SOL
    SOL --> CFG
    CFG --> KAL
    CFG --> SCR
    CFG --> RUL
```

## 3. Běh aplikace

```mermaid
sequenceDiagram
    participant Uživatel
    participant GUI
    participant Manager as SearchManager
    participant Worker as Worker × N

    Uživatel->>GUI: Klikne Hledat rozpisy
    GUI->>GUI: Zkontroluje zadání a řešitelnost
    GUI->>Manager: Spustí výpočet (zadání, režim, procesy)
    Manager->>Worker: Rozdělí úlohy přes Queue
    Worker-->>GUI: Průběžně hlásí počty (Array)
    Uživatel->>GUI: Pozastavit / Pokračovat
    GUI->>Manager: Přepne Event (bezi)
    Manager->>Worker: Pozastaví / obnoví procesy
    Manager->>Worker: Konec (limit / timeout)
    Worker-->>Manager: Zapíše Top 1 000 do CSV a skončí
    Manager-->>GUI: Všechny procesy skončily
    GUI-->>Uživatel: Zobrazí nejlepší rozpis
```

## 4. Rozhraní, protokoly a závislosti
- **Prostředí:** Python 3.10+ (testováno na 3.14.7).
- **Rozhraní procesů:** `Queue`, `Event`, `Value`, `Array` (`multiprocessing`) a soubory JSON/CSV.
- **Knihovny třetích stran:** žádné (pouze standardní knihovny Pythonu).

## 5. Právní a licenční aspekty
Jedná se o školní projekt. Zdrojový kód aplikace je pod licencí MIT a standardní knihovna Pythonu pod PSF License. 

## 6. Konfigurace

### Konfigurační soubor (`*.json`)
| Klíče | Hodnoty a význam |
|---|---|
| `lekari`, `dny`, `smeny`, `pravidla` | **povinné**; unikátní jména (bez `+`, `;`), dny `Po`–`Ne`, směny `["den","noc"]` / `["den"]` / `["noc"]` |
| `tydny` / `mesic`, `od_dne` | počet týdnů (`>= 1`, výchozí `1`) nebo měsíc `"RRRR-MM"` od dne `1–31` |
| `pocet_lekaru`, `vyjimky_poctu` | lékařů na směně (výchozí `1`) a výjimky pro vybrané dny/směny |
| `atestace`, `preference` | např. `{"chirurgie": ["Adam"]}`, nezávazná přání `{"Ivan": "noc"}` |
| `max_sluzeb_tydne`, `max_dni_po_sobe`, `bez_ochrany_odpocinku` | *(jen v JSON)* výchozí limity `4` a `3` (`null` = bez limitu); `true` vypne automatický odpočinek |
| `bodovani`, `vyrovnavat_sluzby` | *(jen v JSON)* váhy `preference: 1`, `rozdil_sluzeb: 5`, `dny_po_sobe: 2` (nebo `false`); vyrovnávání výchozí `true` |

**Pravidla (`typ`):** `jedna_sluzba_denne`, `po_nocni_ne_denni`, `nedostupny`, `pocet_sluzeb`, `min_atestace`, `min_ze_skupiny`, `povinny_partner`, `nesmi_spolu`, `max_po_sobe`.

### Nastavení v GUI před spuštěním
Režim výpočtu (omezený počet `>= 1`, časový limit v sekundách `>= 1` nebo všechny možnosti) a počet procesů (`1` až počet jader CPU, nejvýš `61`).

## 7. Instalace, spuštění a návod
Stačí nainstalovaný **Python 3.10+** (žádné externí balíčky se neinstalují) a zkopírovaná složka projektu.

- **Spuštění:** dvojklikem na `spustit.pyw`, nebo v příkazovém řádku (CMD) ze složky projektu příkazem `py spustit.pyw`.
- **Základní použití:**
  1. Vyber zadání tlačítkem **Otevřít jiné** nebo ho uprav přes **Upravit**.
  2. Zvol režim vyhledávání a počet procesů.
  3. Klikni na **▶ Hledat rozpisy**. Za běhu lze použít **Pozastavit / Pokračovat**, **Zastavit**, **Podrobnosti** nebo spustit **Hledat znovu**.
  4. Po skončení se zobrazí nejlepší rozpis.

## 8. Chybové stavy
| Chyba | Řešení |
|---|---|
| Chybné zadání nebo vstup | Zobrazí se česká hláška a výpočet se nespustí. |
| Neřešitelné zadání | Program vypíše důvod, např. `Pa: dostupných lékařů: 2, potřeba 4`. |
| Pád workeru | Hláška v GUI a traceback v `worker_i.log`. |
| Pád systému | Logy zůstanou na disku díky `os.fsync()`. |


## 9. Ověření, testování a validace
- otestování `py test\test_pravidla.py`
- Scénáře ze zadání: **VO1** 4 rozpisy, **VT2** nalezeny platné rozpisy, **VU3** 10 různých, **O4V** platný 4týdenní rozpis, **R5X** správně označeno jako neřešitelné.
- Ověřeny všechny 3 režimy, pauza, resume, stop, editor, exporty a běh 2 instancí. Všechny požadavky jsou splněné.

## 10. Přehled verzí a známá omezení
- **v0.1:** základní backtracking a paralelismus.
- **v0.2:** logování na disk a bodování řešení.
- **v0.3:** rozdělení projektu do tříd a modulů.
- **v1.0:** grafické rozhraní, editor karet lékařů, Top 1 000 a exporty pro Excel.

**Omezení:** 
- velká zadání nejdou spočítat celá (nutný limit nebo timeout), nejvýš `61` procesů na Windows, vypnutí ochrany odpočinku jen v JSON.
- neřeší se plán z minulého měsíce

## 11. Import a export dat
- **Import (`*.json`, UTF-8):** kontrola povinných klíčů (`lekari`, `dny`, `smeny`, `pravidla`) a platnosti dat; nepovinné položky viz sekce 6.
- **Export (`*.csv`, UTF-8-SIG, oddělovač `;`):** výstupy běhu v `vysledky/<čas>_<PID>/`, export celého rozpisu (`rozpis_<název>.csv`) a složka `rozpisy_lekaru_<název>/` se souborem `Den;Směna` pro každého lékaře.