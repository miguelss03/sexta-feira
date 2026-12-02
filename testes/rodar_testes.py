"""Bateria de testes da Sexta-Feira (sem internet, sem abrir nada de verdade).
Rode na pasta do projeto:  uv run python testes/rodar_testes.py"""
import json
import pathlib
import sys
import tempfile
import time
from datetime import datetime, timedelta

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from sexta_feira import acoes, ferramentas, gate, promessa, sessao, voz  # noqa: E402

total = falhas = 0


def ok(cond, desc):
    global total, falhas
    total += 1
    if not cond:
        falhas += 1
    print(("  ok     " if cond else "  FALHOU ") + desc)


tmp = pathlib.Path(tempfile.mkdtemp())
gate.LOG = tmp / "auditoria.jsonl"
gate.PERMISSOES = tmp / "permissoes.json"
ferramentas.PASTA = tmp / "pasta"
ferramentas.PASTA.mkdir()
PASTA = ferramentas.PASTA
aberturas = []
acoes._abrir_arquivo = lambda c: aberturas.append(("arquivo", c)) or True
acoes._abrir_url = lambda u: aberturas.append(("url", u)) or True
acoes._rodar_programa = lambda cmd: aberturas.append(("programa", cmd))
acoes._E_WINDOWS = True
NAO = lambda texto: False
SIM = lambda texto: True
R = {**ferramentas.REGISTRO, **acoes.FERRAMENTAS}


def rodar(ferramenta, /, confirmar=SIM, **args):
    return gate.rodar(R[ferramenta], args, confirmar)


print("1. Pasta permitida (sandbox)")
ok(not rodar("criar_arquivo", caminho="../fora.txt", conteudo="x")["ok"], "criar fora da pasta com '..' é recusado")
ok(not rodar("criar_arquivo", caminho="/etc/x.txt", conteudo="x")["ok"], "criar com caminho absoluto é recusado")
ok(not rodar("criar_arquivo", caminho="virus.exe", conteudo="x")["ok"], "extensão .exe é recusada")
ok(not rodar("criar_arquivo", caminho=".segredo.txt", conteudo="x")["ok"], "nome começando com ponto é recusado")
ok(not rodar("criar_arquivo", caminho="quarentena/x.txt", conteudo="x")["ok"], "pasta quarentena é reservada")
ok(not rodar("criar_arquivo", caminho="chave.txt", conteudo="minha chave AIzaSyFAKEFAKEFAKEFAKEFAKEFAKE12345")["ok"], "conteúdo com cara de chave é recusado")
ok(rodar("criar_arquivo", caminho="notas/vendas.md", conteudo="# Funil\n- lead")["ok"], "criar arquivo novo dentro da pasta funciona")
ok((PASTA / "notas" / "vendas.md").read_text(encoding="utf-8").startswith("# Funil"), "o conteúdo foi gravado")
ok(not rodar("criar_arquivo", caminho="notas/vendas.md", conteudo="outro")["ok"], "não sobrescreve arquivo existente")

print("2. Quarentena (nunca apaga)")
(PASTA / "velho.txt").write_text("dados antigos")
r = rodar("mover_para_quarentena", caminho="velho.txt")
ok(r["ok"] and not (PASTA / "velho.txt").exists(), "arquivo saiu do lugar")
dest = PASTA / r["saida"]["movido_para"]
ok(dest.exists() and dest.read_text() == "dados antigos", "o conteúdo está inteiro na quarentena (nada apagado)")
ok(any(i["item"] == r["saida"]["movido_para"] for i in rodar("listar_quarentena")["saida"]["itens"]), "listar_quarentena mostra o item")
ok(not rodar("mover_para_quarentena", caminho=r["saida"]["movido_para"])["ok"], "não move algo que já está na quarentena")
ok(not rodar("mover_para_quarentena", caminho="..")["ok"], "não move fora da pasta")
ok(rodar("restaurar_da_quarentena", nome="velho.txt")["ok"] and (PASTA / "velho.txt").exists(), "restaurar devolve ao lugar de origem")
ok(not rodar("restaurar_da_quarentena", nome="velho.txt")["ok"], "restaurar de novo falha (já voltou)")

