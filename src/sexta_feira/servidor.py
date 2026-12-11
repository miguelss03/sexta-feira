import json
import re
import secrets
import time
import traceback
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, Response, StreamingResponse
from starlette.concurrency import run_in_threadpool

from . import acoes, documentos, ferramentas, gate, internet, memoria, proatividade, sessao, voz, workspace
from .cerebro import pensar
from .config import MODELOS, PLANO, PORTA
from .persona import prompt_sistema

TOKEN = secrets.token_urlsafe(16)
WEB = Path(__file__).parent / "web"
REGISTRO = {**ferramentas.REGISTRO, **acoes.FERRAMENTAS, **documentos.FERRAMENTAS, **internet.FERRAMENTAS, **workspace.FERRAMENTAS,
            **proatividade.FERRAMENTAS}
app = FastAPI()

AJUDA_SISTEMA = """Comandos do sistema:
- /modo observar  só leio, não faço nenhuma alteração
- /modo supervisionado  (padrão) alterações só com o seu clique
- /simulacao ligar  ou  desligar  com ela ligada nada acontece de verdade, só fica no registro
- /permissoes  mostra o que está em "sempre permitir";  /permissoes limpar  zera
- /log  mostra o que as ferramentas fizeram hoje
- /rotinas  ou  /lembretes  mostra o bom-dia, o alerta dos compromissos e os lembretes ativos
- /bomdia  monta o resumo do dia na hora (feito no seu computador, sem gastar o Gemini)"""


def _checar(request: Request):
    host = request.headers.get("host", "").split(":")[0]
    if host not in ("127.0.0.1", "localhost") or request.headers.get("x-token") != TOKEN:
        raise HTTPException(status_code=403, detail="acesso negado")


def _local(texto):
    """Resposta feita no próprio computador: não chama o Google."""
    def gerar():
        yield json.dumps({"tipo": "texto", "valor": texto, "local": True}, ensure_ascii=False) + "\n"
        fim = {"modelo": "memória local", "local": True, "trocou": False, "tin": 0, "tout": 0,
               "custo_usd": 0.0, "plano": PLANO}
        yield json.dumps({"tipo": "fim", "valor": fim}, ensure_ascii=False) + "\n"
    return StreamingResponse(gerar(), media_type="application/x-ndjson")


def _comando_sistema(texto):
    b = texto.strip().lower()
    if b == "/log" or "o que você fez hoje" in b or "o que voce fez hoje" in b:
        return gate.resumo_hoje()
    if b in ("/ajuda", "/comandos"):
        return memoria.AJUDA + "\n" + AJUDA_SISTEMA
    if b in ("/rotinas", "/lembretes", "/avisos"):
        return proatividade.resumo_comando()
    if b in ("/bomdia", "/bom-dia", "/resumo"):
        return proatividade._resumo(proatividade.agora())
    m = re.match(r"^/modo(?:\s+(\S+))?$", b)
    if m:
        if not m.group(1):
            return "Modo atual: %s. Opções: observar, supervisionado." % gate.ESTADO["modo"]
        if m.group(1) not in gate.MODOS:
            return "Modo desconhecido. Opções: observar, supervisionado."
        gate.definir_modo(m.group(1))
        return "Modo agora: %s." % m.group(1)
    m = re.match(r"^/simula[cç][aã]o(?:\s+(\S+))?$", b)
    if m:
        if m.group(1) in ("ligar", "on", "ligada"):
            gate.definir_simulacao(True)
            return "Simulação LIGADA: nada será feito de verdade, tudo fica só no registro."
        if m.group(1) in ("desligar", "off", "desligada"):
            gate.definir_simulacao(False)
            return "Simulação desligada: as ações confirmadas passam a valer de verdade."
        return "Simulação: %s. Use /simulacao ligar ou /simulacao desligar." % ("ligada" if gate.ESTADO["simulacao"] else "desligada")
    m = re.match(r"^/permiss[oõ]es(?:\s+(\S+))?$", b)
    if m:
        if m.group(1) == "limpar":
            gate.limpar_permissoes()
            return "Zerei as permissões 'sempre'. Tudo volta a pedir confirmação."
        lista = gate.listar_permissoes()
        return ("Em 'sempre permitir': " + ", ".join(lista)) if lista else "Nenhuma ferramenta está em 'sempre permitir'."
    return None


@app.get("/")
def pagina():
    return FileResponse(WEB / "index.html")


@app.get("/api/info")
def info(request: Request):
    _checar(request)
    return {"plano": PLANO, "modelos": MODELOS, "modo": gate.ESTADO["modo"], "simulacao": gate.ESTADO["simulacao"]}


@app.post("/api/parar")
def parar(request: Request):
    _checar(request)
    gate.PARADO.set()
    sessao.liberar_pendentes()
    return {"parado": True}


@app.get("/api/avisos")
def avisos(request: Request):
    _checar(request)
    return {"avisos": proatividade.pendentes()}


@app.post("/api/avisos/visto")
async def avisos_visto(request: Request):
    _checar(request)
    d = await request.json()
    proatividade.marcar_vistos([str(x)[:20] for x in (d.get("ids") or [])][:50])
    return {"ok": True}


