"""Conecta a Sexta-Feira ao seu Gmail, Google Agenda e Google Drive (uma vez). Rode na pasta do projeto:
    uv run python conectar_google.py
Nada é digitado no chat: o arquivo do app é lido do seu computador e fica só no cofre do Windows."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent / "src"))
from sexta_feira import workspace  # noqa: E402


def main():
    if workspace._ler_cofre(workspace.CHAVE_CLIENTE):
        print("O arquivo do app Google já está guardado no cofre. (Para trocar, apague a entrada 'google-oauth-cliente' do Gerenciador de Credenciais.)")
    else:
        print("Cole o caminho do arquivo JSON baixado do Google Cloud (arrastar o arquivo para esta janela também funciona).")
        caminho = input("Caminho do JSON: ").strip().strip('"').strip("'")
        try:
            print("Guardado no cofre:", workspace.salvar_cliente(caminho))
        except Exception as e:
            print("Não deu certo:", e)
            return 1
    print("\nVou abrir o navegador. Entre com a sua conta Google e marque TODAS as caixas de permissão.")
    print("Se aparecer 'O Google não verificou este app', clique em Avançado > Acessar (é o seu próprio app).\n")
    try:
        r = workspace.conectar()
    except Exception as e:
        print("Não conectou:", e)
        return 1
    print("Conectado%s." % ((" como " + r["conta"]) if r["conta"] else ""))
    if r["permissoes_faltando"]:
        print("ATENÇÃO: faltou marcar estas permissões: %s. Rode de novo e marque todas." % ", ".join(r["permissoes_faltando"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
