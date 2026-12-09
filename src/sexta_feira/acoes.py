"""Ferramentas da Fase 4: AMARELAS (mudam algo que dá para desfazer). Todas pedem confirmação na tela.
Nada aqui apaga de verdade, envia mensagem ou instala programa."""
import difflib
import json
import os
import re
import shutil
import subprocess
import unicodedata
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote, urlparse

from . import ferramentas
from .ferramentas import SEGREDOS, _resolver, ler_agenda
from .gate import Ferramenta, Risco
from .memoria import parece_segredo

EXT_TEXTO = (".txt", ".md", ".csv", ".tsv", ".json", ".html")
QUARENTENA = "quarentena"
_E_WINDOWS = os.name == "nt"
PERIGOSAS = ("HYPERLINK", "WEBSERVICE", "IMPORTDATA", "IMPORTXML", "IMPORTHTML", "IMPORTRANGE", "FILTERXML",
             "EXEC", "DDE", "RTD", "CALL(", "REGISTER", "HTTP", "FILE:", "|", "[", "\\")

# Programas que a Sexta-Feira pode abrir. Para liberar outro, acrescente uma linha (caminho completo se preciso).
APPS = {
    "bloco de notas": ["notepad.exe"],
    "calculadora": ["calc.exe"],
    "paint": ["mspaint.exe"],
    "explorador de arquivos": ["explorer.exe", None],  # None = a pasta permitida
}


# ----- pontes com o sistema (os testes trocam estas funções para nada abrir de verdade)
def _abrir_arquivo(caminho):
    if hasattr(os, "startfile"):
        os.startfile(caminho)
        return True
    return False


def _abrir_url(url):
    import webbrowser
    return bool(webbrowser.open(url))


def _rodar_programa(cmd):
    subprocess.Popen(cmd)


# ----- utilidades
def _nome_ok(alvo, raiz, extensoes=None):
    rel = alvo.relative_to(raiz)
    if not rel.parts:
        raise ValueError("indique um nome de arquivo")
    if any(p.startswith(".") for p in rel.parts):
        raise ValueError("nomes não podem começar com ponto")
    if rel.parts[0].lower() == QUARENTENA:
        raise ValueError("a pasta quarentena é reservada")
    if re.search(r'[<>:"|?*]', str(rel)):
        raise ValueError("o nome tem caracteres que o Windows não aceita")
    if alvo.name.lower().endswith(SEGREDOS):
        raise ValueError("esse tipo de arquivo é bloqueado")
    if extensoes and alvo.suffix.lower() not in extensoes:
        raise ValueError("extensão não permitida; use: " + ", ".join(extensoes))


def _slug(txt):
    t = unicodedata.normalize("NFKD", txt).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", t).strip("-")[:40] or "compromisso"


def _kb(n):
    return "%.1f KB" % (n / 1024)


# ----- criar arquivo de texto
def _pre_arquivo(caminho, conteudo):
    raiz, alvo = _resolver(caminho)
    _nome_ok(alvo, raiz, EXT_TEXTO)
    if alvo.exists():
        raise FileExistsError("já existe um arquivo com esse nome; escolha outro (eu não sobrescrevo)")
    if len(conteudo) > 200_000:
        raise ValueError("conteúdo grande demais (máximo de 200.000 caracteres)")
    if parece_segredo(conteudo):
        raise ValueError("o conteúdo parece ter chave, senha ou documento; não gravo isso")
    return raiz, alvo


def criar_arquivo(caminho, conteudo):
    raiz, alvo = _pre_arquivo(caminho, conteudo)
    alvo.parent.mkdir(parents=True, exist_ok=True)
    alvo.write_text(conteudo, encoding="utf-8", newline="\n")
    return {"criado": str(alvo.relative_to(raiz)).replace("\\", "/"), "caracteres": len(conteudo)}


def _frase_arquivo(caminho, conteudo):
    raiz, alvo = _pre_arquivo(caminho, conteudo)
    previa = conteudo.strip().replace("\n", " ")[:160]
    return "criar o arquivo '%s' (%d caracteres) na pasta permitida. Começa com: «%s»" % (
        str(alvo.relative_to(raiz)).replace("\\", "/"), len(conteudo), previa)


