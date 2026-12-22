"""Vídeo curto vertical (Reels, TikTok, Shorts) com o Resumo do Dia já aprovado.

Uso:
    python -m oeste.video                 # resumo mais recente em conteudo/posts/
    python -m oeste.video 2026-12-17      # um dia específico
    python -m oeste.video --sem-voz       # prévia sem narração (não usa a chave do Gemini)

O vídeo fica em _video/AAAA-MM-DD/resumo-do-dia.mp4, junto com legenda.txt (texto do post, com
os créditos da música e das fotos, que a licença exige). Nada é publicado: quem posta é você.

Regras do projeto respeitadas aqui:
- só usa notícias do resumo aprovado (o post em conteudo/posts/), sem fatos novos: a narração é
  a cidade e o título de cada notícia;
- fotos só do banco de imagens com licença livre (e o crédito aparece na tela e na legenda);
- a chave do Gemini vem da variável GEMINI_API_KEY (secret do GitHub) e nunca é impressa;
- a música é de licença livre (midia/musica/CREDITOS.md).

Precisa do ffmpeg instalado (no GitHub Actions: apt-get install ffmpeg).
"""
from __future__ import annotations

import argparse
import base64
import math
import os
import re
import subprocess
import sys
import time
import wave
from datetime import date
from pathlib import Path

import requests
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from .build import destaques_do_dia, extrair_noticias, ler_post, slug
from .imagens import Escolhedor
from .util import PASTA_POSTS, RAIZ, config_site, normalizar

SAIDA = RAIZ / "_video"
W, H, FPS = 1080, 1920, 30
RESPIRO = 0.35  # segundos de pausa depois de cada trecho narrado
TRANSICAO = 9  # quadros de mistura entre uma cena e outra
GRAFITE, CORAL, BRANCO, CINZA = (24, 26, 31), (230, 57, 70), (255, 255, 255), (201, 204, 211)
MOVIMENTOS = ["zoom_in", "pan_dir", "zoom_out", "pan_esq", "zoom_in", "zoom_out"]
DIAS = ["Segunda-feira", "Terça-feira", "Quarta-feira", "Quinta-feira", "Sexta-feira", "Sábado", "Domingo"]
MESES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro",
         "outubro", "novembro", "dezembro"]
ENDPOINT_TTS = "https://generativelanguage.googleapis.com/v1beta/models/{modelo}:generateContent"

PADRAO = {
    "noticias": 6,
    "voz": "Charon",
    "modelos_voz": ["gemini-2.5-flash-preview-tts", "gemini-3.1-flash-tts-preview"],
    "estilo_voz": ("Diga em português do Brasil, como um locutor profissional de telejornal, "
                   "com voz firme, tom animado e ritmo ágil:"),
    "musica": "midia/musica/inspired.mp3",
    "musica_credito": "",  # vazio = crédito automático das faixas de MUSICAS_LIVRES
}
# faixas de Kevin MacLeod (incompetech.com), licença CC BY 4.0: arquivo -> título original
MUSICAS_LIVRES = {
    "inspired.mp3": "Inspired",
}


# ------------------------------------------------------------------ roteiro
def config_video(site: dict | None = None) -> dict:
    site = site if site is not None else config_site()
    return {**PADRAO, **(site.get("video") or {})}


def data_por_extenso(d: date) -> str:
    return f"{DIAS[d.weekday()]}, {d.day} de {MESES[d.month - 1]}"


def _frase(texto: str) -> str:
    texto = texto.strip()
    return texto if texto[-1:] in ".!?" else texto + "."


def _cidades(cidades: list[str]) -> str:
    if len(cidades) <= 1:
        return "".join(cidades)
    return ", ".join(cidades[:-1]) + " e " + cidades[-1]


def roteiro(post: dict, noticias: list[dict]) -> list[dict]:
    """Trechos do vídeo, na ordem: capa, uma cena por notícia e o fecho.
    A narração repete só a cidade e o título aprovados (nada inventado)."""
    data = data_por_extenso(post["data"])
    trechos = [{"id": "00-capa", "tipo": "capa",
                "texto": f"Resumo do dia do Oeste em Pauta! {data}. Confira os destaques da Região Oeste."}]
    for i, n in enumerate(noticias, 1):
        falados = [re.sub(r"\bSP\b", "São Paulo", c) for c in n.get("cidades", [])]
        lugar = _cidades(falados)
        # a cidade só é falada antes quando o título ainda não diz qual é
        if lugar and not all(normalizar(c) in normalizar(n["titulo"]) for c in falados):
            texto = f"{lugar}. {_frase(n['titulo'])}"
        else:
            texto = _frase(n["titulo"])
        trechos.append({"id": f"{i:02d}", "tipo": "noticia", "texto": texto, "noticia": n})
    trechos.append({"id": "99-fecho", "tipo": "fecho",
                    "texto": "Essas e outras notícias você lê em oesteempauta ponto com. "
                             "Siga o Oeste em Pauta e até amanhã!"})
    return trechos