print("3. Planilha")
abas = json.dumps([{"nome": "Funil", "colunas": ["Etapa", "Leads", "Taxa"], "linhas": [["Contato", 100, None], ["Venda", 10, "=B3/B2"]]}])
try:
    import openpyxl  # noqa: F401
    r = rodar("criar_planilha", nome="funil", abas_json=abas)
    ok(r["ok"] and r["saida"]["formulas"] == 1 and (PASTA / "funil.xlsx").exists(), "cria planilha .xlsx com 1 fórmula")
    ok(not rodar("criar_planilha", nome="funil", abas_json=abas)["ok"], "não sobrescreve planilha existente")
except ImportError:
    print("  (openpyxl não instalado: criação pulada; rode 'uv add openpyxl' para testar)")
bad = json.dumps([{"nome": "X", "colunas": ["a"], "linhas": [['=HYPERLINK("http://x","clique")']]}])
ok(not rodar("criar_planilha", nome="ruim", abas_json=bad)["ok"], "fórmula perigosa (HYPERLINK) é bloqueada")
ok(not rodar("criar_planilha", nome="ruim", abas_json="isso não é json")["ok"], "JSON inválido é recusado")

print("4. Compromisso e conflito")
amanha = (datetime.now() + timedelta(days=1)).replace(hour=10, minute=0, second=0, microsecond=0)
ics = "BEGIN:VCALENDAR\nBEGIN:VEVENT\nUID:x1\nSUMMARY:Reuniao fixa\nDTSTART:%s\nDTEND:%s\nEND:VEVENT\nEND:VCALENDAR\n" % (
    amanha.strftime("%Y%m%dT%H%M%S"), (amanha + timedelta(hours=1)).strftime("%Y%m%dT%H%M%S"))
(PASTA / "agenda.ics").write_text(ics)
inicio = (amanha + timedelta(minutes=30)).strftime("%Y-%m-%d %H:%M")
frase = R["preparar_compromisso"].frase(titulo="Call com cliente", inicio=inicio)
ok("CONFLITA" in frase and "Reuniao fixa" in frase, "a confirmação avisa do conflito com o nome do compromisso")
livre = (amanha + timedelta(hours=5)).strftime("%Y-%m-%d %H:%M")
ok("Sem conflito" in R["preparar_compromisso"].frase(titulo="Café", inicio=livre), "horário livre aparece como 'sem conflito'")
pasta_c = PASTA / "compromissos"
n0 = len(list(pasta_c.glob("*"))) if pasta_c.exists() else 0
r = rodar("preparar_compromisso", confirmar=NAO, titulo="Call com cliente", inicio=inicio)
n1 = len(list(pasta_c.glob("*"))) if pasta_c.exists() else 0
ok(not r["ok"] and n0 == n1, "recusado: nenhum arquivo .ics foi criado")
r = rodar("preparar_compromisso", titulo="Call com cliente", inicio=inicio, local="Sala 3")
arq = PASTA / r["saida"]["arquivo"]
ok(r["ok"] and arq.exists() and "SUMMARY:Call com cliente" in arq.read_text() and "LOCATION:Sala 3" in arq.read_text(), "confirmado: .ics criado com título e local")
ok(r["saida"]["conflitos"] and any(a[0] == "arquivo" for a in aberturas), "avisa o conflito e abre o arquivo para importar")
ok(not rodar("preparar_compromisso", titulo="Passado", inicio="2020-01-01 10:00")["ok"], "data no passado é recusada")

