import keyring
from google import genai
MODELOS = ["gemini-3.8-flash", "gemini-3.5-flash", "gemini-2.5-flash-lite"]
client = genai.Client(api_key=keyring.get_password("sexta-feira", "google-gemini"))
for modelo in MODELOS:
    try:
        r = client.models.generate_content(model=modelo, contents="Diga oi em uma frase curta, em portugues do Brasil.")
        print("Modelo:", modelo)
        print("Resposta:", r.text)
        break
    except Exception as e:
        print("Falhou com", modelo, "->", type(e).__name__, str(e)[:200])
