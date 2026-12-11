import inspect
import re
import time
import traceback
from pathlib import Path

import keyring
from google import genai
from google.genai import errors, types

from .config import MODELOS, PENSAMENTO, PLANO, PRECOS, TIMEOUT_MS
from .promessa import FiltroMarcador, afirmou_feito, limpar_marcador, prometeu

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
_PREF = {"modelo": None, "ate": 0.0}  # o último modelo que respondeu fica como primeiro por uns minutos (evita esperar 503/timeout em toda mensagem)
PREFERIDO_MIN = 180
_GRUPOS = {
    "arquivos": (re.compile(r"arquiv|pasta|planilh|excel|\bpdf\b|\bword\b|docx|\btexto|c[eé]lula|coluna|\blinha|vers[aã]o|restaur|quarentena|renome|\bcopi|"
                            r"\bler\b|\bleia\b|\bleio\b|resum|\bbusc|procur|\bach[ea]|document|\bedit|troque|trocar|substitu|\balter|conte[uú]do|"
                            r"\bcri|mov[ae]|desfa[zç]|\bvolt|categoria|aba\b|\.xlsx|\.docx|\.csv", re.I),
                 {"listar_arquivos", "ler_arquivo", "buscar_nos_arquivos", "listar_versoes", "editar_texto", "editar_celula", "editar_celulas",
                  "acrescentar_linha", "acrescentar_linhas", "copiar_arquivo", "renomear_arquivo", "restaurar_versao", "criar_arquivo",
                  "criar_planilha", "mover_para_quarentena", "restaurar_da_quarentena", "listar_quarentena"}),
    "agenda": (re.compile(r"agenda|compromiss|evento|reuni|\bmarc[ae]|agend|calend|lembr", re.I),
               {"ler_agenda", "preparar_compromisso", "agenda_google", "criar_evento_google"}),
    "web": (re.compile(r"pesquis|\bweb\b|internet|not[ií]cia|\bgoogle\b|\bsite\b|\blink\b|http|www\.|\bacha[ar]? (na|no|sobre)|\bquem [ée]\b|\bquanto (custa|est[aá])|cota[cç][aã]o|pre[cç]o", re.I),
            {"pesquisar_web", "ler_pagina"}),
    "google": (re.compile(r"e-?mail|gmail|inbox|caixa de entrada|rascunho|\benvi[ae]|\bresponda?\b|\bdrive\b|\bcc\b|remetente|anexo", re.I),
               {"listar_emails", "ler_email", "criar_rascunho_email", "enviar_email", "buscar_drive", "ler_drive", "agenda_google", "criar_evento_google"}),
    "lembretes": (re.compile(r"lembr|lembrete|rotina|bom[- ]?dia|resumo d[eo] (?:hoje|dia)|\bavis[ae]|alert|despert|daqui a|me cutuc|"
                             r"\bàs \d|\b\d{1,2}h\b|\b\d{1,2}:\d{2}\b", re.I),
                  {"criar_lembrete", "listar_lembretes", "cancelar_lembrete", "ver_rotinas", "configurar_rotina", "resumo_do_dia"}),
    "sistema": (re.compile(r"programa|aplicativo|\bapp\b|computador|\bcpu\b|mem[oó]ria|disco|espa[cç]o|processador|\bram\b|\buso\b|site|link|"
                           r"mensagem|whatsapp|zap|e-?mail|\babr|excel|notepad|calculadora|bloco de notas", re.I),
                {"listar_apps", "relatorio_uso", "abrir_app", "abrir_site", "preparar_mensagem"}),
}
_cliente_cache = None
# pedido de AÇÃO (verbo no imperativo): o texto do modelo fica retido até sabermos que ele chamou a ferramenta,
# e, se ele disser que fez sem fazer, a nova tentativa OBRIGA uma chamada de ferramenta
_ACAO = re.compile(
    r"\b(crie|cria|criar|envie|envia|enviar|mande|manda|mandar|mova|move|mover|edite|edita|editar|altere|altera|alterar|troque|troca|trocar|"
    r"marque|marca|marcar|agende|agendar|renomeie|renomear|copie|copiar|restaure|restaurar|acrescente|acrescentar|adicione|adiciona|adicionar|"
    r"abra|abre|abrir|prepare|prepara|preparar|gere|gerar|monte|montar|desfa[cç]a|desfazer|coloque|coloca|colocar|substitua|substituir|"
    r"lembre|me lembra|avise|me avisa|cancele|cancela|cancelar|ligue|desligue|mude|muda|mudar)\b", re.I)