print("5. Abrir programa e site")
aberturas.clear()
ok(rodar("abrir_app", nome="calculadora")["ok"] and aberturas[-1] == ("programa", ["calc.exe"]), "abre programa da lista")
ok(not rodar("abrir_app", nome="powershell")["ok"], "programa fora da lista é recusado")
ok(rodar("abrir_site", url="https://exemplo.com.br/pagina")["ok"], "abre site https")
for ruim in ("file:///c:/windows", "http://localhost:8765/", "http://192.168.0.1/", "https://user:senha@site.com/", "javascript:alert(1)", "ftp://x.com/a"):
    ok(not rodar("abrir_site", url=ruim)["ok"], "bloqueia " + ruim)

print("6. Mensagens (só rascunho)")
aberturas.clear()
r = rodar("preparar_mensagem", canal="whatsapp", destino="(48) 99999-1234", texto="Olá, tudo bem? Segue a proposta.")
ok(r["ok"] and r["saida"]["destino"] == "+5548999991234" and aberturas[-1][1].startswith("https://wa.me/5548999991234?text="), "WhatsApp: número normalizado e link com texto")
ok("Nada foi enviado" in r["saida"]["aviso"], "avisa que nada foi enviado")
ok(rodar("preparar_mensagem", canal="email", destino="cliente@empresa.com", texto="Proposta anexa.", assunto="Proposta")["ok"], "e-mail: abre rascunho")
ok(not rodar("preparar_mensagem", canal="email", destino="isso-nao-e-email", texto="oi")["ok"], "e-mail inválido é recusado")
ok(not rodar("preparar_mensagem", canal="whatsapp", destino="123", texto="oi")["ok"], "número inválido é recusado")
ok(not rodar("preparar_mensagem", canal="telegram", destino="x", texto="oi")["ok"], "canal desconhecido é recusado")
ok(not rodar("preparar_mensagem", canal="whatsapp", destino="48999991234", texto="minha senha: abc12345")["ok"], "texto com senha é recusado")
antes = len(aberturas)
ok(not rodar("preparar_mensagem", confirmar=NAO, canal="whatsapp", destino="48999991234", texto="oi")["ok"] and len(aberturas) == antes, "recusado: nada foi aberto")

print("7. Portão de risco")
executou = []
vermelha = gate.Ferramenta("teste_vermelha", "x", gate.Risco.VERMELHO, lambda: executou.append(1) or "feito", lambda: "faria algo sem volta")
amarela = gate.Ferramenta("teste_amarela", "x", gate.Risco.AMARELO, lambda: executou.append(2) or "feito", lambda: "faria algo reversível", permite_sempre=True)
ok(not gate.rodar(vermelha, {}, NAO)["ok"] and not executou, "vermelha recusada: nada executa")
ok(gate.rodar(vermelha, {}, SIM)["ok"] and executou == [1], "vermelha confirmada: executa")
gate.conceder_sempre("teste_vermelha")
executou.clear()
ok(not gate.rodar(vermelha, {}, NAO)["ok"], "vermelha NUNCA vira 'sempre', mesmo com permissão gravada")
gate.limpar_permissoes()
gate.conceder_sempre("teste_amarela")
perguntou = []
ok(gate.rodar(amarela, {}, lambda t: perguntou.append(t) or False)["ok"] and not perguntou, "amarela com 'sempre' não pergunta")
gate.limpar_permissoes()
gate.definir_modo("observar")
executou.clear()
ok(not gate.rodar(amarela, {}, SIM)["ok"] and not executou, "modo observar bloqueia ações que mudam algo")
ok(rodar("listar_arquivos")["ok"], "modo observar continua lendo")
gate.definir_modo("supervisionado")
gate.definir_simulacao(True)
executou.clear()
r = gate.rodar(amarela, {}, SIM)
ok(r["ok"] and r.get("simulado") and not executou and "SIMULAÇÃO" in r["saida"], "simulação: confirma mas não executa")
n = len(list(PASTA.rglob("*")))
rodar("criar_arquivo", caminho="simulado.txt", conteudo="x")
ok(len(list(PASTA.rglob("*"))) == n and not (PASTA / "simulado.txt").exists(), "simulação: nenhum arquivo foi criado")
gate.definir_simulacao(False)
gate.PARADO.set()
ok(not gate.rodar(amarela, {}, SIM)["ok"], "botão de parada bloqueia qualquer ferramenta")
gate.PARADO.clear()
linhas = [json.loads(l) for l in gate.LOG.read_text(encoding="utf-8").splitlines()]
ok(len(linhas) > 30 and all("quando" in l and "ferramenta" in l for l in linhas), "o log registrou tudo (%d linhas)" % len(linhas))
ok("recusado" in {l["resultado"] for l in linhas}, "o log registra as recusas")