# ----- criar planilha
def _ler_abas(abas_json):
    try:
        abas = json.loads(abas_json)
    except Exception:
        raise ValueError("abas_json não é um JSON válido")
    if not isinstance(abas, list) or not abas or len(abas) > 10:
        raise ValueError("abas_json deve ser uma lista de 1 a 10 abas")
    formulas = linhas_total = 0
    for a in abas:
        if not isinstance(a, dict) or not isinstance(a.get("nome"), str) or not a["nome"].strip():
            raise ValueError("cada aba precisa de um 'nome'")
        if len(a["nome"]) > 31 or re.search(r"[\[\]:*?/\\]", a["nome"]):
            raise ValueError("nome de aba inválido: " + a["nome"][:40])
        cols = a.get("colunas", [])
        linhas = a.get("linhas", [])
        if not isinstance(cols, list) or not isinstance(linhas, list) or len(cols) > 50 or len(linhas) > 1000:
            raise ValueError("máximo de 50 colunas e 1000 linhas por aba")
        for cel in list(cols) + [c for l in linhas if isinstance(l, list) for c in l]:
            if isinstance(cel, str):
                if parece_segredo(cel):
                    raise ValueError("uma célula parece ter chave, senha ou documento")
                if cel.startswith("="):
                    if any(x in cel.upper() for x in PERIGOSAS):
                        raise ValueError("fórmula bloqueada por segurança: " + cel[:60])
                    formulas += 1
        linhas_total += len(linhas)
    return abas, formulas, linhas_total


def _pre_planilha(nome, abas_json):
    nome = nome.strip()
    if not nome.lower().endswith(".xlsx"):
        nome += ".xlsx"
    raiz, alvo = _resolver(nome)
    _nome_ok(alvo, raiz, (".xlsx",))
    if alvo.exists():
        raise FileExistsError("já existe uma planilha com esse nome; escolha outro (eu não sobrescrevo)")
    abas, formulas, linhas = _ler_abas(abas_json)
    return raiz, alvo, abas, formulas, linhas


def criar_planilha(nome, abas_json):
    raiz, alvo, abas, formulas, linhas_total = _pre_planilha(nome, abas_json)
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill
    except ImportError:
        raise RuntimeError("falta a biblioteca openpyxl (rode: uv add openpyxl)")
    wb = Workbook()
    wb.remove(wb.active)
    for a in abas:
        ws = wb.create_sheet(a["nome"].strip())
        cols = a.get("colunas", [])
        if cols:
            ws.append(cols)
            for c in ws[1]:
                c.font = Font(bold=True)
                c.fill = PatternFill("solid", fgColor="D9E1F2")
            ws.freeze_panes = "A2"
        for l in a.get("linhas", []):
            ws.append(l if isinstance(l, list) else [l])
        for i, col in enumerate(ws.columns, start=1):
            largura = max((len(str(c.value)) for c in col if c.value is not None), default=8)
            ws.column_dimensions[ws.cell(row=1, column=i).column_letter].width = min(50, largura + 2)
    alvo.parent.mkdir(parents=True, exist_ok=True)
    wb.save(alvo)
    return {"criado": str(alvo.relative_to(raiz)).replace("\\", "/"), "abas": len(abas), "linhas": linhas_total, "formulas": formulas}


def _frase_planilha(nome, abas_json):
    raiz, alvo, abas, formulas, linhas = _pre_planilha(nome, abas_json)
    return "criar a planilha '%s' com %d aba(s) (%s), %d linhas e %d fórmula(s)" % (
        str(alvo.relative_to(raiz)).replace("\\", "/"), len(abas), ", ".join(a["nome"] for a in abas), linhas, formulas)


# ----- compromisso (gera .ics; não envia convite a ninguém)
def _dt_in(s):
    s = s.strip()
    for f in ("%Y-%m-%d %H:%M", "%d/%m/%Y %H:%M", "%Y-%m-%dT%H:%M"):
        try:
            return datetime.strptime(s, f)
        except ValueError:
            pass
    raise ValueError("data inválida: use AAAA-MM-DD HH:MM")


