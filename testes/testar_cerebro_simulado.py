"""Testa o 'cérebro' SEM internet, com um Google de mentirinha: cascata e descanso de modelos, erros de rede,
reforço quando o modelo promete ou afirma sem agir, ferramentas só quando precisa e frase pronta após ação.
Uso:  uv run python testes/testar_cerebro_simulado.py"""
import enum
import pathlib
import sys
import tempfile
import types as T

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))


class Obj:
    def __init__(self, **kw):
        self.__dict__.update(kw)

    def __getattr__(self, n):
        return None


class Part(Obj):
    @staticmethod
    def from_function_response(name, response):
        return Part(function_response=Obj(name=name, response=response))


class Type(enum.Enum):
    OBJECT = "OBJECT"
    STRING = "STRING"
    INTEGER = "INTEGER"


class APIError(Exception):
    def __init__(self, code):
        self.code = code


class ReadTimeout(Exception):   # parecido com o erro de tempo esgotado da internet
    pass


class ConnectError(Exception):  # parecido com o erro de "sem internet"
    pass


class Estranho(Exception):
    pass


tm = T.ModuleType("google.genai.types")
for n, v in dict(Part=Part, Content=Obj, Type=Type, Schema=Obj, FunctionDeclaration=Obj, Tool=Obj, GenerateContentConfig=Obj,
                 HttpOptions=Obj, AutomaticFunctionCallingConfig=Obj).items():
    setattr(tm, n, v)
em = T.ModuleType("google.genai.errors")
em.APIError = APIError
roteiro, chamadas, configs, conversas = [], [], [], []


class Modelos:
    def generate_content_stream(self, model, contents, config):
        chamadas.append(model)
        configs.append(config)
        conversas.append(contents)
        passo = roteiro.pop(0)
        if isinstance(passo, Exception):
            raise passo
        u = Obj(prompt_token_count=10, candidates_token_count=5, thoughts_token_count=0)
        partes = []
        for p in passo:
            partes.append(Part(text=p) if isinstance(p, str) else Part(function_call=Obj(name=p[0], args=p[1])))
        yield Obj(usage_metadata=u, candidates=[Obj(content=Obj(parts=partes))])


class Cliente:
    def __init__(self, **kw):
        self.models = Modelos()


gm = T.ModuleType("google.genai")
gm.types, gm.errors, gm.Client = tm, em, Cliente
g = T.ModuleType("google")
g.genai = gm
kr = T.ModuleType("keyring")
kr.get_password = lambda a, b: "chave-falsa"
sys.modules.update({"google": g, "google.genai": gm, "google.genai.types": tm, "google.genai.errors": em, "keyring": kr})

from sexta_feira import acoes, cerebro, ferramentas  # noqa: E402
from sexta_feira.config import MODELOS  # noqa: E402

cerebro.LOG_ERROS = pathlib.Path(tempfile.mkdtemp()) / "erros.log"
REG = {**ferramentas.REGISTRO, **acoes.FERRAMENTAS}
DADOS = {
    "criar_planilha": {"criado": "x.xlsx", "abas": 1, "linhas": 2, "formulas": 0},
    "mover_para_quarentena": {"movido_para": "quarentena/2026-12-01/x.txt", "nada_foi_apagado": True},
}
total = falhas = 0


def ok(cond, desc):
    global total, falhas
    total += 1
    falhas += 0 if cond else 1
    print(("  ok     " if cond else "  FALHOU ") + desc)


def executar(nome, args, sucesso=True):
    f = REG[nome]
    return {"resposta": {"ok": sucesso, "dados": DADOS.get(nome, {"x": 1})} if sucesso else {"ok": False, "erro": "falhou"},
            "ui": {"nome": nome, "args": args, "risco": f.risco.value, "ok": sucesso, "resumo": "ok" if sucesso else "falhou"}}


def rodar(passos, texto="crie uma planilha de vendas", limpar=True, exec_fn=executar, historico=None):
    roteiro[:] = passos
    chamadas.clear(); configs.clear(); conversas.clear()
    if limpar:
        cerebro._FRIO.clear()
    msgs = (historico or []) + [{"role": "user", "text": texto}]
    return list(cerebro.pensar(msgs, "sistema", REG, exec_fn))


tipos = lambda ev: [e[0] for e in ev]
textos = lambda ev: "".join(e[1] for e in ev if e[0] == "texto")

print("1. Conversa normal e ferramentas só quando precisa")
ev = rodar([["Olá, Sr. M!"]], texto="Quanto é dois mais dois, só para testar a sua cabeça agora?")
ok(tipos(ev) == ["texto", "fim"] and configs[0].tools is None, "pergunta comum: vai SEM ferramentas (economiza tokens)")
ev = rodar([["Certo."]], texto="crie uma planilha de vendas")
ok(configs[0].tools is not None, "pedido de ação: vai COM ferramentas")
ev = rodar([["Certo."]], texto="sim")
ok(configs[0].tools is not None, "resposta curta ('sim'): vai com ferramentas")
ev = rodar([["Certo."]], texto="Hoje foi um dia bem corrido, obrigado pela ajuda que você deu.",
           historico=[{"role": "user", "text": "oi"}, {"role": "model", "text": "Quer que eu liste os arquivos?"}])
