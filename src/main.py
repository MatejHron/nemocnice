import sys
from pathlib import Path

from console import Console

if __name__ == "__main__":
    vychozi = Path(__file__).parent.parent / "zadani.json"
    Console(Path(sys.argv[1]) if len(sys.argv) > 1 else vychozi).run()