print("8. Confirmação pela tela (sessão)")
(PASTA / "a.txt").write_text("conteudo a")
(PASTA / "b.txt").write_text("conteudo b")


def pensar_falso(caminho):
    def f(mensagens, instrucao, registro, executar):
        r = executar("mover_para_quarentena", {"caminho": caminho})
        yield ("ferramenta", r["ui"])
        yield ("texto", "feito" if r["ui"]["ok"] else "recusado")
        yield ("fim", {"custo_usd": 0})
    return f


def conduzir(caminho, resposta):
    eventos = []
    for tipo, valor in sessao.transmitir([{"role": "user", "text": "x"}], "s", pensar_falso(caminho), R):
        eventos.append(tipo)
        if tipo == "confirmar":
            ok(caminho in valor["texto"], "o texto da confirmação traz o nome real do arquivo (%s)" % caminho)
            sessao.decidir(valor["id"], resposta)
    return eventos


ev = conduzir("a.txt", True)
ok("confirmar" in ev and not (PASTA / "a.txt").exists(), "clicou Sim: o arquivo foi para a quarentena")
ev = conduzir("b.txt", False)
ok("confirmar" in ev and (PASTA / "b.txt").exists(), "clicou Não: nada aconteceu")
g = sessao.transmitir([{"role": "user", "text": "x"}], "s", pensar_falso("b.txt"), R)
for tipo, valor in g:
    if tipo == "confirmar":
        break
g.close()
time.sleep(0.5)
ok((PASTA / "b.txt").exists(), "fechar a página no meio da confirmação: nada é executado")
sessao.ESPERA_CONFIRMACAO_S = 1
t0 = time.time()
[t for t, v in sessao.transmitir([{"role": "user", "text": "x"}], "s", pensar_falso("b.txt"), R)]
ok((PASTA / "b.txt").exists() and time.time() - t0 < 5, "sem resposta no prazo: recusa sozinha")
sessao.ESPERA_CONFIRMACAO_S = 120


def pensar_dois(mensagens, instrucao, registro, executar):
    for nome in ("um.txt", "dois.txt"):
        r = executar("criar_arquivo", {"caminho": nome, "conteudo": "x"})
        yield ("ferramenta", r["ui"])
    yield ("fim", {})


pedidos = 0
for tipo, valor in sessao.transmitir([{"role": "user", "text": "x"}], "s", pensar_dois, R):
    if tipo == "confirmar":
        pedidos += 1
        ok(valor["sempre_ok"], "criar_arquivo oferece o botão 'sempre'")
        sessao.decidir(valor["id"], True, True)
ok(pedidos == 1 and (PASTA / "um.txt").exists() and (PASTA / "dois.txt").exists(), "depois de 'sempre', o segundo arquivo não pediu confirmação")
ok("criar_arquivo" in gate.listar_permissoes(), "a permissão 'sempre' ficou registrada")
gate.limpar_permissoes()

print("9. Aviso quando o modelo promete e não age")


def pensar_promete(mensagens, instrucao, registro, executar):
    yield ("texto", "Vou mover o arquivo para a quarentena.")
    yield ("fim", {})


def pensar_age(mensagens, instrucao, registro, executar):
    yield ("texto", "Vou mover o arquivo para a quarentena.")
    executar("listar_quarentena", {})
    yield ("fim", {})


