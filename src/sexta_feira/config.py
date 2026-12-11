# Configuracao da Sexta-Feira (Fase 1). Edite aqui para trocar modelos ou nomes.
NOME_ASSISTENTE = "Sexta-Feira"
NOME_PESSOA = "Sr. M"

# Ordem de tentativa: se um modelo estiver sobrecarregado (503) ou no limite (429), tenta o proximo.
# O 'lite' fica por ultimo porque costuma falhar em usar ferramentas (diz que vai fazer e nao faz).
MODELOS = ["gemini-3.5-flash", "gemini-3.8-flash", "gemini-3.5-flash-lite"]

# USD por 1 milhao de tokens: (entrada, saida). Valores lidos em sites de terceiros que citam o Google.
# Confirme em ai.google.dev/gemini-api/docs/pricing. Modelo fora da tabela mostra "preco nao configurado".
PRECOS = {
    "gemini-3.5-flash": (1.50, 9.00),
    "gemini-3.5-flash-lite": (0.30, 2.50),
}

# "gratuito" ou "pago". No gratuito, o custo real e zero, mas o Google pode usar o conteudo para melhorar produtos.
PLANO = "gratuito"

TIMEOUT_MS = 30_000  # espera máxima por resposta de cada modelo; passou disso, tenta o próximo (era 40 s)
PENSAMENTO = "low"   # quanto o Gemini "pensa" antes de responder: "low" é bem mais rápido; "high" pensa mais (mais lento). None = padrão do Google
PORTA = 8765

# ---- Voz (Fase 5)
WHISPER_MODELO = "small"            # "base" é mais rápido e menos preciso; "small" entende melhor o português
VOZ_NEURAL = "pt-BR-FranciscaNeural"  # outra opção feminina: pt-BR-ThalitaMultilingualNeural; masculina: pt-BR-AntonioNeural

# ---- Proatividade (Fase 8): só AVISA, nunca age sozinha
AVISOS_POR_HORA = 8            # acima disso, os avisos esperam e chegam juntos num só
BOM_DIA_HORA = "08:00"         # resumo da manhã (agenda, lembretes e e-mails não lidos); mude também pela conversa
BOM_DIA_DIAS = "todos"         # "todos" ou "dias_uteis"
ALERTA_MINUTOS_ANTES = 15      # aviso antes de cada evento da agenda
