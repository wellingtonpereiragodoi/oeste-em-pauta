"""Carrossel "Resumo do Dia" no Instagram: gera as imagens e publica pela API da Meta.

Só roda depois do Merge do Pull Request do rascunho (ver .github/workflows/instagram.yml):
nada vai para o Instagram sem a aprovação do editor.

Uso:
    python -m oeste.instagram gerar   [AAAA-MM-DD]   # imagens em static/instagram/AAAA-MM-DD/
    python -m oeste.instagram publicar [AAAA-MM-DD]  # posta o carrossel (precisa dos secrets)
    python -m oeste.instagram renovar                # renova o token e imprime o novo (só no Actions)

Variáveis de ambiente (secrets do GitHub):
    INSTAGRAM_ACCESS_TOKEN  token de longa duração
    INSTAGRAM_USER_ID       ID numérico da conta @oesteempauta2026
O token nunca é impresso no log (exceto em `renovar`, que o passa mascarado ao `gh secret set`).
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

RAIZ = Path(__file__).resolve().parent.parent
FUSO = ZoneInfo("America/Sao_Paulo")
REGISTRO = RAIZ / "data" / "instagram.json"
VERSAO_API = "v23.0"

# Marca (docs/marca.md)
GRAFITE = "#181A1F"
GRAFITE_2 = "#24272E"
CORAL = "#E63946"
GELO = "#F4F5F7"
BRANCO = "#FFFFFF"
SECUNDARIO = "#5A606D"
LARGURA, ALTURA = 1080, 1350  # retrato 4:5, o maior formato aceito no feed


# ---------------------------------------------------------------- leitura do rascunho

def ler_rascunho(dia: str) -> tuple[list[str], str]:
    """Lê rascunhos/<dia>/instagram.md e devolve (slides, legenda)."""
    arquivo = RAIZ / "rascunhos" / dia / "instagram.md"
    if not arquivo.exists():
        raise FileNotFoundError(f"Não achei {arquivo.relative_to(RAIZ)}")
    texto = arquivo.read_text(encoding="utf-8")
    partes = re.split(r"^##\s+", texto, flags=re.M)
    secoes = {p.split("\n", 1)[0].strip().lower(): p.split("\n", 1)[1] if "\n" in p else "" for p in partes[1:]}

    slides: list[str] = []
    for linha in secoes.get("slides", "").splitlines():
        if m := re.match(r"^\s*\d+[.)]\s+(.*)", linha):
            slides.append(m[1].strip())
        elif linha.strip() and slides:
            slides[-1] += "\n" + linha.strip()
    legenda = secoes.get("legenda", "").strip()

    if not slides or any("[ESCREVER]" in s for s in slides):
        raise ValueError("O rascunho do Instagram está vazio ou incompleto ([ESCREVER]).")
    return slides[:10], legenda[:2200]  # limites do Instagram: 10 itens, 2.200 caracteres


# ---------------------------------------------------------------- imagens

def _fonte(tamanho: int, titulo: bool = False):
    from PIL import ImageFont

    candidatos = (
        [RAIZ / "static/fontes/merriweather-latin-900-normal.woff2",
         "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf"]
        if titulo else
        [RAIZ / "static/fontes/inter-latin-wght-normal.woff2",
         "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"]
    )
    for c in candidatos:
        try:
            return ImageFont.truetype(str(c), tamanho)
        except OSError:
            continue
    return ImageFont.load_default(tamanho)


def _quebrar(texto: str, fonte, largura: int) -> list[str]:
    linhas = []
    for paragrafo in texto.split("\n"):
        atual = ""
        for palavra in paragrafo.split():
            teste = f"{atual} {palavra}".strip()
            if fonte.getlength(teste) <= largura:
                atual = teste
            else:
                if atual:
                    linhas.append(atual)
                atual = palavra
        linhas.append(atual)
    return linhas


def _texto_que_cabe(desenho, texto, x, y, largura, altura_max, tamanho, minimo, titulo, cor, entre=1.35):
    """Escreve o texto no maior tamanho (até `tamanho`) que caiba na área. Devolve o y final."""
    while True:
        fonte = _fonte(tamanho, titulo)
        linhas = _quebrar(texto, fonte, largura)
        passo = int(tamanho * entre)
        if len(linhas) * passo <= altura_max or tamanho <= minimo:
            break
        tamanho -= 4
    for linha in linhas:
        desenho.text((x, y), linha, font=fonte, fill=cor)
        y += passo
    return y


def _rodape(img, desenho, n: int, total: int, escuro: bool):
    cor = BRANCO if escuro else GRAFITE
    desenho.rectangle([80, ALTURA - 140, 92, ALTURA - 62], fill=CORAL)
    titulo = _fonte(36, True)
    desenho.text((116, ALTURA - 146), "Oeste em Pauta", font=titulo, fill=cor)
    desenho.text((116 + titulo.getlength("Oeste em Pauta "), ALTURA - 146), "SP", font=titulo, fill=CORAL)
    desenho.text((116, ALTURA - 96), "oesteempauta.com", font=_fonte(28), fill=SECUNDARIO if not escuro else "#C9CCD3")
    contador = f"{n}/{total}"
    f = _fonte(30)
    desenho.text((LARGURA - 80 - f.getlength(contador), ALTURA - 118), contador, font=f,
                 fill=BRANCO if escuro else SECUNDARIO)


def desenhar_slide(texto: str, n: int, total: int):
    from PIL import Image, ImageDraw

    margem = 80
    largura_texto = LARGURA - 2 * margem
    if n == 1:  # capa escura
        img = Image.new("RGB", (LARGURA, ALTURA), GRAFITE)
        d = ImageDraw.Draw(img)
        d.rectangle([0, 0, LARGURA, 18], fill=CORAL)
        linhas = [l for l in texto.split("\n") if l.strip()]
        chapeu = linhas[0] if linhas else "RESUMO DO DIA"
        data = linhas[1] if len(linhas) > 1 else ""
        manchete = " ".join(linhas[2:]) if len(linhas) > 2 else ""
        d.rectangle([margem, 200, margem + 16, 300], fill=CORAL)
        d.text((margem + 44, 196), chapeu.upper(), font=_fonte(64, True), fill=BRANCO)
        d.text((margem + 44, 276), data, font=_fonte(36), fill="#C9CCD3")
        if manchete:
            _texto_que_cabe(d, manchete, margem, 420, largura_texto, 640, 76, 44, True, BRANCO, 1.3)
        _rodape(img, d, n, total, escuro=True)
        return img

    if n == total and re.search(r"\bsiga\b", texto, flags=re.I):  # chamada final, escura
        img = Image.new("RGB", (LARGURA, ALTURA), GRAFITE)
        d = ImageDraw.Draw(img)
        d.rectangle([0, 0, LARGURA, 18], fill=CORAL)
        d.rectangle([margem, 420, margem + 16, 520], fill=CORAL)
        _texto_que_cabe(d, texto, margem + 44, 420, largura_texto - 44, 500, 68, 40, True, BRANCO, 1.3)
        _rodape(img, d, n, total, escuro=True)
        return img

    img = Image.new("RGB", (LARGURA, ALTURA), GELO)
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, LARGURA, 18], fill=CORAL)
    d.rounded_rectangle([48, 90, LARGURA - 48, ALTURA - 210], radius=36, fill=BRANCO)
    y = 170
    # "CIDADE — texto": a cidade vira uma tarja coral
    if m := re.match(r"^([A-ZÀ-Ü][A-ZÀ-Ü\s']{1,40})\s+[—–-]\s+(.*)$", texto, flags=re.S):
        cidade, texto = m[1].strip(), m[2].strip()
        f = _fonte(36, True)
        w = f.getlength(cidade)
        d.rounded_rectangle([margem + 24, y, margem + 24 + w + 48, y + 66], radius=12, fill=CORAL)
        d.text((margem + 48, y + 12), cidade, font=f, fill=BRANCO)
        y += 120
    _texto_que_cabe(d, texto, margem + 24, y, largura_texto - 48, ALTURA - 260 - y, 66, 34, False, GRAFITE, 1.4)
    _rodape(img, d, n, total, escuro=False)
    return img


def gerar(dia: str) -> list[Path]:
    slides, _ = ler_rascunho(dia)
    pasta = RAIZ / "static" / "instagram" / dia
    pasta.mkdir(parents=True, exist_ok=True)
    arquivos = []
    for n, texto in enumerate(slides, 1):
        destino = pasta / f"{n:02d}.jpg"
        desenhar_slide(texto, n, len(slides)).save(destino, "JPEG", quality=90, optimize=True)
        arquivos.append(destino)
    print(f"{len(arquivos)} imagens em {pasta.relative_to(RAIZ)}")
    return arquivos


# ---------------------------------------------------------------- API da Meta

def _host(token: str) -> str:
    # Token de "Login do Instagram" começa com IG; o de "Login do Facebook", com EAA.
    return "https://graph.instagram.com" if token.startswith("IG") else "https://graph.facebook.com"


def _chamar(metodo: str, url: str, **params) -> dict:
    import requests

    for tentativa in range(3):
        r = requests.request(metodo, url, data=params if metodo == "POST" else None,
                             params=params if metodo == "GET" else None, timeout=60)
        if r.status_code < 500:
            break
        time.sleep(5 * (tentativa + 1))
    dados = r.json() if r.content else {}
    if r.status_code >= 400 or "error" in dados:
        erro = dados.get("error", {})
        raise RuntimeError(f"API da Meta recusou ({r.status_code}): {erro.get('message', r.text[:300])}")
    return dados


def _esperar_pronto(base: str, container: str, token: str):
    for _ in range(30):
        status = _chamar("GET", f"{base}/{container}", fields="status_code", access_token=token)
        if status.get("status_code") == "FINISHED":
            return
        if status.get("status_code") == "ERROR":
            raise RuntimeError(f"O Instagram não conseguiu processar a mídia {container}.")
        time.sleep(5)
    raise TimeoutError("O Instagram demorou demais para processar o carrossel.")


def registro() -> dict:
    return json.loads(REGISTRO.read_text(encoding="utf-8")) if REGISTRO.exists() else {}


def publicar(dia: str, base_url: str) -> str:
    token = os.environ.get("INSTAGRAM_ACCESS_TOKEN", "").strip()
    usuario = os.environ.get("INSTAGRAM_USER_ID", "").strip()
    if not token or not usuario:
        raise SystemExit("Faltam os secrets INSTAGRAM_ACCESS_TOKEN e/ou INSTAGRAM_USER_ID.")
    if dia in registro():
        print(f"O carrossel de {dia} já foi publicado; nada a fazer.")
        return registro()[dia]

    slides, legenda = ler_rascunho(dia)
    base = f"{_host(token)}/{VERSAO_API}"
    urls = [f"{base_url.rstrip('/')}/static/instagram/{dia}/{n:02d}.jpg" for n in range(1, len(slides) + 1)]

    if len(urls) == 1:
        criacao = _chamar("POST", f"{base}/{usuario}/media", image_url=urls[0], caption=legenda,
                          access_token=token)["id"]
    else:
        filhos = [_chamar("POST", f"{base}/{usuario}/media", image_url=u, is_carousel_item="true",
                          access_token=token)["id"] for u in urls]
        for filho in filhos:
            _esperar_pronto(base, filho, token)
        criacao = _chamar("POST", f"{base}/{usuario}/media", media_type="CAROUSEL",
                          children=",".join(filhos), caption=legenda, access_token=token)["id"]
    _esperar_pronto(base, criacao, token)
    post = _chamar("POST", f"{base}/{usuario}/media_publish", creation_id=criacao, access_token=token)["id"]

    dados = registro()
    dados[dia] = post
    REGISTRO.write_text(json.dumps(dados, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Carrossel de {dia} publicado no Instagram (id {post}).")
    return post


def renovar() -> str:
    """Renova o token de Login do Instagram (vale mais 60 dias). Devolve o novo token."""
    token = os.environ.get("INSTAGRAM_ACCESS_TOKEN", "").strip()
    if not token.startswith("IG"):
        raise SystemExit("Renovação automática só funciona com token de Login do Instagram (começa com IG).")
    dados = _chamar("GET", "https://graph.instagram.com/refresh_access_token",
                    grant_type="ig_refresh_token", access_token=token)
    dias = int(dados.get("expires_in", 0)) // 86400
    print(f"Token renovado; vale por mais {dias} dias.", file=sys.stderr)
    return dados["access_token"]


def main(argv: list[str]) -> None:
    acao = argv[1] if len(argv) > 1 else ""
    dia = argv[2] if len(argv) > 2 else datetime.now(FUSO).strftime("%Y-%m-%d")
    if acao == "gerar":
        gerar(dia)
    elif acao == "publicar":
        from oeste import util
        publicar(dia, util.config_site()["url"])
    elif acao == "renovar":
        novo = renovar()
        print(f"::add-mask::{novo}")
        Path(os.environ.get("NOVO_TOKEN_ARQUIVO", "/tmp/novo_token")).write_text(novo, encoding="utf-8")
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main(sys.argv)