def caminho_do_post(dia: str | None) -> Path:
    if dia:
        p = PASTA_POSTS / f"{dia}.md"
        if not p.exists():
            raise SystemExit(f"não achei o resumo aprovado {p.relative_to(RAIZ)}")
        return p
    posts = sorted(PASTA_POSTS.glob("*.md"))
    if not posts:
        raise SystemExit("nenhum resumo aprovado em conteudo/posts/")
    return posts[-1]


def credito_musica(cfg: dict) -> str:
    if not cfg.get("musica"):
        return ""
    if cfg.get("musica_credito"):
        return " ".join(cfg["musica_credito"].split())
    titulo = MUSICAS_LIVRES.get(Path(cfg["musica"]).name)
    if not titulo:
        raise SystemExit("música sem crédito conhecido: preencha video.musica_credito em config/site.yaml")
    return (f'"{titulo}" Kevin MacLeod (incompetech.com). Licensed under Creative Commons: '
            "By Attribution 4.0 https://creativecommons.org/licenses/by/4.0/")


def legenda(post: dict, site: dict, cfg: dict, trechos: list[dict], imagens: list[dict]) -> str:
    """Texto para colar no post da rede social, com os créditos obrigatórios."""
    linhas = [f"Resumo do dia · {data_por_extenso(post['data'])}", ""]
    for t in trechos:
        if t["tipo"] == "noticia":
            lugar = _cidades(t["noticia"].get("cidades", []))
            linhas.append(f"📍 {lugar}: {t['noticia']['titulo']}" if lugar else f"📍 {t['noticia']['titulo']}")
    url = site.get("url", "").rstrip("/")
    linhas += ["", f"Leia tudo em {url}/posts/{post['slug']}.html" if url else "", ""]
    creditos = []
    if credito_musica(cfg):
        creditos.append(f"Música: {credito_musica(cfg)}")
    fotos = []
    for img in imagens:
        if img.get("tipo") != "banco":
            continue
        quem = img.get("autor") or img.get("atribuicao") or img.get("acervo", "")
        c = f"{quem} ({img.get('licenca', '')}, {img.get('acervo', 'Wikimedia Commons')})".strip()
        if c not in fotos:
            fotos.append(c)
    if fotos:
        creditos.append("Imagens ilustrativas: " + "; ".join(fotos))
    linhas += creditos
    return "\n".join(l for l in linhas).strip() + "\n"


# ------------------------------------------------------------------ voz (Gemini TTS)
def falar(texto: str, voz: str, modelo: str, chave: str, tentativas: int = 4) -> bytes:
    corpo = {
        "contents": [{"parts": [{"text": texto}]}],
        "generationConfig": {
            "responseModalities": ["AUDIO"],
            "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voz}}},
        },
    }
    for n in range(tentativas):
        r = requests.post(ENDPOINT_TTS.format(modelo=modelo), json=corpo, timeout=180,
                          headers={"x-goog-api-key": chave, "Content-Type": "application/json"})
        if r.status_code in (429, 500, 503):
            print(f"  {modelo}: HTTP {r.status_code}, esperando para tentar de novo", flush=True)
            time.sleep(35 * (n + 1))
            continue
        if not r.ok:
            raise RuntimeError(f"HTTP {r.status_code}")
        parte = r.json()["candidates"][0]["content"]["parts"][0]["inlineData"]
        return base64.b64decode(parte["data"])
    raise RuntimeError("limite de uso do Gemini depois de várias tentativas")


def gravar_wav(destino: Path, pcm: bytes) -> None:
    if pcm[:4] == b"RIFF":
        destino.write_bytes(pcm)
        return
    with wave.open(str(destino), "wb") as w:  # PCM 16 bits, 24 kHz, mono (formato do Gemini TTS)
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(24000)
        w.writeframes(pcm)


def silencio(destino: Path, segundos: float) -> None:
    with wave.open(str(destino), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(24000)
        w.writeframes(b"\0\0" * int(24000 * segundos))


def aparar(origem: Path, destino: Path) -> None:
    """Tira o silêncio do começo e do fim de cada trecho, para o ritmo ficar ágil."""
    corte = "silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.05"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(origem), "-af",
                    f"{corte},areverse,{corte},areverse", str(destino)], check=True)


