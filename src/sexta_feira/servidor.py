import json
import secrets
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, StreamingResponse

from . import memoria
from .cerebro import pensar
from .config import MODELOS, PLANO, PORTA
from .persona import prompt_sistema

TOKEN = secrets.token_urlsafe(16)
WEB = Path(__file__).parent / "web"
app = FastAPI()


def _checar(request: Request):
    host = request.headers.get("host", "").split(":")[0]
    if host not in ("127.0.0.1", "localhost") or request.headers.get("x-token") != TOKEN:
        raise HTTPException(status_code=403, detail="acesso negado")


def _local(texto):
    """Resposta feita no próprio computador (comandos de memória): não chama o Google."""
    def gerar():
        yield json.dumps({"tipo": "texto", "valor": texto}, ensure_ascii=False) + "\n"
        fim = {"modelo": "memória local", "local": True, "trocou": False, "tin": 0, "tout": 0,
               "custo_usd": 0.0, "plano": PLANO}
        yield json.dumps({"tipo": "fim", "valor": fim}, ensure_ascii=False) + "\n"
    return StreamingResponse(gerar(), media_type="application/x-ndjson")


@app.get("/")
def pagina():
    return FileResponse(WEB / "index.html")


@app.get("/api/info")
def info(request: Request):
    _checar(request)
    return {"plano": PLANO, "modelos": MODELOS}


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

    if memoria.parece_segredo(ultimo):
        return _local("Isso parece uma chave, senha ou documento. Não enviei ao Google e não guardei. "
                      "Se for uma chave real, apague-a no painel do serviço e crie outra.")
    resposta_local = memoria.tratar_comando(ultimo)
    if resposta_local is not None:
        return _local(resposta_local)

    try:
        lembrancas = memoria.recuperar(ultimo, mensagens)
    except Exception as e:
        lembrancas = "(memória indisponível agora: %s)" % type(e).__name__
    instrucao = prompt_sistema(lembrancas)

    def gerar():
        try:
            memoria.registrar("voce", ultimo)
        except Exception:
            pass
        partes = []
        for tipo, valor in pensar(mensagens, instrucao):
            if tipo == "texto":
                partes.append(valor)
            elif tipo == "fim" and partes:
                try:
                    memoria.registrar("assistente", "".join(partes))
                except Exception:
                    pass
            yield json.dumps({"tipo": tipo, "valor": valor}, ensure_ascii=False) + "\n"

    return StreamingResponse(gerar(), media_type="application/x-ndjson")


def iniciar():
    print("Abra no navegador: http://127.0.0.1:%d/?t=%s" % (PORTA, TOKEN))
    print("Para parar: aperte Ctrl+C neste terminal.")
    uvicorn.run(app, host="127.0.0.1", port=PORTA, log_level="warning")
