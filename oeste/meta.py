"""Publica o carrossel do dia no Instagram e na Página do Facebook (Graph API da Meta).

Roda no GitHub Actions (.github/workflows/redes.yml) DEPOIS do Merge do Pull Request, ou seja,
só publica o que o editor aprovou. As imagens são as que o `oeste.build` gerou em
https://<site>/social/AAAA-MM-DD/slide-NN.jpg (a Meta baixa as imagens desse endereço público).

Variáveis de ambiente (secrets do GitHub):
  META_TOKEN    token de acesso da Página (longa duração) com permissões de publicação
  IG_USER_ID    ID da conta profissional do Instagram ligada à Página (vazio = não posta no Instagram)
  FB_PAGE_ID    ID da Página do Facebook (vazio = não posta no Facebook)
  GRAPH_VERSAO  versão da Graph API (opcional, padrão abaixo)

Uso:
  python -m oeste.meta                    # publica o resumo mais recente (de hoje ou ontem)
  python -m oeste.meta --dia 2026-12-01
  python -m oeste.meta --teste            # só mostra o que faria, sem publicar
  python -m oeste.meta --redes instagram  # só uma rede
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import date, datetime

import requests

from .carrossel import MAX_SLIDES, PASTA_RASCUNHOS, ler_instagram
from .util import PASTA_POSTS, RAIZ, config_site, fuso

GRAPH_VERSAO = os.environ.get("GRAPH_VERSAO") or "v23.0"
REGISTRO = RAIZ / "data" / "social" / "publicados.json"
LIMITE_LEGENDA = 2200      # limite do Instagram
DIAS_MAXIMOS = 2           # não publica resumo com mais de 2 dias (evita repostar coisa velha)


class ErroMeta(RuntimeError):
    pass


def _graph(sessao, metodo: str, caminho: str, token: str, **dados) -> dict:
    url = f"https://graph.facebook.com/{GRAPH_VERSAO}/{caminho.lstrip('/')}"
    dados["access_token"] = token
    r = sessao.request(metodo, url, data=dados if metodo == "POST" else None,
                       params=dados if metodo == "GET" else None, timeout=60)
    try:
        corpo = r.json()
    except ValueError:
        corpo = {"error": {"message": r.text[:300]}}
    if r.status_code >= 400 or "error" in corpo:
        erro = corpo.get("error", {})
        raise ErroMeta(f"{metodo} {caminho}: {erro.get('message', r.status_code)} "
                       f"(código {erro.get('code')}, {erro.get('error_subcode')})")
    return corpo


# ---------------------------------------------------------------------------
# Registro (evita postar duas vezes o mesmo dia)
# ---------------------------------------------------------------------------
def ler_registro() -> dict:
    if REGISTRO.exists():
        return json.loads(REGISTRO.read_text(encoding="utf-8"))
    return {}


def gravar_registro(reg: dict) -> None:
    REGISTRO.parent.mkdir(parents=True, exist_ok=True)
    REGISTRO.write_text(json.dumps(reg, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


# ---------------------------------------------------------------------------
# Montagem do conteúdo
# ---------------------------------------------------------------------------
def montar(dia: str, site: dict) -> dict:
    arq = PASTA_RASCUNHOS / dia / "instagram.md"
    if not (PASTA_POSTS / f"{dia}.md").exists():
        raise ErroMeta(f"não existe resumo aprovado para {dia} em conteudo/posts/")
    if not arq.exists():
        raise ErroMeta(f"não existe rascunhos/{dia}/instagram.md")
    slides, legenda = ler_instagram(arq)
    if not slides:
        raise ErroMeta(f"o instagram.md de {dia} não tem slides")
    if not legenda or "[ESCREVER]" in legenda:
        raise ErroMeta(f"o instagram.md de {dia} está sem legenda")
    base = site["url"].rstrip("/")
    n = min(len(slides), MAX_SLIDES)
    return {
        "dia": dia,
        "imagens": [f"{base}/social/{dia}/slide-{i:02d}.jpg" for i in range(1, n + 1)],
        "legenda_instagram": legenda[:LIMITE_LEGENDA],
        "texto_facebook": f"{legenda}\n\nLeia o resumo completo: {base}/posts/{dia}.html",
    }


def esperar_imagens(sessao, urls: list[str], minutos: int = 15) -> None:
    """A Cloudflare leva alguns minutos para publicar o site depois do Merge."""
    limite = time.time() + minutos * 60
    pendentes = list(urls)
    while pendentes:
        try:
            r = sessao.get(pendentes[0], timeout=30)
            ok = r.status_code == 200 and r.headers.get("content-type", "").startswith("image/jpeg")
        except requests.RequestException:
            ok = False
        if ok:
            pendentes.pop(0)
            continue
        if time.time() > limite:
            raise ErroMeta(f"a imagem ainda não está no ar: {pendentes[0]}")
        print(f"Esperando o site publicar {pendentes[0]} ...")
        time.sleep(30)


# ---------------------------------------------------------------------------
# Instagram
# ---------------------------------------------------------------------------
def _esperar_container(sessao, cid: str, token: str) -> None:
    for _ in range(30):
        st = _graph(sessao, "GET", cid, token, fields="status_code,status").get("status_code")
        if st in (None, "FINISHED"):
            return
        if st in ("ERROR", "EXPIRED"):
            raise ErroMeta(f"Instagram recusou a mídia {cid}: {st}")
        time.sleep(5)
    raise ErroMeta(f"Instagram não terminou de processar a mídia {cid}")


def publicar_instagram(sessao, conteudo: dict, ig_id: str, token: str) -> str:
    imagens = conteudo["imagens"]
    if len(imagens) == 1:
        cid = _graph(sessao, "POST", f"{ig_id}/media", token,
                     image_url=imagens[0], caption=conteudo["legenda_instagram"])["id"]
    else:
        filhos = []
        for url in imagens:
            filhos.append(_graph(sessao, "POST", f"{ig_id}/media", token,
                                 image_url=url, is_carousel_item="true")["id"])
        for f in filhos:
            _esperar_container(sessao, f, token)
        cid = _graph(sessao, "POST", f"{ig_id}/media", token, media_type="CAROUSEL",
                     children=",".join(filhos), caption=conteudo["legenda_instagram"])["id"]
    _esperar_container(sessao, cid, token)
    return _graph(sessao, "POST", f"{ig_id}/media_publish", token, creation_id=cid)["id"]


# ---------------------------------------------------------------------------
# Facebook (post com várias fotos na Página)
# ---------------------------------------------------------------------------
def publicar_facebook(sessao, conteudo: dict, page_id: str, token: str) -> str:
    fotos = [_graph(sessao, "POST", f"{page_id}/photos", token, url=url, published="false")["id"]
             for url in conteudo["imagens"]]
    dados = {f"attached_media[{i}]": json.dumps({"media_fbid": f}) for i, f in enumerate(fotos)}
    return _graph(sessao, "POST", f"{page_id}/feed", token, message=conteudo["texto_facebook"], **dados)["id"]


# ---------------------------------------------------------------------------
def dia_mais_recente() -> str:
    return sorted(p.stem for p in PASTA_POSTS.glob("*.md"))[-1]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dia", help="AAAA-MM-DD (padrão: resumo mais recente)")
    ap.add_argument("--redes", default="instagram,facebook")
    ap.add_argument("--teste", action="store_true", help="não publica, só mostra")
    ap.add_argument("--forcar", action="store_true", help="publica mesmo se for antigo ou já publicado")
    args = ap.parse_args(argv)

    site = config_site()
    dia = args.dia or dia_mais_recente()
    hoje = datetime.now(fuso(site)).date()
    if not args.forcar and (hoje - date.fromisoformat(dia)).days > DIAS_MAXIMOS:
        print(f"O resumo de {dia} tem mais de {DIAS_MAXIMOS} dias; nada publicado (use --forcar).")
        return 0

    conteudo = montar(dia, site)
    token = os.environ.get("META_TOKEN", "").strip()
    alvos = {"instagram": os.environ.get("IG_USER_ID", "").strip(),
             "facebook": os.environ.get("FB_PAGE_ID", "").strip()}
    redes = [r.strip() for r in args.redes.split(",") if r.strip() in alvos]

    print(f"Resumo {dia}: {len(conteudo['imagens'])} imagem(ns)")
    if args.teste:
        print(json.dumps(conteudo, ensure_ascii=False, indent=2))
        return 0
    if not token:
        print("META_TOKEN não configurado: publicação nas redes desligada.")
        return 0

    reg = ler_registro()
    feitos = reg.get(dia, {})
    sessao = requests.Session()
    sessao.headers["User-Agent"] = "OesteEmPauta/1.0 (+publicacao nas redes)"
    esperar_imagens(sessao, conteudo["imagens"])

    falhas = []
    for rede in redes:
        if not alvos[rede]:
            print(f"{rede}: ID não configurado, pulando.")
            continue
        if rede in feitos and not args.forcar:
            print(f"{rede}: já publicado ({feitos[rede]['id']}), pulando.")
            continue
        try:
            func = publicar_instagram if rede == "instagram" else publicar_facebook
            pid = func(sessao, conteudo, alvos[rede], token)
            feitos[rede] = {"id": pid, "em": datetime.now(fuso(site)).isoformat(timespec="seconds")}
            reg[dia] = feitos
            gravar_registro(reg)
            print(f"{rede}: publicado ({pid})")
        except (ErroMeta, requests.RequestException) as e:
            falhas.append(f"{rede}: {e}")
            print(f"ERRO {rede}: {e}", file=sys.stderr)
    return 1 if falhas else 0


if __name__ == "__main__":
    sys.exit(main())
