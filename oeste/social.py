"""Integração com redes sociais: perfis oficiais, links com UTM, vídeos curtos,
dados estruturados (JSON-LD) e IDs de métricas (GA4, Meta Pixel, TikTok Pixel).

Tudo é lido de `config/site.yaml` (blocos `redes`, `videos` e `metricas`).
Os IDs de métricas podem vir das variáveis de ambiente GA4_ID, META_PIXEL_ID e
TIKTOK_PIXEL_ID (configuradas na Cloudflare Pages), que têm prioridade.
"""
from __future__ import annotations

import json
import os
import re
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

# Ordem de exibição no site. "icone" é o miolo de um <svg viewBox="0 0 24 24">.
REDES = {
    "instagram": {
        "nome": "Instagram",
        "icone": '<rect x="3" y="3" width="18" height="18" rx="5" fill="none" stroke="currentColor" stroke-width="2"/>'
                 '<circle cx="12" cy="12" r="4.2" fill="none" stroke="currentColor" stroke-width="2"/>'
                 '<circle cx="17.4" cy="6.6" r="1.3" fill="currentColor"/>',
    },
    "tiktok": {
        "nome": "TikTok",
        "icone": '<path fill="currentColor" d="M16.6 2h-3.3v13.3a2.9 2.9 0 1 1-2.9-2.9c.3 0 .6 0 .9.1V9.1a6.3 6.3 0 1 0 5.3 6.2V8.6a7.8 7.8 0 0 0 4.4 1.4V6.4A4.4 4.4 0 0 1 16.6 2Z"/>',
    },
    "facebook": {
        "nome": "Facebook",
        "icone": '<path fill="currentColor" d="M13.5 22v-8.2h2.8l.4-3.2h-3.2V8.5c0-.9.3-1.6 1.6-1.6h1.7V4.1a23 23 0 0 0-2.5-.1c-2.5 0-4.2 1.5-4.2 4.3v2.3H7.3v3.2h2.8V22h3.4Z"/>',
    },
    "youtube": {
        "nome": "YouTube",
        "icone": '<path fill="currentColor" d="M21.6 7.2a2.5 2.5 0 0 0-1.8-1.8C18.2 5 12 5 12 5s-6.2 0-7.8.4a2.5 2.5 0 0 0-1.8 1.8A26 26 0 0 0 2 12a26 26 0 0 0 .4 4.8 2.5 2.5 0 0 0 1.8 1.8c1.6.4 7.8.4 7.8.4s6.2 0 7.8-.4a2.5 2.5 0 0 0 1.8-1.8A26 26 0 0 0 22 12a26 26 0 0 0-.4-4.8ZM10 15V9l5.2 3L10 15Z"/>',
    },
    "whatsapp_canal": {
        "nome": "Canal do WhatsApp",
        "curto": "WhatsApp",
        "icone": '<path fill="currentColor" d="M12 2a10 10 0 0 0-8.6 15.1L2 22l5-1.3A10 10 0 1 0 12 2Zm0 18.2a8.2 8.2 0 0 1-4.2-1.2l-.3-.2-3 .8.8-2.9-.2-.3A8.2 8.2 0 1 1 12 20.2Zm4.5-6.1c-.2-.1-1.5-.7-1.7-.8-.2-.1-.4-.1-.6.1l-.8 1c-.1.2-.3.2-.5.1a6.7 6.7 0 0 1-3.3-2.9c-.2-.4.3-.4.8-1.3.1-.2 0-.3 0-.4l-.8-1.8c-.2-.5-.4-.4-.6-.4h-.5a1 1 0 0 0-.7.3 3 3 0 0 0-.9 2.2 5.2 5.2 0 0 0 1.1 2.7 11.8 11.8 0 0 0 4.5 4c1.7.7 2.3.8 3.2.6.5-.1 1.5-.6 1.7-1.2.2-.6.2-1.1.1-1.2l-.5-.3Z"/>',
    },
    "x": {
        "nome": "X (Twitter)",
        "curto": "X",
        "icone": '<path fill="currentColor" d="M17.8 3h3.1l-6.8 7.7L22 21h-6.2l-4.9-6.4L5.3 21H2.2l7.2-8.3L2 3h6.4l4.4 5.8L17.8 3Zm-1.1 16.2h1.7L7.4 4.7H5.6l11.1 14.5Z"/>',
    },
}


