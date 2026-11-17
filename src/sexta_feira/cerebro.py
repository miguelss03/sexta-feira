import keyring
from google import genai
from google.genai import errors, types

from .config import MODELOS, PLANO, PRECOS, TIMEOUT_MS

_cliente_cache = None


def _cliente():
    global _cliente_cache
    if _cliente_cache is None:
        chave = keyring.get_password("sexta-feira", "google-gemini")
        if not chave:
            raise RuntimeError("Não encontrei a chave do Google no cofre do Windows. Guarde a chave de novo.")
        _cliente_cache = genai.Client(api_key=chave, http_options=types.HttpOptions(timeout=TIMEOUT_MS))
    return _cliente_cache


def custo_usd(modelo, tokens_entrada, tokens_saida):
    preco = PRECOS.get(modelo)
    if not preco:
        return None
    return (tokens_entrada * preco[0] + tokens_saida * preco[1]) / 1_000_000


def pensar(mensagens, instrucao):
    """Gera eventos ('texto', str), depois ('fim', dict) ou ('erro', str)."""
    conteudo = [
        types.Content(role="user" if m["role"] == "user" else "model", parts=[types.Part(text=m["text"])])
        for m in mensagens
    ]
    config = types.GenerateContentConfig(system_instruction=instrucao)
    try:
        cli = _cliente()
    except Exception as e:
        yield ("erro", str(e))
        return

    falhas = []
    for modelo in MODELOS:
        enviou = False
        tin = tout = 0
        try:
            for pedaco in cli.models.generate_content_stream(model=modelo, contents=conteudo, config=config):
                if pedaco.text:
                    enviou = True
                    yield ("texto", pedaco.text)
                u = pedaco.usage_metadata
                if u:
                    tin = u.prompt_token_count or tin
                    tout = ((u.candidates_token_count or 0) + (u.thoughts_token_count or 0)) or tout
            yield ("fim", {
                "modelo": modelo,
                "trocou": modelo != MODELOS[0],
                "tin": tin,
                "tout": tout,
                "custo_usd": custo_usd(modelo, tin, tout),
                "plano": PLANO,
            })
            return
        except errors.APIError as e:
            codigo = getattr(e, "code", None)
            falhas.append(f"{modelo}: {codigo}")
            if enviou:
                yield ("erro", "A resposta foi cortada no meio por um erro do Google. Tente enviar de novo.")
                return
            if codigo in (404, 429, 500, 503, 504):
                continue
            if codigo in (401, 403):
                yield ("erro", "O Google recusou a chave (erro %s). Confira se ela está ativa no AI Studio." % codigo)
            else:
                yield ("erro", "O Google recusou o pedido (erro %s)." % codigo)
            return
        except Exception:
            yield ("erro", "Não consegui falar com o Google. Confira a internet e tente de novo.")
            return

    yield ("erro", "Todos os modelos estão ocupados ou no limite agora (%s). Espere um minuto e tente de novo." % "; ".join(falhas))
