import inspect
import re
import time
import traceback
from pathlib import Path

import keyring
from google import genai
from google.genai import errors, types

from .config import MODELOS, PLANO, PRECOS, TIMEOUT_MS
from .promessa import MARCADOR, afirmou_feito, prometeu

MAX_RODADAS = 6                  # no máximo 6 idas e vindas com ferramentas por mensagem
RESPOSTA_LOCAL_APOS_ACAO = True  # depois de uma alteração bem-sucedida, o PROGRAMA confirma (mais rápido e sem risco de invenção)
RAIZ = Path(__file__).resolve().parents[2]
LOG_ERROS = RAIZ / "dados" / "erros.log"
NUDGE_PROMESSA = ("[sistema] Você disse que ia fazer algo, mas não chamou nenhuma ferramenta. Se o pedido era uma ação, "
                  "chame AGORA a ferramenta certa, sem explicar antes. Se não houver ferramenta para isso, diga com franqueza que não consegue.")
NUDGE_AFIRMOU = ("[sistema] Você afirmou que algo foi feito, mas nenhuma ferramenta que altera algo rodou com sucesso. "
                 "Chame a ferramenta agora ou corrija a afirmação, dizendo com franqueza que nada foi feito.")
_REDE = ("timeout", "connect", "remoteprotocol", "readerror", "writeerror", "networkerror", "disconnected", "protocolerror", "transport")
_FRIO = {}  # modelo -> até quando evitar (quem acabou de dar 429/503 não é tentado de novo na hora)
_cliente_cache = None

_PRECISA = re.compile(
    r"arquiv|pasta|planilh|agenda|compromiss|evento|reuni|marc[ae]|agend|\bcri|mov[ae]|restaur|quarentena|\babr|mensagem|whatsapp|zap|"
    r"e-?mail|programa|aplicativo|\bapp\b|computador|\bcpu\b|mem[oó]ria|disco|espa[cç]o|processador|\bram\b|\buso\b|site|link|"
    r"document|\blist|mostr|ferrament|calend|lembr|excel|notepad|calculadora|bloco de notas|confirm|\bsim\b|\bn[aã]o\b|\bpode\b|\bisso\b|\bok\b",
    re.I)


def _cliente():
    global _cliente_cache
    if _cliente_cache is None:
        chave = keyring.get_password("sexta-feira", "google-gemini")
        if not chave:
            raise RuntimeError("Não encontrei a chave do Google no cofre do Windows. Guarde a chave de novo.")
        _cliente_cache = genai.Client(api_key=chave, http_options=types.HttpOptions(timeout=max(TIMEOUT_MS, 90_000)))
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


def _esfriar(modelo, motivo):
    segundos = {429: 60, 503: 20, 500: 20, 504: 20, 404: 3600}.get(motivo, 30)
    _FRIO[modelo] = time.time() + segundos


def _ordem(preferido):
    base = list(MODELOS)
    if preferido in base:
        base.remove(preferido)
        base.insert(0, preferido)
    agora = time.time()
    livres = [m for m in base if _FRIO.get(m, 0) <= agora]
    return livres or base


def _precisa_ferramentas(mensagens):
    """Manda as ferramentas só quando o pedido parece precisar delas (economiza milhares de tokens por mensagem)."""
    ultimo = mensagens[-1]["text"]
    if len(ultimo.split()) <= 2 or _PRECISA.search(ultimo):
        return True
    anteriores = [m for m in mensagens[:-1] if m["role"] == "model"]
    return bool(anteriores and "?" in anteriores[-1]["text"][-200:])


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
    conteudo = [
        types.Content(role="user" if m["role"] == "user" else "model", parts=[types.Part(text=m["text"])])
        for m in mensagens
    ]
    pode_ferramentas = bool(registro and executar)
    usar_ferramentas = pode_ferramentas and _precisa_ferramentas(mensagens)

    def montar_config(com_ferramentas):
        kw = {"system_instruction": instrucao}
        if com_ferramentas:
            kw["tools"] = [_declaracoes(registro)]
            kw["automatic_function_calling"] = types.AutomaticFunctionCallingConfig(disable=True)
        return types.GenerateContentConfig(**kw)

    config = montar_config(usar_ferramentas)
    try:
        cli = _cliente()
    except Exception as e:
        yield ("erro", str(e))
        return

    tin_total = tout_total = 0
    ja_falou = False
    mudou_ok = False
    falhas_total = []
    reforcos = 0
    preferido = None
    for _rodada in range(MAX_RODADAS):
        resultado = None
        falhas = []
        for modelo in _ordem(preferido):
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
                _esfriar(modelo, codigo)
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
                if _erro_de_rede(e):  # demorou demais ou a conexão caiu: tenta o próximo modelo
                    _esfriar(modelo, "rede")
                    falhas.append(rotulo)
                    falhas_total.append(rotulo)
                    continue
                yield ("erro", "Erro inesperado (%s: %s). O detalhe completo ficou em dados/erros.log." % (type(e).__name__, str(e)[:160]))
                return
        if resultado is None:
            if falhas and all("connect" in f.lower() for f in falhas):
                yield ("erro", "Parece que o computador está sem internet: não consegui conectar ao Google. Confira a conexão e tente de novo.")
            else:
                yield ("erro", "Todos os modelos estão ocupados, no limite ou demoraram demais agora (%s). Espere um minuto e tente de novo." % "; ".join(falhas))
            return

        modelo, partes, chamadas, tin, tout = resultado
        preferido = modelo  # nas próximas rodadas desta conversa, começa pelo modelo que funcionou
        tin_total += tin
        tout_total += tout
        if not chamadas and pode_ferramentas and reforcos < 1:
            texto_rodada = "".join(p.text for p in partes if getattr(p, "text", None)
                                   and not getattr(p, "thought", False) and not getattr(p, "function_call", None))
            promessa = prometeu(texto_rodada)
            afirmou = (afirmou_feito(texto_rodada) or MARCADOR in texto_rodada.lower()) and not mudou_ok
            if promessa or afirmou:  # prometeu ou afirmou sem agir: pede de novo, uma vez só (e liga as ferramentas, se estavam desligadas)
                reforcos += 1
                if not usar_ferramentas:
                    usar_ferramentas = True
                    config = montar_config(True)
                conteudo.append(types.Content(role="model", parts=partes))
                conteudo.append(types.Content(role="user", parts=[types.Part(text=NUDGE_AFIRMOU if afirmou and not promessa else NUDGE_PROMESSA)]))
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
        frases, todas_prontas = [], True
        for ch in chamadas:
            r = executar(ch.name, dict(ch.args or {}))
            ui = r["ui"]
            yield ("ferramenta", ui)
            respostas.append(types.Part.from_function_response(name=ch.name, response=r["resposta"]))
            alterou = bool(ui.get("ok")) and ui.get("risco") in ("A", "R")
            if alterou and ui.get("resumo") != "simulado":
                mudou_ok = True
            f = registro.get(ch.name) if registro else None
            resumo = getattr(f, "resumo_ok", None) if f is not None else None
            if alterou and resumo is not None:
                try:
                    frases.append(resumo(r["resposta"].get("dados")))
                except Exception:
                    todas_prontas = False
            else:
                todas_prontas = False
        if RESPOSTA_LOCAL_APOS_ACAO and todas_prontas and frases:
            if ja_falou:
                yield ("texto", "\n\n")
            yield ("texto", "\n".join(frases))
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
        conteudo.append(types.Content(role="user", parts=respostas))

    yield ("erro", "Parei depois de %d usos de ferramentas seguidos, por segurança. Peça de novo, de forma mais específica." % MAX_RODADAS)
