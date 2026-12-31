import sys
from pathlib import Path

from console import Console

if __name__ == "__main__":
    # __file__ = src/main.py -> .parent = src -> .parent.parent = kořenová složka projektu
    vychozi = Path(__file__).parent.parent / "zadani.json"
    # Pokud uživatel předal cestu k zadání jako argument v příkazové řádce, použije ji; jinak výchozí
    Console(Path(sys.argv[1]) if len(sys.argv) > 1 else vychozi).run()
