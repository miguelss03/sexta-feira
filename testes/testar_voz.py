"""Testa a transcrição SEM microfone e mostra o erro completo, se houver.
Uso:  uv run python testes/testar_voz.py            (usa um áudio de teste só com um tom)
      uv run python testes/testar_voz.py meu.wav    (usa um arquivo seu, para ver o texto reconhecido)"""
import importlib.metadata as meta
import io
import math
import pathlib
import struct
import sys
import time
import traceback
import wave

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

for pacote in ("faster-whisper", "ctranslate2", "av", "edge-tts"):
    try:
        print("%-15s versão %s" % (pacote, meta.version(pacote)))
    except Exception:
        print("%-15s NÃO instalado" % pacote)

from sexta_feira import voz  # noqa: E402

if len(sys.argv) > 1:
    audio = pathlib.Path(sys.argv[1]).read_bytes()
    print("usando o arquivo", sys.argv[1])
else:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        quadros = b"".join(struct.pack("<h", int(8000 * math.sin(2 * math.pi * 300 * i / 16000))) for i in range(16000 * 2))
        w.writeframes(quadros)
    audio = buf.getvalue()
    print("usando um áudio de teste de 2 segundos (só um tom, sem fala: o resultado esperado é texto vazio)")

try:
    t0 = time.time()
    r = voz.transcrever(audio)
    print("OK em %.1fs:" % (time.time() - t0), r)
except Exception:
    print("ERRO COMPLETO (copie tudo abaixo e envie):")
    traceback.print_exc()

print()
print("Teste da voz neural:")
import asyncio  # noqa: E402

try:
    mp3 = asyncio.run(voz.sintetizar("Olá, Sr. M. A voz neural está funcionando."))
    print("OK: gerou %d bytes de áudio" % len(mp3))
except Exception:
    print("ERRO COMPLETO da voz neural:")
    traceback.print_exc()
