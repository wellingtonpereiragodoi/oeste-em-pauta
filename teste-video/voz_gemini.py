"""TESTE: gera a narração do vídeo curto com a voz do Gemini (TTS), um arquivo .wav por trecho.

Não publica nada. Roda só no workflow "Teste - voz do vídeo curto" (branch teste/video-curto),
que guarda os .wav como artefato para baixar. Chave: GEMINI_API_KEY (secret), nunca impressa.
"""
from __future__ import annotations

import base64
import json
import os
import sys
import time
import wave
from pathlib import Path

import requests

PASTA = Path(__file__).resolve().parent
SAIDA = PASTA / "saida"
ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/models/{modelo}:generateContent"


def falar(texto: str, voz: str, modelo: str, chave: str) -> bytes:
    corpo = {
        "contents": [{"parts": [{"text": texto}]}],
        "generationConfig": {
            "responseModalities": ["AUDIO"],
            "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voz}}},
        },
    }
    for tentativa in range(4):
        r = requests.post(ENDPOINT.format(modelo=modelo), json=corpo, timeout=180,
                          headers={"x-goog-api-key": chave, "Content-Type": "application/json"})
        if r.status_code in (429, 500, 503):
            print(f"  {modelo}: HTTP {r.status_code}, esperando...", flush=True)
            time.sleep(35 * (tentativa + 1))
            continue
        if not r.ok:
            raise RuntimeError(f"HTTP {r.status_code}: {r.text[:400]}")
        parte = r.json()["candidates"][0]["content"]["parts"][0]["inlineData"]
        print(f"  ok ({parte.get('mimeType')})", flush=True)
        return base64.b64decode(parte["data"])
    raise RuntimeError("limite de uso (429) depois de várias tentativas")


def gravar_wav(destino: Path, pcm: bytes) -> None:
    if pcm[:4] == b"RIFF":  # já veio com cabeçalho WAV
        destino.write_bytes(pcm)
        return
    with wave.open(str(destino), "wb") as w:  # PCM 16 bits, 24 kHz, mono
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(24000)
        w.writeframes(pcm)


def main() -> int:
    chave = os.environ.get("GEMINI_API_KEY")
    if not chave:
        print("GEMINI_API_KEY não definida")
        return 1
    roteiro = json.loads((PASTA / "roteiro.json").read_text(encoding="utf-8"))
    SAIDA.mkdir(exist_ok=True)
    erros = 0
    for voz in roteiro["vozes"]:
        (SAIDA / voz).mkdir(exist_ok=True)
        for t in roteiro["trechos"]:
            print(f"{voz} / {t['id']}", flush=True)
            for modelo in roteiro["modelos"]:
                try:
                    pcm = falar(f"{roteiro['estilo']} {t['texto']}", voz, modelo, chave)
                    gravar_wav(SAIDA / voz / f"{t['id']}.wav", pcm)
                    (SAIDA / voz / f"{t['id']}.modelo.txt").write_text(modelo)
                    break
                except Exception as e:  # tenta o próximo modelo
                    print(f"  {modelo} falhou: {e}", flush=True)
            else:
                erros += 1
            time.sleep(8)
    print(f"fim, {erros} trecho(s) sem áudio")
    return 0 if erros < len(roteiro["trechos"]) * len(roteiro["vozes"]) else 1


if __name__ == "__main__":
    sys.exit(main())
