"""Voz (Fase 5): ouvir com Whisper LOCAL (o áudio não sai do computador) e falar com a voz neural da Microsoft."""
import asyncio
import difflib
import io
import re
import threading
import time
import unicodedata

from .config import VOZ_NEURAL, WHISPER_MODELO

PROMPT_INICIAL = "Conversa em português do Brasil com a assistente Sexta-Feira. Palavras comuns: agenda, planilha, compromisso, arquivo, quarentena, WhatsApp, mensagem, abrir, criar."
ALUCINACOES = ("amara.org", "legendas pela comunidade", "obrigado por assistir", "inscreva-se", "inscreva se no canal",
               "legenda adriana zanotto", "transcricao e legendas", "tchau tchau")
SAUDACOES = {"ei", "oi", "ola", "ok", "hey", "opa"}
ALVO = "sextafeira"

_modelo = None
_trava = threading.Lock()


# ----- funções puras (testadas sem internet)
def normalizar(t):
    t = unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9\s]", " ", t)


def _parecido(a, b, minimo=0.8):
    return bool(a) and difflib.SequenceMatcher(None, a, b).ratio() >= minimo


def extrair_comando(texto):
    """Procura a palavra de chamada no INÍCIO da frase. Devolve (chamada: bool, comando: str)."""
    original = texto.strip()
    palavras = re.findall(r"\S+", original)
    norm = [re.sub(r"[^a-z0-9]", "", normalizar(p)) for p in palavras]
    i = 1 if norm and norm[0] in SAUDACOES else 0
    if i < len(norm) and _parecido(norm[i], ALVO):                                   # "Sexta-Feira" numa palavra só
        return True, " ".join(palavras[i + 1:]).strip(" ,.:;!?-")
    if i + 1 < len(norm) and _parecido(norm[i], "sexta") and _parecido(norm[i + 1], "feira"):   # "sexta feira"
        return True, " ".join(palavras[i + 2:]).strip(" ,.:;!?-")
    return False, original


def descartar_alucinacao(texto):
    n = normalizar(texto).strip()
    if len(n.replace(" ", "")) < 2:
        return True
    if any(a in n for a in ALUCINACOES):
        return True
    palavras = n.split()
    return len(palavras) >= 6 and len(set(palavras)) <= 2  # repetição estranha ("sim sim sim sim...")


def limpar_para_fala(t):
    t = re.sub(r"```.*?```", " trecho de código ", t, flags=re.S)
    t = re.sub(r"https?://\S+", "link", t)
    t = re.sub(r"[`*_#>~|]+", "", t)
    t = re.sub(r"^\s*[-•]\s+", "", t, flags=re.M)
    t = re.sub(r"[\U0001F300-\U0001FAFF\u2600-\u27BF\uFE0F]", "", t)
    return re.sub(r"\s+", " ", t).strip()


# ----- ouvir (Whisper local, sob demanda)
def carregar_modelo():
    global _modelo
    with _trava:
        if _modelo is None:
            from faster_whisper import WhisperModel
            try:  # depois do primeiro download, usa só os arquivos locais (sem internet)
                _modelo = WhisperModel(WHISPER_MODELO, device="cpu", compute_type="int8", local_files_only=True)
            except Exception:
                _modelo = WhisperModel(WHISPER_MODELO, device="cpu", compute_type="int8")
    return _modelo


def transcrever(audio_bytes):
    t0 = time.time()
    modelo = carregar_modelo()
    carga_ms = int((time.time() - t0) * 1000)
    t1 = time.time()
    segmentos, info = modelo.transcribe(
        io.BytesIO(audio_bytes), language="pt", vad_filter=True,
        vad_parameters={"min_silence_duration_ms": 500}, beam_size=1,
        condition_on_previous_text=False, initial_prompt=PROMPT_INICIAL)
    partes = []
    for s in segmentos:
        sem_fala = getattr(s, "no_speech_prob", 0) or 0
        confianca = getattr(s, "avg_logprob", 0) or 0
        if sem_fala > 0.6 and confianca < -1.0:
            continue
        partes.append((getattr(s, "text", "") or "").strip())
    texto = " ".join(p for p in partes if p).strip()
    if texto and descartar_alucinacao(texto):
        texto = ""
    return {"texto": texto, "carga_ms": carga_ms, "transcricao_ms": int((time.time() - t1) * 1000),
            "duracao_s": round(float(getattr(info, "duration", 0) or 0), 1)}


# ----- falar (voz neural da Microsoft pela internet; sem chave e sem garantia de estabilidade)
async def sintetizar(texto, voz=None):
    import edge_tts

    async def _gerar():
        blocos = []
        async for c in edge_tts.Communicate(texto, voz or VOZ_NEURAL, rate="+8%").stream():
            if c["type"] == "audio":
                blocos.append(c["data"])
        if not blocos:
            raise RuntimeError("a voz neural não devolveu áudio")
        return b"".join(blocos)

    return await asyncio.wait_for(_gerar(), timeout=20)
