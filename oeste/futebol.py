"""Seção Futebol: notícias de Corinthians, Palmeiras, São Paulo e Santos na imprensa esportiva
(ge, Lance, UOL e Estadão), mescladas e sem repetidas; jogos vêm dos sites oficiais dos clubes.

Uso:  python -m oeste.futebol              (coleta e grava data/futebol.json)
      python -m oeste.futebol --rascunho   (copia a coleta para conteudo/futebol.json,
                                            que só vai ao ar depois do Merge do PR do dia)

Como no resto do site, só guardamos título, um trecho curto e o link: a matéria
completa fica no site do veículo. O robots.txt de cada site é respeitado.
"""
from __future__ import annotations

import argparse
import logging
import re
import sys
from urllib.parse import urlsplit
from datetime import datetime, timedelta

from .collect import id_da_noticia, ler_html, ler_rss, ler_wordpress, mesma_noticia, normalizar_link
from .fetch import Bloqueado, Navegador
from .jogos import do_clube, e_resultado, ler_jogos
from .util import (
    PASTA_DADOS, PASTA_POSTS, PASTA_RASCUNHOS, RAIZ, agora, carregar_yaml, config_site, encurtar,
    fuso, gravar_json, ler_json, normalizar,
)

log = logging.getLogger("futebol")

ARQ_DADOS = PASTA_DADOS.parent / "futebol.json"        # coleta (não vai ao ar sozinha)
ARQ_PUBLICADO = PASTA_POSTS.parent / "futebol.json"    # versão aprovada, usada pelo site
LEITORES = {"rss": lambda f, r, fz: ler_rss(f, r.content, fz),
            "wordpress": lambda f, r, fz: ler_wordpress(f, r.content, fz),
            "html": lambda f, r, fz: ler_html(f, r.text, fz)}


def config_futebol() -> dict:
    return carregar_yaml(RAIZ / "config" / "futebol.yaml")


def max_por_clube(cfg: dict | None = None) -> int:
    """Quantas notícias cada clube mostra (as mais recentes), para nenhum time dominar a seção."""
    cfg = config_futebol() if cfg is None else cfg
    return max(int(cfg.get("max_por_clube", 2)), 1)


def _quando(n: dict) -> str:
    return n.get("publicado_em") or n["visto_em"]


def _palavras(titulo: str) -> set[str]:
    # só o começo de cada palavra: "renova"/"renovam", "patrocinador"/"patrocinadora" contam iguais
    return {p[:6] for p in re.findall(r"[a-z0-9]+", normalizar(titulo)) if len(p) > 3}


def repetida(a: dict, b: dict) -> bool:
    """Mesmo link, ou o mesmo assunto contado por veículos diferentes (títulos muito parecidos)."""
    if normalizar_link(a["link"]) == normalizar_link(b["link"]):
        return True
    if mesma_noticia(a["titulo"], b["titulo"]):
        return True
    pa, pb = _palavras(a["titulo"]), _palavras(b["titulo"])
    comuns = len(pa & pb)
    menor = min(len(pa), len(pb)) or 1
    return (comuns >= 3 and comuns / menor >= 0.75) or (comuns >= 4 and comuns / menor >= 0.6)


def fala_do_clube(item: dict, clube: dict) -> bool:
    texto = normalizar(f"{item['titulo']} {item.get('resumo', '')}")
    termos = clube.get("termos_noticia") or clube.get("apelidos") or [clube["nome"]]
    return any(re.search(rf"\b{re.escape(normalizar(t))}\b", texto) for t in termos)


def ler_clube(clube: dict, navegador, fz) -> tuple[list[dict], str]:
    """Lê TODAS as fontes do clube (ge, Lance, UOL, Estadão...) e junta as notícias.

    Fonte bloqueada pelo robots.txt ou fora do ar é pulada: as outras continuam valendo.
    Fontes gerais (so_com_clube: true) só entram com notícias que citam o clube.
    """
    itens, partes = [], []
    for fonte in clube.get("fontes", []):
        veiculo = fonte.get("veiculo") or urlsplit(fonte["url"]).netloc.removeprefix("www.")
        fonte = {"nome": veiculo, "id": clube["id"], **fonte}
        try:
            resposta = navegador.baixar(fonte["url"])
            lidos = LEITORES[fonte["tipo"]](fonte, resposta, fz)
        except Bloqueado:
            partes.append(f"{veiculo}: bloqueada pelo robots.txt")
            continue
        except Exception as e:  # segue com as outras fontes
            partes.append(f"{veiculo}: erro {e}")
            continue
        if fonte["tipo"] == "html":  # só matérias do próprio veículo (fora placares, vídeos de outros sites)
            casa = urlsplit(fonte["url"]).netloc.removeprefix("www.")
            lidos = [i for i in lidos if urlsplit(i["link"]).netloc.removeprefix("www.") == casa]
        if fonte.get("data_na_url"):  # a URL só tem o dia, não a hora
            for i in lidos:
                i["so_dia"] = True
        if fonte.get("max_itens"):
            lidos = lidos[: int(fonte["max_itens"])]
        if fonte.get("so_com_clube"):
            lidos = [i for i in lidos if fala_do_clube(i, clube)]
        for i in lidos:
            i["fonte"] = veiculo
        itens += lidos
        partes.append(f"{veiculo}: {len(lidos)}")
    return itens, "; ".join(partes) or "sem fontes"


