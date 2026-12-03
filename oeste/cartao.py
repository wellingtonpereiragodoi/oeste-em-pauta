"""Cartão de compartilhamento (og:image) de cada resumo: 1200x630 com a manchete do dia.

É a imagem que aparece na prévia do link no WhatsApp, Facebook, Instagram (Direct), X,
Telegram e LinkedIn. Gerado pelo build (oeste/build.py) em _site/static/og/<slug>.jpg.
A foto de fundo vem só do banco de imagens (licença livre, com crédito); sem foto, fundo grafite.
"""
from __future__ import annotations

from pathlib import Path

from . import instagram as ig

LARGURA, ALTURA = 1200, 630
MARGEM = 64


def gerar(destino: Path, titulo: str, data_curta: str, foto: dict | None = None) -> Path:
    from PIL import Image, ImageDraw

    img = Image.new("RGB", (LARGURA, ALTURA), ig.GRAFITE)
    f = ig._abrir_foto(foto) if foto and foto.get("tipo") == "banco" else None
    if f is not None:
        img.paste(ig._cobrir(f, LARGURA, ALTURA), (0, 0))
        ig._degrade(img, 0, ALTURA, de=140, ate=250)
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, LARGURA, 14], fill=ig.CORAL)

    y = ig._tarja(d, f"RESUMO DO DIA · {data_curta.upper()}", MARGEM, 56, 30) + 30
    ig._texto_que_cabe(d, titulo, MARGEM, y, LARGURA - 2 * MARGEM, ALTURA - 150 - y, 64, 36, True, ig.BRANCO, 1.25)

    # rodapé com a marca
    d.rectangle([MARGEM, ALTURA - 96, MARGEM + 10, ALTURA - 36], fill=ig.CORAL)
    marca = ig._fonte(34, True)
    d.text((MARGEM + 28, ALTURA - 102), "Oeste em Pauta", font=marca, fill=ig.BRANCO)
    d.text((MARGEM + 28 + marca.getlength("Oeste em Pauta "), ALTURA - 102), "SP", font=marca, fill=ig.CORAL)
    d.text((MARGEM + 28, ALTURA - 58), "oesteempauta.com", font=ig._fonte(24), fill="#C9CCD3")

    if f is not None:  # crédito exigido pelas licenças CC BY/BY-SA
        partes = ["Imagem ilustrativa", foto.get("autor") or foto.get("atribuicao"), foto.get("licenca")]
        texto = " · ".join(p for p in partes if p)[:80]
        fc = ig._fonte(18)
        d.text((LARGURA - MARGEM - fc.getlength(texto), ALTURA - 44), texto, font=fc, fill="#AEB2BB")

    destino.parent.mkdir(parents=True, exist_ok=True)
    img.save(destino, "JPEG", quality=85, optimize=True, progressive=True)
    return destino