def narrar(trechos: list[dict], pasta: Path, cfg: dict, sem_voz: bool = False) -> dict[str, Path]:
    pasta.mkdir(parents=True, exist_ok=True)
    chave = os.environ.get("GEMINI_API_KEY", "")
    if not sem_voz and not chave:
        raise SystemExit("GEMINI_API_KEY não definida (use --sem-voz para uma prévia sem narração)")
    audios = {}
    for t in trechos:
        destino = pasta / f"{t['id']}.wav"
        if sem_voz:
            destino = pasta / f"{t['id']}.mudo.wav"  # nunca reaproveitado como narração
            silencio(destino, 2.5 if t["tipo"] == "capa" else 4.0)
            audios[t["id"]] = destino
            continue
        texto_salvo = pasta / f"{t['id']}.txt"
        if (destino.exists() and texto_salvo.exists()
                and texto_salvo.read_text(encoding="utf-8") == t["texto"]):
            # já narrado numa tentativa anterior: não gasta de novo o limite do Gemini
            audios[t["id"]] = destino
            continue
        bruto = pasta / f"{t['id']}.bruto.wav"
        for modelo in cfg["modelos_voz"]:
            try:
                print(f"voz {t['id']} ({modelo})", flush=True)
                gravar_wav(bruto, falar(f"{cfg['estilo_voz']} {t['texto']}", cfg["voz"], modelo, chave))
                break
            except Exception as e:  # tenta o próximo modelo
                print(f"  {modelo} falhou: {e}", flush=True)
        else:
            raise SystemExit(f"não consegui a narração do trecho {t['id']}")
        aparar(bruto, destino)
        bruto.unlink()
        texto_salvo.write_text(t["texto"], encoding="utf-8")
        audios[t["id"]] = destino
        time.sleep(6)  # não estourar o limite por minuto do Gemini
    return audios


def duracao_wav(p: Path) -> float:
    with wave.open(str(p)) as w:
        return w.getnframes() / w.getframerate()


# ------------------------------------------------------------------ desenho
def fonte(tam: int, titulo: bool = False) -> ImageFont.FreeTypeFont:
    arq = "merriweather-latin-900-normal.woff2" if titulo else "inter-latin-wght-normal.woff2"
    return ImageFont.truetype(str(RAIZ / "static" / "fontes" / arq), tam)


