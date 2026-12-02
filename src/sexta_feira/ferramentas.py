"""Ferramentas da Fase 3: todas VERDES (só leem). Nenhuma escreve, apaga, envia ou instala."""
import os
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .gate import PARADO, Ferramenta, Risco

PASTA = Path.home() / "SextaFeira-arquivos"   # a ÚNICA pasta que as ferramentas enxergam
AGENDA_ICS = "agenda.ics"                    # arquivo de agenda dentro da pasta acima
SEGREDOS = (".env", ".key", ".pem", ".pfx", ".kdbx", "id_rsa", "id_ed25519", ".ppk")


def _resolver(sub=""):
    PASTA.mkdir(parents=True, exist_ok=True)
    raiz = PASTA.resolve()
    alvo = (raiz / (sub or ".")).resolve()   # resolve .. e atalhos antes de checar
    if not alvo.is_relative_to(raiz):
        raise PermissionError("caminho fora da pasta permitida (%s)" % raiz)
    return raiz, alvo


def listar_arquivos(subpasta=""):
    raiz, alvo = _resolver(subpasta)
    if not alvo.is_dir():
        raise FileNotFoundError("essa pasta não existe dentro da pasta permitida")
    itens, ocultos = [], 0
    for p in sorted(alvo.iterdir(), key=lambda x: x.name.lower()):
        if p.name.startswith((".", "~$")) or p.name.lower().endswith(SEGREDOS):
            ocultos += 1
            continue
        try:
            st = p.stat()
        except OSError:
            continue
        itens.append({
            "nome": p.name,
            "tipo": "pasta" if p.is_dir() else "arquivo",
            "tamanho_kb": round(st.st_size / 1024, 1) if p.is_file() else None,
            "modificado": datetime.fromtimestamp(st.st_mtime).strftime("%d/%m/%Y %H:%M"),
        })
        if len(itens) >= 200:
            break
    return {"pasta": str(alvo), "itens": itens, "ocultos_ignorados": ocultos}


DIAS = {"MO": 0, "TU": 1, "WE": 2, "TH": 3, "FR": 4, "SA": 5, "SU": 6}


def _dt(valor):
    valor = valor.strip()
    if len(valor) == 8:
        return datetime.strptime(valor, "%Y%m%d"), True
    if valor.endswith("Z"):
        d = datetime.strptime(valor, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc).astimezone()
        return d.replace(tzinfo=None), False
    return datetime.strptime(valor[:15], "%Y%m%dT%H%M%S"), False


def _texto(v):
    return v.replace("\\,", ",").replace("\\;", ";").replace("\\n", " ").replace("\\N", " ").strip()


def _ler_eventos(texto):
    linhas = []
    for l in texto.splitlines():
        if l[:1] in (" ", "\t") and linhas:
            linhas[-1] += l[1:]
        else:
            linhas.append(l)
    eventos, atual = [], None
    for l in linhas:
        if l == "BEGIN:VEVENT":
            atual = {"EXDATE": []}
        elif l == "END:VEVENT":
            if atual:
                eventos.append(atual)
            atual = None
        elif atual is not None and ":" in l:
            chave, valor = l.split(":", 1)
            nome = chave.split(";")[0].upper()
            if nome == "EXDATE":
                atual["EXDATE"] += valor.split(",")
            elif nome in ("SUMMARY", "DTSTART", "DTEND", "LOCATION", "RRULE", "UID", "RECURRENCE-ID", "STATUS"):
                atual[nome] = valor
    return eventos