def url_perfil(rede: str, valor: str) -> str:
    """Monta o endereço do perfil a partir do usuário (ou aceita o link completo)."""
    valor = (valor or "").strip()
    if not valor:
        return ""
    if valor.startswith(("http://", "https://")):
        return valor
    usuario = valor.lstrip("@")
    return {
        "instagram": f"https://www.instagram.com/{usuario}/",
        "tiktok": f"https://www.tiktok.com/@{usuario}",
        "facebook": f"https://www.facebook.com/{usuario}",
        "youtube": f"https://www.youtube.com/@{usuario}",
        "x": f"https://x.com/{usuario}",
    }.get(rede, "")  # canal do WhatsApp só aceita o link completo


def redes_ativas(site: dict) -> list[dict]:
    """Redes preenchidas em `redes:`, na ordem de REDES."""
    cfg = site.get("redes") or {}
    ativas = []
    for chave, info in REDES.items():
        url = url_perfil(chave, str(cfg.get(chave) or ""))
        if not url:
            continue
        usuario = str(cfg.get(chave)).strip().lstrip("@")
        ativas.append({
            "chave": chave, "nome": info["nome"], "curto": info.get("curto", info["nome"]),
            "url": url, "icone": info["icone"],
            "usuario": "" if usuario.startswith("http") else usuario,
        })
    return ativas


def com_utm(url: str, fonte: str, meio: str = "share_button", campanha: str = "", conteudo: str = "") -> str:
    """Acrescenta (ou substitui) parâmetros UTM num endereço."""
    partes = urlsplit(url)
    params = [(k, v) for k, v in parse_qsl(partes.query) if not k.startswith("utm_")]
    params += [("utm_source", fonte), ("utm_medium", meio)]
    if campanha:
        params.append(("utm_campaign", campanha))
    if conteudo:
        params.append(("utm_content", conteudo))
    return urlunsplit(partes._replace(query=urlencode(params)))


def url_publica(site: dict, destino: str) -> str:
    """Endereço canônico de uma página gerada (sem '.html', como a Cloudflare Pages serve)."""
    base = site["url"].rstrip("/")
    caminho = re.sub(r"(^|/)index\.html$", r"\1", destino)
    caminho = re.sub(r"\.html$", "", caminho)
    return f"{base}/{caminho}"


def url_absoluta(site: dict, caminho: str) -> str:
    if not caminho:
        return ""
    if caminho.startswith(("http://", "https://")):
        return caminho
    return f"{site['url'].rstrip('/')}/{caminho.lstrip('/')}"


# ---------------------------------------------------------------- vídeos curtos

def _video(item: dict) -> dict | None:
    url = str(item.get("url") or "").strip()
    if not url:
        return None
    video = {"titulo": item.get("titulo") or "Vídeo do Oeste em Pauta", "url": url, "capa": item.get("capa") or "",
             "rede": "", "embed": ""}
    if m := re.search(r"(?:youtube\.com/(?:shorts/|watch\?v=|embed/)|youtu\.be/)([\w-]{6,})", url):
        video.update(rede="youtube", embed=f"https://www.youtube-nocookie.com/embed/{m[1]}?autoplay=1&rel=0")
        video["capa"] = video["capa"] or f"https://i.ytimg.com/vi/{m[1]}/hqdefault.jpg"
    elif m := re.search(r"tiktok\.com/.*/video/(\d+)", url):
        video.update(rede="tiktok", embed=f"https://www.tiktok.com/player/v1/{m[1]}?autoplay=1&rel=0")
    elif m := re.search(r"instagram\.com/(?:reels?|p|tv)/([\w-]+)", url):
        video.update(rede="instagram", embed=f"https://www.instagram.com/reel/{m[1]}/embed/")
    else:
        return video  # rede sem player embutido: o cartão vira um link simples
    return video


