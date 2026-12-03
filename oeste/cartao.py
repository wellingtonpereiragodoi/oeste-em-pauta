"""Cartão de compartilhamento (og:image) de cada resumo: 1200x630.

É a imagem que aparece na prévia do link no WhatsApp, Facebook, Instagram (Direct), X,
Telegram e LinkedIn. Gerado pelo build (oeste/build.py) em _site/static/og/<slug>.jpg.

Tudo fica centralizado dentro do quadrado do meio (630x630): o Facebook no celular e o
WhatsApp cortam as laterais da imagem. A manchete não vai na imagem porque as redes já
mostram o título do post logo abaixo dela.
A foto de fundo vem só do banco de imagens (licença livre, com crédito); sem foto, fundo grafite.
"""
from __future__ import annotations

from pathlib import Path

from . import instagram as ig

LARGURA, ALTURA = 1200, 630
SEGURA = 560  # largura útil no centro (cabe no recorte quadrado de 630)
MESES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto",
         "setembro", "outubro", "novembro", "dezembro"]


def _centro(d, texto: str, y: int, fonte, cor) -> int:
    w = fonte.getlength(texto)
    d.text(((LARGURA - w) / 2, y), texto, font=fonte, fill=cor)
    return y


def _maior_que_cabe(texto: str, tamanho: int, minimo: int, titulo: bool):
    while tamanho > minimo and ig._fonte(tamanho, titulo).getlength(texto) > SEGURA:
        tamanho -= 2
    return ig._fonte(tamanho, titulo)


def gerar(destino: Path, data, foto: dict | None = None) -> Path:
    """`data` é um datetime.date."""
    from PIL import Image, ImageDraw

    img = Image.new("RGB", (LARGURA, ALTURA), ig.GRAFITE)
    f = ig._abrir_foto(foto) if foto and foto.get("tipo") == "banco" else None
    if f is not None:
        img.paste(ig._cobrir(f, LARGURA, ALTURA), (0, 0))
        ig._degrade(img, 0, ALTURA, de=170, ate=225)
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, LARGURA, 12], fill=ig.CORAL)

    # selo "RESUMO DO DIA"
    fs = ig._fonte(30, True)
    selo = "RESUMO DO DIA"
    w = fs.getlength(selo)
    x0 = (LARGURA - w) / 2 - 24
    d.rounded_rectangle([x0, 96, x0 + w + 48, 96 + 64], radius=10, fill=ig.CORAL)
    d.text((x0 + 24, 106), selo, font=fs, fill=ig.BRANCO)

    # data: "3 de dezembro" + "de 2026"
    dia = f"{data.day} de {MESES[data.month - 1]}"
    _centro(d, dia, 196, _maior_que_cabe(dia, 76, 48, True), ig.BRANCO)
    _centro(d, f"de {data.year}", 292, ig._fonte(34), "#C9CCD3")

    d.rectangle([(LARGURA - 100) / 2, 364, (LARGURA + 100) / 2, 370], fill=ig.CORAL)

    # marca
    marca = ig._fonte(42, True)
    nome, sp = "Oeste em Pauta ", "SP"
    x = (LARGURA - marca.getlength(nome + sp)) / 2
    d.text((x, 400), nome, font=marca, fill=ig.BRANCO)
    d.text((x + marca.getlength(nome), 400), sp, font=marca, fill=ig.CORAL)
    _centro(d, "Notícias da Região Oeste da Grande SP", 466, _maior_que_cabe("Notícias da Região Oeste da Grande SP", 26, 18, False), "#E6E8EC")

    if f is not None:  # crédito exigido pelas licenças CC BY/BY-SA
        partes = ["Imagem ilustrativa", foto.get("autor") or foto.get("atribuicao"), foto.get("licenca")]
        texto = " · ".join(p for p in partes if p)[:70]
        _centro(d, texto, ALTURA - 48, _maior_que_cabe(texto, 18, 13, False), "#AEB2BB")

    destino.parent.mkdir(parents=True, exist_ok=True)
    img.save(destino, "JPEG", quality=85, optimize=True, progressive=True)
    return destino