def pensar_conversa(mensagens, instrucao, registro, executar):
    yield ("texto", "Claro! Posso ajudar com isso.")
    yield ("fim", {})


def tipos(fn):
    return [t for t, v in sessao.transmitir([{"role": "user", "text": "x"}], "s", fn, R)]


ok("aviso" in tipos(pensar_promete), "prometeu e não chamou ferramenta: aparece o aviso")
ok("aviso" not in tipos(pensar_age), "prometeu e chamou a ferramenta: sem aviso")
ok("aviso" not in tipos(pensar_conversa), "conversa normal: sem aviso")

print("10. Voz: palavra de chamada, limpeza do texto e filtro de alucinação")
for frase, esperado_chamada, esperado_cmd in [
    ("Sexta-Feira, o que tenho na agenda hoje?", True, "o que tenho na agenda hoje"),
    ("sexta feira abre a calculadora", True, "abre a calculadora"),
    ("Ei, Sexta-Feira. Que horas são?", True, "Que horas são"),
    ("ok sextafeira cria uma planilha", True, "cria uma planilha"),
    ("Sesta-feira, me lembra do cliente", True, "me lembra do cliente"),
    ("Sexta-Feira", True, ""),
    ("a sexta-feira foi muito boa", False, None),
    ("vamos marcar na sexta feira às dez", False, None),
    ("o jornal de hoje traz as notícias", False, None),
    ("sexta", False, None),
]:
    c, cmd = voz.extrair_comando(frase)
    ok(c == esperado_chamada and (esperado_cmd is None or cmd == esperado_cmd), "chamada em %r -> %s %r" % (frase, c, cmd if c else ""))
ok(voz.limpar_para_fala("**Olá**, veja https://exemplo.com/x e `código`! 😀") == "Olá, veja link e código!", "limpar_para_fala tira markdown, link e emoji")
ok(voz.limpar_para_fala("- item um\n- item dois") == "item um item dois", "limpar_para_fala tira marcadores de lista")
ok("R$ 1.500,00" in voz.limpar_para_fala("Custa R$ 1.500,00 hoje."), "limpar_para_fala preserva valores em reais")
ok(voz.descartar_alucinacao("Legendas pela comunidade Amara.org"), "descarta alucinação típica do Whisper")
ok(voz.descartar_alucinacao("sim sim sim sim sim sim sim"), "descarta repetição estranha")
ok(not voz.descartar_alucinacao("quais são os meus compromissos de amanhã"), "frase normal não é descartada")

print("11. Nomes parecidos, arquivo em uso e agenda com compromissos preparados")
(PASTA / "contas-a-pagar.xlsx").write_text("x")
(PASTA / "planilha-vendas.xlsx").write_text("y")
(PASTA / "~$planilha-vendas.xlsx").write_text("trava do Excel")
(PASTA / "relatorio-2025.txt").write_text("a")
(PASTA / "relatorio-2026.txt").write_text("b")
ok("contas-a-pagar.xlsx" in R["mover_para_quarentena"].frase(caminho="contas a pagar"), "'contas a pagar' acha contas-a-pagar.xlsx e a confirmação mostra o nome real")
r = rodar("mover_para_quarentena", caminho="planilha-vendas")
ok(r["ok"] and not (PASTA / "planilha-vendas.xlsx").exists(), "nome sem extensão ('planilha-vendas') acha o arquivo certo")
ok(rodar("restaurar_da_quarentena", nome="planilha vendas")["ok"] and (PASTA / "planilha-vendas.xlsx").exists(), "restaurar por nome parecido funciona")
r = rodar("mover_para_quarentena", caminho="relatorio")
ok(not r["ok"] and "relatorio-2025.txt" in r["motivo"] and "relatorio-2026.txt" in r["motivo"], "nome ambíguo: não escolhe sozinho e lista os parecidos")
r = rodar("mover_para_quarentena", caminho="nada parecido aqui")
ok(not r["ok"] and "listar_arquivos" in r["motivo"] or "Parecidos" in r["motivo"], "nome inexistente: orienta o que fazer")
nomes = [i["nome"] for i in rodar("listar_arquivos")["saida"]["itens"]]
ok("~$planilha-vendas.xlsx" not in nomes and "planilha-vendas.xlsx" in nomes, "arquivos temporários do Office ficam escondidos")
mover_original = acoes.shutil.move