def _ocorrencias(d0, regra, limite):
    """Gera as datas de uma série repetida, de d0 até 'limite'. Levanta NotImplementedError se a regra for complexa."""
    r = dict(p.split("=", 1) for p in regra.split(";") if "=" in p)
    freq = r.get("FREQ")
    passo = max(1, int(r.get("INTERVAL", "1")))
    contagem = int(r["COUNT"]) if "COUNT" in r else None
    until = None
    if "UNTIL" in r:
        try:
            until, _ = _dt(r["UNTIL"])
        except Exception:
            until = None
    n = 0
    if freq == "DAILY":
        d, it = d0, 0
        while d < limite and it < 20000:
            it += 1
            if until and d > until:
                return
            yield d
            n += 1
            if contagem and n >= contagem:
                return
            d += timedelta(days=passo)
    elif freq == "WEEKLY":
        dias = sorted(DIAS[x[-2:]] for x in r.get("BYDAY", "").split(",") if x[-2:] in DIAS) or [d0.weekday()]
        sem, it = d0 - timedelta(days=d0.weekday()), 0
        while sem < limite and it < 5000:
            it += 1
            for wd in dias:
                d = sem + timedelta(days=wd)
                if d < d0:
                    continue
                if (until and d > until) or d >= limite:
                    return
                yield d
                n += 1
                if contagem and n >= contagem:
                    return
            sem += timedelta(weeks=passo)
    elif freq in ("MONTHLY", "YEARLY"):
        if any(k in r for k in ("BYDAY", "BYMONTHDAY", "BYSETPOS", "BYMONTH")) and not (freq == "YEARLY" and list(r.keys()) == ["FREQ", "BYMONTH"]):
            raise NotImplementedError("regra complexa")
        k, it = 0, 0
        while it < 3000:
            it += 1
            if freq == "MONTHLY":
                total = d0.month - 1 + k * passo
                ano, mes = d0.year + total // 12, total % 12 + 1
            else:
                ano, mes = d0.year + k * passo, d0.month
            k += 1
            try:
                d = d0.replace(year=ano, month=mes)
            except ValueError:
                continue
            if d >= limite or (until and d > until):
                return
            yield d
            n += 1
            if contagem and n >= contagem:
                return
    else:
        raise NotImplementedError("frequência desconhecida")


def ler_agenda(dias=7):
    dias = max(1, min(int(dias), 60))
    raiz, _ = _resolver("")
    importados = sorted(p for p in raiz.iterdir() if p.is_file() and p.name.lower().endswith(".ics"))
    pasta_pend = raiz / "compromissos"
    pendentes = sorted(pasta_pend.glob("*.ics")) if pasta_pend.is_dir() else []
    if not importados and not pendentes:
        raise FileNotFoundError("não achei nenhum arquivo .ics na pasta permitida. Exporte sua agenda e salve em %s" % raiz)
    fontes = [(a, a.name[:-4]) for a in importados] + [(a, "Sexta-Feira (preparado, pendente de importar)") for a in pendentes]
    arquivos = importados + pendentes
    ini = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    fim = ini + timedelta(days=dias)
    achados, vistos, nao_expandidos, cancelados = [], set(), 0, 0
    for arq, calendario in fontes:
        eventos = _ler_eventos(arq.read_text(encoding="utf-8", errors="replace"))
        trocados = set()
        for e in eventos:
            if "RECURRENCE-ID" in e:
                try:
                    trocados.add((e.get("UID"), _dt(e["RECURRENCE-ID"])[0].isoformat()))
                except Exception:
                    pass
        for e in eventos:
            if "DTSTART" not in e:
                continue
            if e.get("STATUS", "").upper() == "CANCELLED":
                cancelados += 1
                continue
            try:
                d0, dia_todo = _dt(e["DTSTART"])
                dur = None
                if "DTEND" in e:
                    dur = _dt(e["DTEND"])[0] - d0
            except Exception:
                continue
            excecoes = set()
            for x in e["EXDATE"]:
                try:
                    excecoes.add(_dt(x)[0].isoformat())
                except Exception:
                    pass
            if "RRULE" in e:
                try:
                    datas = [d for d in _ocorrencias(d0, e["RRULE"], fim)
                             if d >= ini and d.isoformat() not in excecoes and (e.get("UID"), d.isoformat()) not in trocados]
                except NotImplementedError:
                    nao_expandidos += 1
                    datas = [d0] if ini <= d0 < fim else []
            else:
                datas = [d0] if ini <= d0 < fim else []
            for d in datas:
                titulo = _texto(e.get("SUMMARY", "(sem título)"))[:120]
                quando = d.strftime("%d/%m/%Y") if dia_todo else d.strftime("%d/%m/%Y %H:%M")
                chave = (titulo, quando)
                if chave in vistos:
                    continue
                vistos.add(chave)
                item = {"quando": quando, "titulo": titulo, "local": _texto(e.get("LOCATION", ""))[:80],
                        "dia_inteiro": dia_todo, "agenda": calendario, "_ord": d.isoformat()}
                if dur and not dia_todo:
                    item["ate"] = (d + dur).strftime("%H:%M")
                achados.append(item)
    achados.sort(key=lambda x: x["_ord"])
    for a in achados:
        a.pop("_ord")
    aviso = "Fusos TZID são tratados como horário local."
    if nao_expandidos:
        aviso += " %d série(s) repetida(s) de regra complexa (ex.: 'toda 1ª segunda do mês') só aparecem se a primeira data cair no período." % nao_expandidos
    return {"periodo_dias": dias, "arquivos_lidos": [a.name for a in arquivos], "compromissos_preparados_pendentes": len(pendentes), "total": len(achados),
            "eventos": achados[:60], "cancelados_ignorados": cancelados, "aviso": aviso}