def filtrar(itens: list[dict], cfg: dict, momento: datetime, anteriores: list[dict],
            memoria: dict | None = None) -> list[dict]:
    """Junta as notícias lidas com as da rodada anterior, tira repetidas e devolve as mais recentes.

    memoria (link -> quando apareceu e veículo) guarda TODAS as notícias já vistas, não só as
    que foram ao ar, para que uma notícia sem data não pareça nova a cada coleta.
    """
    memoria = {} if memoria is None else memoria
    ignorar = [normalizar(t) for t in cfg.get("ignorar_termos", [])]
    tamanho = min(int(cfg.get("tamanho_trecho", 240)), 400)
    limite = momento - timedelta(days=int(cfg.get("idade_maxima_dias", 10)))
    vistos = {normalizar_link(n["link"]): n for n in anteriores}
    veiculos_antes = {m.get("fonte") for m in memoria.values()} | {n.get("fonte") for n in anteriores}

    novas = []
    for item in itens:
        titulo_norm = normalizar(item["titulo"])
        if any(re.search(rf"\b{re.escape(t)}\b", titulo_norm) for t in ignorar):
            continue
        chave = normalizar_link(item["link"])
        antiga = vistos.pop(chave, None) or memoria.get(chave)
        publicado = item.get("publicado")
        if publicado and item.get("so_dia") and publicado.date() >= momento.date():
            publicado = None  # notícia de hoje sem hora: vale a hora em que apareceu
        visto = momento
        if not publicado and antiga is None and item.get("fonte") and item["fonte"] not in veiculos_antes:
            # primeira leitura de um veículo sem data: não dá para saber a hora, conta como mais antiga
            visto = momento - timedelta(hours=12)
        memoria.setdefault(chave, {"visto_em": (antiga or {}).get("visto_em") or visto.isoformat(timespec="seconds"),
                                   "fonte": item.get("fonte", "")})
        novas.append({
            "id": id_da_noticia(item["link"]),
            "titulo": item["titulo"],
            "link": item["link"],
            "fonte": item.get("fonte") or (antiga or {}).get("fonte", ""),
            "resumo": encurtar(item.get("resumo", ""), tamanho),
            "publicado_em": publicado.isoformat() if publicado else (antiga or {}).get("publicado_em"),
            # páginas HTML não trazem data: guardamos quando a notícia apareceu pela primeira vez
            "visto_em": (antiga or {}).get("visto_em") or visto.isoformat(timespec="seconds"),
        })
    # notícias da rodada anterior que saíram da capa do clube continuam até ficarem velhas
    # (as que não têm veículo são da época dos sites oficiais e saem)
    todas = novas + [n for n in vistos.values() if n.get("fonte")]
    todas = [n for n in todas if datetime.fromisoformat(_quando(n)) >= limite]
    for chave in [k for k, m in memoria.items() if datetime.fromisoformat(m["visto_em"]) < limite]:
        del memoria[chave]
    todas.sort(key=_quando, reverse=True)
    # a mesma notícia em vários veículos aparece uma vez só (fica a mais recente)
    unicas = []
    for n in todas:
        if not any(repetida(n, u) for u in unicas):
            unicas.append(n)
    return unicas[: max_por_clube(cfg)]


def ler_partidas(clube: dict, navegador, momento: datetime, anteriores: list[dict]) -> tuple[list[dict], str]:
    """Jogos do clube nas páginas de agenda/calendário configuradas (mantém os anteriores se o site cair)."""
    apelidos = clube.get("apelidos") or [clube["nome"]]
    jogos, problemas = {}, []
    for url in clube.get("jogos", []):
        try:
            achados = ler_jogos(navegador.baixar(url).text, momento, url)
        except Bloqueado:
            problemas.append(f"{url}: bloqueada pelo robots.txt")
            continue
        except Exception as e:
            problemas.append(f"{url}: erro {e}")
            continue
        for j in achados:
            if do_clube(j, apelidos):
                chave = (j["data"][:10], normalizar(j["mandante"]), normalizar(j["visitante"]))
                # a mesma partida pode aparecer na home e no calendário: fica a versão com placar
                if chave not in jogos or (j["placar_mandante"] is not None and jogos[chave]["placar_mandante"] is None):
                    jogos[chave] = j
    if not jogos and problemas:
        return anteriores, "; ".join(problemas)
    lista = sorted(jogos.values(), key=lambda j: j["data"])
    return lista, f"{len(lista)} jogo(s)" + (f" ({'; '.join(problemas)})" if problemas else "")


