"""Detecta quando o modelo PROMETE uma ação (ou diz que a fez) sem ter chamado nenhuma ferramenta."""
import re

PROMESSA = re.compile(
    r"\b(vou|irei)\s+(?:agora\s+)?(mover|criar|abrir|preparar|restaurar|gerar|enviar|apagar|montar|agendar|marcar)\b|"
    r"\b(criei|movi|abri|preparei|restaurei|enviei|apaguei|agendei|marquei|montei)\b", re.I)


def prometeu(texto):
    return bool(PROMESSA.search(texto or ""))
