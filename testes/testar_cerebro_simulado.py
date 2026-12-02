"""Testa o 'cérebro' SEM internet, com um Google de mentirinha: cascata de modelos, erros de rede,
reforço quando o modelo promete e não age, e erro inesperado registrado em dados/erros.log.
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


class Estranho(Exception):
    pass


tm = T.ModuleType("google.genai.types")
for n, v in dict(Part=Part, Content=Obj, Type=Type, Schema=Obj, FunctionDeclaration=Obj, Tool=Obj, GenerateContentConfig=Obj,
                 HttpOptions=Obj, AutomaticFunctionCallingConfig=Obj).items():
    setattr(tm, n, v)
em = T.ModuleType("google.genai.errors")
em.APIError = APIError
roteiro = []
chamadas = []


class Modelos:
    def generate_content_stream(self, model, contents, config):
        chamadas.append(model)
        passo = roteiro.pop(0)
        if isinstance(passo, Exception):
            raise passo
        u = Obj(prompt_token_count=10, candidates_token_count=5, thoughts_token_count=0)
        partes = []
        for p in passo:
            if isinstance(p, str):
                partes.append(Part(text=p))
            else:
                partes.append(Part(function_call=Obj(name=p[0], args=p[1])))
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

from sexta_feira import cerebro, ferramentas  # noqa: E402
from sexta_feira.config import MODELOS  # noqa: E402

cerebro.LOG_ERROS = pathlib.Path(tempfile.mkdtemp()) / "erros.log"
total = falhas = 0


def ok(cond, desc):
    global total, falhas
    total += 1
    falhas += 0 if cond else 1
    print(("  ok     " if cond else "  FALHOU ") + desc)


def executar(nome, args):
    return {"resposta": {"ok": True, "dados": {"x": 1}}, "ui": {"nome": nome, "args": args, "risco": "A", "ok": True, "resumo": "ok"}}


def rodar(passos):
    roteiro[:] = passos
    chamadas.clear()
    return list(cerebro.pensar([{"role": "user", "text": "oi"}], "sistema", ferramentas.REGISTRO, executar))


tipos = lambda ev: [e[0] for e in ev]

print("1. Conversa normal")
ev = rodar([["Olá, Sr. M!"]])
ok(tipos(ev) == ["texto", "fim"] and len(chamadas) == 1, "uma chamada, sem reforço")

print("2. Modelo sobrecarregado (503) passa para o próximo")
ev = rodar([APIError(503), ["Oi!"]])
ok(tipos(ev)[-1] == "fim" and chamadas == [MODELOS[0], MODELOS[1]] and ev[-1][1]["trocou"], "caiu para o segundo modelo")
ok("erro 503" in " ".join(ev[-1][1]["falhas"]), "o rodapé saberá o motivo da troca")

print("3. Tempo esgotado na internet passa para o próximo")
ev = rodar([ReadTimeout("demorou"), ["Oi!"]])
ok(tipos(ev)[-1] == "fim" and len(chamadas) == 2, "timeout não derruba: tenta o próximo modelo")
ev = rodar([ReadTimeout("a"), ReadTimeout("b"), ReadTimeout("c")])
ok(tipos(ev) == ["erro"] and "demoraram demais" in ev[0][1], "todos demoraram: mensagem clara")

print("4. Erro inesperado mostra o tipo e fica registrado")
ev = rodar([Estranho("algo deu errado")])
ok(tipos(ev) == ["erro"] and "Estranho" in ev[0][1] and "erros.log" in ev[0][1], "a mensagem diz o tipo do erro")
ok("Estranho" in cerebro.LOG_ERROS.read_text(encoding="utf-8"), "o detalhe foi gravado em erros.log")

print("5. Prometeu e não agiu: reforço automático")
ev = rodar([["Vou criar a planilha agora."], [("criar_planilha", {"nome": "x"})], ["Planilha criada."]])
ok("ferramenta" in tipos(ev) and tipos(ev)[-1] == "fim" and len(chamadas) == 3, "o reforço fez o modelo chamar a ferramenta")
ok("\n\n" in [e[1] for e in ev if e[0] == "texto"], "textos de rodadas diferentes vêm separados")
ev = rodar([["Vou criar a planilha."], ["Vou criar a planilha, prometo."]])
ok(tipos(ev)[-1] == "fim" and len(chamadas) == 2 and "ferramenta" not in tipos(ev), "o reforço acontece uma vez só (sem laço infinito)")
ev = rodar([["Posso ajudar com isso quando quiser."]])
ok(len(chamadas) == 1, "frase sem promessa não dispara reforço")

print("6. Ferramenta direta")
ev = rodar([[("listar_arquivos", {})], ["Achei os arquivos."]])
ok(tipos(ev) == ["ferramenta", "texto", "fim"], "chamou a ferramenta e respondeu")

print()
print("%d verificações, %d falha(s)." % (total, falhas))
sys.exit(1 if falhas else 0)
