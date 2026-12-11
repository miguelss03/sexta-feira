# Roteiro de teste da Fase 8 (proatividade + velocidade)

Antes: extraia o zip por cima da pasta do projeto, feche o terminal antigo e rode de novo `uv run python iniciar.py`.
Deixe a página aberta (pode minimizar). Clique uma vez em "Ativar notificações do Windows" e aceite.
Uma ordem por vez; me conte o resultado e o tempo do rodapé ("levou X s").

## A. Velocidade
1. "Leia meu último e-mail e me conte o que ele diz."  → só UMA linha de ferramenta (ler_email com "ultimo"), sem listar antes. Anote o tempo.
2. "Liste meus 5 últimos e-mails."  → anote o tempo.

## B. Lembretes
3. "Daqui a 2 minutos me lembre de beber água."  → cartão amarelo; clique Sim. Espere: em até 2 min e 20 s aparece o aviso verde com som (e falado, se a voz estiver ligada).
4. "Me lembre de ligar para o contador amanhã às 9h."  → cartão com a data de amanhã 09:00.
5. "Quais lembretes eu tenho?"  → lista com código, data e hora.
6. "Cancele o lembrete do contador."  → cartão amarelo mostrando qual; depois /lembretes não mostra mais.

## C. Computador dormindo (o portão da fase)
7. "Daqui a 3 minutos me lembre de testar o sono."  → clique Sim.
8. Coloque o computador para DORMIR logo em seguida (Iniciar > Energia > Suspender). Espere uns 5 minutos e acorde.
9. Em até 20 s depois de acordar (com a página aberta), o lembrete aparece dizendo que atrasou.

## D. Bom-dia e alertas
10. Digite /bomdia  → resumo na hora (agenda de hoje, lembretes, e-mails não lidos), feito no computador, sem gastar o Gemini.
11. "Mude o bom-dia para 7h30 só em dias úteis."  → cartão amarelo; depois /rotinas mostra 07:30, de segunda a sexta.
12. Crie no Google Agenda (pelo celular ou site) um evento daqui a 20 minutos. Em até 5 minutos depois, quando faltar 15 min, chega o alerta.
    Depois apague esse evento de teste.

## E. Segurança
13. Confira que nenhum aviso automático fez nada sozinho: /log não mostra ações que você não confirmou.
