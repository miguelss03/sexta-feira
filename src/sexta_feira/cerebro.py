import inspect
import time
import traceback
from pathlib import Path

import keyring
from google import genai
from google.genai import errors, types

from .config import MODELOS, PLANO, PRECOS, TIMEOUT_MS
from .promessa import prometeu

MAX_RODADAS = 6  # no máximo 6 idas e vindas com ferramentas por mensagem
MAX_HISTORICO = 10  # limita o contexto recente para não estourar cota de tokens (429)
TIMEOUT_EFETIVO_MS = min(max(TIMEOUT_MS, 25_000), 40_000)  # evita travar 90s por tentativa

RAIZ = Path(__file__).resolve().parents[2]
LOG_ERROS = RAIZ / "dados" / "erros.log"
NUDGE = ("[sistema] Você disse que ia fazer algo, mas não chamou nenhuma ferramenta. Se o pedido era uma ação, "
         "chame AGORA a ferramenta certa, sem explicar antes. Se não houver ferramenta para isso, diga com franqueza que não consegue.")
_REDE = ("timeout", "connect", "remoteprotocol", "readerror", "writeerror", "networkerror", "disconnected", "protocolerror", "transport")
_cliente_cache = None


def _cliente(forcar_novo=False):
    global _cliente_cache
    if _cliente_cache is None or forcar_novo:
        chave = keyring.get_password("sexta-feira", "google-gemini")
        if not chave:
            raise RuntimeError("Não encontrei a chave do Google no cofre do Windows. Guarde a chave de novo.")
        _cliente_cache = genai.Client(
            api_key=chave,
            http_options=types.HttpOptions(timeout=TIMEOUT_EFETIVO_MS),
        )
    return _cliente_cache


def custo_usd(modelo, tokens_entrada, tokens_saida):
    preco = PRECOS.get(modelo)
    if not preco:
        return None
    return (tokens_entrada * preco[0] + tokens_saida * preco[1]) / 1_000_000


