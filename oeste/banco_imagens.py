"""Baixa as fotos do banco de imagens (config/imagens-banco.yaml) do Wikimedia Commons.

Cada item da lista tem a página do arquivo no Commons ("origem"), os temas e, se for o caso,
a cidade ou o clube. Este script:
  - confere na API do Commons se a licença é livre (domínio público, CC0, CC BY ou CC BY-SA);
  - grava autor, licença e link da licença no próprio yaml (é o registro de origem de cada foto);
  - recorta em 16:9, reduz para 960x540 e salva em static/imagens/banco/<tema>/.
Foto com licença que não seja livre é recusada e marcada com "recusada".

Uso:  python -m oeste.banco_imagens          (baixa só as que faltam)
      python -m oeste.banco_imagens --todas  (baixa de novo todas)
Roda no GitHub Actions (workflow "Banco de imagens"); a rede do Claude na nuvem não acessa o Commons.
"""
from __future__ import annotations

import hashlib
import html
import io
import re
import sys
import time
from urllib.parse import unquote

import requests
import yaml
from PIL import Image, ImageOps

from .fetch import AGENTE
from .imagens import ARQ_BANCO
from .util import RAIZ

API = "https://commons.wikimedia.org/w/api.php"
LARGURA, ALTURA = 960, 540
LIVRES = re.compile(r"^(cc0|public domain|domínio público|pd\b|pd-|cc[ -]by(-sa)?[ -]\d|attribution$)", re.I)
CABECALHO = """\
# Banco de imagens do Oeste em Pauta — registro de origem, autor e licença de cada foto.
#
# Só entram fotos de licença livre do Wikimedia Commons (domínio público, CC0, CC BY, CC BY-SA, "Attribution").
# Para incluir uma foto: adicione um item com "origem" (página do arquivo no Commons), "temas",
# "descricao" e, se for o caso, "cidade" ou o tema do clube (futebol-palmeiras...). Depois rode
# o workflow "Banco de imagens": ele baixa a foto e preenche autor/licença sozinho.
# Para tirar uma foto: apague o item e o arquivo em static/imagens/banco/.
#
# Temas: os de config/imagens.yaml, mais politica, empregos, cursos, eventos, cidade (foto geral
# da cidade, com "cidade"), futebol (genérica) e futebol-<clube>.
"""


def limpar(texto: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", texto or ""))).strip()


def titulo_do_arquivo(origem: str) -> str:
    m = re.search(r"(File:[^?#]+)$", unquote(origem).replace("_", " "))
    if not m:
        raise ValueError(f"origem não é uma página de arquivo do Commons: {origem}")
    return m[1]


def pedir(sessao: requests.Session, url: str, **kw) -> requests.Response:
    """GET com paciência: o Commons responde 429 quando o robô pede rápido demais."""
    for tentativa in range(4):
        r = sessao.get(url, **kw)
        if r.status_code != 429:
            break
        time.sleep(min(int(r.headers.get("Retry-After", "0") or 0) or 15 * (tentativa + 1), 60))
    r.raise_for_status()
    return r


def dados_commons(sessao: requests.Session, origem: str) -> dict:
    r = pedir(sessao, API, params={"action": "query", "format": "json", "titles": titulo_do_arquivo(origem),
                                "prop": "imageinfo", "iiprop": "url|extmetadata|mime",
                                "iiurlwidth": 1920}, timeout=30)
    pagina = next(iter(r.json()["query"]["pages"].values()))
    info = pagina["imageinfo"][0]
    meta = {k: limpar(str(v.get("value", ""))) for k, v in info.get("extmetadata", {}).items()}
    return {
        "url": info.get("thumburl") or info["url"],
        "pagina": info.get("descriptionurl", origem),
        "licenca": meta.get("LicenseShortName", ""),
        "licenca_url": meta.get("LicenseUrl", ""),
        # nome curto do autor (vai no card) e o texto de crédito pedido pelo autor, se houver
        # (vai na página de créditos)
        "autor": (meta.get("Artist") or meta.get("Credit") or "Autor desconhecido")[:120],
        "atribuicao": meta.get("Attribution", "")[:300],
    }


def recortar(conteudo: bytes, foco: float = 0.5) -> Image.Image:
    img = ImageOps.exif_transpose(Image.open(io.BytesIO(conteudo))).convert("RGB")
    return ImageOps.fit(img, (LARGURA, ALTURA), Image.LANCZOS, centering=(0.5, foco))


def nome_arquivo(item: dict) -> str:
    base = item.get("cidade") or item["temas"][0]
    pasta = item["temas"][0]
    titulo = titulo_do_arquivo(item["origem"])
    slug = re.sub(r"[^a-z0-9]+", "-", titulo[5:].lower()).strip("-")[:40].strip("-")
    # o código no fim evita que arquivos de nome parecido (fotos da mesma série) se sobrescrevam
    codigo = hashlib.sha1(titulo.encode()).hexdigest()[:6]
    return f"static/imagens/banco/{pasta}/{re.sub(r'[^a-z0-9]+', '-', base.lower())}-{slug}-{codigo}.jpg"


def atualizar(todas: bool = False) -> int:
    dados = yaml.safe_load(ARQ_BANCO.read_text(encoding="utf-8")) or {}
    itens = dados.get("imagens", []) or []
    sessao = requests.Session()
    sessao.headers["User-Agent"] = AGENTE
    erros = 0
    for item in itens:
        destino = item.get("arquivo") or nome_arquivo(item)
        ja_baixada = item.get("arquivo") and (RAIZ / destino).exists()
        if not todas and ja_baixada and "atribuicao" in item:
            continue
        try:
            info = dados_commons(sessao, item["origem"])
            if not todas and ja_baixada:  # só atualiza autor/licença (registro antigo)
                item.update({k: info[k] for k in ("autor", "atribuicao", "licenca", "licenca_url")})
                print(f"metadados {destino}")
                continue
            if not LIVRES.search(info["licenca"]):
                item["recusada"] = f"licença não livre: {info['licenca']}"
                print(f"RECUSADA {item['origem']}: {info['licenca']}")
                continue
            r = pedir(sessao, info["url"], timeout=60)
            img = recortar(r.content, float(item.get("foco", 0.5)))
            (RAIZ / destino).parent.mkdir(parents=True, exist_ok=True)
            img.save(RAIZ / destino, "JPEG", quality=80, optimize=True, progressive=True)
            item.update({"arquivo": destino, "autor": info["autor"], "atribuicao": info["atribuicao"], "licenca": info["licenca"],
                         "licenca_url": info["licenca_url"], "origem": info["pagina"],
                         "acervo": "Wikimedia Commons", "alterada": "recortada e reduzida"})
            item.pop("recusada", None)
            print(f"ok {destino} ({info['licenca']}, {info['autor'][:40]})")
        except Exception as e:  # uma foto com problema não impede as outras
            erros += 1
            print(f"ERRO {item.get('origem')}: {e}")
        time.sleep(1.5)
    dados["imagens"] = itens
    ARQ_BANCO.write_text(CABECALHO + yaml.safe_dump(dados, allow_unicode=True, sort_keys=False, width=200),
                         encoding="utf-8")
    return 1 if erros else 0


if __name__ == "__main__":
    sys.exit(atualizar("--todas" in sys.argv))
