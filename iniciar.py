import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent / "src"))

from sexta_feira.servidor import iniciar

if __name__ == "__main__":
    iniciar()
