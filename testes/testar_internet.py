"""Teste AO VIVO da Fase 7 (usa a internet e, se já conectado, o seu Google). Rode na pasta do projeto:
    uv run python testes/testar_internet.py
Nada é alterado: só pesquisa, abre páginas públicas e LÊ e-mails, agenda (15 dias) e arquivos."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))
from sexta_feira import internet, workspace  # noqa: E402


def passo(titulo, fn):
    print("\n== " + titulo)
    try:
        r = fn()
        print("   OK")
        return r
    except Exception as e:
        print("   FALHOU: %s: %s" % (type(e).__name__, str(e)[:300]))
        return None


def mostra_pesquisa(r):
    if r:
        print("   origem:", r["origem"])
        if r.get("resposta"):
            print("   resposta:", r["resposta"][:300].replace("\n", " "))
        for x in r.get("resultados", [])[:4]:
            print("   -", x["titulo"][:60], "|", x["url"][:70])
        print("   fontes:", len(r["fontes"]))


print("\n########## 1. INTERNET ##########")
r = passo("1a. Pesquisa: cotação do dólar", lambda: internet.pesquisar_web("cotação do dólar hoje"))
mostra_pesquisa(r)
r2 = passo("1b. Pesquisa: Vingadores Doomsday no cinema", lambda: internet.pesquisar_web("Vingadores Doomsday estreia cinemas Brasil"))
mostra_pesquisa(r2)
if r2 and r2.get("resultados"):
    alvo = r2["resultados"][0]["url"]
    r = passo("1c. Abrir o 1º resultado da pesquisa (%s)" % alvo[:50], lambda: internet.ler_pagina(alvo))
    if r:
        print("   título:", r["titulo"][:80], "| texto:", r["texto"][:150].replace("\n", " "))
r = passo("1d. Abrir uma página pública (example.com)", lambda: internet.ler_pagina("https://example.com/"))
if r:
    print("   título:", r["titulo"], "| texto:", r["texto"][:120].replace("\n", " "))
passo("1e. Bloqueio de endereço interno (deve FALHAR de propósito)", lambda: internet.ler_pagina("http://127.0.0.1/"))

if workspace._ler_cofre(workspace.CHAVE_TOKEN):
    print("\n########## 2. GMAIL ##########")
    r = passo("2a. Listar os 5 e-mails mais recentes", lambda: workspace.listar_emails("", 5))
    if r:
        for e in r["emails"]:
            print("   -", e["data"], "|", e["de"][:30], "|", e["assunto"][:50])
        if r["emails"]:
            cod = r["emails"][0]["id"]
            r = passo("2b. Ler o e-mail completo do topo da lista", lambda: workspace.ler_email(cod, 0, 600))
            if r:
                print("   assunto:", r.get("assunto", "")[:70], "| começo do texto:", str(r.get("texto", ""))[:160].replace("\n", " "))
    r = passo("2c. Buscar e-mails por assunto (recibos)", lambda: workspace.listar_emails("recibo OR receipt", 3))
    if r:
        print("   %d resultado(s)" % len(r["emails"]))

    print("\n########## 3. AGENDA (próximos 15 dias) ##########")
    r = passo("3a. Google Agenda: próximos 15 dias", lambda: workspace.agenda_google(15))
    if r:
        print("   %d evento(s) em %d dias" % (r["total"], r["dias"]))
        for e in r["eventos"]:
            print("   -", e["quando"], "|", e["titulo"], ("| " + e["local"]) if e["local"] else "")
        achou = [e for e in r["eventos"] if "vingadores" in e["titulo"].lower() or "doomsday" in e["titulo"].lower()]
        print("   Vingadores/Doomsday na agenda:", "SIM -> " + achou[0]["quando"] if achou else "não apareceu (confira o título do evento no Google Agenda)")
    r = passo("3b. Google Agenda: só os próximos 7 dias (para comparar)", lambda: workspace.agenda_google(7))
    if r:
        print("   %d evento(s)" % r["total"])

    print("\n########## 4. DRIVE ##########")
    r = passo("4a. Arquivos mais recentes (busca vazia)", lambda: workspace.buscar_drive("", 5))
    if r:
        print("   ", [a["nome"] for a in r["arquivos"]])
        if r["arquivos"]:
            cod = r["arquivos"][0]["id"]
            r = passo("4b. Ler o 1º arquivo da lista", lambda: workspace.ler_drive(cod, 0, 600))
            if r:
                print("   começo do texto:", str(r.get("texto", ""))[:160].replace("\n", " "))
    r = passo("4c. Buscar no Drive por uma palavra (\"sexta\")", lambda: workspace.buscar_drive("sexta", 3))
    if r:
        print("   ", [a["nome"] for a in r["arquivos"]])
else:
    print("\n(Google ainda não conectado: rode  uv run python conectar_google.py  e depois este teste de novo.)")
print("\nFim do teste. Cole tudo que apareceu aqui no chat.")
