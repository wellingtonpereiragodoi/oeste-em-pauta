"""Publica o carrossel "Resumo do Dia" também na Página do Facebook (Oeste em Pauta SP).

Usa as mesmas imagens e a mesma legenda do Instagram (static/instagram/AAAA-MM-DD/ e
rascunhos/AAAA-MM-DD/instagram.md). Roda no workflow "Publicar no Instagram", depois do post no
Instagram: só existe porque a Meta não repassa ao Facebook os posts feitos pela API.

Uso:
    python -m oeste.facebook publicar [AAAA-MM-DD]

Variáveis de ambiente (secrets do GitHub):
    FACEBOOK_PAGE_TOKEN  token da Página (o de longa duração não vence)
    FACEBOOK_PAGE_ID     ID numérico da Página
Sem os secrets, avisa e sai sem erro: o Instagram continua funcionando sozinho.
O token nunca é impresso no log.
"""
from __future__ import annotations

import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

from . import instagram as ig

RAIZ = Path(__file__).resolve().parent.parent
REGISTRO = RAIZ / "data" / "facebook.json"
GRAPH = f"https://graph.facebook.com/{ig.VERSAO_API}"


def _post(url: str, dados: dict) -> dict:
    """POST na Graph API com os parâmetros em `dados` (aqui um deles se chama "url")."""
    import requests

    for tentativa in range(3):
        r = requests.post(url, data=dados, timeout=60)
        if r.status_code < 500:
            break
        time.sleep(5 * (tentativa + 1))
    resposta = r.json() if r.content else {}
    if r.status_code >= 400 or "error" in resposta:
        erro = resposta.get("error", {})
        raise RuntimeError(f"API da Meta recusou ({r.status_code}): {erro.get('message', r.text[:300])}")
    return resposta


def registro() -> dict:
    return json.loads(REGISTRO.read_text(encoding="utf-8")) if REGISTRO.exists() else {}


def imagens_do_dia(dia: str, base_url: str) -> list[str]:
    """URLs públicas das imagens já geradas para o Instagram, em ordem."""
    pasta = RAIZ / "static" / "instagram" / dia
    arquivos = sorted(pasta.glob("*.jpg")) if pasta.exists() else []
    return [f"{base_url.rstrip('/')}/static/instagram/{dia}/{a.name}" for a in arquivos][:10]


def publicar(dia: str, base_url: str) -> str | None:
    token = os.environ.get("FACEBOOK_PAGE_TOKEN", "").strip()
    pagina = os.environ.get("FACEBOOK_PAGE_ID", "").strip()
    if not token or not pagina:
        print("::notice::Facebook desligado: faltam os secrets FACEBOOK_PAGE_TOKEN e/ou FACEBOOK_PAGE_ID.")
        return None
    if dia in registro():
        print(f"O carrossel de {dia} já está na Página do Facebook; nada a fazer.")
        return registro()[dia]

    ig.RAIZ = RAIZ  # mesmo rascunho do Instagram
    _, legenda = ig.ler_rascunho(dia)
    urls = imagens_do_dia(dia, base_url)
    if not urls:
        raise FileNotFoundError(f"Não há imagens em static/instagram/{dia}/ (rode oeste.instagram gerar).")

    # Cada foto sobe sem aparecer no feed; depois um único post junta todas (álbum no feed).
    fotos = [_post(f"{GRAPH}/{pagina}/photos", {"url": u, "published": "false", "access_token": token})["id"]
             for u in urls]
    dados_post = {"message": legenda, "access_token": token}
    dados_post.update({f"attached_media[{i}]": json.dumps({"media_fbid": f}) for i, f in enumerate(fotos)})
    post = _post(f"{GRAPH}/{pagina}/feed", dados_post)["id"]

    dados = registro()
    dados[dia] = post
    REGISTRO.parent.mkdir(parents=True, exist_ok=True)
    REGISTRO.write_text(json.dumps(dados, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Carrossel de {dia} publicado na Página do Facebook (id {post}).")
    return post


def main(argv: list[str]) -> None:
    acao = argv[1] if len(argv) > 1 else ""
    dia = argv[2] if len(argv) > 2 else datetime.now(ig.FUSO).strftime("%Y-%m-%d")
    if acao == "publicar":
        from oeste import util
        publicar(dia, util.config_site()["url"])
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main(sys.argv)
