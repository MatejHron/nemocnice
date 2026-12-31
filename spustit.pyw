import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "src"))

from gui import spust

if __name__ == "__main__":
    spust()