def listar_apps():
    if os.name != "nt":
        raise RuntimeError("esta ferramenta foi escrita para o Windows")
    cmd = ["powershell", "-NoProfile", "-Command",
           "Get-Process | Where-Object {$_.MainWindowHandle -ne 0} | Select-Object -ExpandProperty ProcessName -Unique | Sort-Object"]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=15, creationflags=0x08000000)
    if r.returncode != 0:
        raise RuntimeError("o PowerShell não respondeu")
    nomes = [x.strip() for x in r.stdout.splitlines() if x.strip()]
    return {"programas_com_janela": nomes, "total": len(nomes), "nota": "só nomes dos programas, sem títulos de janela"}


def relatorio_uso(segundos=3):
    import psutil
    segundos = max(1, min(int(segundos), 30))
    amostras = []
    for _ in range(segundos):
        if PARADO.is_set():
            raise InterruptedError("parado pela pessoa")
        amostras.append(psutil.cpu_percent(interval=1))
    mem = psutil.virtual_memory()
    por_nome = {}
    for p in psutil.process_iter(["name", "memory_info"]):
        try:
            por_nome[p.info["name"]] = por_nome.get(p.info["name"], 0) + p.info["memory_info"].rss
        except Exception:
            continue
    top = sorted(por_nome.items(), key=lambda x: x[1], reverse=True)[:5]
    disco = psutil.disk_usage(str(Path.home().anchor or "/"))
    return {
        "cpu_media_pct": round(sum(amostras) / len(amostras), 1),
        "cpu_pico_pct": round(max(amostras), 1),
        "segundos_medidos": segundos,
        "memoria_usada_pct": mem.percent,
        "memoria_total_gb": round(mem.total / 1024 ** 3, 1),
        "top5_memoria_mb": [{"programa": n, "mb": round(b / 1024 ** 2)} for n, b in top],
        "disco_livre_gb": round(disco.free / 1024 ** 3, 1),
    }


REGISTRO = {f.nome: f for f in [
    Ferramenta("listar_arquivos",
               "Lista nomes, tipo, tamanho e data dos arquivos da pasta permitida (ou de uma subpasta dela). Não lê o conteúdo.",
               Risco.VERDE, listar_arquivos,
               lambda subpasta="": "listar arquivos da pasta permitida (subpasta: %s)" % (subpasta or "raiz"),
               {"subpasta": ("texto", "Subpasta dentro da pasta permitida. Vazio = a própria pasta.")}),
    Ferramenta("ler_agenda",
               "Lê os compromissos dos próximos dias a partir dos arquivos .ics da pasta permitida (todos os calendários exportados), incluindo eventos que se repetem.",
               Risco.VERDE, ler_agenda,
               lambda dias=7: "ler a agenda dos próximos %s dias" % dias,
               {"dias": ("inteiro", "Quantos dias à frente (1 a 60). Padrão 7.")}),
    Ferramenta("listar_apps",
               "Lista os nomes dos programas abertos com janela no computador. Não mostra títulos de janela.",
               Risco.VERDE, listar_apps, lambda: "listar programas abertos"),
    Ferramenta("relatorio_uso",
               "Mede o uso de CPU e memória e mostra os 5 programas que mais usam memória.",
               Risco.VERDE, relatorio_uso,
               lambda segundos=3: "medir CPU e memória por %s segundos" % segundos,
               {"segundos": ("inteiro", "Duração da medição em segundos (1 a 30). Padrão 3.")}),
]}