@app.post("/api/confirmar")
async def confirmar(request: Request):
    _checar(request)
    d = await request.json()
    if not sessao.decidir(d.get("id"), d.get("decisao"), d.get("sempre")):
        raise HTTPException(status_code=404, detail="não há confirmação pendente com esse código")
    return {"ok": True}


@app.post("/api/chat")
async def chat(request: Request):
    _checar(request)
    dados = await request.json()
    mensagens = []
    for m in dados.get("mensagens", [])[-30:]:
        if m.get("role") in ("user", "model") and isinstance(m.get("text"), str):
            mensagens.append({"role": m["role"], "text": m["text"][:8000]})
    if not mensagens or mensagens[-1]["role"] != "user":
        raise HTTPException(status_code=400, detail="mensagem vazia")
    ultimo = mensagens[-1]["text"]
    gate.PARADO.clear()

    if memoria.parece_segredo(ultimo):
        return _local("Isso parece uma chave, senha ou documento. Não enviei ao Google e não guardei. "
                      "Se for uma chave real, apague-a no painel do serviço e crie outra.")
    resposta_sistema = _comando_sistema(ultimo)
    if resposta_sistema is not None:
        return _local(resposta_sistema)
    if PLANO == "pago" and gate.limite_atingido():
        return _local("Cheguei ao teto diário de gasto (US$ %.2f). Volto a responder amanhã ou depois que você ajustar o limite." % gate.LIMITE_DIARIO_USD)
    resposta_local = memoria.tratar_comando(ultimo)
    if resposta_local is not None:
        return _local(resposta_local)

    try:
        lembrancas = memoria.recuperar(ultimo, mensagens)
    except Exception as e:
        lembrancas = "(memória indisponível agora: %s)" % type(e).__name__
    instrucao = prompt_sistema(lembrancas, bool(dados.get("voz")))

    def gerar():
        try:
            memoria.registrar("voce", ultimo)
        except Exception:
            pass
        partes = []
        for tipo, valor in sessao.transmitir(mensagens, instrucao, pensar, REGISTRO):
            if tipo == "texto":
                partes.append(valor)
            elif tipo == "limpar":
                partes = ["".join(partes)[:int(valor or 0)]]
            elif tipo == "fim":
                gate.somar_gasto(valor.get("custo_usd") or 0)
                if partes:
                    try:
                        memoria.registrar("assistente", "".join(partes))
                    except Exception:
                        pass
            yield json.dumps({"tipo": tipo, "valor": valor}, ensure_ascii=False) + "\n"

    return StreamingResponse(gerar(), media_type="application/x-ndjson")


@app.post("/api/voz/transcrever")
async def voz_transcrever(request: Request, chamada: int = 0):
    _checar(request)
    corpo = await request.body()
    if not corpo or len(corpo) > 5_000_000:
        raise HTTPException(status_code=413, detail="áudio vazio ou grande demais")
    try:
        r = await run_in_threadpool(voz.transcrever, corpo)
    except ImportError:
        raise HTTPException(status_code=501, detail="faltam as bibliotecas de voz (rode: uv add faster-whisper edge-tts)")
    except Exception as e:
        traceback.print_exc()  # mostra o erro completo no terminal
        raise HTTPException(status_code=500, detail="falha ao transcrever (%s: %s)" % (type(e).__name__, str(e)[:200]))
    achou, comando = voz.extrair_comando(r["texto"]) if r["texto"] else (False, "")
    r.update({"chamada": bool(achou) if chamada else False, "comando": comando if (chamada and achou) else ""})
    return r


@app.post("/api/voz/falar")
async def voz_falar(request: Request):
    _checar(request)
    d = await request.json()
    texto = voz.limpar_para_fala(str(d.get("texto", "")))[:500]
    if not texto:
        raise HTTPException(status_code=400, detail="sem texto")
    try:
        audio = await voz.sintetizar(texto)
    except ImportError:
        raise HTTPException(status_code=501, detail="falta a biblioteca edge-tts (rode: uv add edge-tts)")
    except Exception:
        raise HTTPException(status_code=503, detail="voz neural indisponível agora")
    return Response(content=audio, media_type="audio/mpeg")


@app.post("/api/voz/medida")
async def voz_medida(request: Request):
    _checar(request)
    d = await request.json()
    linha = {k: d.get(k) for k in ("transcricao_total_ms", "modelo_ms", "carga_ms", "resposta_ms", "fala_ms", "total_ms") if isinstance(d.get(k), (int, float))}
    linha["quando"] = time.strftime("%Y-%m-%d %H:%M:%S")
    arq = gate.RAIZ / "dados" / "voz-latencias.jsonl"
    arq.parent.mkdir(parents=True, exist_ok=True)
    with arq.open("a", encoding="utf-8") as f:
        f.write(json.dumps(linha) + "\n")
    return {"ok": True}


def iniciar():
    proatividade.iniciar()  # lembretes, bom-dia e alertas (só avisam)
    print("Abra no navegador: http://127.0.0.1:%d/?t=%s" % (PORTA, TOKEN))
    print("Deixe a página aberta (pode minimizar) para receber lembretes e avisos.")
    print("Para parar: aperte Ctrl+C neste terminal.")
    uvicorn.run(app, host="127.0.0.1", port=PORTA, log_level="warning")
