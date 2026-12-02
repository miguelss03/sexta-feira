"""Portão de risco (Fase 3). Toda ferramenta passa por rodar(): registra, respeita o botão de parada e exige confirmação da PESSOA."""
import json
import threading
import time
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Callable

RAIZ = Path(__file__).resolve().parents[2]
LOG = RAIZ / "dados" / "auditoria.jsonl"
LIMITE_DIARIO_USD = 2.00  # vale só no plano pago (no gratuito o custo real é zero)

PARADO = threading.Event()  # botão de parada: qualquer ferramenta longa checa isto
_gasto = {"dia": "", "usd": 0.0}
PERMISSOES = RAIZ / "dados" / "permissoes.json"
ESTADO = {"modo": "supervisionado", "simulacao": False}  # sempre volta a isto ao reiniciar
MODOS = ("observar", "supervisionado")


def definir_modo(modo):
    if modo not in MODOS:
        raise ValueError("modo desconhecido")
    ESTADO["modo"] = modo


def definir_simulacao(ligada):
    ESTADO["simulacao"] = bool(ligada)


def _ler_permissoes():
    try:
        return json.loads(PERMISSOES.read_text(encoding="utf-8"))
    except Exception:
        return {}


def permissao_sempre(nome):
    return bool(_ler_permissoes().get(nome))


def conceder_sempre(nome):
    d = _ler_permissoes()
    d[nome] = True
    PERMISSOES.parent.mkdir(parents=True, exist_ok=True)
    PERMISSOES.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    registrar({"ferramenta": nome, "risco": "A", "acao": "permissão 'sempre' concedida pela pessoa", "resultado": "ok"})


def limpar_permissoes():
    PERMISSOES.parent.mkdir(parents=True, exist_ok=True)
    PERMISSOES.write_text("{}", encoding="utf-8")


def listar_permissoes():
    return sorted(k for k, v in _ler_permissoes().items() if v)


class Risco(str, Enum):
    VERDE = "V"      # só lê
    AMARELO = "A"    # muda algo reversível
    VERMELHO = "R"   # apaga, envia, gasta dinheiro, sem volta


@dataclass
class Ferramenta:
    nome: str
    descricao: str
    risco: Risco
    executar: Callable[..., Any]
    frase: Callable[..., str]  # descreve a ação com os valores reais
    parametros: dict = field(default_factory=dict)  # nome -> (tipo "texto"|"inteiro", descrição)
    permite_sempre: bool = False  # amarela que pode virar 'sempre permitir' (nunca vermelha)
    resumo_ok: Callable[[Any], str] = None  # frase pronta, feita pelo programa, para depois de uma ação bem-sucedida


def registrar(evento: dict) -> None:
    LOG.parent.mkdir(parents=True, exist_ok=True)
    evento["quando"] = time.strftime("%Y-%m-%d %H:%M:%S")
    with LOG.open("a", encoding="utf-8") as f:  # só acrescenta; nunca reescreve
        f.write(json.dumps(evento, ensure_ascii=False) + "\n")


def somar_gasto(usd: float) -> None:
    hoje = time.strftime("%Y-%m-%d")
    if _gasto["dia"] != hoje:
        _gasto.update(dia=hoje, usd=0.0)
    _gasto["usd"] += usd or 0.0


def limite_atingido() -> bool:
    hoje = time.strftime("%Y-%m-%d")
    return _gasto["dia"] == hoje and _gasto["usd"] >= LIMITE_DIARIO_USD


def rodar(f: Ferramenta, args: dict, confirmar: Callable[[str], bool], auto_amarelo: bool = False) -> dict:
    """confirmar() pergunta à PESSOA (clique), nunca ao modelo."""
    if PARADO.is_set():
        registrar({"ferramenta": f.nome, "risco": f.risco.value, "acao": "(não executada)", "resultado": "parado pela pessoa"})
        return {"ok": False, "motivo": "parado pela pessoa"}
    args = {k: v for k, v in (args or {}).items() if k in f.parametros}
    try:
        texto = f.frase(**args)
    except (ValueError, OSError) as e:  # mensagens nossas: seguras para mostrar
        registrar({"ferramenta": f.nome, "risco": f.risco.value, "acao": str(args)[:300], "resultado": "pedido inválido: %s" % e})
        return {"ok": False, "motivo": "pedido inválido: %s" % e}
    except Exception:
        registrar({"ferramenta": f.nome, "risco": f.risco.value, "acao": str(args)[:300], "resultado": "argumentos inválidos"})
        return {"ok": False, "motivo": "argumentos inválidos (falta algum campo?)"}
    if f.risco is not Risco.VERDE and ESTADO["modo"] == "observar":
        registrar({"ferramenta": f.nome, "risco": f.risco.value, "acao": texto, "resultado": "bloqueado: modo observar"})
        return {"ok": False, "motivo": "modo observar: só leio, não faço alterações"}
    auto = f.risco is Risco.AMARELO and (auto_amarelo or (f.permite_sempre and permissao_sempre(f.nome)))
    precisa = f.risco is Risco.VERMELHO or (f.risco is Risco.AMARELO and not auto)
    if precisa:
        if not confirmar(texto) or PARADO.is_set():
            registrar({"ferramenta": f.nome, "risco": f.risco.value, "acao": texto, "resultado": "recusado"})
            return {"ok": False, "motivo": "a pessoa não confirmou"}
    if ESTADO["simulacao"] and f.risco is not Risco.VERDE:
        registrar({"ferramenta": f.nome, "risco": f.risco.value, "acao": texto, "resultado": "simulado (nada foi feito)"})
        return {"ok": True, "saida": "[SIMULAÇÃO] Nada foi feito de verdade. Eu faria: " + texto, "simulado": True}
    try:
        saida = f.executar(**args)
        resultado = {"ok": True, "saida": saida}
    except Exception as e:  # erro vira dado, não vira "concluído"
        resultado = {"ok": False, "motivo": "%s: %s" % (type(e).__name__, e)}
    registrar({"ferramenta": f.nome, "risco": f.risco.value, "acao": texto,
               "resultado": "ok" if resultado["ok"] else resultado["motivo"]})
    return resultado


def resumo_hoje() -> str:
    if not LOG.exists():
        return "Hoje ainda não usei nenhuma ferramenta."
    hoje = time.strftime("%Y-%m-%d")
    linhas = []
    for l in LOG.read_text(encoding="utf-8").splitlines():
        try:
            e = json.loads(l)
        except Exception:
            continue
        if e.get("quando", "").startswith(hoje):
            linhas.append("%s · %s · risco %s · %s · %s" % (e["quando"][11:], e["ferramenta"], e["risco"], e["acao"], e["resultado"]))
    if not linhas:
        return "Hoje ainda não usei nenhuma ferramenta."
    return "O que as ferramentas fizeram hoje (%d):\n%s" % (len(linhas), "\n".join(linhas[-30:]))