def resumo_jogos(jogos: list[dict], noticias: list[dict], momento: datetime) -> dict:
    """Próximos 3 jogos e o último resultado (do calendário ou, se não houver placar, das notícias)."""
    corte = (momento - timedelta(hours=3)).isoformat()
    proximos = [j for j in jogos if j["data"] >= corte][:3]
    com_placar = [j for j in jogos if j["placar_mandante"] is not None and j["placar_visitante"] is not None
                  and j["data"] < momento.isoformat()]
    resultado = None
    if com_placar:
        j = com_placar[-1]
        resultado = {"texto": f"{j['mandante']} {j['placar_mandante']} x {j['placar_visitante']} {j['visitante']}",
                     "competicao": j["competicao"], "data": j["data"], "link": j["fonte"]}
    noticia = next((n for n in noticias if e_resultado(n["titulo"])), None)
    if noticia and (resultado is None or _quando(noticia)[:10] > resultado["data"][:10]):
        resultado = {"texto": noticia["titulo"], "competicao": "", "data": _quando(noticia), "link": noticia["link"]}
    return {"proximos_jogos": proximos, "ultimo_resultado": resultado}


def coletar(navegador: Navegador | None = None, momento: datetime | None = None,
            cfg: dict | None = None) -> dict:
    site = config_site()
    fz = fuso(site)
    cfg = cfg or config_futebol()
    momento = momento or agora(site)
    navegador = navegador or Navegador()
    anterior = {c["id"]: c for c in ler_json(ARQ_DADOS, {}).get("clubes", [])}

    clubes = []
    for clube in cfg.get("clubes", []):
        if not clube.get("ativo", True):
            continue
        log.info("Lendo %s...", clube["nome"])
        itens, status = ler_clube(clube, navegador, fz)
        antes = anterior.get(clube["id"], {}).get("noticias", [])
        memoria = dict(anterior.get(clube["id"], {}).get("memoria", {}))
        noticias = filtrar(itens, cfg, momento, antes, memoria)
        jogos, status_jogos = ler_partidas(clube, navegador, momento, anterior.get(clube["id"], {}).get("jogos", []))
        clubes.append({"id": clube["id"], "nome": clube["nome"], "site": clube["site"],
                       "calendario": clube.get("calendario", clube["site"]),
                       "status": status, "status_jogos": status_jogos, "noticias": noticias, "memoria": memoria,
                       "jogos": jogos, **resumo_jogos(jogos, noticias, momento)})
    dados = {"atualizado_em": momento.isoformat(timespec="seconds"), "clubes": clubes}
    gravar_json(ARQ_DADOS, dados)
    return dados


def preparar_rascunho(momento: datetime | None = None) -> dict:
    """Copia a coleta para conteudo/futebol.json (entra no PR do dia) e lista na revisão."""
    momento = momento or agora()
    dados = ler_json(ARQ_DADOS, {})
    if not dados.get("clubes"):
        return {}
    gravar_json(ARQ_PUBLICADO, dados)
    linhas = ["", "## ⚽ Futebol (ge, Lance, UOL e Estadão)", ""]
    for c in dados["clubes"]:
        linhas.append(f"**{c['nome']}** — {len(c['noticias'])} notícia(s)")
        for j in c.get("proximos_jogos", []):
            linhas.append(f"- Próximo jogo: {j['mandante']} x {j['visitante']} em {j['data'][8:10]}/{j['data'][5:7]}"
                          f" {j['data'][11:16] if j['hora_definida'] else ''} {j['competicao']} {j['local']}".rstrip())
        if c.get("ultimo_resultado"):
            linhas.append(f"- Último resultado: {c['ultimo_resultado']['texto']}")
        linhas += [f"- [{n['titulo']}]({n['link']}) ({n.get('fonte', '')})" for n in c["noticias"]]
        if not c["noticias"]:
            linhas.append(f"- (nada coletado: {c['status']})")
        linhas.append("")
    pasta = PASTA_RASCUNHOS / momento.date().isoformat()
    pasta.mkdir(parents=True, exist_ok=True)
    with open(pasta / "revisao.md", "a", encoding="utf-8") as f:
        f.write("\n".join(linhas) + "\n")
    return dados


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    p = argparse.ArgumentParser()
    p.add_argument("--rascunho", action="store_true", help="prepara a versão do PR do dia")
    if p.parse_args().rascunho:
        dados = preparar_rascunho()
        print(f"Futebol no rascunho: {sum(len(c['noticias']) for c in dados.get('clubes', []))} notícia(s)")
        return 0
    dados = coletar()
    for c in dados["clubes"]:
        print(f"  {c['id']}: {c['status']} -> {len(c['noticias'])} na página | jogos: {c['status_jogos']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
