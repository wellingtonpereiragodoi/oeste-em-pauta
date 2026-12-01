"""Leitura de próximos jogos e resultados nas páginas oficiais dos clubes.

Os sites mostram cada partida num "cartão" com data, hora, times (em texto ou no
texto alternativo do escudo), separados por "x", e o placar quando o jogo já
aconteceu. Em vez de depender do HTML exato de cada clube (que muda), o leitor
procura, para cada data na página, o menor bloco que contém um confronto "A x B"
e só uma data, e tira dele os dados da partida.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta

from bs4 import BeautifulSoup, NavigableString, Tag

from .util import normalizar

DATA = re.compile(r"(?<![\d/])(\d{1,2})/(\d{1,2})(?:/(\d{4}))?(?![\d/])")
HORA = re.compile(r"(?<![\d/])(\d{1,2})[hH:](\d{2})(?!\d)")
SEPARADORES = {"x", "vs", "vs.", "×"}
CONFRONTO = re.compile(r"^(?P<a>[^\d]{2,40}?)\s+(?:(?P<pa>\d+)\s*)?[xX×]\s*(?:(?P<pb>\d+)\s+)?(?P<b>[^\d]{2,40})$")
COMPETICAO = re.compile(
    r"brasileir|copa|paulista|libertadores|sul-americana|sudamericana|intercontinental|copinha|"
    r"supercopa|serie [abcd]\b|recopa|mundial|amistoso"
)
DIAS = r"(domingo|segunda|terca|quarta|quinta|sexta|sabado)(-feira)?"
NAO_E_LOCAL = re.compile(
    r"ingresso|pagina do jogo|saiba mais|proxim|contagem|calendario|transmiss|rodada|fase|final|"
    r"semifinal|quartas|oitavas|ao vivo|assista|compre|socio|veja|confira|^" + DIAS + "$"
)
IGNORAR_TAGS = {"script", "style", "noscript", "template", "svg", "head"}


def _tokens(no: Tag) -> list[str]:
    """Textos do bloco, em ordem, incluindo o texto alternativo das imagens (escudos)."""
    saida = []
    for d in no.descendants:
        if isinstance(d, NavigableString):
            if d.parent and d.parent.name in IGNORAR_TAGS or type(d) is not NavigableString:
                continue
            t = re.sub(r"\s+", " ", str(d)).strip()
            if t:
                saida.append(t)
        elif isinstance(d, Tag) and d.name == "img" and (d.get("alt") or "").strip():
            saida.append(d["alt"].strip())
    return saida


def _nome_valido(t: str) -> bool:
    n = normalizar(t)
    return (2 <= len(t) <= 40 and len(t.split()) <= 4 and not re.search(r"[:?!,;\"“”]", t) and re.search(r"[a-z]", n) is not None and not DATA.search(t)
            and not HORA.search(t) and not COMPETICAO.search(n) and not re.search(DIAS, n)
            and "proximo" not in n and "jogo" not in n)


def _confronto(toks: list[str]) -> tuple[str, str, int | None, int | None] | None:
    for j, t in enumerate(toks):
        m = CONFRONTO.match(t)
        if m and _nome_valido(m["a"]) and _nome_valido(m["b"]):
            pa, pb = m["pa"], m["pb"]
            return m["a"].strip(), m["b"].strip(), int(pa) if pa else None, int(pb) if pb else None
        if t.lower() not in SEPARADORES:
            continue
        a = b = pa = pb = None
        for k in range(j - 1, max(j - 4, -1), -1):  # para trás: [placar] e time da casa
            if toks[k].isdigit() and pa is None and a is None:
                pa = int(toks[k])
            elif _nome_valido(toks[k]):
                a = toks[k]
                break
        for k in range(j + 1, min(j + 4, len(toks))):  # para frente: [placar] e visitante
            if toks[k].isdigit() and pb is None and b is None:
                pb = int(toks[k])
            elif _nome_valido(toks[k]):
                b = toks[k]
                break
        if a and b:
            return a, b, pa, pb
    return None


def _tem_separador(toks: list[str]) -> bool:
    return any(t.lower() in SEPARADORES or CONFRONTO.match(t) for t in toks)


def _limpar_competicao(t: str) -> str:
    t = DATA.sub("", HORA.sub("", t))
    t = re.sub(r"(?i)pr[oó]ximo jogo|\((\w|-)+\)", "", t)
    t = re.sub(r"(?i)\b(domingo|segunda|ter[cç]a|quarta|quinta|sexta|s[aá]bado)(-feira)?\b", "", t)
    return re.sub(r"\s*[|·–-]\s*$|^\s*[|·–-]\s*", "", re.sub(r"(\s*[|·–-]\s*)+", " | ", t)).strip(" |-")


def _data(m: re.Match, hora: re.Match | None, momento: datetime) -> datetime:
    dia, mes = int(m[1]), int(m[2])
    ano = int(m[3]) if m[3] else momento.year
    h, mi = (int(hora[1]), int(hora[2])) if hora else (0, 0)
    dt = datetime(ano, mes, dia, h, mi, tzinfo=momento.tzinfo)
    if not m[3]:  # "02/12" sem ano: o jogo mais próximo de hoje
        if dt < momento - timedelta(days=180):
            dt = dt.replace(year=ano + 1)
        elif dt > momento + timedelta(days=180):
            dt = dt.replace(year=ano - 1)
    return dt


def ler_jogos(html: str, momento: datetime, url: str = "") -> list[dict]:
    sopa = BeautifulSoup(html, "html.parser")
    for tag in sopa.find_all(list(IGNORAR_TAGS)):
        tag.decompose()
    jogos, vistos = [], set()
    for texto in sopa.find_all(string=DATA):
        no = texto.parent
        while isinstance(no, Tag) and no.name not in ("body", "html", "[document]"):
            toks = _tokens(no)
            if _tem_separador(toks):
                break
            no = no.parent
        else:
            continue
        datas = {m.group(0) for t in toks for m in DATA.finditer(t)}
        if len({d.split("/")[0] + "/" + d.split("/")[1] for d in datas}) != 1:
            continue  # bloco grande demais (lista inteira): não dá para saber qual data é de qual jogo
        confronto = _confronto(toks)
        if not confronto:
            continue
        i_data = next(i for i, t in enumerate(toks) if DATA.search(t))
        m_data = DATA.search(toks[i_data])
        m_hora = next((h for t in toks[i_data:i_data + 3] for h in [HORA.search(DATA.sub("", t))] if h), None)
        quando = _data(m_data, m_hora, momento)
        mandante, visitante, pa, pb = confronto
        if m_hora is None and pa is None:
            continue  # sem hora nem placar, provavelmente é a data de uma notícia ("Time x Time: onde assistir")
        chave = (quando.date(), normalizar(mandante), normalizar(visitante))
        if chave in vistos:
            continue
        vistos.add(chave)
        competicao = next((_limpar_competicao(t) for t in toks if COMPETICAO.search(normalizar(t))), "")
        nomes = {normalizar(mandante), normalizar(visitante)}
        local = next((t for t in toks[i_data + 1:]
                      if 3 <= len(t) <= 40 and not re.search(r"\d", t) and t.lower() not in SEPARADORES
                      and normalizar(t) not in nomes and not COMPETICAO.search(normalizar(t))
                      and not NAO_E_LOCAL.search(normalizar(t))), "")
        jogos.append({
            "data": quando.isoformat(), "hora_definida": m_hora is not None,
            "mandante": mandante, "visitante": visitante,
            "placar_mandante": pa, "placar_visitante": pb,
            "competicao": competicao, "local": local, "fonte": url,
        })
    return jogos


RESULTADO_TITULO = re.compile(
    r"\b(vence|venceu|bate|goleia|derrota|supera|empata|empatou|perde|perdeu|vira|elimina)\b.*\b\d+ a \d+\b"
    r"|\b(empata|empatou) (com|sem gols)\b"
)


def e_resultado(titulo: str) -> bool:
    """Título de notícia que conta o resultado de um jogo ("São Paulo vence o Remo por 3 a 1")."""
    return RESULTADO_TITULO.search(normalizar(titulo)) is not None


def do_clube(jogo: dict, apelidos: list[str]) -> bool:
    times = normalizar(f"{jogo['mandante']} | {jogo['visitante']}")
    return any(normalizar(a) in times for a in apelidos)
