"""Memoria permanente da Sexta-Feira (Fase 2): SQLite local em dados/memoria.db, fora do Git."""
import re
import sqlite3
import time
from contextlib import closing
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
DADOS = RAIZ / "dados"
DB = DADOS / "memoria.db"

ESQUEMA = """
CREATE TABLE IF NOT EXISTS fatos (
  id INTEGER PRIMARY KEY,
  chave TEXT NOT NULL UNIQUE,
  valor TEXT NOT NULL,
  origem TEXT,
  criado_em TEXT DEFAULT (datetime('now','localtime')),
  atualizado_em TEXT DEFAULT (datetime('now','localtime'))
);
CREATE TABLE IF NOT EXISTS conversa (
  id INTEGER PRIMARY KEY,
  quando TEXT DEFAULT (datetime('now','localtime')),
  quem TEXT CHECK (quem IN ('voce','assistente')),
  texto TEXT NOT NULL
);
CREATE VIRTUAL TABLE IF NOT EXISTS conversa_fts USING fts5(
  texto, content='conversa', content_rowid='id',
  tokenize='unicode61 remove_diacritics 2');
CREATE TRIGGER IF NOT EXISTS conversa_ai AFTER INSERT ON conversa BEGIN
  INSERT INTO conversa_fts(rowid, texto) VALUES (new.id, new.texto);
END;
CREATE TRIGGER IF NOT EXISTS conversa_ad AFTER DELETE ON conversa BEGIN
  INSERT INTO conversa_fts(conversa_fts, rowid, texto) VALUES ('delete', old.id, old.texto);
END;
"""

PARADAS = set("""que com para por uma uns umas dos das nos nas num numa meu minha meus minhas seu sua seus suas
 voce você vc eu ele ela isso isto esse essa este esta aqui ali qual quais quando onde como mais menos muito
 sobre disse falei falou fale dizer pelo pela entre ate até nao não sim tem ter foi era são sao ser estar""".split())

PADROES_SEGREDO = [
    r"AIza[0-9A-Za-z_\-]{20,}",
    r"\b(?:sk|pk)-[A-Za-z0-9_\-]{16,}",
    r"\b\d{3}\.\d{3}\.\d{3}-\d{2}\b",
    r"(?i)\b(?:senha|password|token|chave de api)\b\s*[:=]\s*\S+",
    r"[A-Za-z0-9_\-]{40,}",
]

AJUDA = """Comandos da memória (rodam no seu computador, sem enviar nada ao Google):
- lembra que <frase>  (ou /lembra chave = valor)  guarda um fato
- /fatos  ou  "o que você sabe sobre mim?"  lista os fatos
- /buscar <palavras>  procura no histórico de conversas
- /corrige <nº> <novo texto>  corrige um fato
- /esquece <nº>  apaga um fato
- /esquece periodo AAAA-MM-DD AAAA-MM-DD  apaga conversas de um período (pede confirmação)
- /esquece tudo  apaga toda a memória (pede confirmação)
- /confirmo  confirma o apagamento pedido há pouco
- /exportar  gera dados/memoria-exportada.md
- /backup  copia o banco para dados/backup/
- /log  ou  "o que você fez hoje?"  mostra o que as ferramentas fizeram hoje"""

_pendente = {}


def _con():
    DADOS.mkdir(exist_ok=True)
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    con.executescript(ESQUEMA)
    return con


def _br(ts, hora=False):
    try:
        d = datetime.strptime(ts[:19], "%Y-%m-%d %H:%M:%S")
        return d.strftime("%d/%m/%Y %H:%M" if hora else "%d/%m/%Y")
    except Exception:
        return ts or ""


def _luhn(numero):
    soma, alterna = 0, False
    for d in reversed(numero):
        n = int(d)
        if alterna:
            n *= 2
            if n > 9:
                n -= 9
        soma += n
        alterna = not alterna
    return soma % 10 == 0


def parece_segredo(texto):
    if any(re.search(p, texto) for p in PADROES_SEGREDO):
        return True
    for m in re.finditer(r"(?<![\d])(?:\d[ -]?){12,18}\d(?![\d])", texto):
        digitos = re.sub(r"\D", "", m.group(0))
        if 13 <= len(digitos) <= 19 and _luhn(digitos):
            return True  # parece número de cartão
    return False


def registrar(quem, texto):
    if not texto.strip() or parece_segredo(texto):
        return
    with closing(_con()) as con:
        con.execute("INSERT INTO conversa (quem, texto) VALUES (?, ?)", (quem, texto[:4000]))
        con.commit()


