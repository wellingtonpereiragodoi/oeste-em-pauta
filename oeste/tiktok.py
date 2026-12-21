"""Publica o vídeo curto do Resumo do Dia no TikTok (@oesteempauta4) pela Content Posting API.

Uso:
    python -m oeste.tiktok link                 # mostra o link para autorizar a conta (uma vez só)
    python -m oeste.tiktok conectar <URL|código> # troca o código da autorização pelo refresh token
    python -m oeste.tiktok publicar AAAA-MM-DD   # posta _video/AAAA-MM-DD/resumo-do-dia.mp4

Secrets do GitHub (Settings → Secrets and variables → Actions):
    TIKTOK_CLIENT_KEY, TIKTOK_CLIENT_SECRET  — do app em developers.tiktok.com
    TIKTOK_REFRESH_TOKEN                      — gravado pelo workflow "Conectar TikTok"
Variável (aba Variables), opcional:
    TIKTOK_PRIVACIDADE — SELF_ONLY (padrão) ou PUBLIC_TO_EVERYONE. Enquanto o app não passar pela
    auditoria do TikTok, a API só aceita SELF_ONLY: o vídeo sai privado (só o dono vê).
Sem os secrets, só avisa. Tokens nunca são impressos. O refresh token novo que o TikTok devolver é
gravado em $NOVO_REFRESH_ARQUIVO para o workflow atualizar o secret (precisa do GH_PAT).
O registro fica em data/reels.json → "tiktok", para o mesmo dia nunca sair duas vezes.
"""
from __future__ import annotations

import os
import sys
import time
from urllib.parse import parse_qs, quote, unquote, urlparse

from . import reels

API = "https://open.tiktokapis.com/v2"
AUTORIZAR = "https://www.tiktok.com/v2/auth/authorize/"
ESCOPOS = "user.info.basic,video.publish"
REDIRECT_PADRAO = "https://oesteempauta.com/links.html"
PEDACO = 10 * 1024 * 1024  # 10 MB por pedaço; o TikTok aceita de 5 a 64 MB (o último pode ser maior)


def _redirect() -> str:
    return os.environ.get("TIKTOK_REDIRECT_URI", "").strip() or REDIRECT_PADRAO


def _credenciais() -> tuple[str, str]:
    chave = os.environ.get("TIKTOK_CLIENT_KEY", "").strip()
    segredo = os.environ.get("TIKTOK_CLIENT_SECRET", "").strip()
    if not chave or not segredo:
        raise SystemExit("Faltam os secrets TIKTOK_CLIENT_KEY e/ou TIKTOK_CLIENT_SECRET.")
    return chave, segredo


def _token(dados: dict) -> dict:
    import requests

    r = requests.post(f"{API}/oauth/token/", data=dados, timeout=60,
                      headers={"Content-Type": "application/x-www-form-urlencoded"})
    resposta = r.json() if r.content else {}
    if r.status_code >= 400 or "access_token" not in resposta:
        raise RuntimeError(f"TikTok recusou o token ({r.status_code}): "
                           f"{resposta.get('error_description') or resposta.get('error') or r.text[:300]}")
    return resposta


def _guardar_refresh(novo: str, antigo: str = "") -> None:
    arquivo = os.environ.get("NOVO_REFRESH_ARQUIVO", "").strip()
    if novo and novo != antigo and arquivo:
        with open(arquivo, "w", encoding="utf-8") as f:
            f.write(novo)


def link() -> str:
    chave = os.environ.get("TIKTOK_CLIENT_KEY", "").strip()
    if not chave:
        raise SystemExit("Falta o secret TIKTOK_CLIENT_KEY.")
    return (f"{AUTORIZAR}?client_key={quote(chave)}&scope={quote(ESCOPOS)}&response_type=code"
            f"&redirect_uri={quote(_redirect(), safe='')}&state=oesteempauta")


def conectar(entrada: str) -> None:
    """Aceita o endereço inteiro que o navegador mostrou depois de autorizar, ou só o código."""
    entrada = entrada.strip()
    codigo = parse_qs(urlparse(entrada).query).get("code", [""])[0] if "code=" in entrada else unquote(entrada)
    if not codigo:
        raise SystemExit("Não achei o código (code=...) no que foi colado.")
    chave, segredo = _credenciais()
    resposta = _token({"client_key": chave, "client_secret": segredo, "code": codigo,
                       "grant_type": "authorization_code", "redirect_uri": _redirect()})
    escopos = resposta.get("scope", "")
    if "video.publish" not in escopos:
        raise SystemExit(f"A autorização veio sem a permissão video.publish (veio: {escopos or 'nada'}).")
    _guardar_refresh(resposta["refresh_token"])
    print(f"TikTok conectado (escopos: {escopos}). O refresh token vale "
          f"{int(resposta.get('refresh_expires_in', 0)) // 86400} dias.")