def _periodo(inicio, fim):
    ini = _dt_in(inicio)
    fi = _dt_in(fim) if fim and fim.strip() else ini + timedelta(hours=1)
    if fi <= ini:
        raise ValueError("o fim precisa ser depois do início")
    if ini < datetime.now() - timedelta(minutes=1):
        raise ValueError("essa data já passou")
    return ini, fi


def _conflitos(ini, fi):
    dias = (ini.date() - datetime.now().date()).days + 1
    if dias > 60:
        return None, "não conferi conflitos (mais de 60 dias à frente)"
    try:
        ag = ler_agenda(dias)
    except FileNotFoundError:
        return None, "não conferi conflitos (não há arquivo .ics na pasta)"
    out = []
    for e in ag["eventos"]:
        if e["dia_inteiro"]:
            continue
        try:
            i = datetime.strptime(e["quando"], "%d/%m/%Y %H:%M")
            f = datetime.strptime(e["quando"][:11] + e["ate"], "%d/%m/%Y %H:%M") if e.get("ate") else i + timedelta(hours=1)
        except ValueError:
            continue
        if f <= i:
            f = i + timedelta(hours=1)
        if i < fi and f > ini:
            out.append("%s às %s" % (e["titulo"], e["quando"][11:]))
    return out, None


def _duplicados(titulo, ini):
    """Compromissos quase iguais (mesmo horário, título parecido) já existentes na agenda."""
    dias = (ini.date() - datetime.now().date()).days + 1
    if dias < 1 or dias > 60:
        return []
    try:
        ag = ler_agenda(dias)
    except FileNotFoundError:
        return []
    alvo, out = _norm_nome(titulo), []
    for e in ag["eventos"]:
        try:
            i = datetime.strptime(e["quando"], "%d/%m/%Y %H:%M")
        except ValueError:
            continue
        t = _norm_nome(e["titulo"])
        if abs((i - ini).total_seconds()) <= 15 * 60 and t and alvo and (
                t in alvo or alvo in t or difflib.SequenceMatcher(None, t, alvo).ratio() >= 0.6):
            out.append("%s às %s" % (e["titulo"], e["quando"][11:]))
    return out


def _esc(t):
    return t.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\r", "").replace("\n", "\\n")


def _frase_compromisso(titulo, inicio, fim="", local="", descricao=""):
    if not titulo.strip():
        raise ValueError("falta o título")
    ini, fi = _periodo(inicio, fim)
    conf, aviso = _conflitos(ini, fi)
    t = "criar o compromisso '%s' em %s das %s às %s%s e abrir o arquivo .ics para você importar (não envio convite a ninguém)." % (
        titulo.strip()[:100], ini.strftime("%d/%m/%Y"), ini.strftime("%H:%M"), fi.strftime("%H:%M"),
        (" em " + local.strip()[:80]) if local.strip() else "")
    dups = _duplicados(titulo, ini)
    if dups:
        t += " POSSÍVEL DUPLICADO: já existe " + "; ".join(dups) + "."
    if conf:
        t += " ATENÇÃO, CONFLITA COM: " + "; ".join(conf) + "."
    elif conf == []:
        t += " Sem conflito na agenda."
    else:
        t += " (" + aviso + ")"
    return t


