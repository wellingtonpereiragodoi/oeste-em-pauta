"""Transforma o carrossel do dia (rascunhos/AAAA-MM-DD/instagram.md) em imagens JPEG 1080×1350.

As imagens são geradas pelo `oeste.build` dentro de `_site/social/AAAA-MM-DD/` e publicadas junto
com o site. Como os rascunhos só chegam ao `main` pelo Merge do Pull Request, só existe imagem
de conteúdo aprovado. O `oeste.meta` usa esses endereços para postar no Instagram e no Facebook.

Uso para conferir localmente:  python -m oeste.carrossel 2026-12-01   (grava em _site/social/)
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from .util import RAIZ

PASTA_RASCUNHOS = RAIZ / "rascunhos"
FONTES = RAIZ / "static" / "fontes"
LARGURA, ALTURA = 1080, 1350          # 4:5, o maior formato vertical aceito no feed do Instagram
MAX_SLIDES = 10                       # limite do carrossel na API da Meta

GRAFITE = "#181A1F"
GRAFITE_2 = "#24272E"
CORAL = "#E63946"
GELO = "#F4F5F7"
BRANCO = "#FFFFFF"
CINZA = "#5A606D"


# ---------------------------------------------------------------------------
# Leitura do instagram.md
# ---------------------------------------------------------------------------
def ler_instagram(caminho: Path) -> tuple[list[str], str]:
    """Devolve (slides, legenda). Cada slide pode ter várias linhas."""
    texto = caminho.read_text(encoding="utf-8")
    partes = re.split(r"^##\s+", texto, flags=re.M)
    secoes = {p.split("\n", 1)[0].strip().lower(): (p.split("\n", 1) + [""])[1] for p in partes[1:]}
    slides: list[str] = []
    for linha in secoes.get("slides", "").splitlines():
        m = re.match(r"^\s*\d+[.)]\s+(.*)$", linha)
        if m:
            slides.append(m.group(1).strip())
        elif linha.strip() and slides:
            slides[-1] += "\n" + linha.strip()
    legenda = secoes.get("legenda", "").strip()
    return [s for s in slides if s and "[ESCREVER]" not in s], legenda


# ---------------------------------------------------------------------------
# Desenho
# ---------------------------------------------------------------------------
def _fonte(tipo: str, tamanho: int) -> ImageFont.FreeTypeFont:
    if tipo == "titulo":
        return ImageFont.truetype(str(FONTES / "merriweather-latin-900-normal.woff2"), tamanho)
    f = ImageFont.truetype(str(FONTES / "inter-latin-wght-normal.woff2"), tamanho)
    try:  # Inter é variável: escolhe o peso
        f.set_variation_by_axes([700 if tipo == "negrito" else 500])
    except Exception:
        pass
    return f


def _quebrar(texto: str, fonte, largura: int) -> list[str]:
    linhas: list[str] = []
    for paragrafo in texto.split("\n"):
        atual = ""
        for palavra in paragrafo.split():
            teste = f"{atual} {palavra}".strip()
            if fonte.getlength(teste) <= largura or not atual:
                atual = teste
            else:
                linhas.append(atual)
                atual = palavra
        linhas.append(atual)
    return linhas


def _bloco(draw, texto, tipo, maior, menor, largura, altura_max, entrelinha=1.3):
    """Escolhe o maior tamanho de fonte em que o texto cabe na área."""
    for tamanho in range(maior, menor - 1, -2):
        fonte = _fonte(tipo, tamanho)
        linhas = _quebrar(texto, fonte, largura)
        altura = int(len(linhas) * tamanho * entrelinha)
        if altura <= altura_max:
            return fonte, linhas, tamanho, altura
    return fonte, linhas, tamanho, altura


def _escrever(draw, xy, linhas, fonte, tamanho, cor, entrelinha=1.3):
    x, y = xy
    for linha in linhas:
        draw.text((x, y), linha, font=fonte, fill=cor)
        y += int(tamanho * entrelinha)
    return y


def _marca(draw, x, y, cor_nome, tamanho=40):
    f = _fonte("titulo", tamanho)
    draw.text((x, y), "Oeste em Pauta", font=f, fill=cor_nome)
    draw.text((x + f.getlength("Oeste em Pauta ") , y), "SP", font=f, fill=CORAL)


def _pin(draw, cx, cy, r, cor, miolo):
    """Pin de localização simples (círculo + ponta), lembrando o símbolo da marca."""
    draw.polygon([(cx - r * 0.8, cy + r * 0.55), (cx + r * 0.8, cy + r * 0.55), (cx, cy + r * 2.0)], fill=cor)
    draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=cor)
    draw.ellipse([cx - r * 0.4, cy - r * 0.4, cx + r * 0.4, cy + r * 0.4], fill=miolo)


def _rodape(draw, n, total, escuro):
    cor = "#AEB4C0" if escuro else CINZA
    _marca(draw, 80, ALTURA - 120, BRANCO if escuro else GRAFITE, 34)
    f = _fonte("negrito", 30)
    txt = f"{n}/{total}"
    draw.text((LARGURA - 80 - f.getlength(txt), ALTURA - 112), txt, font=f, fill=cor)


def separar_rotulo(texto: str) -> tuple[str, str]:
    """'BARUERI — Texto' → ('BARUERI', 'Texto'). Sem rótulo → ('', texto)."""
    m = re.match(r"^([A-ZÁÉÍÓÚÂÊÔÃÕÇ0-9 /.,'-]{2,40}?)\s*[—–:-]\s+(.+)$", texto, flags=re.S)
    if m and m.group(1).strip() == m.group(1).strip().upper():
        return m.group(1).strip(), m.group(2).strip()
    return "", texto.strip()


def desenhar_capa(texto: str, total: int) -> Image.Image:
    img = Image.new("RGB", (LARGURA, ALTURA), GRAFITE)
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, LARGURA, 18], fill=CORAL)
    _pin(d, 140, 210, 46, CORAL, GRAFITE)
    _marca(d, 220, 175, BRANCO, 54)
    linhas = [l.strip() for l in texto.split("\n") if l.strip()]
    rotulo, resto = linhas[0], linhas[1:]
    data = ""
    if resto and re.search(r"\d{4}|\d{1,2}/\d{1,2}|dezembro|janeiro|fevereiro|março|abril|maio|junho|julho|agosto|setembro|outubro|novembro", resto[0], flags=re.I):
        data, resto = resto[0], resto[1:]
    if not data:  # 'RESUMO DO DIA — 30/11/2026' numa linha só
        rotulo, data = (separar_rotulo(rotulo) if separar_rotulo(rotulo)[0] else (rotulo, ""))
    rot_f = _fonte("negrito", 44)
    d.rounded_rectangle([80, 400, 80 + rot_f.getlength(rotulo) + 64, 480], radius=40, fill=CORAL)
    d.text((112, 413), rotulo, font=rot_f, fill=BRANCO)
    y = 530
    if data:
        d.text((80, y), data, font=_fonte("negrito", 42), fill="#AEB4C0")
        y += 100
    fonte, ls, tam, _ = _bloco(d, "\n".join(resto), "titulo", 84, 44, LARGURA - 160, ALTURA - 200 - y, 1.25)
    _escrever(d, (80, y), ls, fonte, tam, BRANCO, 1.25)
    _rodape(d, 1, total, True)
    return img


def desenhar_noticia(texto: str, n: int, total: int) -> Image.Image:
    img = Image.new("RGB", (LARGURA, ALTURA), GELO)
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([50, 50, LARGURA - 50, ALTURA - 170], radius=36, fill=BRANCO)
    d.rectangle([50, 120, 62, 260], fill=CORAL)
    rotulo, corpo = separar_rotulo(texto)
    y = 130
    if rotulo:
        f = _fonte("negrito", 40)
        _pin(d, 120, y + 18, 18, CORAL, BRANCO)
        d.text((158, y), rotulo, font=f, fill=CORAL)
        y += 130
    area = ALTURA - 170 - y - 90
    fonte, ls, tam, alt = _bloco(d, corpo, "titulo", 76, 36, LARGURA - 220, area, 1.3)
    _escrever(d, (110, y + max(0, (area - alt) // 3)), ls, fonte, tam, GRAFITE, 1.3)
    _rodape(d, n, total, False)
    return img


def desenhar_final(texto: str, n: int, total: int) -> Image.Image:
    img = Image.new("RGB", (LARGURA, ALTURA), GRAFITE)
    d = ImageDraw.Draw(img)
    d.rectangle([0, ALTURA - 18, LARGURA, ALTURA], fill=CORAL)
    _pin(d, LARGURA // 2, 330, 70, CORAL, GRAFITE)
    fonte, ls, tam, alt = _bloco(d, texto, "titulo", 70, 40, LARGURA - 200, 560, 1.3)
    y = 560
    for linha in ls:
        d.text(((LARGURA - fonte.getlength(linha)) / 2, y), linha, font=fonte, fill=BRANCO)
        y += int(tam * 1.3)
    _rodape(d, n, total, True)
    return img


def desenhar(slides: list[str]) -> list[Image.Image]:
    slides = slides[:MAX_SLIDES]
    total = len(slides)
    imgs = []
    for i, s in enumerate(slides, 1):
        if i == 1 and total > 1:
            imgs.append(desenhar_capa(s, total))
        elif i == total and total > 1 and re.search(r"\bsiga\b|@\w", s, flags=re.I):
            imgs.append(desenhar_final(s, i, total))
        else:
            imgs.append(desenhar_noticia(s, i, total))
    return imgs


def gerar(dia: str, destino: Path) -> list[Path]:
    """Grava destino/slide-01.jpg… para o dia. Devolve a lista de arquivos (vazia se não houver)."""
    arq = PASTA_RASCUNHOS / dia / "instagram.md"
    if not arq.exists():
        return []
    slides, _ = ler_instagram(arq)
    if not slides:
        return []
    destino.mkdir(parents=True, exist_ok=True)
    saida = []
    for i, img in enumerate(desenhar(slides), 1):
        p = destino / f"slide-{i:02d}.jpg"
        img.save(p, "JPEG", quality=90, optimize=True)   # a API do Instagram só aceita JPEG
        saida.append(p)
    return saida


if __name__ == "__main__":
    dia = sys.argv[1] if len(sys.argv) > 1 else sorted(p.name for p in PASTA_RASCUNHOS.iterdir())[-1]
    for p in gerar(dia, RAIZ / "_site" / "social" / dia):
        print(p)
