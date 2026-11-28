"""Corre los notebooks de punta a punta sin guardarlos. Si alguno falla, sale con error.

uv run python scripts/correr_notebooks.py
"""

import sys
import time
from pathlib import Path

import nbformat
from nbclient import NotebookClient
from nbclient.exceptions import CellExecutionError

CARPETA = Path(__file__).resolve().parents[1] / "notebooks"


def main() -> int:
    fallas = 0
    for ruta in sorted(CARPETA.glob("*.ipynb")):
        nb = nbformat.read(ruta, as_version=4)
        inicio = time.time()
        try:
            NotebookClient(
                nb, timeout=900, resources={"metadata": {"path": str(CARPETA)}}
            ).execute()
            print(f"{ruta.name}: ok en {time.time() - inicio:.0f}s")
        except CellExecutionError as e:
            fallas += 1
            print(f"{ruta.name}: fallo\n{e}")
    return 1 if fallas else 0


if __name__ == "__main__":
    sys.exit(main())