def preparar_compromisso(titulo, inicio, fim="", local="", descricao=""):
    ini, fi = _periodo(inicio, fim)
    conf, _ = _conflitos(ini, fi)
    raiz, _ = _resolver("")
    pasta = raiz / "compromissos"
    pasta.mkdir(exist_ok=True)
    arq = pasta / ("%s-%s.ics" % (_slug(titulo), ini.strftime("%Y%m%d-%H%M")))
    if arq.exists():
        arq = pasta / ("%s-%s-%s.ics" % (_slug(titulo), ini.strftime("%Y%m%d-%H%M"), uuid.uuid4().hex[:4]))
    linhas = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Sexta-Feira//PT", "BEGIN:VEVENT",
              "UID:%s@sexta-feira" % uuid.uuid4(), "DTSTAMP:" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ"),
              "DTSTART:" + ini.strftime("%Y%m%dT%H%M%S"), "DTEND:" + fi.strftime("%Y%m%dT%H%M%S"),
              "SUMMARY:" + _esc(titulo.strip()[:100])]
    if local.strip():
        linhas.append("LOCATION:" + _esc(local.strip()[:80]))
    if descricao.strip():
        linhas.append("DESCRIPTION:" + _esc(descricao.strip()[:500]))
    linhas += ["END:VEVENT", "END:VCALENDAR"]
    arq.write_text("\r\n".join(linhas) + "\r\n", encoding="utf-8", newline="")
    aberto = False
    try:
        aberto = _abrir_arquivo(str(arq))
    except Exception:
        pass
    return {"arquivo": str(arq.relative_to(raiz)).replace("\\", "/"), "aberto_no_app_de_agenda": aberto,
            "conflitos": conf or [], "duplicados": _duplicados(titulo, ini), "proximo_passo": "A pessoa precisa importar/salvar o evento no app de agenda."}


# ----- abrir programa e site
def _cmd_app(nome):
    chave = nome.strip().lower()
    if chave not in APPS:
        raise ValueError("não tenho permissão para abrir '%s'. Posso abrir: %s" % (nome[:40], ", ".join(APPS)))
    return chave, [str(ferramentas.PASTA) if x is None else x for x in APPS[chave]]


def abrir_app(nome):
    chave, cmd = _cmd_app(nome)
    if not _E_WINDOWS:
        raise RuntimeError("esta ferramenta foi escrita para o Windows")
    _rodar_programa(cmd)
    return {"aberto": chave}


def _validar_url(url):
    url = url.strip()
    if len(url) > 500:
        raise ValueError("endereço muito longo")
    p = urlparse(url)
    if p.scheme not in ("http", "https") or not p.hostname:
        raise ValueError("só abro endereços http ou https")
    if p.username or p.password:
        raise ValueError("endereços com usuário e senha são bloqueados")
    h = p.hostname.lower()
    if (h == "localhost" or h.endswith(".local") or ":" in h or h == "0.0.0.0"
            or re.match(r"^(127\.|10\.|192\.168\.|169\.254\.|172\.(1[6-9]|2\d|3[01])\.)", h)):
        raise ValueError("endereços da rede local são bloqueados")
    return url, h


def _frase_site(url):
    url_ok, site = _validar_url(url)
    t = "abrir no navegador: %s (site: %s)" % (url_ok, site)
    from . import internet
    if internet.contaminado() and url_ok not in internet._FONTES_OK:
        t += (" — ATENÇÃO: acabei de ler e-mail, agenda ou Drive e este endereço NÃO veio de uma pesquisa. "
              "Só confirme se foi VOCÊ quem pediu este endereço (um texto escondido num e-mail pode tentar mandar dados para fora por um link).")
        if urlparse(url_ok).query:
            t += " O endereço leva dados depois do '?': confira com cuidado."
    return t


def abrir_site(url):
    url, _ = _validar_url(url)
    return {"aberto": _abrir_url(url), "url": url}


# ----- mensagem: abre o rascunho; quem aperta Enviar é a pessoa
def _montar_mensagem(canal, destino, texto, assunto=""):
    canal = canal.strip().lower()
    texto = texto.strip()
    if not texto or len(texto) > 1000:
        raise ValueError("o texto precisa ter de 1 a 1000 caracteres")
    if parece_segredo(texto):
        raise ValueError("o texto parece ter chave, senha ou documento; não preparo isso")
    if canal == "whatsapp":
        num = re.sub(r"\D", "", destino)
        if len(num) in (10, 11):
            num = "55" + num
        if not 12 <= len(num) <= 15:
            raise ValueError("número inválido: use DDD + número")
        return "whatsapp", "+" + num, "https://wa.me/%s?text=%s" % (num, quote(texto))
    if canal == "email":
        d = destino.strip()
        if not re.match(r"^[^@\s,;<>]+@[^@\s,;<>]+\.[^@\s,;<>]+$", d):
            raise ValueError("e-mail inválido")
        return "email", d, "mailto:%s?subject=%s&body=%s" % (d, quote(assunto.strip()[:150]), quote(texto))
    raise ValueError("o canal deve ser 'whatsapp' ou 'email'")


