"""Liga a pesquisa gratuita na web da Sexta-Feira (uma vez). Rode na pasta do projeto:
    uv run python conectar_pesquisa.py            (ligar)
    uv run python conectar_pesquisa.py --remover  (desligar e apagar a chave do cofre)
A chave da Tavily (grátis, 1.000 pesquisas por mês, sem cartão) é digitada AQUI no terminal e fica só no cofre do Windows.
Nunca mande a chave no chat."""
import getpass
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent / "src"))
from sexta_feira import internet  # noqa: E402


def pedir_chave():
    for tentativa in range(3):
        if tentativa == 0:
            chave = getpass.getpass("Cole a chave aqui (ela NÃO aparece na tela; botão direito do mouse cola) e aperte Enter: ").strip()
        else:
            chave = input("Veio vazio. Agora vai APARECER na tela (só você vê). Cole a chave e aperte Enter: ").strip()
        if chave:
            return chave
    return ""


def main():
    if "--remover" in sys.argv:
        internet.remover_chave_busca()
        print("Chave da pesquisa apagada do cofre. A pesquisa volta a tentar só o DuckDuckGo.")
        return 0
    if internet._ler_chave_busca():
        r = input("Já existe uma chave guardada. Trocar por outra? (s/N): ").strip().lower()
        if r not in ("s", "sim"):
            print("Mantive a chave que já estava.")
            return 0
    print("Pegue a chave em https://app.tavily.com (entre com o Google; no painel, copie a 'API Key', que começa com tvly-).")
    chave = pedir_chave()
    if not chave:
        print("Sem chave, não dá para continuar. Rode de novo quando tiver copiado.")
        return 1
    try:
        chave = chave.strip().strip('"').strip("'")
        if not re.fullmatch(r"tvly-[A-Za-z0-9_-]{10,}", chave):
            raise ValueError("essa chave não parece a da Tavily (ela começa com tvly-). Copie de novo no painel deles.")
        print("Testando a chave com uma pesquisa de verdade...")
        itens = internet._busca_tavily("cotação do dólar hoje", chave)
        print("Funcionou: %d resultado(s), por exemplo: %s" % (len(itens), itens[0]["titulo"][:70]))
        internet.guardar_chave_busca(chave)
    except Exception as e:
        print("Não deu certo, e a chave NÃO foi guardada:", e)
        return 1
    print("Pronto. A chave ficou só no cofre do Windows. Reinicie a Sexta-Feira se ela estiver aberta.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
