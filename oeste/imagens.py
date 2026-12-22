"""Imagem de cada notícia, só de fontes liberadas.

Ordem de escolha:
  1. Foto da própria prefeitura, quando a notícia veio do site dela e os termos de uso do site
     permitem a reprodução (lista em config/imagens.yaml → prefeituras). Crédito: "Foto: Prefeitura de X".
  2. Banco próprio (config/imagens-banco.yaml): fotos de licença livre do Wikimedia Commons,
     escolhidas pelo tema da notícia (saúde, educação, trânsito...) e, se houver, pela cidade.
     Modalidade esportiva sem foto própria usa o tema reserva (config/imagens.yaml → tema_reserva).
     Aparecem como "Imagem ilustrativa", com autor e licença. Sem tema, só uma vista neutra da
     cidade (foto marcada apenas como "cidade"); nunca a foto de outro assunto.
  3. Arte padrão da marca (grafite + coral), uma por editoria.

A escolha é fixa para cada notícia (não muda de um build para outro) e roda pelas fotos do
tema na ordem das notícias, para que notícias vizinhas não repitam a mesma imagem.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from .util import RAIZ, carregar_yaml, normalizar

ARQ_CONFIG = RAIZ / "config" / "imagens.yaml"
ARQ_BANCO = RAIZ / "config" / "imagens-banco.yaml"
PASTA_PADRAO = "static/imagens/padrao"
RECENTES = 8  # quantas fotos usadas por último ficam de fora da próxima escolha


def config() -> dict:
    return carregar_yaml(ARQ_CONFIG) if ARQ_CONFIG.exists() else {}


def banco() -> list[dict]:
    """Imagens do banco que já estão baixadas em static/ (as que só estão na lista ficam de fora)."""
    if not ARQ_BANCO.exists():
        return []
    itens = carregar_yaml(ARQ_BANCO).get("imagens", []) or []
    return [i for i in itens if i.get("arquivo") and (RAIZ / i["arquivo"]).exists()]


def _tem(termo: str, texto: str) -> bool:
    return re.search(rf"(?<![a-z0-9]){re.escape(termo)}(?![a-z0-9])", texto) is not None


# Nome de bairro ou de lugar no texto ("Parque Imperial", "Jardim Tupã", "Vila Boa Vista") não diz
# do que a notícia trata: sem isto, "remédios em UBSs do Parque Imperial" virava tema "parque" (mata).
_NOME_DE_LUGAR = re.compile(
    r"\b(?:Parque|Jardim|Jd\.|Vila|Recanto|Chácara|Chacara|Residencial|Conjunto|Bosque|Horto|Lago)"
    r"(?:\s+(?:d[aoe]s?|e)\b)?(?:\s+[A-ZÁÂÃÉÊÍÓÔÕÚÇ][\wÀ-ÿ'-]*)+")


def sem_nomes_de_lugar(texto: str) -> str:
    return _NOME_DE_LUGAR.sub(" ", texto)


def tema_da_noticia(titulo: str, texto: str, editoria: str, cfg: dict | None = None) -> str | None:
    """Tema da foto: 1) primeiro tema (na ordem de config/imagens.yaml) cujas palavras aparecem no
    título; 2) o tema da editoria (vagas, cursos, eventos, política); 3) palavras no texto. Nomes de
    bairro e de lugar não contam (um "Parque Imperial" não faz a notícia ser sobre parque)."""
    cfg = cfg if cfg is not None else config()
    temas = cfg.get("temas", {})

    def procurar(alvo: str) -> str | None:
        for tema, palavras in temas.items():
            if any(_tem(normalizar(p), alvo) for p in palavras):
                return tema
        return None

    titulo = sem_nomes_de_lugar(titulo)
    return (procurar(normalizar(titulo)) or cfg.get("tema_por_editoria", {}).get(editoria)
            or procurar(normalizar(f"{titulo} {sem_nomes_de_lugar(texto)}")))


def _ordem(chave: str, itens: list[dict]) -> list[dict]:
    """Embaralha o grupo de forma fixa (o mesmo grupo sempre na mesma ordem)."""
    return sorted(itens, key=lambda i: hashlib.sha1(f"{chave}|{i['arquivo']}".encode()).hexdigest())


def credito_banco(img: dict) -> dict:
    return {
        "tipo": "banco",
        "src": img["arquivo"],
        "alt": img.get("descricao", ""),
        "ilustrativa": True,
        "autor": img.get("autor", ""),
        "atribuicao": img.get("atribuicao", ""),
        "licenca": img.get("licenca", ""),
        "licenca_url": img.get("licenca_url", ""),
        "origem": img.get("origem", ""),
        "acervo": img.get("acervo", "Wikimedia Commons"),
    }


def arte_padrao(editoria_slug: str) -> dict:
    nome = editoria_slug if (RAIZ / PASTA_PADRAO / f"{editoria_slug}.svg").exists() else "geral"
    return {"tipo": "padrao", "src": f"{PASTA_PADRAO}/{nome}.svg", "alt": "", "ilustrativa": False}


class Escolhedor:
    """Escolhe a imagem de cada notícia. Chame na ordem das notícias (da mais antiga para a mais nova)."""

    def __init__(self, cfg: dict | None = None, itens_banco: list[dict] | None = None,
                 fotos_fontes: dict[str, str] | None = None):
        self.cfg = cfg if cfg is not None else config()
        self.banco = itens_banco if itens_banco is not None else banco()
        self.fotos = fotos_fontes if fotos_fontes is not None else fotos_das_fontes()
        self.prefeituras = {nome: dados for nome, dados in (self.cfg.get("prefeituras") or {}).items()
                            if dados.get("liberado")}
        self.contador: dict[str, int] = {}
        self.recentes: list[str] = []  # últimas fotos usadas: notícias vizinhas não repetem

    def _do_grupo(self, chave: str, itens: list[dict], repetir: bool = False) -> dict | None:
        if not itens:
            return None
        n = self.contador.get(chave, 0)
        ordem = _ordem(chave, itens)
        for passo in range(len(ordem)):
            img = ordem[(n + passo) % len(ordem)]
            if repetir or img["arquivo"] not in self.recentes:
                self.contador[chave] = n + passo + 1
                self.recentes = (self.recentes + [img["arquivo"]])[-RECENTES:]
                return img
        return None

    def _primeira(self, grupos: list[tuple[str, list[dict]]]) -> dict | None:
        """Primeira foto dos grupos (na ordem) que não foi usada há pouco; se todas foram, repete."""
        for repetir in (False, True):
            for chave, itens in grupos:
                img = self._do_grupo(chave, itens, repetir)
                if img:
                    return img
        return None

    def foto_fonte(self, fontes: list[dict]) -> dict | None:
        for f in fontes:
            pref = self.prefeituras.get(f.get("nome", ""))
            foto = self.fotos.get(_chave_link(f.get("url", "")))
            if pref and foto:
                return {"tipo": "fonte", "src": foto, "alt": "", "ilustrativa": False,
                        "credito": pref.get("credito") or f"Foto: {f['nome']}", "origem": f["url"]}
        return None

    def para_noticia(self, n: dict, editoria_slug: str) -> dict:
        foto = self.foto_fonte(n.get("fontes", []))
        if foto:
            return foto
        tema = tema_da_noticia(n["titulo"], n.get("texto", ""), editoria_slug, self.cfg)
        cidades = n.get("cidades", [])
        do_tema, da_cidade = [], []
        if tema:
            for c in cidades:
                do_tema.append((f"{tema}|{c}", [i for i in self.banco if tema in i.get("temas", []) and i.get("cidade") == c]))
        geral = [(tema, [i for i in self.banco if tema in i.get("temas", []) and not i.get("cidade")])] if tema else []
        # modalidade sem foto própria (ex.: futebol): fotos gerais do tema reserva (esporte), que não
        # têm outra modalidade; assim uma final de futebol nunca leva foto de bicicleta
        reserva = (self.cfg.get("tema_reserva") or {}).get(tema)
        if reserva:
            geral.append((reserva, [i for i in self.banco if reserva in i.get("temas", []) and not i.get("cidade")]))
        # sem foto do tema: uma vista neutra da cidade. Foto da cidade que mostra outra coisa (mata,
        # borboletário, estação de trem) só vai para notícia daquele tema, nunca para qualquer uma;
        # sem vista neutra, fica o fundo escuro da marca (no site, no carrossel e no vídeo)
        for c in cidades:
            da_cidade.append((f"cidade|{c}", [i for i in self.banco if i.get("temas") == ["cidade"] and i.get("cidade") == c]))
        # temas genéricos demais (ex.: política → urna) ficam atrás da foto da cidade
        if tema in (self.cfg.get("temas_depois_da_cidade") or []):
            grupos = do_tema + da_cidade + geral
        else:
            grupos = do_tema + geral + da_cidade
        img = self._primeira(grupos)
        return credito_banco(img) if img else arte_padrao(editoria_slug)



def _chave_link(url: str) -> str:
    return re.sub(r"^https?://(www\.)?", "", url.strip().lower()).rstrip("/")


def fotos_das_fontes(pasta: Path | None = None) -> dict[str, str]:
    """Endereço da foto de cada notícia coletada (campo "imagem" dos dados), por link."""
    from . import util
    pasta = pasta or util.PASTA_DADOS
    fotos = {}
    if not pasta.exists():
        return fotos
    for arq in sorted(pasta.glob("*.json")):
        try:
            dados = json.loads(arq.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(dados, list):
            continue
        for n in dados:
            if isinstance(n, dict) and str(n.get("imagem", "")).startswith("https://") and n.get("link"):
                fotos[_chave_link(n["link"])] = n["imagem"]
    return fotos


def conferir(dia: str) -> list[dict]:
    """Foto que cada notícia do resumo AAAA-MM-DD vai receber, para a revisão diária (22/12/2026):
    mostra o tema achado e se caiu em foto genérica (vista da cidade ou arte da marca)."""
    from . import build
    from .util import PASTA_POSTS
    caminho = PASTA_POSTS / f"{dia}.md"
    post = build.ler_post(caminho)
    escolhedor = Escolhedor()
    por_arquivo = {i["arquivo"]: i for i in escolhedor.banco}
    linhas = []
    for n in build.extrair_noticias(caminho, post):
        ed = build.slug(n["editoria"])
        img = escolhedor.para_noticia(n, ed)
        tema = tema_da_noticia(n["titulo"], n.get("texto", ""), ed, escolhedor.cfg)
        item = por_arquivo.get(img.get("src"), {})
        tem_foto_do_tema = bool(tema) and tema in item.get("temas", [])
        linhas.append({"titulo": n["titulo"], "tema": tema, "foto": item.get("descricao") or img.get("tipo"),
                       "arquivo": img.get("src"), "generica": not tem_foto_do_tema and img.get("tipo") != "fonte"})
    return linhas


if __name__ == "__main__":
    import sys
    if len(sys.argv) == 3 and sys.argv[1] == "conferir":
        for l in conferir(sys.argv[2]):
            aviso = "  <-- SEM FOTO DO ASSUNTO" if l["generica"] else ""
            print(f"[{l['tema'] or 'sem tema'}] {l['titulo']} -> {l['foto']}{aviso}")
    else:
        print("uso: python -m oeste.imagens conferir AAAA-MM-DD")