def recuperar(pergunta, atuais=()):
    """Monta o bloco LEMBRANÇAS: fatos (até 30) e até 5 trechos relevantes do histórico."""
    linhas = []
    with closing(_con()) as con:
        for f in con.execute("SELECT id, valor, atualizado_em FROM fatos ORDER BY atualizado_em DESC LIMIT 30"):
            linhas.append("[FATO #%d · %s] %s" % (f["id"], _br(f["atualizado_em"]), f["valor"]))
        termos = [t for t in re.findall(r"\w{3,}", pergunta.lower()) if t not in PARADAS][:8]
        if termos:
            consulta = " OR ".join('"%s"' % t.replace('"', "") for t in termos)
            try:
                achados = con.execute(
                    "SELECT c.quando, c.quem, c.texto FROM conversa_fts JOIN conversa c ON c.id = conversa_fts.rowid "
                    "WHERE conversa_fts MATCH ? ORDER BY rank LIMIT 12", (consulta,)).fetchall()
            except sqlite3.OperationalError:
                achados = []
            vistos = {a["text"] for a in atuais}
            n = 0
            for a in achados:
                if a["texto"] in vistos:
                    continue
                linhas.append("[CONVERSA %s · %s] %s" % (_br(a["quando"], True), a["quem"], a["texto"][:300]))
                n += 1
                if n == 5:
                    break
    return "\n".join(linhas) if linhas else "(nada guardado ainda)"


def _listar():
    with closing(_con()) as con:
        fs = con.execute("SELECT id, valor, atualizado_em FROM fatos ORDER BY id").fetchall()
    if not fs:
        return "Ainda não guardei nenhum fato. Diga: lembra que ..."
    return "Fatos guardados:\n" + "\n".join("#%d · %s · %s" % (f["id"], _br(f["atualizado_em"]), f["valor"]) for f in fs)


def _guardar(frase):
    frase = frase.strip()
    if "?" in frase:
        return ("Sua mensagem mistura um fato com uma pergunta, então não guardei nada. "
                "Envie o fato sozinho (lembra que ...) e faça a pergunta em outra mensagem.")
    if "=" in frase:
        chave, valor = [x.strip() for x in frase.split("=", 1)]
    else:
        chave = valor = frase
    chave = chave.lower()[:80]
    if not chave or not valor:
        return "Não entendi o que guardar. Exemplo: lembra que meu café favorito é coado."
    with closing(_con()) as con:
        existia = con.execute("SELECT id FROM fatos WHERE chave = ?", (chave,)).fetchone()
        con.execute(
            "INSERT INTO fatos (chave, valor, origem) VALUES (?, ?, 'conversa') "
            "ON CONFLICT(chave) DO UPDATE SET valor = excluded.valor, atualizado_em = datetime('now','localtime')",
            (chave, valor))
        con.commit()
        fid = con.execute("SELECT id FROM fatos WHERE chave = ?", (chave,)).fetchone()["id"]
    return ("Atualizei o fato #%d: %s" if existia else "Guardei o fato #%d: %s") % (fid, valor) + "\n(Para apagar: /esquece %d)" % fid


def _buscar(termos):
    palavras = [t for t in re.findall(r"\w{2,}", termos.lower())]
    if not palavras:
        return "Diga o que procurar. Exemplo: /buscar reunião"
    consulta = " OR ".join('"%s"' % p.replace('"', "") for p in palavras[:8])
    with closing(_con()) as con:
        try:
            rs = con.execute(
                "SELECT c.quando, c.quem, snippet(conversa_fts, 0, '[', ']', '…', 12) AS trecho "
                "FROM conversa_fts JOIN conversa c ON c.id = conversa_fts.rowid "
                "WHERE conversa_fts MATCH ? ORDER BY rank LIMIT 5", (consulta,)).fetchall()
        except sqlite3.OperationalError:
            rs = []
    if not rs:
        return "Não achei nada no histórico sobre isso."
    return "Achei no histórico:\n" + "\n".join("%s · %s · %s" % (_br(r["quando"], True), r["quem"], r["trecho"]) for r in rs)


def _corrigir(num, texto):
    with closing(_con()) as con:
        if not con.execute("SELECT 1 FROM fatos WHERE id = ?", (num,)).fetchone():
            return "Não existe o fato #%d." % num
        con.execute("UPDATE fatos SET valor = ?, atualizado_em = datetime('now','localtime') WHERE id = ?", (texto.strip(), num))
        con.commit()
    return "Corrigi o fato #%d: %s" % (num, texto.strip())


def _esquecer_fato(num):
    with closing(_con()) as con:
        cur = con.execute("DELETE FROM fatos WHERE id = ?", (num,))
        con.commit()
    return "Apaguei o fato #%d." % num if cur.rowcount else "Não existe o fato #%d." % num


def _pedir_confirmacao(acao, args, descricao):
    _pendente.clear()
    _pendente.update({"acao": acao, "args": args, "ate": time.time() + 120})
    return "%s\nPara confirmar, envie /confirmo nos próximos 2 minutos. Isso não pode ser desfeito." % descricao


