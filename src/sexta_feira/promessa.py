"""Detecta quando o modelo PROMETE uma ação, ou diz que a FEZ, sem ter rodado a ferramenta correspondente.
Também esconde o registro "[ferramentas usadas ...]", que só o PROGRAMA escreve no histórico."""
import re

MARCADOR = "[ferramentas usadas"

_VERBOS = r"lembrar|avisar|cancelar|mover|criar|abrir|preparar|restaurar|gerar|enviar|apagar|montar|agendar|marcar|editar|alterar|trocar|acrescentar|copiar|renomear"
_EU = r"cancelei|movi|criei|abri|preparei|restaurei|enviei|apaguei|agendei|marquei|montei|editei|alterei|troquei|acrescentei|copiei|renomeei"
PROMESSA = re.compile(r"\b(vou|irei)\s+(?:agora\s+)?(" + _VERBOS + r")\b|\b(" + _EU + r")\b", re.I)

_PART = r"(?:cancelad|ativad|desativad|ligad|desligad|programad|movid|criad|restaurad|enviad|apagad|agendad|marcad|preparad|montad|editad|alterad|trocad|acrescentad|copiad|renomead)[oa]s?"
FEITO = re.compile(
    r"\b(?:foi|foram|ficou|ficaram)\s+(?:\w+\s+){0,2}?" + _PART + r"\b|"
    r"\b(?:" + _EU + r")\b", re.I)
# "Planilha criada", "Pronto: evento criado" contam; "você tem UM evento agendado", "o evento marcado para..." só descrevem
FEITO_NOME = re.compile(r"\b(?:planilha|arquivo|compromisso|evento|rascunho|pasta|c[ée]lula|linha|trecho|lembrete|rotina|alarme)s?\s+" + _PART + r"\b", re.I)
_DESCREVE = re.compile(r"\b(?:o|a|os|as|um|uma|uns|umas|seu|sua|seus|suas|meu|minha|nenhum|nenhuma|outro|outra|esse|essa|este|esta|"
                       r"aquele|aquela|do|da|dos|das|no|na|nos|nas|ao|pelo|pela|dois|duas|tr[eê]s|tem|t[eê]m|h[aá]|possui|existe|existem|"
                       r"aparece|aparecem|consta|constam)\s+$", re.I)
_NEG = re.compile(r"\b(?:n[ãa]o|nada|nenhum[a]?|nunca|jamais|sem)\b", re.I)
_FRASES = re.compile(r"[.!?;\n]+")
_MARCA_RE = re.compile(r"\n?\[ferramentas usadas[^\]]*\]", re.I)


def limpar_marcador(texto):
    return _MARCA_RE.sub("", texto or "")


def prometeu(texto):
    """Diz que VAI fazer (ou que fez, na 1ª pessoa). Frases com negação ('não criei nada', 'não vou mover') não contam."""
    for frase in _FRASES.split(limpar_marcador(texto)):
        if frase.strip() and not _NEG.search(frase) and PROMESSA.search(frase):
            return True
    return False


def afirmou_feito(texto):
    """Diz que algo JÁ foi feito (movido, criado...). Frases com negação ('não foi criada', 'nada foi movido') não contam."""
    for frase in _FRASES.split(limpar_marcador(texto)):
        if not frase.strip() or _NEG.search(frase):
            continue
        if FEITO.search(frase):
            return True
        for m in FEITO_NOME.finditer(frase):
            if not _DESCREVE.search(frase[:m.start()]):
                return True
    return False


class FiltroMarcador:
    """Tira do texto que vai para a tela o registro falso '[ferramentas usadas ...]', mesmo quando ele chega em pedaços."""

    def __init__(self):
        self.buf = ""
        self.dentro = False

    def _parcial(self):
        baixo = self.buf.lower()
        for k in range(min(len(MARCADOR) - 1, len(baixo)), 0, -1):
            if MARCADOR.startswith(baixo[-k:]):
                return k
        return 0

    def alimentar(self, texto):
        self.buf += texto
        saida = []
        while True:
            if self.dentro:
                j = self.buf.find("]")
                if j < 0:
                    self.buf = ""
                    break
                self.buf = self.buf[j + 1:]
                self.dentro = False
                continue
            i = self.buf.lower().find(MARCADOR)
            if i >= 0:
                saida.append(self.buf[:i].rstrip("\n "))
                self.buf = self.buf[i + len(MARCADOR):]
                self.dentro = True
                continue
            k = self._parcial()
            if k:
                saida.append(self.buf[:-k])
                self.buf = self.buf[-k:]
            else:
                saida.append(self.buf)
                self.buf = ""
            break
        return "".join(saida)

    def finalizar(self):
        resto = "" if self.dentro else self.buf
        self.buf = ""
        self.dentro = False
        return resto