def _acesso() -> str:
    chave, segredo = _credenciais()
    refresh = os.environ.get("TIKTOK_REFRESH_TOKEN", "").strip()
    if not refresh:
        raise SystemExit("Falta o secret TIKTOK_REFRESH_TOKEN (rode o workflow \"Conectar TikTok\").")
    resposta = _token({"client_key": chave, "client_secret": segredo,
                       "grant_type": "refresh_token", "refresh_token": refresh})
    _guardar_refresh(resposta.get("refresh_token", ""), refresh)
    return resposta["access_token"]


def _api(metodo: str, caminho: str, token: str, **json) -> dict:
    import requests

    r = requests.request(metodo, f"{API}{caminho}", json=json or None, timeout=60,
                         headers={"Authorization": f"Bearer {token}",
                                  "Content-Type": "application/json; charset=UTF-8"})
    resposta = r.json() if r.content else {}
    erro = resposta.get("error", {})
    if r.status_code >= 400 or (erro.get("code") not in (None, "", "ok")):
        raise RuntimeError(f"TikTok recusou {caminho} ({r.status_code}): {erro.get('code')} — {erro.get('message', r.text[:300])}")
    return resposta.get("data", {})


def pedacos(tamanho: int) -> tuple[int, int]:
    """(tamanho do pedaço, quantidade). Até 64 MB vai inteiro; acima, pedaços de 10 MB e o resto no último."""
    if tamanho <= 64 * 1024 * 1024:
        return tamanho, 1
    return PEDACO, tamanho // PEDACO


def publicar(dia: str) -> str | None:
    import requests

    faltam = [n for n in ("TIKTOK_CLIENT_KEY", "TIKTOK_CLIENT_SECRET", "TIKTOK_REFRESH_TOKEN")
              if not os.environ.get(n, "").strip()]
    if faltam:
        print(f"::notice::TikTok desligado: faltam os secrets {', '.join(faltam)}.")
        return None
    feito = reels.registro().get("tiktok", {})
    if dia in feito:
        print(f"O vídeo de {dia} já está no TikTok; nada a fazer.")
        return feito[dia]
    video, legenda = reels.arquivos(dia)
    token = _acesso()

    info = _api("POST", "/post/publish/creator_info/query/", token)
    privacidade = os.environ.get("TIKTOK_PRIVACIDADE", "").strip() or "SELF_ONLY"
    opcoes = info.get("privacy_level_options") or []
    if privacidade not in opcoes:
        raise RuntimeError(f"A conta @{info.get('creator_username', '?')} não aceita privacidade {privacidade} "
                           f"agora (aceita: {', '.join(opcoes) or 'nada'}).")
    limite = int(info.get("max_video_post_duration_sec") or 0)
    print(f"TikTok: postando em @{info.get('creator_username', '?')} como {privacidade}"
          + (f" (vídeos até {limite} s)" if limite else ""), flush=True)

    tamanho = video.stat().st_size
    pedaco, total = pedacos(tamanho)
    inicio = _api("POST", "/post/publish/video/init/", token,
                  post_info={"title": legenda[:2200], "privacy_level": privacidade,
                             "disable_comment": False, "disable_duet": False, "disable_stitch": False},
                  source_info={"source": "FILE_UPLOAD", "video_size": tamanho,
                               "chunk_size": pedaco, "total_chunk_count": total})
    publish_id, destino = inicio["publish_id"], inicio["upload_url"]

    with video.open("rb") as arq:
        for i in range(total):
            de = i * pedaco
            ate = tamanho - 1 if i == total - 1 else de + pedaco - 1
            arq.seek(de)
            corpo = arq.read(ate - de + 1)
            r = requests.put(destino, data=corpo, timeout=600,
                             headers={"Content-Type": "video/mp4", "Content-Length": str(len(corpo)),
                                      "Content-Range": f"bytes {de}-{ate}/{tamanho}"})
            if r.status_code not in (200, 201, 206):
                raise RuntimeError(f"TikTok recusou o envio do pedaço {i + 1}/{total} ({r.status_code}).")

    for _ in range(40):  # até 10 minutos processando
        time.sleep(15)
        estado = _api("POST", "/post/publish/status/fetch/", token, publish_id=publish_id)
        situacao = estado.get("status", "")
        print(f"TikTok processando o vídeo: {situacao}", flush=True)
        if situacao == "PUBLISH_COMPLETE":
            ids = estado.get("publicaly_available_post_id") or []
            ident = str(ids[0]) if ids else publish_id
            reels._anotar("tiktok", dia, ident)
            print(f"Vídeo de {dia} publicado no TikTok ({privacidade}).")
            return ident
        if situacao == "FAILED":
            raise RuntimeError(f"O TikTok não publicou o vídeo: {estado.get('fail_reason', 'motivo não informado')}.")
    raise TimeoutError("O TikTok demorou demais para processar o vídeo.")


def main(argv: list[str]) -> int:
    if len(argv) >= 2 and argv[1] == "link":
        print(link())
        return 0
    if len(argv) >= 3 and argv[1] == "conectar":
        conectar(argv[2])
        return 0
    if len(argv) >= 3 and argv[1] == "publicar":
        publicar(argv[2])
        return 0
    raise SystemExit(__doc__)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
