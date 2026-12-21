"""Publica o vídeo curto do Resumo do Dia como Reels no Instagram e como vídeo na Página do Facebook.

Uso (no workflow "Vídeo curto do dia", só quando alguém marca "postar"):
    python -m oeste.reels publicar AAAA-MM-DD

Lê o que `python -m oeste.video` deixou em _video/AAAA-MM-DD/ (resumo-do-dia.mp4 e legenda.txt).
O Instagram (login do Instagram) só aceita vídeo por link público: o workflow põe uma cópia em
static/videos/AAAA-MM-DD.mp4, espera a Cloudflare colocar no ar e passa esse link. O Facebook
recebe o arquivo direto.
Usa os mesmos secrets do carrossel (INSTAGRAM_ACCESS_TOKEN, INSTAGRAM_USER_ID, FACEBOOK_PAGE_TOKEN,
FACEBOOK_PAGE_ID). Sem os do Facebook, só avisa. O token nunca é impresso.
data/reels.json guarda o que já saiu, para o mesmo dia nunca ser publicado duas vezes.
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

from . import instagram as ig
from .util import RAIZ

REGISTRO = RAIZ / "data" / "reels.json"
PASTA_VIDEO = RAIZ / "_video"


def registro() -> dict:
    dados = json.loads(REGISTRO.read_text(encoding="utf-8")) if REGISTRO.exists() else {}
    dados.setdefault("instagram", {})
    dados.setdefault("facebook", {})
    dados.setdefault("tiktok", {})
    return dados


def _anotar(rede: str, dia: str, ident: str) -> None:
    dados = registro()
    dados[rede][dia] = ident
    REGISTRO.parent.mkdir(parents=True, exist_ok=True)
    REGISTRO.write_text(json.dumps(dados, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def arquivos(dia: str) -> tuple[Path, str]:
    pasta = PASTA_VIDEO / dia
    video, legenda = pasta / "resumo-do-dia.mp4", pasta / "legenda.txt"
    if not video.is_file() or not legenda.is_file():
        raise SystemExit(f"Não achei o vídeo de {dia} em _video/{dia}/ (rode python -m oeste.video {dia}).")
    return video, legenda.read_text(encoding="utf-8").strip()[:2200]


def url_publica(dia: str, base_url: str) -> str:
    return f"{base_url.rstrip('/')}/static/videos/{dia}.mp4"


def _esperar_video(base: str, container: str, token: str, limite: int = 600) -> None:
    """Vídeo demora mais que foto para a Meta processar: consulta a cada 15 s, por até 10 min."""
    for _ in range(limite // 15):
        time.sleep(15)
        status = ig._chamar("GET", f"{base}/{container}", fields="status_code", _repetir=False,
                            access_token=token).get("status_code")
        print(f"Instagram processando o vídeo: {status}", flush=True)
        if status == "FINISHED":
            return
        if status == "ERROR":
            raise RuntimeError("O Instagram não conseguiu processar o vídeo.")
    raise TimeoutError("O Instagram demorou demais para processar o vídeo.")


def publicar_instagram(dia: str, base_url: str) -> str:
    token = os.environ.get("INSTAGRAM_ACCESS_TOKEN", "").strip()
    usuario = os.environ.get("INSTAGRAM_USER_ID", "").strip()
    if not token or not usuario:
        raise SystemExit("Faltam os secrets INSTAGRAM_ACCESS_TOKEN e/ou INSTAGRAM_USER_ID.")
    if dia in registro()["instagram"]:
        print(f"O Reels de {dia} já está no Instagram; nada a fazer.")
        return registro()["instagram"][dia]
    _, legenda = arquivos(dia)
    base = f"{ig._host(token)}/{ig.VERSAO_API}"
    url = url_publica(dia, base_url)
    container = ig._chamar("POST", f"{base}/{usuario}/media", _repetir=False, media_type="REELS",
                           video_url=url, caption=legenda, share_to_feed="true", access_token=token)["id"]
    print(f"Instagram buscando o vídeo em {url}", flush=True)
    _esperar_video(base, container, token)
    post = ig._publicar_container(base, usuario, container, token)
    _anotar("instagram", dia, post)
    print(f"Reels de {dia} publicado no Instagram (id {post}).")
    return post


def publicar_facebook(dia: str) -> str | None:
    import requests

    token = os.environ.get("FACEBOOK_PAGE_TOKEN", "").strip()
    pagina = os.environ.get("FACEBOOK_PAGE_ID", "").strip()
    if not token or not pagina:
        print("::notice::Facebook desligado: faltam os secrets FACEBOOK_PAGE_TOKEN e/ou FACEBOOK_PAGE_ID.")
        return None
    if dia in registro()["facebook"]:
        print(f"O vídeo de {dia} já está na Página do Facebook; nada a fazer.")
        return registro()["facebook"][dia]
    video, legenda = arquivos(dia)
    with video.open("rb") as arq:  # uma tentativa só: repetir um envio pode publicar duas vezes
        r = requests.post(f"https://graph-video.facebook.com/{ig.VERSAO_API}/{pagina}/videos", timeout=600,
                          data={"description": legenda, "access_token": token},
                          files={"source": ("resumo-do-dia.mp4", arq, "video/mp4")})
    resposta = r.json() if r.content else {}
    if r.status_code >= 400 or "error" in resposta:
        erro = resposta.get("error", {}) if isinstance(resposta.get("error"), dict) else {}
        raise RuntimeError(f"API da Meta recusou o vídeo no Facebook ({r.status_code}): "
                           f"{erro.get('message', r.text[:300])}")
    _anotar("facebook", dia, resposta["id"])
    print(f"Vídeo de {dia} publicado na Página do Facebook (id {resposta['id']}).")
    return resposta["id"]


def main(argv: list[str]) -> int:
    if len(argv) < 3 or argv[1] != "publicar":
        raise SystemExit(__doc__)
    from .util import config_site

    dia, site = argv[2], config_site()["url"]
    falhas = []
    for nome, func in (("Instagram", lambda d: publicar_instagram(d, site)), ("Facebook", publicar_facebook)):
        try:  # uma rede falhar não impede a outra
            func(dia)
        except Exception as e:  # noqa: BLE001
            print(f"::error::{nome}: {e}", file=sys.stderr)
            falhas.append(nome)
    return 1 if falhas else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