def _confirmar():
    if not _pendente or time.time() > _pendente.get("ate", 0):
        _pendente.clear()
        return "Não há nada pendente de confirmação (ou o prazo de 2 minutos acabou)."
    acao, args = _pendente["acao"], _pendente["args"]
    _pendente.clear()
    with closing(_con()) as con:
        if acao == "periodo":
            cur = con.execute("DELETE FROM conversa WHERE date(quando) BETWEEN ? AND ?", args)
            con.commit()
            return "Apaguei %d mensagens do período %s a %s." % (cur.rowcount, args[0], args[1])
        if acao == "tudo":
            nf = con.execute("DELETE FROM fatos").rowcount
            nc = con.execute("DELETE FROM conversa").rowcount
            con.commit()
            return "Apaguei toda a memória: %d fatos e %d mensagens." % (nf, nc)
    return "Ação desconhecida."


def _exportar():
    with closing(_con()) as con:
        fs = con.execute("SELECT id, valor, atualizado_em FROM fatos ORDER BY id").fetchall()
        cs = con.execute("SELECT quando, quem, texto FROM conversa ORDER BY id").fetchall()
    out = ["# Memória da Sexta-Feira", "", "Exportado em %s" % datetime.now().strftime("%d/%m/%Y %H:%M"), "", "## Fatos", ""]
    out += ["- #%d (%s): %s" % (f["id"], _br(f["atualizado_em"]), f["valor"]) for f in fs] or ["(nenhum)"]
    out += ["", "## Conversas", ""]
    dia = None
    for c in cs:
        d = _br(c["quando"])
        if d != dia:
            out += ["", "### " + d, ""]
            dia = d
        out.append("- %s · %s: %s" % (c["quando"][11:16], c["quem"], c["texto"].replace("\n", " ")))
    destino = DADOS / "memoria-exportada.md"
    destino.write_text("\n".join(out) + "\n", encoding="utf-8")
    return "Exportei %d fatos e %d mensagens para %s" % (len(fs), len(cs), destino)


def _backup():
    pasta = DADOS / "backup"
    pasta.mkdir(parents=True, exist_ok=True)
    destino = pasta / ("memoria-%s.db" % datetime.now().strftime("%Y%m%d-%H%M%S"))
    with closing(_con()) as con, closing(sqlite3.connect(destino)) as dst:
        con.backup(dst)
    return "Backup criado em %s" % destino


def tratar_comando(texto):
    """Devolve a resposta (texto) se a mensagem for um comando de memória; senão None."""
    t = texto.strip()
    baixo = t.lower()
    try:
        m = re.match(r"^(?:/lembra\s+(.+)|(?:lembra|lembre)(?:-se)?\s+que\s+(.+))$", t, re.I | re.S)
        if m:
            return _guardar(m.group(1) or m.group(2))
        if baixo in ("/fatos", "/memoria", "/memória") or re.search(r"o que (?:voc[eê]|vc) sabe sobre mim", baixo):
            return _listar()
        if baixo in ("/ajuda", "/comandos"):
            return AJUDA
        if baixo == "/buscar":
            return "Diga o que procurar. Exemplo: /buscar reunião"
        m = re.match(r"^/buscar\s+(.+)$", t, re.I | re.S)
        if m:
            return _buscar(m.group(1))
        m = re.match(r"^/corrige\s+(\d+)\s+(.+)$", t, re.I | re.S)
        if m:
            return _corrigir(int(m.group(1)), m.group(2))
        m = re.match(r"^/?esque[cç][ae]\s+(?:o\s+)?(?:fato\s+|item\s+)?#?(\d+)\s*[.!]*\s*$", t, re.I)
        if m:
            return _esquecer_fato(int(m.group(1)))
        m = re.match(r"^/esque[cç][ae]\s+periodo\s+(\d{4}-\d{2}-\d{2})\s+(\d{4}-\d{2}-\d{2})\s*$", t, re.I)
        if m:
            return _pedir_confirmacao("periodo", (m.group(1), m.group(2)),
                                      "Vou apagar as conversas de %s a %s." % (m.group(1), m.group(2)))
        if re.match(r"^/esque[cç][ae]\s+tudo\s*$", t, re.I):
            return _pedir_confirmacao("tudo", (), "Vou apagar TODOS os fatos e TODO o histórico.")
        if baixo == "/confirmo":
            return _confirmar()
        if baixo == "/exportar":
            return _exportar()
        if baixo == "/backup":
            return _backup()
        if t.startswith("/"):
            return "Não conheço esse comando, então não executei nada. Envie /ajuda para ver a lista."
    except Exception as e:
        return "Erro na memória (%s). Nada foi perdido; tente de novo ou me conte a mensagem." % type(e).__name__
    return None