_MARCA_HIST = re.compile(r"\[ferramentas usadas[^\]]*\]", re.I)

_PRECISA = re.compile(
    r"arquiv|pasta|planilh|agenda|compromiss|evento|reuni|marc[ae]|agend|\bcri|mov[ae]|restaur|quarentena|\babr|mensagem|whatsapp|zap|"
    r"e-?mail|programa|aplicativo|\bapp\b|computador|\bcpu\b|mem[oó]ria|disco|espa[cç]o|processador|\bram\b|\buso\b|site|link|"
    r"document|\blist|mostr|ferrament|calend|lembr|excel|notepad|calculadora|bloco de notas|confirm|\bsim\b|\bn[aã]o\b|\bpode\b|\bisso\b|\bok\b|"
    r"\bler\b|\bleia\b|\bleio\b|resum|\bpdf\b|\bword\b|docx|\btexto|c[eé]lula|coluna|\blinha|troque|trocar|substitu|\bedit|\balter|renome|\bcopi|"
    r"\bbusc|procur|\bach[ea]|conte[uú]do|vers[aã]o|desfa[zç]|\bvolt|pesquis|\bweb\b|internet|not[ií]cia|gmail|inbox|rascunho|\bdrive\b|\bgoogle\b|"
    r"\benvi[ae]|\bresponda?\b|cota[cç][aã]o|pre[cç]o|\bquem [ée]\b|\bquanto (custa|est[aá])|"
    r"lembr|rotina|bom[- ]?dia|resumo d[eo] (?:hoje|dia)|\bavis[ae]|alert|despert|daqui a|cancel",
    re.I)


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
    segundos = {429: 90, 503: 120, 500: 60, 504: 180, "rede": 600, 404: 3600, "vazio": 30}.get(motivo, 60)
    _FRIO[modelo] = time.time() + segundos


_SEM_PENSAMENTO = set()  # modelos que recusaram o ajuste de pensamento (erro 400): vão sem ele


def _pensamento():
    """Pensamento curto = resposta bem mais rápida e menos tokens (o 'pensar' conta no limite do plano gratuito)."""
    if not PENSAMENTO or "todos" in _SEM_PENSAMENTO:
        return None
    try:
        return types.ThinkingConfig(thinking_level=PENSAMENTO)
    except Exception:
        _SEM_PENSAMENTO.add("todos")  # biblioteca antiga sem esse ajuste
        return None


def _lembrar_modelo(modelo):
    _PREF["modelo"] = modelo if modelo != MODELOS[0] else None
    _PREF["ate"] = time.time() + PREFERIDO_MIN


def _ordem(preferido):
    if preferido is None and _PREF["modelo"] and time.time() < _PREF["ate"]:
        preferido = _PREF["modelo"]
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