def em_uso(*a, **k):
    raise PermissionError("em uso")


acoes.shutil.move = em_uso
r = rodar("mover_para_quarentena", caminho="contas-a-pagar.xlsx")
acoes.shutil.move = mover_original
ok(not r["ok"] and "aberto em outro programa" in r["motivo"] and (PASTA / "contas-a-pagar.xlsx").exists(), "arquivo aberto no Excel: mensagem clara e nada se perde")
r = rodar("ler_agenda", dias=7)
eventos = r["saida"]["eventos"]
ok(any(e["titulo"] == "Call com cliente" and "pendente" in e["agenda"] for e in eventos), "a agenda mostra o compromisso que a Sexta-Feira preparou (pendente de importar)")
ok(r["saida"]["compromissos_preparados_pendentes"] >= 1, "a resposta informa quantos estão pendentes")

print("12. Detector: prometeu ou afirmou que fez, sem ter feito")
for frase in ["O arquivo planilha-vendas.xlsx foi movido para a quarentena.", "Compromisso criado e aberto na tela.", "Eu movi o arquivo.",
              "A planilha foi criada com sucesso.", "[ferramentas usadas nesta resposta: mover_para_quarentena (ok)]"]:
    ok(promessa.afirmou_feito(frase), "reconhece afirmação: " + frase[:60])
for frase in ["O arquivo já está aberto em outro programa. Feche o arquivo.", "A planilha não foi criada pois você não confirmou.", "Ainda não foi movido.",
              "Posso criar uma planilha se quiser.", "Nada foi feito de verdade.", "Não achei o arquivo na pasta.", "Hoje é dia 1 de dezembro."]:
    ok(not promessa.afirmou_feito(frase), "não confunde: " + frase[:60])
ok(promessa.prometeu("Vou criar a planilha agora."), "reconhece promessa")
ok(not promessa.prometeu("Posso criar a planilha."), "oferta não é promessa")
ok(promessa.limpar_marcador("Pronto.\n[ferramentas usadas nesta resposta: x (ok)]") == "Pronto.", "limpa o registro falso do texto")

print("13. Aviso na tela: afirmou que fez e só leu")


def pensar_leu_e_afirmou(mensagens, instrucao, registro, executar):
    yield ("ferramenta", executar("listar_arquivos", {})["ui"])
    yield ("texto", "O arquivo foi movido para a quarentena.")
    yield ("fim", {})


def pensar_agiu_de_verdade(mensagens, instrucao, registro, executar):
    yield ("ferramenta", executar("criar_arquivo", {"caminho": "fim-do-teste.txt", "conteudo": "ok"})["ui"])
    yield ("texto", "Pronto: criei o arquivo.")
    yield ("fim", {})


def tipos_de(fn, resposta):
    saida = []
    for tipo, valor in sessao.transmitir([{"role": "user", "text": "x"}], "s", fn, R):
        saida.append(tipo)
        if tipo == "confirmar":
            sessao.decidir(valor["id"], resposta)
    return saida


ok("aviso" in tipos_de(pensar_leu_e_afirmou, False), "só leu mas disse que moveu: aparece o aviso")
ok("aviso" not in tipos_de(pensar_agiu_de_verdade, True), "criou de verdade e disse que criou: sem aviso")
ok("aviso" in tipos_de(pensar_agiu_de_verdade, False), "recusado pela pessoa mas disse que criou: aparece o aviso")

print()
print("%d verificações, %d falha(s)." % (total, falhas))
sys.exit(1 if falhas else 0)
