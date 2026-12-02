"""Detecta quando o modelo PROMETE uma ação, ou diz que a FEZ, sem ter rodado a ferramenta correspondente."""
import re

MARCADOR = "[ferramentas usadas"  # registro que só o PROGRAMA escreve no histórico; se o modelo escrever, é invenção

PROMESSA = re.compile(
    r"\b(vou|irei)\s+(?:agora\s+)?(mover|criar|abrir|preparar|restaurar|gerar|enviar|apagar|montar|agendar|marcar)\b|"
    r"\b(criei|movi|abri|preparei|restaurei|enviei|apaguei|agendei|marquei|montei)\b", re.I)

_PART = r"(?:movid|criad|restaurad|enviad|apagad|agendad|marcad|preparad|montad)[oa]s?"
FEITO = re.compile(
    r"(?<!n[ãa]o )(?<!ainda n[ãa]o )\b(?:foi|foram|ficou|ficaram)\s+(?:\w+\s+){0,2}?" + _PART + r"\b|"
    r"\b(?:movi|criei|abri|preparei|restaurei|enviei|apaguei|agendei|marquei|montei)\b|"
    r"\b(?:planilha|arquivo|compromisso|evento|rascunho|pasta)\s+" + _PART + r"\b", re.I)

_MARCA_RE = re.compile(r"\n?\[ferramentas usadas[^\]]*\]", re.I)


def prometeu(texto):
    return bool(PROMESSA.search(texto or ""))


def afirmou_feito(texto):
    """Diz que algo JÁ foi feito (movido, criado...). Frases negadas ('não foi criada') não contam."""
    return bool(FEITO.search(texto or "")) or MARCADOR in (texto or "").lower()


def limpar_marcador(texto):
    return _MARCA_RE.sub("", texto or "")