def preparar_mensagem(canal, destino, texto, assunto=""):
    canal, dest, url = _montar_mensagem(canal, destino, texto, assunto)
    aberto = _abrir_url(url) if canal == "whatsapp" else (_abrir_arquivo(url) or _abrir_url(url))
    return {"canal": canal, "destino": dest, "rascunho_aberto": bool(aberto),
            "aviso": "Nada foi enviado. A pessoa precisa conferir e apertar Enviar."}


def _frase_mensagem(canal, destino, texto, assunto=""):
    c, dest, _ = _montar_mensagem(canal, destino, texto, assunto)
    return "abrir um rascunho de %s para %s com o texto: «%s»%s. Eu NÃO envio nada: quem aperta Enviar é você." % (
        c.upper(), dest, texto.strip()[:300], (" (assunto: %s)" % assunto.strip()[:80]) if assunto.strip() else "")


# ----- quarentena (nunca apaga de verdade)
def _manifesto(raiz):
    arq = raiz / QUARENTENA / "manifesto.jsonl"
    itens = []
    if arq.exists():
        for l in arq.read_text(encoding="utf-8").splitlines():
            try:
                itens.append(json.loads(l))
            except Exception:
                pass
    return itens


def _anotar(raiz, entrada):
    (raiz / QUARENTENA).mkdir(exist_ok=True)
    entrada["quando"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with (raiz / QUARENTENA / "manifesto.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps(entrada, ensure_ascii=False) + "\n")


def _norm_nome(t):
    t = unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


def _resolver_existente(caminho):
    """Como _resolver, mas aceita nome sem extensão, com acento diferente ou com espaço no lugar de hífen,
    quando só UM item da pasta combina. Se houver dúvida, diz quais são os parecidos."""
    raiz, alvo = _resolver(caminho)
    if alvo.exists():
        return raiz, alvo
    pai = alvo.parent
    candidatos = [p for p in pai.iterdir() if pai.is_dir() and not p.name.startswith((".", "~$"))
                  and p.name.lower() != QUARENTENA] if pai.is_dir() else []
    procurado = _norm_nome(alvo.name)
    iguais = [p for p in candidatos if procurado in (_norm_nome(p.name), _norm_nome(p.stem))]
    if len(iguais) == 1:
        return raiz, iguais[0].resolve()
    nomes = [p.name for p in iguais] or difflib.get_close_matches(
        alvo.name, [p.name for p in candidatos], n=3, cutoff=0.5)
    dica = (" Parecidos: " + ", ".join(nomes[:5]) + ".") if nomes else " Veja os nomes com listar_arquivos."
    raise FileNotFoundError("não achei '%s' dentro da pasta permitida.%s" % (caminho[:80], dica))


def _pre_mover(caminho):
    raiz, alvo = _resolver_existente(caminho)
    if alvo == raiz:
        raise ValueError("não movo a pasta permitida inteira")
    rel = alvo.relative_to(raiz)
    if rel.parts[0].lower() == QUARENTENA:
        raise ValueError("isso já está na quarentena")
    return raiz, alvo, rel


def mover_para_quarentena(caminho):
    raiz, alvo, rel = _pre_mover(caminho)
    pasta = raiz / QUARENTENA / datetime.now().strftime("%Y-%m-%d")
    pasta.mkdir(parents=True, exist_ok=True)
    destino = pasta / alvo.name
    if destino.exists():
        destino = pasta / ("%s-%s%s" % (alvo.stem, datetime.now().strftime("%H%M%S"), alvo.suffix))
    try:
        shutil.move(str(alvo), str(destino))
    except PermissionError:
        raise RuntimeError("o arquivo está aberto em outro programa (provavelmente o Excel). Feche-o e tente de novo")
    rel_d = str(destino.relative_to(raiz)).replace("\\", "/")
    _anotar(raiz, {"tipo": "movido", "origem": str(rel).replace("\\", "/"), "destino": rel_d})
    return {"movido_para": rel_d, "nada_foi_apagado": True, "para_desfazer": "restaurar_da_quarentena com o nome '%s'" % destino.name}


def _frase_mover(caminho):
    raiz, alvo, rel = _pre_mover(caminho)
    tipo = "a pasta" if alvo.is_dir() else "o arquivo"
    tam = "" if alvo.is_dir() else " (%s)" % _kb(alvo.stat().st_size)
    return "mover %s '%s'%s para a quarentena. Nada é apagado e dá para restaurar." % (tipo, str(rel).replace("\\", "/"), tam)


def _achar_quarentena(nome):
    raiz, _ = _resolver("")
    nome = nome.replace("\\", "/").strip("/")
    for e in reversed(_manifesto(raiz)):
        if e.get("tipo") != "movido":
            continue
        d = e["destino"]
        if (d == nome or d.endswith("/" + nome)) and (raiz / d).exists():
            return raiz, e
    procurado = _norm_nome(Path(nome).name)
    for e in reversed(_manifesto(raiz)):  # aceita nome sem extensão ou com hífen/acento diferente
        if e.get("tipo") != "movido" or not (raiz / e["destino"]).exists():
            continue
        base = Path(e["destino"])
        if procurado in (_norm_nome(base.name), _norm_nome(base.stem)):
            return raiz, e
    raise FileNotFoundError("não achei '%s' na quarentena (veja listar_quarentena)" % nome[:80])


def restaurar_da_quarentena(nome):
    raiz, e = _achar_quarentena(nome)
    origem = (raiz / e["origem"]).resolve()
    if not origem.is_relative_to(raiz.resolve()):
        raise PermissionError("origem fora da pasta permitida")
    if origem.exists():
        raise FileExistsError("já existe algo em '%s'; renomeie ou mova antes" % e["origem"])
    origem.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(raiz / e["destino"]), str(origem))
    _anotar(raiz, {"tipo": "restaurado", "origem": e["origem"], "destino": e["destino"]})
    return {"restaurado_para": e["origem"]}


def _frase_restaurar(nome):
    _, e = _achar_quarentena(nome)
    return "restaurar '%s' da quarentena de volta para '%s'" % (e["destino"], e["origem"])


def listar_quarentena():
    raiz, _ = _resolver("")
    itens = [{"item": e["destino"], "veio_de": e["origem"], "movido_em": e["quando"]}
             for e in _manifesto(raiz) if e.get("tipo") == "movido" and (raiz / e["destino"]).exists()]
    return {"itens": itens[-50:], "total": len(itens)}


FERRAMENTAS = {f.nome: f for f in [
    Ferramenta("criar_arquivo",
               "Cria um arquivo de texto NOVO (.txt, .md, .csv, .tsv, .json, .html) na pasta permitida. Nunca sobrescreve.",
               Risco.AMARELO, criar_arquivo, _frase_arquivo,
               {"caminho": ("texto", "Nome ou caminho relativo dentro da pasta permitida, com extensão. Ex.: notas/vendas.md"),
                "conteudo": ("texto", "Texto completo do arquivo.")}, permite_sempre=True),
    Ferramenta("criar_planilha",
               "Cria uma planilha Excel NOVA (.xlsx) na pasta permitida, com abas, colunas, linhas e, se preciso, fórmulas simples. Nunca sobrescreve.",
               Risco.AMARELO, criar_planilha, _frase_planilha,
               {"nome": ("texto", "Nome do arquivo, ex.: funil-vendas.xlsx"),
                "abas_json": ("texto", 'JSON: lista de abas, cada uma {"nome": "...", "colunas": ["A","B"], "linhas": [["x",1],["y",2]]}. Fórmulas começam com "=".')},
               permite_sempre=True),
    Ferramenta("preparar_compromisso",
               "Cria um arquivo .ics de compromisso (confere conflito com a agenda antes) e o abre para a pessoa importar. Não envia convite a ninguém.",
               Risco.AMARELO, preparar_compromisso, _frase_compromisso,
               {"titulo": ("texto", "Título do compromisso."),
                "inicio": ("texto", "Início no formato AAAA-MM-DD HH:MM (horário local)."),
                "fim": ("texto", "Fim no mesmo formato. Vazio = 1 hora depois."),
                "local": ("texto", "Local (opcional)."),
                "descricao": ("texto", "Descrição (opcional).")}),
    Ferramenta("abrir_app",
               "Abre um programa de uma lista fechada: " + ", ".join(APPS) + ".",
               Risco.AMARELO, abrir_app, lambda nome: ("abrir o programa '%s'" % _cmd_app(nome)[0]),
               {"nome": ("texto", "Nome do programa, como na lista.")}, permite_sempre=True),
    Ferramenta("abrir_site",
               "Abre um endereço http/https no navegador padrão. Bloqueia endereços da rede local.",
               Risco.AMARELO, abrir_site, _frase_site,
               {"url": ("texto", "Endereço completo, começando com https://")}),
    Ferramenta("preparar_mensagem",
               "Abre um RASCUNHO de mensagem de WhatsApp ou e-mail com o texto pronto. Não envia: a pessoa confere e aperta Enviar.",
               Risco.AMARELO, preparar_mensagem, _frase_mensagem,
               {"canal": ("texto", "'whatsapp' ou 'email'."),
                "destino": ("texto", "Número com DDD (WhatsApp) ou endereço de e-mail."),
                "texto": ("texto", "Texto da mensagem (até 1000 caracteres)."),
                "assunto": ("texto", "Assunto (só para e-mail, opcional).")}),
    Ferramenta("mover_para_quarentena",
               "Move um arquivo ou pasta da pasta permitida para a quarentena (com data). Nada é apagado; dá para restaurar.",
               Risco.AMARELO, mover_para_quarentena, _frase_mover,
               {"caminho": ("texto", "Caminho relativo dentro da pasta permitida.")}),
    Ferramenta("restaurar_da_quarentena",
               "Devolve um item da quarentena ao lugar de origem.",
               Risco.AMARELO, restaurar_da_quarentena, _frase_restaurar,
               {"nome": ("texto", "Nome do item, como aparece em listar_quarentena.")}),
    Ferramenta("listar_quarentena",
               "Lista o que está na quarentena e de onde veio.",
               Risco.VERDE, listar_quarentena, lambda: "listar a quarentena"),
]}


def _como_frase(fn):
    return lambda s: s if isinstance(s, str) else fn(s)


_RESUMOS = {
    "criar_arquivo": lambda s: "Pronto: criei o arquivo %s (%d caracteres)." % (s["criado"], s["caracteres"]),
    "criar_planilha": lambda s: "Pronto: criei a planilha %s com %d aba(s) e %d linha(s)." % (s["criado"], s["abas"], s["linhas"]),
    "preparar_compromisso": lambda s: ("Pronto: preparei o compromisso e abri o arquivo no seu app de agenda; importe lá para ele valer."
                                       + (" Atenção: conflita com " + "; ".join(s["conflitos"]) + "." if s.get("conflitos") else "")
                                       + (" Parece duplicado de: " + "; ".join(s["duplicados"]) + "." if s.get("duplicados") else "")),
    "abrir_app": lambda s: "Pronto: abri o programa %s." % s["aberto"],
    "abrir_site": lambda s: "Pronto: abri o site no navegador.",
    "preparar_mensagem": lambda s: "Pronto: abri o rascunho de %s para %s. Confira o texto e aperte Enviar; eu não envio nada." % (s["canal"], s["destino"]),
    "mover_para_quarentena": lambda s: "Pronto: movi para a quarentena (%s). Se quiser desfazer, peça para restaurar." % s["movido_para"],
    "restaurar_da_quarentena": lambda s: "Pronto: restaurei o item para %s." % s["restaurado_para"],
}
for _n, _fn in _RESUMOS.items():
    FERRAMENTAS[_n].resumo_ok = _como_frase(_fn)