def _filtrar(registro, texto, anterior=""):
    """Manda só o grupo de ferramentas do assunto (arquivos, agenda, sistema). Sem pista clara, manda todas.
    Também mantém o grupo usado na resposta anterior (ex.: 'leia o primeiro' depois de buscar_drive continua com o Drive)."""
    if len(texto.split()) <= 3:
        return registro
    nomes = set()
    for rx, grupo in _GRUPOS.values():
        if rx.search(texto):
            nomes |= grupo
    if not nomes:
        return registro
    marca = " ".join(_MARCA_HIST.findall(anterior or ""))
    if marca:
        for _rx, grupo in _GRUPOS.values():
            if any(n in marca for n in grupo):
                nomes |= grupo
    sub = {n: f for n, f in registro.items() if n in nomes}
    return sub or registro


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
    t0 = time.time()
    pode_ferramentas = bool(registro and executar)
    usar_ferramentas = pode_ferramentas and _precisa_ferramentas(mensagens)
    ultimo = mensagens[-1]["text"]
    anterior = next((m["text"] for m in reversed(mensagens[:-1]) if m["role"] == "model"), "")
    acao = pode_ferramentas and bool(_ACAO.search(ultimo))

    reg_rodada = _filtrar(registro, ultimo, anterior) if pode_ferramentas else registro

    ultimos_args = {}

    def montar_config(com_ferramentas, completo=False, forcar=False, pensar=True):
        if pensar:
            ultimos_args.update(com_ferramentas=com_ferramentas, completo=completo, forcar=forcar)
        kw = {"system_instruction": instrucao}
        pensamento = _pensamento() if pensar else None
        if pensamento is not None:
            kw["thinking_config"] = pensamento
        if com_ferramentas:
            reg = registro if completo else reg_rodada
            kw["tools"] = [_declaracoes(reg)]
            kw["automatic_function_calling"] = types.AutomaticFunctionCallingConfig(disable=True)
            if forcar:  # o modelo disse que fez sem fazer: agora ele É OBRIGADO a chamar uma ferramenta (o clique da pessoa continua valendo)
                try:
                    kw["tool_config"] = types.ToolConfig(function_calling_config=types.FunctionCallingConfig(
                        mode="ANY", allowed_function_names=sorted(reg)))
                except Exception:
                    pass  # versão da biblioteca sem esse recurso: fica só o pedido de reforço
        return types.GenerateContentConfig(**kw)

    def fim_info(modelo):
        return {"modelo": modelo, "trocou": modelo != MODELOS[0], "tin": tin_total, "tout": tout_total,
                "custo_usd": custo_usd(modelo, tin_total, tout_total), "plano": PLANO, "falhas": falhas_total[-3:],
                "segundos": round(time.time() - t0, 1)}

    config = montar_config(usar_ferramentas)
    forcado = (False, False)
    try:
        cli = _cliente()
    except Exception as e:
        yield ("erro", str(e))
        return

    tin_total = tout_total = 0
    ja_falou = False
    enviados = 0  # quantos caracteres já foram para a tela (para poder apagar só o desta rodada)
    mudou_ok = False
    falhas_total = []
    reforcos = 0
    preferido = None
    for _rodada in range(MAX_RODADAS):
        resultado = None
        falhas = []
        reter = acao and reforcos < 1   # pedido de ação: só mostra o texto quando souber que não é uma afirmação falsa
        inicio_rodada = enviados
        retido = []
        ja_falou_antes = ja_falou
        for modelo in _ordem(preferido):
            partes, chamadas, enviou = [], [], False
            retido = []
            teve_texto = False
            tin = tout = 0
            filtro = FiltroMarcador()
            try:
                cfg_modelo = config
                if modelo in _SEM_PENSAMENTO and getattr(config, "thinking_config", None) is not None:
                    cfg_modelo = montar_config(pensar=False, **ultimos_args)
                for pedaco in cli.models.generate_content_stream(model=modelo, contents=conteudo, config=cfg_modelo):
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
                                limpo = filtro.alimentar(p.text)  # o registro falso '[ferramentas usadas ...]' não vai para a tela
                                if limpo:
                                    teve_texto = teve_texto or bool(limpo.strip())
                                    if reter:
                                        retido.append(limpo)
                                        continue
                                    if not enviou and ja_falou:
                                        yield ("texto", "\n\n")  # separa o texto de rodadas diferentes
                                        enviados += 2
                                    enviou = True
                                    ja_falou = True
                                    enviados += len(limpo)
                                    yield ("texto", limpo)
                resto = filtro.finalizar()
                if resto:
                    teve_texto = teve_texto or bool(resto.strip())
                    if reter:
                        retido.append(resto)
                    else:
                        if not enviou and ja_falou:
                            yield ("texto", "\n\n")
                            enviados += 2
                        enviou = True
                        ja_falou = True
                        enviados += len(resto)
                        yield ("texto", resto)
                if not chamadas and not teve_texto:  # resposta vazia: tenta o próximo modelo em vez de deixar a pessoa sem resposta
                    falhas.append("%s: resposta vazia" % modelo)
                    falhas_total.append("%s: resposta vazia" % modelo)
                    _esfriar(modelo, "vazio")
                    continue
                resultado = (modelo, partes, chamadas, tin, tout)
                break
            except errors.APIError as e:
                codigo = getattr(e, "code", None)
                if codigo == 400 and not enviou and modelo not in _SEM_PENSAMENTO and getattr(cfg_modelo, "thinking_config", None) is not None:
                    _SEM_PENSAMENTO.add(modelo)  # este modelo não aceita o ajuste de pensamento: tenta de novo sem ele, já
                    try:
                        cfg_modelo = montar_config(pensar=False, **ultimos_args)
                        for pedaco in cli.models.generate_content_stream(model=modelo, contents=conteudo, config=cfg_modelo):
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
                                        limpo = filtro.alimentar(p.text)
                                        if limpo:
                                            teve_texto = teve_texto or bool(limpo.strip())
                                            retido.append(limpo)
                        resto = filtro.finalizar()
                        if resto:
                            teve_texto = True
                            retido.append(resto)
                        if not reter and retido:  # o texto desta tentativa não foi mostrado ainda: mostra de uma vez
                            junto = "".join(retido)
                            retido = []
                            if ja_falou:
                                yield ("texto", "\n\n")
                                enviados += 2
                            ja_falou = True
                            enviados += len(junto)
                            yield ("texto", junto)
                        if not chamadas and not teve_texto:
                            falhas.append("%s: resposta vazia" % modelo)
                            falhas_total.append("%s: resposta vazia" % modelo)
                            _esfriar(modelo, "vazio")
                            continue
                        resultado = (modelo, partes, chamadas, tin, tout)
                        break
                    except errors.APIError as e2:
                        e = e2
                        codigo = getattr(e2, "code", None)
                    except Exception as e2:
                        _registrar_erro(modelo, e2)
                        if _erro_de_rede(e2):
                            _esfriar(modelo, "rede")
                            falhas.append("%s: %s" % (modelo, type(e2).__name__))
                            falhas_total.append("%s: %s" % (modelo, type(e2).__name__))
                            continue
                        yield ("erro", "Erro inesperado (%s: %s). O detalhe completo ficou em dados/erros.log." % (type(e2).__name__, str(e2)[:160]))
                        return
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
        _lembrar_modelo(modelo)
        tin_total += tin
        tout_total += tout
        if not chamadas and pode_ferramentas and reforcos < 1:
            texto_rodada = "".join(p.text for p in partes if getattr(p, "text", None)
                                   and not getattr(p, "thought", False) and not getattr(p, "function_call", None))
            texto_rodada = limpar_marcador(texto_rodada)
            promessa = prometeu(texto_rodada)
            afirmou = afirmou_feito(texto_rodada) and not mudou_ok
            if promessa or afirmou:  # prometeu ou afirmou sem agir: pede de novo, uma vez só (e liga as ferramentas, se estavam desligadas)
                reforcos += 1
                if enviados > inicio_rodada:  # o texto falso já foi para a tela: apaga só o desta rodada (e para a fala)
                    yield ("limpar", inicio_rodada)
                    enviados = inicio_rodada
                    ja_falou = ja_falou_antes
                completo = not usar_ferramentas
                config = montar_config(True, completo=completo, forcar=acao)
                forcado = (acao, completo)
                usar_ferramentas = True
                conteudo.append(types.Content(role="model", parts=partes))
                conteudo.append(types.Content(role="user", parts=[types.Part(text=NUDGE_AFIRMOU if afirmou and not promessa else NUDGE_PROMESSA)]))
                continue
        if retido:  # não era afirmação falsa: agora pode mostrar
            texto_retido = "".join(retido)
            if ja_falou:
                yield ("texto", "\n\n")
                enviados += 2
            ja_falou = True
            enviados += len(texto_retido)
            yield ("texto", texto_retido)
        if forcado[0] and chamadas:
            config = montar_config(True, completo=forcado[1])  # depois da chamada obrigatória, volta ao normal (sem forçar de novo)
            forcado = (False, forcado[1])
        if not chamadas:
            yield ("fim", fim_info(modelo))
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
            yield ("fim", fim_info(modelo))
            return
        conteudo.append(types.Content(role="user", parts=respostas))

    yield ("erro", "Parei depois de %d usos de ferramentas seguidos, por segurança. Peça de novo, de forma mais específica." % MAX_RODADAS)
