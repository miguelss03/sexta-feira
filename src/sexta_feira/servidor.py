import json
import secrets
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, StreamingResponse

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

    def gerar():
        for tipo, valor in pensar(mensagens, prompt_sistema()):
            yield json.dumps({"tipo": tipo, "valor": valor}, ensure_ascii=False) + "\n"

    return StreamingResponse(gerar(), media_type="application/x-ndjson")


def iniciar():
    print("Abra no navegador: http://127.0.0.1:%d/?t=%s" % (PORTA, TOKEN))
    print("Para parar: aperte Ctrl+C neste terminal.")
    uvicorn.run(app, host="127.0.0.1", port=PORTA, log_level="warning")