def videos(site: dict) -> list[dict]:
    return [v for v in (_video(i) for i in (site.get("videos") or []) if isinstance(i, dict)) if v][:6]


# ---------------------------------------------------------------- métricas

FORMATO_ID = {
    "ga4": (re.compile(r"^G-[A-Z0-9]{4,20}$"), "GA4_ID"),
    "meta_pixel": (re.compile(r"^\d{6,20}$"), "META_PIXEL_ID"),
    "tiktok_pixel": (re.compile(r"^[A-Z0-9]{10,30}$"), "TIKTOK_PIXEL_ID"),
}


def metricas(site: dict) -> dict:
    """IDs válidos de GA4 / Meta Pixel / TikTok Pixel. ID com formato estranho é ignorado
    (evita que um valor errado quebre a página ou injete código)."""
    cfg = site.get("metricas") or {}
    saida = {}
    for chave, (formato, variavel) in FORMATO_ID.items():
        valor = (os.environ.get(variavel) or str(cfg.get(chave) or "")).strip()
        if valor and formato.match(valor):
            saida[chave] = valor
        elif valor:
            print(f"Aviso: {variavel}/{chave} = {valor!r} não parece um ID válido; ignorado.")
    return saida


UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")


def push_app_id(site: dict) -> str:
    """App ID do OneSignal (notificação no navegador). Valor com formato estranho é ignorado."""
    valor = (os.environ.get("ONESIGNAL_APP_ID") or str(site.get("onesignal_app_id") or "")).strip().lower()
    if valor and not UUID.match(valor):
        print(f"Aviso: ONESIGNAL_APP_ID/onesignal_app_id = {valor!r} não parece um App ID válido; ignorado.")
        return ""
    return valor


# ---------------------------------------------------------------- JSON-LD

def json_ld(dados: dict) -> str:
    """Serializa para um <script type="application/ld+json"> sem permitir fechar a tag."""
    return json.dumps(dados, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")


def organizacao(site: dict) -> dict:
    base = site["url"].rstrip("/")
    return {
        "@context": "https://schema.org",
        "@type": "NewsMediaOrganization",
        "@id": f"{base}/#organizacao",
        "name": site["nome"],
        "url": f"{base}/",
        "description": " ".join(str(site.get("descricao", "")).split()),
        "logo": {"@type": "ImageObject", "url": f"{base}/static/marca/icone-512.png", "width": 512, "height": 512},
        "email": site.get("contato", ""),
        "publishingPrinciples": f"{base}/sobre",
        "areaServed": [{"@type": "City", "name": c} for c in site.get("cidades", {})],
        "sameAs": [r["url"] for r in redes_ativas(site)],
    }


def artigo(site: dict, post: dict, url: str, imagem: str) -> dict:
    base = site["url"].rstrip("/")
    publicado = post["data_iso"]
    return {
        "@context": "https://schema.org",
        "@type": "NewsArticle",
        "mainEntityOfPage": {"@type": "WebPage", "@id": url},
        "url": url,
        "headline": post["titulo"][:110],
        "description": post.get("descricao") or site.get("slogan", ""),
        "image": [imagem],
        "datePublished": publicado,
        "dateModified": publicado,
        "inLanguage": "pt-BR",
        "isAccessibleForFree": True,
        "articleSection": post.get("editorias") or ["Geral"],
        "keywords": ", ".join(post.get("cidades") or []),
        "contentLocation": [{"@type": "City" if c in site.get("cidades", {}) else "Place", "name": c}
                            for c in post.get("cidades") or []],
        "author": {"@type": "Organization", "@id": f"{base}/#organizacao", "name": site["nome"], "url": f"{base}/"},
        "publisher": {"@id": f"{base}/#organizacao"},
    }
