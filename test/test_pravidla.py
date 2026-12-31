import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from shift_rules import (ForbiddenTogether, MaxConsecutiveDays, MaxShiftsPerWeek,
                         MinFromGroup, NoDayAfterNight, OneShiftPerDay,
                         RequiredPartner, ShiftCount, Unavailable)

sloty = [("Po", "den"), ("Po", "noc"), ("Ut", "den")]
A, B, C, D = ("Adam",), ("Barbora",), ("Cyril",), ("David",)

jedna = OneShiftPerDay()
assert not jedna.smi([A], A, sloty)
assert jedna.smi([A], B, sloty)
assert jedna.smi([A, B], A, sloty)
assert not jedna.smi([("Adam", "Eva")], ("Barbora", "Eva"), sloty)

po_nocni = NoDayAfterNight()
assert not po_nocni.smi([A, B], B, sloty)
assert po_nocni.smi([A, B], A, sloty)
assert po_nocni.smi([], A, sloty)
assert not po_nocni.smi([A, ("Barbora", "Cyril")], ("Cyril", "David"), sloty)

jen_noc = Unavailable("Cyril", smena="den")
assert not jen_noc.smi([], ("Adam", "Cyril"), sloty)
assert jen_noc.smi([], A, sloty)
assert jen_noc.smi([A], C, sloty)
bez_pondeli = Unavailable("Adam", dny=["Po"])
assert not bez_pondeli.smi([B, C], A, [("Po", "den")] * 3)
assert bez_pondeli.smi([B, C], A, sloty)

pocet = ShiftCount("Adam", min_sluzeb=2, max_sluzeb=2)
assert not pocet.smi([A, A], A, sloty)
assert pocet.smi([A, A], B, sloty)
assert not pocet.smi([B, B], B, sloty)
assert pocet.smi([B, A], A, sloty)
assert not pocet.smi([("Adam", "Eva")] * 2, ("Adam", "Barbora"), sloty)

assert MinFromGroup(["Adam"]).smi([], ("Adam", "Eva"), sloty)
assert not MinFromGroup(["Adam"]).smi([], ("Barbora", "Eva"), sloty)
assert RequiredPartner("David", ["Adam"]).smi([], ("Adam", "David"), sloty)
assert not RequiredPartner("David", ["Adam"]).smi([], ("David", "Eva"), sloty)
assert not ForbiddenTogether(["Barbora", "Cyril"]).smi([], ("Barbora", "Cyril"), sloty)
assert ForbiddenTogether(["Barbora", "Cyril"], dny=["Ut"]).smi([], ("Barbora", "Cyril"), sloty)
assert not ForbiddenTogether(["Adam", "Barbora", "Cyril"]).smi([], ("Adam", "Barbora"), sloty)
gabriela = MaxConsecutiveDays("Gabriela", 1, smena="noc")
sloty_noci = [("Po", "den"), ("Po", "noc"), ("Ut", "den"), ("Ut", "noc")]
G, X = ("Gabriela",), ("Xaver",)
assert not gabriela.smi([X, G, X], G, sloty_noci)
assert gabriela.smi([G, X, X], G, sloty_noci)
assert gabriela.smi([X, X, X], G, sloty_noci)

tydenni = MaxShiftsPerWeek(1, [1, 1, 1])
assert not tydenni.smi([A], A, sloty)
assert tydenni.smi([A], B, sloty)

sloty_pa = [("Pa", "den"), ("Pa", "noc")]
volni = [{"Adam", "Barbora"}, {"Adam", "Barbora"}]
assert "Pa" in jedna.kontrola_predem(volni, sloty_pa, [2, 2])
assert jedna.kontrola_predem(volni, sloty_pa, [1, 1]) is None
assert not Unavailable("Adam", dny=["Pa"]).dostupny("Adam", ("Pa", "den"))

print("Pravidla v pořádku")