ok(configs[0].tools is not None, "depois de uma pergunta dela: vai com ferramentas")
ev = rodar([["Vou criar a planilha."], [("criar_planilha", {"nome": "x"})]], texto="Quanto é dois mais dois, só para testar a sua cabeça agora?")
ok(configs[0].tools is None and configs[1].tools is not None and "ferramenta" in tipos(ev), "se prometeu agir sem ferramentas, liga as ferramentas e tenta de novo")

print("2. Modelo sobrecarregado (503) passa para o próximo")
ev = rodar([APIError(503), ["Oi!"]])
ok(tipos(ev)[-1] == "fim" and chamadas == [MODELOS[0], MODELOS[1]] and ev[-1][1]["trocou"], "caiu para o segundo modelo")
ok("erro 503" in " ".join(ev[-1][1]["falhas"]), "o rodapé sabe o motivo da troca")

print("3. Modelos em descanso e modelo fixo")
rodar([APIError(429), ["Oi!"]])
ev = rodar([["De novo."]], limpar=False)
ok(chamadas == [MODELOS[1]], "quem deu 429 há pouco não é tentado de novo na hora (menos espera)")
ev = rodar([APIError(503), [("listar_arquivos", {})], ["Ok."]])
ok(chamadas == [MODELOS[0], MODELOS[1], MODELOS[1]], "nas rodadas seguintes fica no modelo que funcionou")

print("4. Tempo esgotado e falta de internet")
ev = rodar([ReadTimeout("demorou"), ["Oi!"]])
ok(tipos(ev)[-1] == "fim" and len(chamadas) == 2, "timeout não derruba: tenta o próximo modelo")
ev = rodar([ReadTimeout("a"), ReadTimeout("b"), ReadTimeout("c")])
ok(tipos(ev) == ["erro"] and "demoraram demais" in ev[0][1], "todos demoraram: mensagem clara")
ev = rodar([ConnectError("x"), ConnectError("y"), ConnectError("z")])
ok(tipos(ev) == ["erro"] and "sem internet" in ev[0][1], "sem conexão: diz que o computador está sem internet")

print("5. Erro inesperado mostra o tipo e fica registrado")
ev = rodar([Estranho("algo deu errado")])
ok(tipos(ev) == ["erro"] and "Estranho" in ev[0][1] and "erros.log" in ev[0][1], "a mensagem diz o tipo do erro")
ok("Estranho" in cerebro.LOG_ERROS.read_text(encoding="utf-8"), "o detalhe foi gravado em erros.log")

print("6. Prometeu e não agiu: reforço automático")
ev = rodar([["Vou criar a planilha agora."], [("criar_planilha", {"nome": "x"})]])
ok(tipos(ev).count("ferramenta") == 1 and tipos(ev)[-1] == "fim" and len(chamadas) == 2, "o reforço fez o modelo chamar a ferramenta")
ev = rodar([["Vou criar a planilha."], ["Vou criar a planilha, prometo."]])
ok(tipos(ev)[-1] == "fim" and len(chamadas) == 2 and "ferramenta" not in tipos(ev), "o reforço acontece uma vez só (sem laço infinito)")
ev = rodar([["Posso ajudar com isso quando quiser."]])
ok(len(chamadas) == 1, "frase sem promessa não dispara reforço")

print("7. Afirmou que fez e só leu (o caso do 'sim' que mentiu)")
ev = rodar([[("listar_arquivos", {})], ["O arquivo foi movido para a quarentena."], [("mover_para_quarentena", {"caminho": "x.txt"})]])
ok(tipos(ev).count("ferramenta") == 2 and len(chamadas) == 3, "afirmou sem ter alterado nada: o reforço pede a ferramenta de verdade")
ok("Pronto: movi para a quarentena" in textos(ev), "no fim, quem confirma é o programa, com o caminho real")
ev = rodar([["[ferramentas usadas nesta resposta: mover_para_quarentena (ok)] Feito."], [("mover_para_quarentena", {"caminho": "x.txt"})]])
ok(len(chamadas) == 2 and "ferramenta" in tipos(ev), "registro falso escrito pelo modelo também dispara o reforço")

print("8. Depois de alterar com sucesso, o programa confirma (sem outra chamada ao modelo)")
ev = rodar([[("criar_planilha", {"nome": "x"})]])
ok(len(chamadas) == 1 and "Pronto: criei a planilha x.xlsx com 1 aba(s) e 2 linha(s)." in textos(ev) and tipos(ev)[-1] == "fim", "uma chamada só, e a frase vem do programa")
ev = rodar([[("criar_planilha", {"nome": "x"})], ["Não consegui."]], exec_fn=lambda n, a: executar(n, a, sucesso=False))
ok(len(chamadas) == 2 and "Não consegui." in textos(ev), "se a ação falhou, o modelo explica (segunda chamada)")
ev = rodar([[("listar_arquivos", {})], ["Achei os arquivos."]])
ok(len(chamadas) == 2 and tipos(ev) == ["ferramenta", "texto", "fim"], "leitura: o modelo responde com o que leu")

print()
print("%d verificações, %d falha(s)." % (total, falhas))
sys.exit(1 if falhas else 0)
