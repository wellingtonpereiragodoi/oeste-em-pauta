"""Gera o site estático em _site/ a partir dos posts aprovados em conteudo/posts/.

Uso:  python -m oeste.build
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import sys
from datetime import date, datetime, timedelta
from email.utils import format_datetime
from pathlib import Path

import markdown
import yaml
from jinja2 import Environment, FileSystemLoader, select_autoescape

from . import cartao, imagens, social
from .classify import EDITORIAS
from .util import PASTA_POSTS, RAIZ, config_fontes, config_site, fuso, ler_json, normalizar

SAIDA = RAIZ / "_site"
PASTA_MATERIAS = RAIZ / "conteudo" / "materias"  # matérias próprias (fontes oficiais), ver oeste/materia.py
OG_PADRAO = "{url}/static/marca/og-padrao.jpg"
CARTOES_MAX = 90  # cartão próprio de compartilhamento para os resumos mais recentes
DIAS_SEMANA = ["seg", "ter", "qua", "qui", "sex", "sáb", "dom"]
MESES = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"]


def ler_post(caminho: Path, materias_por_link: dict | None = None) -> dict:
    texto = caminho.read_text(encoding="utf-8")
    meta, corpo = {}, texto
    if texto.startswith("---"):
        _, bruto, corpo = texto.split("---", 2)
        meta = yaml.safe_load(bruto) or {}
    data = meta.get("data")
    if isinstance(data, str):
        data = date.fromisoformat(data)
    data = data or date.fromisoformat(caminho.stem)
    html = markdown.markdown(corpo, extensions=["extra", "sane_lists"])
    html = saiba_mais(html, materias_por_link)
    # links externos abrem em nova aba
    html = re.sub(r'<a href="(https?://[^"]+)"(?! target)', r'<a href="\1" target="_blank" rel="noopener"', html)
    editorias = [ed for ed in EDITORIAS.values() if f"<h2>{ed}</h2>" in html]
    return {
        "slug": caminho.stem,
        "titulo": meta.get("titulo") or f"Resumo de {data.strftime('%d/%m/%Y')}",
        "descricao": meta.get("descricao", ""),
        "data": data,
        "data_curta": f"{data.day} {MESES[data.month - 1]} {data.year}",
        "html": html,
        "editorias": editorias,
        # imagem de compartilhamento própria (opcional, 1200x630): caminho em static/ ou URL
        "imagem": str(meta.get("imagem") or ""),
    }


DIAS_LONGOS = ["segunda-feira", "terça-feira", "quarta-feira", "quinta-feira", "sexta-feira", "sábado", "domingo"]
MESES_LONGOS = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro",
                "outubro", "novembro", "dezembro"]


def video_do_resumo(posts: list[dict], raiz: Path | None = None) -> dict | None:
    """Vídeo curto do resumo mais recente que já tem vídeo (static/videos/AAAA-MM-DD.mp4, colocado no
    site pelo workflow "Vídeo curto do dia"). Olha só os 2 resumos mais novos: vídeo antigo não fica na capa.
    Se houver a versão deitada (AAAA-MM-DD-16x9.mp4, desde 22/12/2026), a capa mostra essa; a vertical
    continua em static/videos/ porque o Instagram (Reels) busca o vídeo por esse link."""
    raiz = raiz or RAIZ
    for p in posts[:2]:
        deitado = raiz / "static" / "videos" / f"{p['slug']}-16x9.mp4"
        mp4 = deitado if deitado.is_file() else raiz / "static" / "videos" / f"{p['slug']}.mp4"
        if not mp4.is_file():
            continue
        capa = mp4.with_suffix(".jpg")
        d = p["data"]
        return {"src": f"static/videos/{mp4.name}", "deitado": mp4 == deitado,
                "capa": f"static/videos/{capa.name}" if capa.is_file() else "",
                "slug": p["slug"], "dia": f"{DIAS_LONGOS[d.weekday()]}, {d.day} de {MESES_LONGOS[d.month - 1]}",
                "versao": hashlib.sha1(f"{mp4.stat().st_size}".encode()).hexdigest()[:8]}
    return None


LINK_FONTE = re.compile(r'<a href="(https?://[^"]+)"[^>]*>(.*?)</a>')
LINHA_FONTE = re.compile(r"<em>Fonte: (.*?)</em>", re.S)


def saiba_mais(html: str, materias_por_link: dict | None = None) -> str:
    """Troca '*Fonte: [Nome](url)*' por 'Fonte: Nome · Saiba mais →' (o link vai no 'Saiba mais').
    O nome da fonte continua visível como crédito; o post em Markdown não muda.
    Se a notícia tem matéria própria no site, entra antes o botão "Leia a matéria completa"."""
    def trocar(m: re.Match) -> str:
        fontes = LINK_FONTE.findall(m[1])
        if not fontes:
            return m[0]
        materia = next((materias_por_link[u] for u, _ in fontes if materias_por_link and u in materias_por_link), None)
        leia = (f'<a class="leia-materia" href="../noticias/{materia["slug"]}.html" data-evento="leia_materia" '
                f'data-item="{materia["slug"]}">Leia a matéria completa →</a> ') if materia else ""
        itens = [f'<span class="fonte-nome">{nome}</span> <a class="saiba-mais" href="{url}" target="_blank" '
                 f'rel="noopener" aria-label="Saiba mais no site {nome} (abre em nova aba)">Saiba mais →</a>'
                 for url, nome in fontes]
        rotulo = "Fontes" if len(itens) > 1 else "Fonte"
        return f'{leia}<em class="fonte">{rotulo}: {" · ".join(itens)}</em>'
    return LINHA_FONTE.sub(trocar, html)


def ler_materias(pasta: Path | None = None, pasta_posts: Path | None = None) -> list[dict]:
    """Matérias próprias em conteudo/materias/*.md (frontmatter + texto em Markdown).

    Uma matéria com `junto_com: AAAA-MM-DD` só entra no site quando o resumo desse dia já está em
    conteudo/posts/ (isto é, quando o editor aprova o resumo com Merge): assim uma nota avulsa vai
    ao ar junto com as notícias do dia, e não antes."""
    pasta = pasta or PASTA_MATERIAS
    pasta_posts = pasta_posts or PASTA_POSTS
    saida = []
    for arq in sorted(pasta.glob("*.md")) if pasta.exists() else []:
        texto = arq.read_text(encoding="utf-8")
        if not texto.startswith("---"):
            continue
        _, bruto, corpo = texto.split("---", 2)
        meta = yaml.safe_load(bruto) or {}
        junto_com = meta.get("junto_com")
        if junto_com and not (pasta_posts / f"{junto_com}.md").exists():
            continue  # espera o resumo desse dia ser aprovado
        data = meta.get("data")
        data = date.fromisoformat(data) if isinstance(data, str) else data or date.fromisoformat(arq.stem[:10])
        html = markdown.markdown(corpo, extensions=["extra", "sane_lists"])
        saida.append({
            "slug": arq.stem,
            "titulo": meta.get("titulo") or arq.stem,
            "linha_fina": meta.get("linha_fina", ""),
            # frase curta e chamativa para a capa (cai para a linha fina em matérias antigas)
            "chamada": meta.get("chamada") or meta.get("linha_fina", ""),
            "descricao": meta.get("linha_fina", ""),
            "data": data,
            "data_curta": f"{data.day} {MESES[data.month - 1]} {data.year}",
            "editoria": meta.get("editoria") or "Geral",
            "editorias": [meta.get("editoria") or "Geral"],
            "cidades": list(meta.get("cidades") or []),
            "fontes": [{"nome": f.get("nome", ""), "url": f.get("link", "")} for f in meta.get("fontes") or []],
            "resumo_do_dia": str(meta.get("resumo_do_dia") or data.isoformat()),
            # foto própria da matéria: página do arquivo no Commons, já baixada no banco de imagens
            "foto_origem": str(meta.get("foto") or ""),
            "html": html,
        })
    return saida


def slug(texto: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", normalizar(texto)).strip("-")


ITEM = re.compile(
    r"^- \*\*(?P<titulo>.+?)\*\*(?: \((?P<cidades>[^)]*)\))?\s*[—-]\s*(?P<texto>.*?)\s*\*Fonte: (?P<fontes>.+)\*\s*$"
)
LINK_MD = re.compile(r"\[([^\]]+)\]\((https?://[^)]+)\)")


def extrair_noticias(caminho: Path, post: dict, materias_por_link: dict | None = None) -> list[dict]:
    """Lê as notícias de um post (uma por linha '- **Título** (Cidade) — texto *Fonte: ...*')."""
    noticias, editoria = [], "Geral"
    for linha in caminho.read_text(encoding="utf-8").splitlines():
        if linha.startswith("## "):
            editoria = linha[3:].strip()
            continue
        m = ITEM.match(linha.strip())
        if not m:
            continue
        noticias.append({
            "titulo": m["titulo"].strip(),
            "cidades": [c.strip() for c in (m["cidades"] or "").split(",") if c.strip()],
            "texto": m["texto"].strip(),
            "fontes": [{"nome": n, "url": u} for n, u in LINK_MD.findall(m["fontes"])],
            "editoria": editoria,
            "data": post["data"],
            "data_curta": post["data_curta"],
            "post": post["slug"],
            "post_titulo": post["titulo"],
            "materia": next((materias_por_link[u]["slug"] for _, u in LINK_MD.findall(m["fontes"])
                             if materias_por_link and u in materias_por_link), None),
        })
    return noticias


def agrupar_por_dia(noticias: list[dict]) -> list[dict]:
    dias: dict = {}
    for n in noticias:
        dias.setdefault(n["post"], {"data_curta": n["data_curta"], "post": n["post"], "data": n["data"], "itens": []})
        dias[n["post"]]["itens"].append(n)
    return sorted(dias.values(), key=lambda d: d["data"], reverse=True)


def destaques_do_dia(post: dict | None, total: int = 6) -> list[dict]:
    """Notícias do carrossel da home: as primeiras de cada editoria do resumo mais recente, alternando."""
    if not post:
        return []
    grupos: dict = {}
    for n in post["noticias"]:
        grupos.setdefault(n["editoria"], []).append(n)
    filas = [list(g) for g in grupos.values()]
    escolhidas: list[dict] = []
    while len(escolhidas) < total and any(filas):
        for fila in filas:
            if fila and len(escolhidas) < total:
                escolhidas.append(fila.pop(0))
    return escolhidas


LARGURAS_FOTO = (480, 720, 960)


def fotos_leves(pasta: Path, cache: Path | None = None) -> int:
    """Gera versões WebP menores (480/720/960 px) das fotos do banco de imagens, para o celular baixar
    só o tamanho que vai mostrar (<picture> em templates/_imagem.html). Os JPG continuam como reserva.
    Com `cache`, as versões já prontas são reaproveitadas entre um build e outro."""
    from PIL import Image

    geradas = 0
    for jpg in pasta.rglob("*.jpg"):
        rel = jpg.relative_to(pasta)
        alvos = {largura: jpg.with_name(f"{jpg.stem}-{largura}.webp") for largura in LARGURAS_FOTO}
        guardadas = {largura: (cache / rel).with_name(f"{jpg.stem}-{largura}.webp") for largura in LARGURAS_FOTO} if cache else {}
        if cache and all(g.exists() and g.stat().st_mtime >= jpg.stat().st_mtime for g in guardadas.values()):
            for largura, g in guardadas.items():
                shutil.copy(g, alvos[largura])
            geradas += len(alvos)
            continue
        try:
            with Image.open(jpg) as im:
                im = im.convert("RGB")
                for largura, destino in alvos.items():
                    w = min(largura, im.width)
                    im.resize((w, round(im.height * w / im.width)), Image.LANCZOS).save(
                        destino, "WEBP", quality=68, method=4)
                    if cache:
                        guardadas[largura].parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy(destino, guardadas[largura])
                    geradas += 1
        except Exception as erro:  # noqa: BLE001
            print(f"Aviso: versão leve de {jpg.name} não gerada ({erro}); fica o JPG.")
    return geradas


AGENDA = [("Empregos", "Vagas de emprego", "empregos"), ("Cursos gratuitos", "Cursos gratuitos", "cursos"),
          ("Eventos", "Eventos e passeios", "eventos")]


def agenda_da_semana(noticias: list[dict], dias: int = 7) -> list[dict]:
    """Vagas, cursos e eventos dos últimos `dias` dias (contados a partir do resumo mais recente)."""
    if not noticias:
        return []
    limite = max(n["data"] for n in noticias) - timedelta(days=dias - 1)
    vistos: set = set()
    secoes = []
    for editoria, titulo, ancora in AGENDA:
        itens = []
        for n in noticias:
            chave = normalizar(n["titulo"])
            if n["editoria"] == editoria and n["data"] >= limite and chave not in vistos:
                vistos.add(chave)
                itens.append(n)
        secoes.append({"titulo": titulo, "ancora": ancora, "editoria": editoria, "itens": itens})
    return secoes


def curiosidade_do_dia(dia: date, cidades: list[str], lista: list[dict]) -> dict | None:
    """Card "Você sabia?" da capa: uma cidade por dia, em rodízio na ordem de config/site.yaml, e dentro
    da cidade as curiosidades de config/curiosidades.yaml uma de cada vez."""
    por_cidade = {c: [x for x in lista if x.get("cidade") == c] for c in cidades}
    com_itens = [c for c in cidades if por_cidade[c]]
    if not com_itens:
        return None
    n = dia.toordinal()
    cidade = com_itens[n % len(com_itens)]
    itens = por_cidade[cidade]
    return itens[(n // len(com_itens)) % len(itens)]


def minha_cidade(cidades: list[dict], noticias: list[dict], total: int = 4) -> dict:
    """{slug da cidade: {"nome", "itens": [notícias mais recentes]}} para o bloco "Minha cidade" da capa."""
    saida = {}
    for c in cidades:
        itens = [n for n in noticias if c["nome"] in n["cidades"]][:total]
        saida[c["slug"]] = {"nome": c["nome"], "itens": [
            {"t": n["titulo"], "e": n["editoria"], "es": slug(n["editoria"]), "d": n["data_curta"], "p": n["post"]}
            for n in itens]}
    return saida


def leia_tambem(post: dict, noticias: list[dict], total: int = 6) -> list[dict]:
    """Notícias de outros dias para o fim do resumo: primeiro as das mesmas cidades, depois as das
    mesmas editorias; entre as empatadas, as mais recentes. Nunca repete título nem o próprio dia."""
    cidades = {c for n in post["noticias"] for c in n["cidades"]}
    editorias = {n["editoria"] for n in post["noticias"]}
    vistos = {normalizar(n["titulo"]) for n in post["noticias"]}
    candidatas = []
    for n in noticias:
        chave = normalizar(n["titulo"])
        if n["post"] == post["slug"] or chave in vistos:
            continue
        vistos.add(chave)
        pontos = 2 * len(cidades & set(n["cidades"])) + (1 if n["editoria"] in editorias else 0)
        if pontos:
            candidatas.append((pontos, n["data"], n))
    candidatas.sort(key=lambda c: (min(c[0], 3), c[1]), reverse=True)
    return [n for _, _, n in candidatas[:total]]


# Página "Sobre e fontes": as fontes do coletor agrupadas por tipo, sem repetir.
# O coletor lê algumas prefeituras mais de uma vez (feed geral + categorias de emprego e cidade) e a
# Agência SP duas vezes (cursos/empregos e notícias da região): no coletor isso é de propósito, mas na
# página cada fonte aparece uma vez só.
CATEGORIAS_FONTES = [("jornais", "Jornais e portais regionais"), ("prefeituras", "Prefeituras"),
                     ("camaras", "Câmaras Municipais"), ("empregos", "Empregos e educação"),
                     ("estado", "Estado e utilidade pública")]
FONTES_EMPREGO = ["centro-paula-souza", "senai-sp", "sde-sp", "fundo-social-sp"]  # nesta ordem na página
# serviços citados na página que o coletor não lê (aparecem sem link)
FONTES_SEM_LINK = {"empregos": ["Postos de Atendimento ao Trabalhador (PATs)", "Emprega SP", "Qualifica SP"]}


def categoria_fonte(f: dict) -> str:
    fid = f.get("id", "")
    if f.get("jornal"):
        return "jornais"
    if fid.startswith("pref-"):
        return "prefeituras"
    if fid.startswith("camara-"):
        return "camaras"
    if fid in FONTES_EMPREGO:
        return "empregos"
    return "estado"


def endereco_fonte(f: dict) -> str:
    """Página da fonte para o leitor: `site:` do sources.yaml, a própria página (fontes html) ou o início do
    site (feeds, APIs e sitemaps não são páginas para ler)."""
    if f.get("site"):
        return f["site"]
    url = f.get("url", "")
    if f.get("tipo") == "html":
        return url
    m = re.match(r"https?://[^/]+", f.get("link_modelo") or url)
    return m[0] + "/" if m else url


def fontes_por_categoria(fontes: list[dict], cidades: list[str]) -> list[dict]:
    """Fontes ativas em grupos (CATEGORIAS_FONTES), sem repetir nome nem endereço."""
    grupos: dict[str, list[dict]] = {chave: [] for chave, _ in CATEGORIAS_FONTES}
    vistos: set[str] = set()
    for f in fontes:
        nome, url = (f.get("nome") or "").strip(), endereco_fonte(f)
        chaves = {"nome:" + normalizar(nome), "url:" + url.rstrip("/").lower()}
        if not nome or chaves & vistos:
            continue
        vistos |= chaves
        grupos[categoria_fonte(f)].append({"nome": nome, "url": url, "id": f.get("id", ""), "cidade": f.get("cidade")})
    ordem_cidade = {c: i for i, c in enumerate(cidades)}
    for chave in ("prefeituras", "camaras"):  # na ordem das cidades do site
        grupos[chave].sort(key=lambda x: ordem_cidade.get(x["cidade"], len(ordem_cidade)))
    grupos["empregos"].sort(key=lambda x: FONTES_EMPREGO.index(x["id"]) if x["id"] in FONTES_EMPREGO else 99)
    for chave, nomes in FONTES_SEM_LINK.items():
        grupos[chave] += [{"nome": n, "url": ""} for n in nomes]
    return [{"chave": chave, "titulo": titulo, "itens": grupos[chave]}
            for chave, titulo in CATEGORIAS_FONTES if grupos[chave]]


def construir() -> int:
    site = config_site()
    env = Environment(
        loader=FileSystemLoader(RAIZ / "templates"),
        autoescape=select_autoescape(["html", "xml"]),
    )
    env.filters["utm"] = social.com_utm
    arquivos = sorted(PASTA_POSTS.glob("*.md")) if PASTA_POSTS.exists() else []
    materias = ler_materias()
    materias_por_link = {f["url"]: m for m in materias for f in m["fontes"] if f["url"]}
    posts, noticias = [], []
    for arq in arquivos:
        p = ler_post(arq, materias_por_link)
        p["noticias"] = extrair_noticias(arq, p, materias_por_link)
        posts.append(p)
        noticias.extend(p["noticias"])
    posts.sort(key=lambda p: p["data"], reverse=True)
    # imagem de cada notícia (da mais antiga para a mais nova: a escolha de uma notícia antiga
    # não muda quando entram notícias novas)
    escolhedor = imagens.Escolhedor()
    for n in noticias:
        n["imagem"] = escolhedor.para_noticia(n, slug(n["editoria"]))
    noticias.sort(key=lambda n: n["data"], reverse=True)
    hora_pub = datetime.min.time().replace(hour=7)
    com_pagina = set(site.get("cidades", {}))  # só cidades com página própria viram etiqueta/link
    for p in posts:
        p["cidades"] = sorted({c for n in p["noticias"] for c in n["cidades"] if c in com_pagina})
        publicado = datetime.combine(p["data"], hora_pub, fuso(site))
        p["data_iso"] = publicado.isoformat()
        p["data_rss"] = format_datetime(publicado)
        p["url"] = social.url_publica(site, f"posts/{p['slug']}.html")
        p["og_imagem"] = social.url_absoluta(site, p["imagem"]) or OG_PADRAO.format(url=site["url"].rstrip("/"))
    fontes = [f for f in config_fontes() if f.get("ativo", True)]

    editorias = [{"nome": e, "slug": slug(e)} for e in EDITORIAS.values()]
    cidades = [{"nome": c, "slug": slug(c)} for c in site.get("cidades", {})]
    for e in editorias:
        e["total"] = sum(n["editoria"] == e["nome"] for n in noticias)
    for c in cidades:
        c["total"] = sum(c["nome"] in n["cidades"] for n in noticias)

    if SAIDA.exists():
        shutil.rmtree(SAIDA)
    for pasta in ("posts", "editoria", "cidade", "noticias"):
        (SAIDA / pasta).mkdir(parents=True)
    shutil.copytree(RAIZ / "static", SAIDA / "static")
    if (SAIDA / "static" / "imagens" / "banco").exists():
        fotos_leves(SAIDA / "static" / "imagens" / "banco", RAIZ / ".cache" / "fotos")
    # cartão de compartilhamento de cada resumo (prévia do link nas redes) com a manchete do dia;
    # se der erro (fonte/foto), o post continua com a imagem padrão da marca
    for p in posts[:CARTOES_MAX]:
        if p["imagem"]:
            continue
        try:
            foto = next((n["imagem"] for n in p["noticias"] if (n.get("imagem") or {}).get("tipo") == "banco"), None)
            arq = cartao.gerar(SAIDA / "static" / "og" / f"{p['slug']}.jpg", p["data"], foto)
            versao_og = hashlib.sha1(arq.read_bytes()).hexdigest()[:10]
            p["og_imagem"] = social.url_absoluta(site, f"static/og/{p['slug']}.jpg?v={versao_og}")
            p["og_arquivo"] = arq
        except Exception as erro:  # noqa: BLE001
            print(f"Aviso: cartão de {p['slug']} não gerado ({erro}); usando a imagem padrão.")
    # ícones na raiz, onde navegadores e o WhatsApp procuram por padrão
    for nome in ("favicon.ico", "apple-touch-icon.png"):
        shutil.copy(RAIZ / "static" / "marca" / nome, SAIDA / nome)
    (SAIDA / "site.webmanifest").write_text(json.dumps({
        "name": site["nome"], "short_name": site["nome"], "lang": "pt-BR", "start_url": "/",
        "display": "standalone", "background_color": "#F4F5F7", "theme_color": "#181A1F",
        "icons": [{"src": "/static/marca/icone-192.png", "sizes": "192x192", "type": "image/png"},
                  {"src": "/static/marca/icone-512.png", "sizes": "512x512", "type": "image/png"}],
    }, ensure_ascii=False), encoding="utf-8")

    redes = social.redes_ativas(site)
    # versão dos arquivos estáticos (?v=...): o celular baixa o CSS/JS novo assim que o site muda
    # (inclui os arquivos da marca: sem isso o navegador continua mostrando o logo antigo do cache)
    versao = {nome: hashlib.sha1((RAIZ / "static" / nome).read_bytes()).hexdigest()[:10]
              for nome in ("style.css", "social.js")}
    versao.update({f"marca/{a.name}": hashlib.sha1(a.read_bytes()).hexdigest()[:10]
                   for a in (RAIZ / "static" / "marca").iterdir() if a.is_file()})
    comum = {"versao": versao, "site": site, "ano": datetime.now(fuso(site)).year, "editorias": editorias, "cidades": cidades,
             "slug": slug, "redes": redes, "rede": {r["chave"]: r for r in redes},
             "metricas": social.metricas(site), "videos": social.videos(site), "push_app_id": social.push_app_id(site),
             "og_padrao": OG_PADRAO.format(url=site["url"].rstrip("/")),
             "ld_organizacao": social.json_ld(social.organizacao(site)),
             "ultimo_post": posts[0] if posts else None}

    def gravar(destino: str, modelo: str, raiz: str = "", **extra) -> None:
        extra.setdefault("pagina_url", social.url_publica(site, destino))
        (SAIDA / destino).write_text(env.get_template(modelo).render(**comum, raiz=raiz, **extra), encoding="utf-8")

    # matérias próprias: chamada e foto nos cards de notícia e na seção "Matérias" da capa
    materia_por_slug = {m["slug"]: m for m in materias}
    for n in noticias:
        if n.get("materia") in materia_por_slug:
            n["chamada"] = materia_por_slug[n["materia"]]["chamada"]
    banco_por_origem = {i.get("origem"): i for i in escolhedor.banco}
    for m in materias:
        m["foto"] = next((n.get("imagem") for n in noticias if n.get("materia") == m["slug"]), None)
        if m["foto_origem"] in banco_por_origem:  # foto da própria pessoa ou lugar: não é ilustrativa
            m["foto"] = {**imagens.credito_banco(banco_por_origem[m["foto_origem"]]), "ilustrativa": False}
    materias_capa = sorted(materias, key=lambda m: (m["data"], m["slug"]), reverse=True)[:7]
    destaques = destaques_do_dia(posts[0] if posts else None)
    ids_destaques = {id(n) for n in destaques}
    ultimas = [n for n in noticias if id(n) not in ids_destaques][:6]
    curiosidades = yaml.safe_load((RAIZ / "config" / "curiosidades.yaml").read_text(encoding="utf-8")) or {}
    curiosidade = curiosidade_do_dia(datetime.now(fuso(site)).date(), list(site.get("cidades", {})),
                                     curiosidades.get("curiosidades") or [])
    if curiosidade:
        curiosidade = {**curiosidade, "slug_cidade": slug(curiosidade["cidade"])}
    gravar("index.html", "index.html", posts=posts, destaques=destaques, ultimas=ultimas, materias=materias_capa,
           curiosidade=curiosidade, video_resumo=video_do_resumo(posts))
    for i, p in enumerate(posts):
        ld = social.json_ld(social.artigo(site, p, p["url"], p["og_imagem"]))
        # "Leia também" e navegação entre resumos: o leitor segue no site depois do fim do resumo
        gravar(f"posts/{p['slug']}.html", "post.html", "../", post=p, ld_artigo=ld,
               leia=leia_tambem(p, noticias), anterior=posts[i + 1] if i + 1 < len(posts) else None,
               proximo=posts[i - 1] if i > 0 else None)
    # matérias próprias: uma página por notícia de fonte oficial (o leitor fica no site)
    post_por_slug = {p["slug"]: p for p in posts}
    for m in materias:
        m["url"] = social.url_publica(site, f"noticias/{m['slug']}.html")
        publicado = datetime.combine(m["data"], hora_pub, fuso(site))
        m["data_iso"] = publicado.isoformat()
        resumo = post_por_slug.get(m["resumo_do_dia"])
        m["og_imagem"] = resumo["og_imagem"] if resumo else OG_PADRAO.format(url=site["url"].rstrip("/"))
        ld = social.json_ld(social.artigo(site, m, m["url"], m["og_imagem"]))
        gravar(f"noticias/{m['slug']}.html", "materia.html", "../", materia=m, resumo=resumo, ld_artigo=ld,
               leia=[n for n in leia_tambem({"slug": m["resumo_do_dia"], "noticias": [
                   {"cidades": m["cidades"], "editoria": m["editoria"], "titulo": m["titulo"]}]}, noticias, 4)])
    gravar("sobre.html", "sobre.html", grupos_fontes=fontes_por_categoria(fontes, list(site.get("cidades", {}))))
    gravar("anuncie.html", "anuncie.html")
    # Serviços úteis: emergência, trânsito/transporte e prefeituras (dados conferidos em config/servicos.yaml)
    gravar("servicos.html", "servicos.html", atual="servicos",
           servicos=yaml.safe_load((RAIZ / "config" / "servicos.yaml").read_text(encoding="utf-8")))


    # Agenda da semana: vagas, cursos gratuitos e eventos dos últimos 7 dias, com filtro por cidade
    gravar("agenda.html", "agenda.html", atual="agenda", secoes=agenda_da_semana(noticias))
    gravar("busca.html", "busca.html")
    # créditos de todas as fotos do banco de imagens (registro público de autor e licença)
    gravar("creditos-imagens.html", "creditos_imagens.html", banco=escolhedor.banco,
           prefeituras=[nome for nome, d in (escolhedor.cfg.get("prefeituras") or {}).items() if d.get("liberado")])
    # página de "link na bio" (Instagram, TikTok, Facebook, YouTube): oesteempauta.com/links
    gravar("links.html", "links.html")
    # /redes é um apelido de /links (o _redirects vale na Cloudflare; o redes.html cobre outros servidores)
    gravar("redes.html", "redirecionar.html", destino_url=social.url_publica(site, "links.html"))
    # a editoria Segurança foi retirada do site: o endereço antigo leva para a capa
    # cache no navegador: fontes e fotos quase nunca mudam; CSS/JS já mudam de endereço (?v=) a cada versão
    (SAIDA / "_headers").write_text(
        "/static/fontes/*\n  Cache-Control: public, max-age=31536000, immutable\n"
        "/static/imagens/*\n  Cache-Control: public, max-age=2592000\n"
        "/static/marca/*\n  Cache-Control: public, max-age=604800\n"
        "/static/style.css\n  Cache-Control: public, max-age=31536000, immutable\n"
        "/static/social.js\n  Cache-Control: public, max-age=31536000, immutable\n", encoding="utf-8")
    # a editoria Segurança e a seção Futebol foram retiradas do site: os endereços antigos levam para a capa
    (SAIDA / "_redirects").write_text("/redes /links 301\n/redes.html /links 301\n"
                                      "/editoria/seguranca / 301\n/editoria/seguranca.html / 301\n"
                                      "/futebol / 301\n/futebol.html / 301\n", encoding="utf-8")

    meses: dict = {}
    for p in posts:
        meses.setdefault((p["data"].year, p["data"].month), []).append(p)
    nomes_meses = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto",
                   "setembro", "outubro", "novembro", "dezembro"]
    arquivo = [{"nome": f"{nomes_meses[m - 1].capitalize()} de {a}", "posts": ps} for (a, m), ps in meses.items()]
    gravar("arquivo.html", "arquivo.html", meses=arquivo)

    for e in editorias:
        gravar(f"editoria/{e['slug']}.html", "lista.html", "../", tipo="Editoria", nome=e["nome"], atual=e["slug"],
               dias=agrupar_por_dia([n for n in noticias if n["editoria"] == e["nome"]]))
    for c in cidades:
        gravar(f"cidade/{c['slug']}.html", "lista.html", "../", tipo="Cidade", nome=c["nome"], atual=c["slug"],
               dias=agrupar_por_dia([n for n in noticias if c["nome"] in n["cidades"]]))

    # índice para a busca (feita no navegador, sem servidor)
    indice = [{"t": n["titulo"], "x": n["texto"], "c": [c for c in n["cidades"] if c in com_pagina], "e": n["editoria"], "d": n["data_curta"],
               "p": n["post"], "f": n["fontes"][0]["nome"] if n["fontes"] else ""} for n in noticias]
    (SAIDA / "busca.json").write_text(json.dumps(indice, ensure_ascii=False), encoding="utf-8")
    # "Minha cidade": as 4 notícias mais recentes de cada cidade, que a capa mostra primeiro
    # para quem escolheu a cidade (a escolha fica só no navegador do leitor)
    (SAIDA / "minha-cidade.json").write_text(json.dumps(minha_cidade(cidades, noticias), ensure_ascii=False),
                                              encoding="utf-8")

    # Feed RSS do próprio site: serve para ferramentas de newsletter (Beehiiv, Substack,
    # Mailchimp) e de agendamento nas redes (Meta Business Suite, Buffer, IFTTT, Zapier...).
    # /rss.xml é o endereço oficial; /feed.xml continua igual para quem já assinou.
    og = SAIDA / "static" / "marca" / "og-padrao.jpg"
    for p in posts:
        local = SAIDA / p["imagem"].lstrip("/") if p["imagem"] and not p["imagem"].startswith("http") else None
        if not p["imagem"]:
            local = p.get("og_arquivo") or og
        p["imagem_bytes"] = local.stat().st_size if local and local.exists() else 0
    for nome in ("rss.xml", "feed.xml"):
        (SAIDA / nome).write_text(env.get_template("feed.xml").render(
            **comum, posts=posts[:20], feed_url=f"{site['url'].rstrip('/')}/{nome}",
            atualizado=format_datetime(datetime.now(fuso(site)))), encoding="utf-8")
    if comum["push_app_id"]:
        # o OneSignal procura o service worker na raiz do site
        (SAIDA / "OneSignalSDKWorker.js").write_text(
            'importScripts("https://cdn.onesignal.com/sdks/web/v16/OneSignalSDK.sw.js");\n', encoding="utf-8")
    (SAIDA / ".nojekyll").write_text("")
    print(f"Site gerado em {SAIDA} com {len(posts)} post(s).")
    return 0


if __name__ == "__main__":
    sys.exit(construir())