def suave(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return t * t * (3 - 2 * t)


def saida_rapida(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 1 - (1 - t) ** 3


def quebrar(texto: str, f, largura: int) -> list[str]:
    linhas, atual = [], ""
    for p in texto.split():
        t = f"{atual} {p}".strip()
        if f.getlength(t) <= largura or not atual:
            atual = t
        else:
            linhas.append(atual)
            atual = p
    return linhas + [atual]


def texto_rgba(texto: str, f, cor, sombra: bool = True) -> Image.Image:
    _, _, r, b = f.getbbox(texto)
    img = Image.new("RGBA", (r + 12, b + 14), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    if sombra:
        d.text((4, 5), texto, font=f, fill=(0, 0, 0, 150))
        img = img.filter(ImageFilter.GaussianBlur(3))
        d = ImageDraw.Draw(img)
    d.text((0, 0), texto, font=f, fill=cor + (255,))
    return img


def com_alpha(img: Image.Image, a: float) -> Image.Image:
    if a >= 0.999:
        return img
    im = img.copy()
    im.putalpha(im.getchannel("A").point(lambda v: int(v * a)))
    return im


def cobrir(img: Image.Image, w: int, h: int) -> Image.Image:
    esc = max(w / img.width, h / img.height)
    img = img.resize((math.ceil(img.width * esc), math.ceil(img.height * esc)), Image.LANCZOS)
    x, y = (img.width - w) // 2, (img.height - h) // 2
    return img.crop((x, y, x + w, y + h))


def cantos(w: int, h: int, r: int) -> Image.Image:
    m = Image.new("L", (w, h), 0)
    ImageDraw.Draw(m).rounded_rectangle([0, 0, w - 1, h - 1], r, fill=255)
    return m


def logo() -> Image.Image:
    img = Image.new("RGBA", (700, 80), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    t = fonte(46, True)
    d.rectangle([0, 8, 12, 62], fill=CORAL)
    d.text((30, 0), "Oeste em Pauta", font=t, fill=BRANCO)
    d.text((30 + t.getlength("Oeste em Pauta "), 0), "SP", font=t, fill=CORAL)
    return img


def barra_progresso(d: ImageDraw.ImageDraw, indice: int, total: int, frac: float, largura: int = W) -> None:
    larg = (largura - 160 - (total - 1) * 10) / total
    for i in range(total):
        x0 = 80 + i * (larg + 10)
        d.rounded_rectangle([x0, 60, x0 + larg, 68], 4, fill=(255, 255, 255, 70))
        f = 1 if i < indice else (frac if i == indice else 0)
        if f > 0:
            d.rounded_rectangle([x0, 60, x0 + larg * f, 68], 4, fill=CORAL + (255,))


class CenaNoticia:
    FOTO_Y, FOTO_W, FOTO_H = 330, 1000, 640

    def __init__(self, trecho: dict, img_info: dict, indice: int, total: int, dur: float, data: str):
        n = trecho["noticia"]
        self.dur, self.indice, self.total, self.data = dur, indice, total, data
        self.mov = MOVIMENTOS[(indice - 1) % len(MOVIMENTOS)]
        arquivo = RAIZ / img_info.get("src", "")
        if img_info.get("tipo") == "banco" and arquivo.is_file():
            foto = Image.open(arquivo).convert("RGB")
        else:  # sem foto liberada: painel escuro com a marca
            foto = Image.new("RGB", (960, 540), (36, 39, 46))
            ImageDraw.Draw(foto).rectangle([0, 520, 960, 540], fill=CORAL)
            img_info = {}
        self.fundo = cobrir(foto, int(W * 1.12), int(H * 1.12)).filter(ImageFilter.GaussianBlur(28))
        self.fundo = Image.blend(self.fundo, Image.new("RGB", self.fundo.size, GRAFITE), 0.55).convert("RGBA")
        self.foto = cobrir(foto, int(self.FOTO_W * 1.3), int(self.FOTO_H * 1.3))
        self.mascara = cantos(self.FOTO_W, self.FOTO_H, 28)
        self.cred = None
        if img_info.get("tipo") == "banco":
            quem = img_info.get("autor") or img_info.get("atribuicao") or img_info.get("acervo", "")
            c = f"Imagem ilustrativa · {quem} · {img_info.get('licenca', '')}"
            f = fonte(22)
            c = c if f.getlength(c) < self.FOTO_W - 60 else c[:72] + "…"
            self.cred = texto_rgba(c, f, CINZA)
        self.logo = logo()
        fc = fonte(40, True)
        cid = (_cidades(n.get("cidades", [])) or "Região Oeste").upper()
        while fc.getlength(cid) > W - 220 and fc.size > 24:
            fc = fonte(fc.size - 4, True)
        self.tag = Image.new("RGBA", (int(fc.getlength(cid)) + 44, 70), CORAL + (255,))
        ImageDraw.Draw(self.tag).text((22, 8 + (40 - fc.size) // 2), cid, font=fc, fill=BRANCO)
        tam = 68
        while True:
            ft = fonte(tam, True)
            linhas = quebrar(n["titulo"], ft, W - 170)
            if len(linhas) <= 4 or tam <= 46:
                break
            tam -= 4
        self.linhas = [texto_rgba(l, ft, BRANCO) for l in linhas]
        self.passo = int(tam * 1.3)

    def _recorte(self, t: float) -> Image.Image:
        p = suave(t / self.dur)
        fw, fh = self.foto.size
        if self.mov == "zoom_in":
            z, cx = 1.0 + 0.22 * p, 0.5
        elif self.mov == "zoom_out":
            z, cx = 1.22 - 0.22 * p, 0.5
        elif self.mov == "pan_dir":
            z, cx = 1.12, 0.3 + 0.4 * p
        else:
            z, cx = 1.12, 0.7 - 0.4 * p
        cw, ch = fw / z, fh / z
        x, y = (fw - cw) * cx, (fh - ch) / 2
        return self.foto.resize((self.FOTO_W, self.FOTO_H), Image.BILINEAR, box=(x, y, x + cw, y + ch))

    def quadro(self, t: float) -> Image.Image:
        fx = int((self.fundo.width - W) * (0.5 + 0.4 * math.sin(t * 0.35)))
        fy = int((self.fundo.height - H) * (0.5 + 0.3 * math.cos(t * 0.3)))
        im = self.fundo.crop((fx, fy, fx + W, fy + H))
        d = ImageDraw.Draw(im)
        barra_progresso(d, self.indice, self.total + 2, min(1, t / self.dur))
        im.alpha_composite(self.logo, (80, 110))
        d.text((80, 205), f"RESUMO DO DIA · {self.data.upper()}", font=fonte(28), fill=CINZA)
        e = saida_rapida(t / 0.45)  # a foto entra crescendo
        foto = self._recorte(t).convert("RGBA")
        foto.putalpha(self.mascara)
        if e < 1:
            esc = 0.9 + 0.1 * e
            foto = com_alpha(foto.resize((int(self.FOTO_W * esc), int(self.FOTO_H * esc)), Image.BILINEAR), e)
        x = (W - foto.width) // 2
        y = self.FOTO_Y + (self.FOTO_H - foto.height) // 2
        sombra = Image.new("RGBA", (foto.width + 60, foto.height + 60), (0, 0, 0, 0))
        ImageDraw.Draw(sombra).rounded_rectangle([30, 40, foto.width + 30, foto.height + 30], 28,
                                                 fill=(0, 0, 0, int(120 * e)))
        im.alpha_composite(sombra.filter(ImageFilter.GaussianBlur(16)), (x - 30, y - 30))
        im.alpha_composite(foto, (x, y))
        if self.cred and e > 0.9:
            im.alpha_composite(self.cred, ((W - self.FOTO_W) // 2 + 6, self.FOTO_Y + self.FOTO_H + 12))
        ty = self.FOTO_Y + self.FOTO_H + 80  # etiqueta da cidade desliza
        et = saida_rapida((t - 0.25) / 0.4)
        if et > 0:
            im.alpha_composite(com_alpha(self.tag, et), (int(-self.tag.width + (80 + self.tag.width) * et), ty))
        y = ty + 110  # título linha a linha
        for i, ln in enumerate(self.linhas):
            a = saida_rapida((t - 0.45 - 0.13 * i) / 0.4)
            if a > 0:
                im.alpha_composite(com_alpha(ln, a), (80, int(y + 40 * (1 - a))))
            y += self.passo
        ImageDraw.Draw(im).text((80, H - 150), "oesteempauta.com", font=fonte(32), fill=CINZA)
        return im


class CenaCapa:
    def __init__(self, dur: float, total: int, data: str):
        self.dur, self.total = dur, total
        self.logo = logo()
        self.p1 = texto_rgba("RESUMO", fonte(150, True), BRANCO)
        self.p2 = texto_rgba("DO DIA", fonte(150, True), CORAL)
        self.dt = texto_rgba(data, fonte(50), CINZA, False)
        self.rg = texto_rgba("Região Oeste da Grande SP", fonte(42), CINZA, False)

    def quadro(self, t: float) -> Image.Image:
        im = Image.new("RGBA", (W, H), GRAFITE + (255,))
        luz = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        dl = ImageDraw.Draw(luz)
        for k, cor in enumerate([CORAL, (60, 120, 220), (255, 190, 60)]):
            cx = W / 2 + 360 * math.cos(t * 0.6 + k * 2.1)
            cy = H / 2 + 520 * math.sin(t * 0.5 + k * 2.1)
            dl.ellipse([cx - 330, cy - 330, cx + 330, cy + 330], fill=cor + (70,))
        im.alpha_composite(luz.filter(ImageFilter.GaussianBlur(120)))
        barra_progresso(ImageDraw.Draw(im), 0, self.total + 2, min(1, t / self.dur))
        a = saida_rapida(t / 0.4)
        im.alpha_composite(com_alpha(self.logo, a), (80, int(600 - 40 * (1 - a))))
        for i, (img, y) in enumerate([(self.p1, 760), (self.p2, 930)]):
            e = saida_rapida((t - 0.25 - 0.2 * i) / 0.45)
            if e > 0:
                esc = 1.4 - 0.4 * e
                tmp = com_alpha(img.resize((int(img.width * esc), int(img.height * esc)), Image.BILINEAR), e)
                im.alpha_composite(tmp, (80, int(y - (tmp.height - img.height) / 2)))
        lg = saida_rapida((t - 0.8) / 0.5)
        if lg > 0:
            ImageDraw.Draw(im).rectangle([80, 1140, 80 + 300 * lg, 1152], fill=CORAL)
        for img, y, t0 in [(self.dt, 1200, 1.0), (self.rg, 1280, 1.2)]:
            e = saida_rapida((t - t0) / 0.4)
            if e > 0:
                im.alpha_composite(com_alpha(img, e), (int(80 - 60 * (1 - e)), y))
        return im


class CenaFecho:
    def __init__(self, dur: float, total: int, instagram: str):
        self.dur, self.total = dur, total
        self.logo = logo()
        self.l1 = texto_rgba("Leia tudo em", fonte(54), CINZA, False)
        self.l2 = texto_rgba("oesteempauta.com", fonte(84, True), BRANCO)
        self.l3 = texto_rgba(f"Siga @{instagram}", fonte(54), BRANCO, False) if instagram else None

    def quadro(self, t: float) -> Image.Image:
        im = Image.new("RGBA", (W, H), GRAFITE + (255,))
        luz = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        r = 420 + 40 * math.sin(t * 2)
        ImageDraw.Draw(luz).ellipse([W / 2 - r, 1000 - r, W / 2 + r, 1000 + r], fill=CORAL + (60,))
        im.alpha_composite(luz.filter(ImageFilter.GaussianBlur(140)))
        barra_progresso(ImageDraw.Draw(im), self.total + 1, self.total + 2, min(1, t / self.dur))
        partes = [(self.logo, 680, 0), (self.l1, 860, 0.2), (self.l2, 930, 0.35)]
        if self.l3:
            partes.append((self.l3, 1180, 0.8))
        for img, y, t0 in partes:
            e = saida_rapida((t - t0) / 0.4)
            if e > 0:
                im.alpha_composite(com_alpha(img, e), (80, int(y + 50 * (1 - e))))
        lg = saida_rapida((t - 0.6) / 0.5)
        if lg > 0:
            ImageDraw.Draw(im).rectangle([80, 1110, 80 + 300 * lg, 1122], fill=CORAL)
        return im


# ------------------------------------------------------------------ versão deitada (16:9) para o site
# Pedido do Wellington em 22/12/2026: no site o vídeo não fica "em pé" (formato de celular).
# Mesma narração, mesmas fotos e mesma ordem do vídeo vertical; só o desenho muda.
HW, HH = 1920, 1080


class CenaNoticiaH(CenaNoticia):
    FOTO_X, FOTO_Y, FOTO_W, FOTO_H = 80, 190, 1040, 585
    COL_X = 1180

    def __init__(self, trecho: dict, img_info: dict, indice: int, total: int, dur: float, data: str):
        super().__init__(trecho, img_info, indice, total, dur, data)
        n = trecho["noticia"]
        largura = HW - self.COL_X - 80
        foto = self.foto
        self.fundo = cobrir(foto, int(HW * 1.12), int(HH * 1.12)).filter(ImageFilter.GaussianBlur(28))
        self.fundo = Image.blend(self.fundo.convert("RGB"), Image.new("RGB", self.fundo.size, GRAFITE), 0.55).convert("RGBA")
        fc = fonte(34, True)
        cid = (_cidades(n.get("cidades", [])) or "Região Oeste").upper()
        while fc.getlength(cid) > largura - 44 and fc.size > 20:
            fc = fonte(fc.size - 2, True)
        self.tag = Image.new("RGBA", (int(fc.getlength(cid)) + 40, 60), CORAL + (255,))
        ImageDraw.Draw(self.tag).text((20, 6 + (36 - fc.size) // 2), cid, font=fc, fill=BRANCO)
        tam = 60
        while True:
            ft = fonte(tam, True)
            linhas = quebrar(n["titulo"], ft, largura)
            if len(linhas) <= 6 or tam <= 38:
                break
            tam -= 4
        self.linhas = [texto_rgba(l, ft, BRANCO) for l in linhas]
        self.passo = int(tam * 1.3)

    def quadro(self, t: float) -> Image.Image:
        fx = int((self.fundo.width - HW) * (0.5 + 0.4 * math.sin(t * 0.35)))
        fy = int((self.fundo.height - HH) * (0.5 + 0.3 * math.cos(t * 0.3)))
        im = self.fundo.crop((fx, fy, fx + HW, fy + HH))
        d = ImageDraw.Draw(im)
        barra_progresso(d, self.indice, self.total + 2, min(1, t / self.dur), HW)
        im.alpha_composite(self.logo, (80, 95))
        d.text((HW - 80 - fonte(26).getlength(f"RESUMO DO DIA · {self.data.upper()}"), 112),
               f"RESUMO DO DIA · {self.data.upper()}", font=fonte(26), fill=CINZA)
        e = saida_rapida(t / 0.45)
        foto = self._recorte(t).convert("RGBA")
        foto.putalpha(self.mascara)
        if e < 1:
            esc = 0.9 + 0.1 * e
            foto = com_alpha(foto.resize((int(self.FOTO_W * esc), int(self.FOTO_H * esc)), Image.BILINEAR), e)
        x = self.FOTO_X + (self.FOTO_W - foto.width) // 2
        y = self.FOTO_Y + (self.FOTO_H - foto.height) // 2
        sombra = Image.new("RGBA", (foto.width + 60, foto.height + 60), (0, 0, 0, 0))
        ImageDraw.Draw(sombra).rounded_rectangle([30, 40, foto.width + 30, foto.height + 30], 28,
                                                 fill=(0, 0, 0, int(120 * e)))
        im.alpha_composite(sombra.filter(ImageFilter.GaussianBlur(16)), (x - 30, y - 30))
        im.alpha_composite(foto, (x, y))
        if self.cred and e > 0.9:
            im.alpha_composite(self.cred, (self.FOTO_X + 6, self.FOTO_Y + self.FOTO_H + 12))
        altura = 60 + 40 + self.passo * len(self.linhas)
        ty = max(self.FOTO_Y, self.FOTO_Y + (self.FOTO_H - altura) // 2)
        et = saida_rapida((t - 0.25) / 0.4)
        if et > 0:
            im.alpha_composite(com_alpha(self.tag, et), (int(self.COL_X + 60 * (1 - et)), ty))
        y = ty + 100
        for i, ln in enumerate(self.linhas):
            a = saida_rapida((t - 0.45 - 0.13 * i) / 0.4)
            if a > 0:
                im.alpha_composite(com_alpha(ln, a), (self.COL_X, int(y + 30 * (1 - a))))
            y += self.passo
        ImageDraw.Draw(im).text((80, HH - 120), "oesteempauta.com", font=fonte(30), fill=CINZA)
        return im


class CenaCapaH(CenaCapa):
    def __init__(self, dur: float, total: int, data: str):
        super().__init__(dur, total, data)
        self.p1 = texto_rgba("RESUMO", fonte(140, True), BRANCO)
        self.p2 = texto_rgba("DO DIA", fonte(140, True), CORAL)

    def quadro(self, t: float) -> Image.Image:
        im = Image.new("RGBA", (HW, HH), GRAFITE + (255,))
        barra_progresso(ImageDraw.Draw(im), 0, self.total + 2, min(1, t / self.dur), HW)
        x0 = 160
        a = saida_rapida(t / 0.4)
        im.alpha_composite(com_alpha(self.logo, a), (x0, int(250 - 40 * (1 - a))))
        x = x0
        for i, img in enumerate([self.p1, self.p2]):
            e = saida_rapida((t - 0.25 - 0.2 * i) / 0.45)
            if e > 0:
                im.alpha_composite(com_alpha(img, e), (x, int(390 + 30 * (1 - e))))
            x += img.width + 40
        lg = saida_rapida((t - 0.8) / 0.5)
        if lg > 0:
            ImageDraw.Draw(im).rectangle([x0, 600, x0 + 300 * lg, 612], fill=CORAL)
        for img, y, t0 in [(self.dt, 660, 1.0), (self.rg, 740, 1.2)]:
            e = saida_rapida((t - t0) / 0.4)
            if e > 0:
                im.alpha_composite(com_alpha(img, e), (int(x0 - 60 * (1 - e)), y))
        return im


class CenaFechoH(CenaFecho):
    def quadro(self, t: float) -> Image.Image:
        im = Image.new("RGBA", (HW, HH), GRAFITE + (255,))
        barra_progresso(ImageDraw.Draw(im), self.total + 1, self.total + 2, min(1, t / self.dur), HW)
        x0 = 160
        partes = [(self.logo, 280, 0), (self.l1, 440, 0.2), (self.l2, 510, 0.35)]
        if self.l3:
            partes.append((self.l3, 720, 0.8))
        for img, y, t0 in partes:
            e = saida_rapida((t - t0) / 0.4)
            if e > 0:
                im.alpha_composite(com_alpha(img, e), (x0, int(y + 50 * (1 - e))))
        lg = saida_rapida((t - 0.6) / 0.5)
        if lg > 0:
            ImageDraw.Draw(im).rectangle([x0, 660, x0 + 300 * lg, 672], fill=CORAL)
        return im


# ------------------------------------------------------------------ montagem
def mixar_audio(ordem: list[str], audios: dict[str, Path], musica: Path | None, total: float,
                destino: Path) -> None:
    """Junta a narração (com respiro entre trechos) e põe a música por baixo, abaixando
    sozinha quando a voz fala (ducking)."""
    entradas, filtros = [], []
    for i, k in enumerate(ordem):
        entradas += ["-i", str(audios[k])]
        filtros.append(f"[{i}:a]aresample=48000,aformat=channel_layouts=stereo,apad=pad_dur={RESPIRO}[a{i}]")
    voz = "".join(f"[a{i}]" for i in range(len(ordem))) + f"concat=n={len(ordem)}:v=0:a=1"
    if musica and musica.is_file():
        m = len(ordem)
        entradas += ["-stream_loop", "-1", "-i", str(musica)]
        filtros.append(f"{voz},loudnorm=I=-14:TP=-1.5:LRA=9,asplit=2[voz][chave]")
        filtros.append(f"[{m}:a]atrim=0:{total:.2f},asetpts=N/SR/TB,aresample=48000,"
                       f"aformat=channel_layouts=stereo,loudnorm=I=-24:TP=-3,"
                       f"afade=t=out:st={max(0.0, total - 3):.2f}:d=3[mus]")
        filtros.append("[mus][chave]sidechaincompress=threshold=0.03:ratio=6:attack=20:release=450[fundo]")
        filtros.append("[voz][fundo]amix=inputs=2:normalize=0:duration=first,loudnorm=I=-14:TP=-1.5[out]")
    else:
        filtros.append(f"{voz},loudnorm=I=-14:TP=-1.5:LRA=9[out]")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *entradas, "-filter_complex", ";".join(filtros),
                    "-map", "[out]", "-ar", "48000", str(destino)], check=True)


def renderizar(cenas: list, audio: Path, destino: Path, tamanho: tuple[int, int] = (W, H)) -> None:
    enc = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
                            "-s", f"{tamanho[0]}x{tamanho[1]}", "-r", str(FPS), "-i", "-", "-i", str(audio),
                            "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p",
                            "-c:a", "aac", "-b:a", "160k", "-shortest", "-movflags", "+faststart",
                            str(destino)], stdin=subprocess.PIPE)
    anterior = None
    for n, c in enumerate(cenas, 1):
        ultimo = None
        for q in range(round(c.dur * FPS)):
            img = c.quadro(q / FPS).convert("RGB")
            if anterior is not None and q < TRANSICAO:
                img = Image.blend(anterior, img, suave((q + 1) / (TRANSICAO + 1)))
            enc.stdin.write(img.tobytes())
            ultimo = img
        anterior = ultimo
        print(f"cena {n}/{len(cenas)} pronta", flush=True)
    enc.stdin.close()
    if enc.wait() != 0:
        raise SystemExit("o ffmpeg falhou ao montar o vídeo")


def gerar(dia: str | None = None, sem_voz: bool = False) -> Path:
    site = config_site()
    cfg = config_video(site)
    caminho = caminho_do_post(dia)
    post = ler_post(caminho)
    post["noticias"] = extrair_noticias(caminho, post)
    noticias = destaques_do_dia(post, int(cfg["noticias"]))
    if not noticias:
        raise SystemExit(f"o resumo {caminho.name} não tem notícias")
    trechos = roteiro(post, noticias)
    pasta = SAIDA / post["slug"]
    audios = narrar(trechos, pasta / "voz", cfg, sem_voz)
    durs = {t["id"]: duracao_wav(audios[t["id"]]) + RESPIRO for t in trechos}
    data = data_por_extenso(post["data"])
    escolhedor = Escolhedor(fotos_fontes={})  # só o banco com licença livre
    cenas, cenas_h, imagens = [], [], []
    total = len(noticias)
    instagram = (site.get("redes") or {}).get("instagram", "")
    for t in trechos:
        if t["tipo"] == "capa":
            cenas.append(CenaCapa(durs[t["id"]], total, data))
            cenas_h.append(CenaCapaH(durs[t["id"]], total, data))
        elif t["tipo"] == "fecho":
            cenas.append(CenaFecho(durs[t["id"]], total, instagram))
            cenas_h.append(CenaFechoH(durs[t["id"]], total, instagram))
        else:
            img = escolhedor.para_noticia(t["noticia"], slug(t["noticia"]["editoria"]))
            imagens.append(img)
            cenas.append(CenaNoticia(t, img, len(cenas), total, durs[t["id"]], data))
            cenas_h.append(CenaNoticiaH(t, img, len(cenas_h), total, durs[t["id"]], data))
    duracao = sum(round(c.dur * FPS) for c in cenas) / FPS
    musica = RAIZ / cfg["musica"] if cfg.get("musica") else None
    audio = pasta / "audio.wav"
    mixar_audio([t["id"] for t in trechos], audios, musica, duracao, audio)
    video = pasta / "resumo-do-dia.mp4"
    renderizar(cenas, audio, video)
    # versão deitada (16:9) para a capa do site; a vertical continua indo para Reels/TikTok
    renderizar(cenas_h, audio, pasta / "resumo-do-dia-16x9.mp4", (HW, HH))
    (pasta / "legenda.txt").write_text(legenda(post, site, cfg, trechos, imagens), encoding="utf-8")
    (pasta / "roteiro.txt").write_text("\n".join(t["texto"] for t in trechos) + "\n", encoding="utf-8")
    print(f"pronto: {video.relative_to(RAIZ)} ({duracao:.0f} s)")
    return video


def main() -> int:
    ap = argparse.ArgumentParser(description="Gera o vídeo curto do Resumo do Dia (não publica nada).")
    ap.add_argument("dia", nargs="?", help="AAAA-MM-DD (padrão: o resumo aprovado mais recente)")
    ap.add_argument("--sem-voz", action="store_true", help="prévia sem narração, sem usar a chave do Gemini")
    a = ap.parse_args()
    gerar(a.dia, a.sem_voz)
    return 0


if __name__ == "__main__":
    sys.exit(main())