def _registrar_erro(modelo, exc):
    print("[erro com %s] %s: %s" % (modelo, type(exc).__name__, str(exc)[:200]))
    try:
        LOG_ERROS.parent.mkdir(parents=True, exist_ok=True)
        with LOG_ERROS.open("a", encoding="utf-8") as f:
            f.write("=== %s · %s ===\n%s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), modelo,
                                               "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))))
    except Exception:
        pass


def _erro_de_rede(exc):
    nome = type(exc).__name__.lower()
    return isinstance(exc, (TimeoutError, ConnectionError)) or any(k in nome for k in _REDE)


def _declaracoes(registro):
    decls = []
    for f in registro.values():
        props = {
            nome: types.Schema(type=types.Type.INTEGER if tipo == "inteiro" else types.Type.STRING, description=desc)
            for nome, (tipo, desc) in f.parametros.items()
        }
        assinatura = inspect.signature(f.executar)
        obrigatorios = [n for n in f.parametros if n in assinatura.parameters
                        and assinatura.parameters[n].default is inspect.Parameter.empty]
        parametros = (types.Schema(type=types.Type.OBJECT, properties=props, required=obrigatorios or None)
                      if props else None)
        decls.append(types.FunctionDeclaration(name=f.nome, description=f.descricao, parameters=parametros))
    return types.Tool(function_declarations=decls)


def pensar(mensagens, instrucao, registro=None, executar=None):
    """Gera eventos: ('texto', str), ('ferramenta', dict), depois ('fim', dict) ou ('erro', str).

    executar(nome, args) -> {"resposta": dict para o modelo, "ui": dict para a tela}
    """
    # Recorta o histórico mantendo sempre o início em uma mensagem do usuário
    recentes = mensagens[-MAX_HISTORICO:] if len(mensagens) > MAX_HISTORICO else mensagens
    while recentes and recentes[0].get("role") != "user":
        recentes = recentes[1:]

    conteudo = [
        types.Content(role="user" if m["role"] == "user" else "model", parts=[types.Part(text=m["text"])])
        for m in recentes
    ]
    tem_ferramentas = bool(registro and executar)
    kwargs = {"system_instruction": instrucao}
    if tem_ferramentas:
        kwargs["tools"] = [_declaracoes(registro)]
        kwargs["automatic_function_calling"] = types.AutomaticFunctionCallingConfig(disable=True)
    config = types.GenerateContentConfig(**kwargs)
    try:
        cli = _cliente()
    except Exception as e:
        yield ("erro", str(e))
        return

    tin_total = tout_total = 0
    ja_falou = False
    falhas_total = []
    reforcos = 0
    for rodada in range(MAX_RODADAS):
        # Pequena pausa entre rodadas de ferramentas para evitar 429 no plano gratuito
        if rodada > 0:
            time.sleep(1.2)

        resultado = None
        falhas = []
        for idx, modelo in enumerate(MODELOS):
            if idx > 0:
                # Respiro curto antes de tentar o modelo de fallback
                time.sleep(1.5)

            partes, chamadas, enviou = [], [], False
            tin = tout = 0
            try:
                for pedaco in cli.models.generate_content_stream(model=modelo, contents=conteudo, config=config):
                    u = pedaco.usage_metadata
                    if u:
                        tin = u.prompt_token_count or tin
                        tout = ((u.candidates_token_count or 0) + (u.thoughts_token_count or 0)) or tout
                    cands = pedaco.candidates or []
                    if cands and cands[0].content and cands[0].content.parts:
                        for p in cands[0].content.parts:
                            partes.append(p)
                            if getattr(p, "function_call", None):
                                chamadas.append(p.function_call)
                            elif p.text and not getattr(p, "thought", False):
                                if not enviou and ja_falou:
                                    yield ("texto", "\n\n")  # separa o texto de rodadas diferentes
                                enviou = True
                                ja_falou = True
                                yield ("texto", p.text)
                resultado = (modelo, partes, chamadas, tin, tout)
                break
            except errors.APIError as e:
                codigo = getattr(e, "code", None)
                _registrar_erro(modelo, e)
                falhas.append(f"{modelo}: {codigo}")
                falhas_total.append(f"{modelo}: erro {codigo}")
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
            except Exception as e:
                _registrar_erro(modelo, e)
                rotulo = "%s: %s" % (modelo, type(e).__name__)
                if enviou:
                    yield ("erro", "A resposta foi cortada no meio (%s). Tente enviar de novo." % type(e).__name__)
                    return
                if _erro_de_rede(e):  # conexão caiu ou deu timeout: renova o cliente HTTP e tenta o próximo modelo
                    falhas.append(rotulo)
                    falhas_total.append(rotulo)
                    try:
                        cli = _cliente(forcar_novo=True)
                    except Exception:
                        pass
                    continue
                yield ("erro", "Erro inesperado (%s: %s). O detalhe completo ficou em dados/erros.log." % (type(e).__name__, str(e)[:160]))
                return
        if resultado is None:
            yield ("erro", "Todos os modelos estão ocupados, no limite ou demoraram demais agora (%s). Espere um minuto e tente de novo." % "; ".join(falhas))
            return

        modelo, partes, chamadas, tin, tout = resultado
        tin_total += tin
        tout_total += tout
        if not chamadas and tem_ferramentas and reforcos < 1:
            texto_rodada = "".join(p.text for p in partes if getattr(p, "text", None)
                                   and not getattr(p, "thought", False) and not getattr(p, "function_call", None))
            if prometeu(texto_rodada):  # prometeu agir e não chamou a ferramenta: pede de novo, uma vez só
                reforcos += 1
                conteudo.append(types.Content(role="model", parts=partes))
                conteudo.append(types.Content(role="user", parts=[types.Part(text=NUDGE)]))
                continue
        if not chamadas:
            yield ("fim", {
                "modelo": modelo,
                "trocou": modelo != MODELOS[0],
                "tin": tin_total,
                "tout": tout_total,
                "custo_usd": custo_usd(modelo, tin_total, tout_total),
                "plano": PLANO,
                "falhas": falhas_total[-3:],
            })
            return

        conteudo.append(types.Content(role="model", parts=partes))  # mantém as partes originais do modelo
        respostas = []
        for ch in chamadas:
            r = executar(ch.name, dict(ch.args or {}))
            yield ("ferramenta", r["ui"])
            respostas.append(types.Part.from_function_response(name=ch.name, response=r["resposta"]))
        conteudo.append(types.Content(role="user", parts=respostas))

    yield ("erro", "Parei depois de %d usos de ferramentas seguidos, por segurança. Peça de novo, de forma mais específica." % MAX_RODADAS)