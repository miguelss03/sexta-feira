"""Desconecta a Sexta-Feira do Google: revoga o acesso e apaga o token do cofre. Rode: uv run python desconectar_google.py"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent / "src"))
from sexta_feira import workspace  # noqa: E402

r = workspace.desconectar()
print("Acesso revogado no Google." if r["revogado_no_google"] else
      "Não consegui avisar o Google (sem internet?). O token local foi apagado; para garantir, remova o app em myaccount.google.com/permissions.")
print("Token apagado do cofre. Para conectar de novo: uv run python conectar_google.py")
