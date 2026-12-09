# Conectar a Sexta-Feira ao Gmail, Agenda e Drive (uma vez, ~10 minutos)

Nada de chave no chat: o arquivo do app é lido do seu computador e vai direto para o cofre do Windows.

## 1. Criar o app no Google Cloud (grátis)
1. Abra https://console.cloud.google.com e entre com a conta Google que você usa (a mesma do Gmail/Agenda/Drive).
2. No topo, clique no seletor de projeto > **Novo projeto**. Nome: `sexta-feira`. Criar.
3. Menu (☰) > **APIs e serviços** > **Biblioteca**. Procure e clique em **Ativar** em cada uma:
   - **Gmail API**
   - **Google Calendar API**
   - **Google Drive API**
4. Menu > **APIs e serviços** > **Tela de consentimento OAuth** (ou "Google Auth Platform").
   - Tipo de usuário: **Externo**. Nome do app: `Sexta-Feira`. E-mail de suporte e de contato: o seu.
   - Em **Usuários de teste** (Público-alvo), **adicione o seu próprio e-mail**. Sem isso o Google bloqueia o login.
   - Salvar e continuar até o fim (não precisa preencher escopos aqui).
5. Menu > **APIs e serviços** > **Credenciais** (ou Clientes) > **Criar credenciais** > **ID do cliente OAuth**.
   - Tipo de aplicativo: **App para computador (Desktop)**. Nome: `sexta-feira-pc`. Criar.
   - Clique em **Baixar JSON**. Guarde o arquivo (por exemplo em Downloads).

## 2. Conectar
No PowerShell, na pasta do projeto:

    uv run python conectar_google.py

- Cole o caminho do JSON quando ele pedir (arrastar o arquivo para a janela também funciona).
- O navegador abre. Entre, e se aparecer "O Google não verificou este app", clique em **Avançado** > **Acessar Sexta-Feira (não seguro)** (o app é seu).
- **Marque TODAS as caixas** de permissão. O script avisa se faltar alguma.

## 3. Testar ao vivo
    uv run python testes/testar_internet.py

## Importante
- Enquanto o app estiver em modo **Teste**, o Google vence o acesso a cada **7 dias**: a Sexta-Feira avisa e você roda `conectar_google.py` de novo (30 segundos). Para não renovar, dá para mudar a tela de consentimento para **Em produção**; o app continua só seu, mas aparece o aviso "não verificado" no login.
- **Plano gratuito do Gemini:** o que a Sexta-Feira lê de e-mails e arquivos passa pelo Gemini, e no plano gratuito o Google pode usar esse conteúdo para melhorar produtos. Evite abrir e-mails e arquivos de clientes ou muito sensíveis enquanto estiver no gratuito.
- **Desconectar a qualquer hora:** `uv run python desconectar_google.py` (revoga o acesso no Google e apaga o token). Também dá para remover em https://myaccount.google.com/permissions.
- O que ela faz: lê e-mails, agenda e Drive; cria rascunhos e eventos (com o seu clique); **envia e-mail só com o seu clique em cada envio**. Não apaga nada, não convida ninguém e não mexe no Drive.
