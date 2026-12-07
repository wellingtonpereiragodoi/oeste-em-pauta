"""Gera os rascunhos do dia: post do site, newsletter, roteiro de TikTok e carrossel de Instagram.

Uso:  python -m oeste.draft            (usa o Gemini se houver GEMINI_API_KEY)
      python -m oeste.draft --sem-ia   (só organiza as manchetes, sem IA)

Nada aqui é publicado direto: os arquivos vão para um Pull Request no GitHub
e só entram no site depois que o editor aprova (Merge).
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
from datetime import datetime, timedelta

from . import materia as materias
from . import tempo
from .classify import EDITORIAS, POLICIAL
from .gemini import ErroGemini
from .ia import gerar as gerar_ia
from .ia import gerar_json
from .util import (
    PASTA_DADOS, PASTA_POSTS, PASTA_RASCUNHOS, agora, config_fontes, config_site, encurtar, gravar_json, ler_json,
)

log = logging.getLogger("rascunho")

ORDEM_EDITORIAS = ["politica", "empregos", "cursos", "eventos", "geral"]
MAX_NOTICIAS = 45
ARQ_OFERECIDAS = PASTA_DADOS.parent / "oferecidas.json"  # notícias já enviadas a um rascunho
MAX_GERAL = 12           # notícias "gerais" (esporte, obras, serviços) no máximo por dia
IDADE_MAXIMA_HORAS = 72  # não resumir notícia publicada há mais de 3 dias

MESES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto",
         "setembro", "outubro", "novembro", "dezembro"]

REGRAS = """
Você é editor do site "{nome}", que resume as notícias da Região Oeste da Grande São Paulo.
Escreva em português do Brasil, tom jornalístico, claro e neutro, para o morador comum.

REGRAS OBRIGATÓRIAS
1. Escreva SEMPRE com suas próprias palavras. Nunca copie frases das fontes. Cada notícia
   vira 1 ou 2 frases curtas (no máximo 45 palavras).
2. Use SOMENTE as informações fornecidas abaixo. Não invente números, datas, nomes, horários
   ou locais. Se a informação for vaga, seja vago também.
3. O site NÃO publica notícias policiais: ignore crimes, prisões, ocorrências, operações
   policiais e investigações. NÃO escreva nomes de suspeitos, vítimas ou de qualquer menor de idade.
4. Política: neutralidade total. Descreva o fato, sem opinião, sem adjetivos de valor e sem
   favorecer partido ou político.
5. Empregos e cursos: destaque quantidade de vagas, prazos e como se inscrever, se informado.
   Notícias com cidade "Estado de SP" valem para o estado todo: diga isso no texto e só
   inclua as que interessam a quem mora na região (cursos gratuitos, vestibulinho, vagas).
   Eventos (teatro, shows, cinema, festivais, exposições, festas populares e artistas ou
   celebridades que vão se apresentar na região): destaque data, local e se é gratuito, se
   informado. Esporte, obras e serviços ficam em "geral".
6. Ignore notícias que não sejam de interesse da região ou que sejam só propaganda.
7. Refira-se às notícias pelo campo "id" exatamente como fornecido. NÃO escreva links.
8. Em "alertas", liste o que o editor humano deve conferir antes de publicar (ex.: notícia
   sensível, informação que pode estar desatualizada, possível duplicidade).

Responda APENAS com um JSON neste formato:
{{
  "titulo": "título do resumo do dia (até 80 caracteres)",
  "descricao": "uma frase de até 160 caracteres para o Google e redes sociais",
  "abertura": "2 ou 3 frases apresentando os destaques do dia",
  "secoes": [
    {{"editoria": "politica|empregos|cursos|eventos|geral",
      "itens": [{{"id": "id da notícia", "titulo": "título reescrito", "texto": "1-2 frases"}}]}}
  ],
  "newsletter_assunto": "assunto do e-mail (até 60 caracteres, sem emoji)",
  "newsletter_abertura": "2 frases de abertura da newsletter, tom próximo",
  "tiktok_roteiro": "roteiro de vídeo de 45 a 60 segundos: gancho inicial, 3 a 5 notícias, chamada final para seguir o perfil",
  "instagram_slides": ["texto curto do slide 1 (capa)", "slide 2", "..."],
  "instagram_legenda": "legenda com as fontes citadas pelo nome e 5 a 8 hashtags regionais",
  "alertas": ["..."]
}}
Instagram no formato fixo "Resumo do Dia" (carrossel de 5 a 7 slides): slide 1 é a capa
"RESUMO DO DIA" com a data e o destaque principal; depois 3 a 5 slides, um acontecimento por
slide, começando pela cidade em maiúsculas (ex.: "BARUERI — ..."); o último slide chama para
seguir @oesteempauta2026 e ler tudo no site oesteempauta.com. Coloque as editorias na ordem: politica,
empregos, cursos, eventos, geral, e só inclua editorias que tenham notícias.
"""


def data_por_extenso(d: datetime) -> str:
    return f"{d.day} de {MESES[d.month - 1]} de {d.year}"


def links_ja_publicados(antes_de: str) -> set[str]:
    """Links que já apareceram em resumos anteriores (para não repetir notícia)."""
    import re as _re

    links = set()
    if PASTA_POSTS.exists():
        for p in PASTA_POSTS.glob("*.md"):
            if p.stem < antes_de:
                links.update(_re.findall(r"\]\((https?://[^)\s]+)\)", p.read_text(encoding="utf-8")))
    return links


def selecionar(momento: datetime) -> list[dict]:
    """Notícias coletadas nas últimas 48 horas que ainda não foram usadas em rascunhos anteriores."""
    publicados = links_ja_publicados(momento.date().isoformat())
    oferecidas = set(ler_json(ARQ_OFERECIDAS, {}).get("ids", []))
    limite = momento - timedelta(hours=48)  # o registro de "oferecidas" já evita repetir
    antiga = momento - timedelta(hours=IDADE_MAXIMA_HORAS)
    noticias = []
    for d in (momento, momento - timedelta(days=1)):
        for n in ler_json(PASTA_DADOS / f"{d.date().isoformat()}.json", []):
            if datetime.fromisoformat(n["coletado_em"]) < limite:
                continue
            if n.get("publicado_em") and datetime.fromisoformat(n["publicado_em"]) < antiga:
                continue
            if n["id"] in oferecidas or n["link"] in publicados or any(o["link"] in publicados for o in n.get("outras_fontes", [])):
                continue
            if n.get("editoria") not in ORDEM_EDITORIAS:
                continue  # notícias policiais (coletadas antes da mudança) não entram no resumo
            noticias.append(n)
    vistos, unicas = set(), []
    for n in noticias:
        if n["id"] not in vistos:
            vistos.add(n["id"])
            unicas.append(n)
    # mais recentes primeiro dentro de cada editoria; "geral" limitada
    unicas.sort(key=lambda n: n.get("publicado_em") or n["coletado_em"], reverse=True)
    gerais = [n for n in unicas if n["editoria"] == "geral"][:MAX_GERAL]
    principais = [n for n in unicas if n["editoria"] != "geral"]
    selecionadas = principais + gerais
    selecionadas.sort(key=lambda n: ORDEM_EDITORIAS.index(n["editoria"]))
    return selecionadas[:MAX_NOTICIAS]


def montar_prompt(noticias: list[dict], site: dict, momento: datetime) -> str:
    entrada = [
        {
            "id": n["id"],
            "editoria_sugerida": n["editoria"],
            "cidades": n["cidades"],
            "fonte": n["fonte"],
            "titulo_original": n["titulo"],
            "trecho": encurtar(n["resumo"], 300),
        }
        for n in noticias
    ]
    return (
        REGRAS.format(nome=site["nome"])
        + f"\nData de hoje: {data_por_extenso(momento)}.\n\nNOTÍCIAS COLETADAS:\n"
        + json.dumps(entrada, ensure_ascii=False, indent=1)
    )


def rascunho_sem_ia(noticias: list[dict], site: dict, momento: datetime) -> dict:
    secoes = []
    for ed in ORDEM_EDITORIAS:
        itens = [
            {"id": n["id"], "titulo": n["titulo"], "texto": encurtar(n["resumo"], 220)}
            for n in noticias if n["editoria"] == ed
        ]
        if itens:
            secoes.append({"editoria": ed, "itens": itens})
    return {
        "titulo": f"Resumo do dia — {momento.strftime('%d/%m')}",
        "descricao": f"As principais notícias da Região Oeste em {data_por_extenso(momento)}.",
        "abertura": "[ESCREVER] Rascunho gerado sem IA: reescreva os títulos e textos com suas palavras.",
        "secoes": secoes,
        "newsletter_assunto": f"Região Oeste hoje — {momento.strftime('%d/%m')}",
        "newsletter_abertura": "[ESCREVER]",
        "tiktok_roteiro": "[ESCREVER]",
        "instagram_slides": ["[ESCREVER]"],
        "instagram_legenda": "[ESCREVER]",
        "alertas": ["Rascunho gerado SEM IA: os textos abaixo são os originais das fontes e precisam ser reescritos."],
    }


def _secoes_markdown(resp: dict, por_id: dict) -> tuple[str, list[str]]:
    """Monta as seções em Markdown. Os links vêm dos nossos dados, nunca da IA."""
    linhas, problemas = [], []
    usados = set()
    secoes = [s for s in resp.get("secoes", []) if s.get("editoria") != POLICIAL]
    if len(secoes) < len(resp.get("secoes", [])):
        problemas.append("A IA montou uma seção policial; ela foi descartada (o site não publica notícias policiais).")
    for secao in sorted(secoes,
                        key=lambda s: ORDEM_EDITORIAS.index(s.get("editoria", "geral"))
                        if s.get("editoria") in ORDEM_EDITORIAS else 99):
        itens_ok = []
        for item in secao.get("itens", []):
            n = por_id.get(item.get("id"))
            if n is None:
                problemas.append(f"A IA citou uma notícia inexistente (id {item.get('id')}); item descartado.")
                continue
            if n["id"] in usados:
                continue
            usados.add(n["id"])
            fontes = [f"[{n['fonte']}]({n['link']})"] + [
                f"[{o['fonte']}]({o['link']})" for o in n.get("outras_fontes", [])
            ]
            cidades = f" ({', '.join(n['cidades'])})" if n["cidades"] else ""
            itens_ok.append(
                f"- **{item.get('titulo', n['titulo']).strip()}**{cidades} — {item.get('texto', '').strip()} "
                f"*Fonte: {' · '.join(fontes)}*"
            )
        if itens_ok:
            nome = EDITORIAS.get(secao.get("editoria"), "Geral")
            linhas.append(f"## {nome}\n\n" + "\n".join(itens_ok))
    return "\n\n".join(linhas), problemas


def _aspas(texto: str) -> str:
    return json.dumps(texto, ensure_ascii=False)  # string YAML válida


def escolhidas_pela_ia(resp: dict, noticias: list[dict]) -> list[tuple[dict, str]]:
    """[(notícia, editoria)] na ordem em que a IA as colocou no resumo (sem policiais nem ids inventados)."""
    por_id = {n["id"]: n for n in noticias}
    saida, usados = [], set()
    for secao in resp.get("secoes", []):
        ed = secao.get("editoria")
        if ed not in ORDEM_EDITORIAS:
            continue
        for item in secao.get("itens", []):
            n = por_id.get(item.get("id"))
            if n and n["id"] not in usados:
                usados.add(n["id"])
                saida.append((n, ed))
    return saida


def escrever_arquivos(resp: dict, noticias: list[dict], site: dict, momento: datetime, com_ia: bool,
                      feitas: list[dict] | None = None, alertas_materias: list[str] | None = None,
                      tempo_md: str = "") -> dict:
    dia = momento.date().isoformat()
    por_id = {n["id"]: n for n in noticias}
    corpo, problemas = _secoes_markdown(resp, por_id)
    alertas = list(resp.get("alertas", [])) + problemas + list(alertas_materias or [])

    post = (
        "---\n"
        f"titulo: {_aspas(resp.get('titulo') or 'Resumo do dia')}\n"
        f"data: {dia}\n"
        f"descricao: {_aspas(resp.get('descricao', ''))}\n"
        f"gerado_por: {'gemini' if com_ia else 'sem-ia'}\n"
        "---\n\n"
        f"{resp.get('abertura', '').strip()}\n\n"
        + (f"{tempo_md}\n\n" if tempo_md else "")
        + f"{corpo}\n"
    )
    PASTA_POSTS.mkdir(parents=True, exist_ok=True)
    (PASTA_POSTS / f"{dia}.md").write_text(post, encoding="utf-8")

    pasta = PASTA_RASCUNHOS / dia
    pasta.mkdir(parents=True, exist_ok=True)
    url_post = f"{site['url'].rstrip('/')}/posts/{dia}.html"
    (pasta / "newsletter.md").write_text(
        f"**Assunto:** {resp.get('newsletter_assunto', '')}\n\n"
        f"{resp.get('newsletter_abertura', '').strip()}\n\n"
        + (f"{tempo_md}\n\n" if tempo_md else "")
        + f"{corpo}\n\n"
        f"---\nLeia no site: {url_post}\n",
        encoding="utf-8",
    )
    (pasta / "tiktok.md").write_text(
        f"# Roteiro TikTok/Reels — {momento.strftime('%d/%m/%Y')}\n\n{resp.get('tiktok_roteiro', '').strip()}\n\n"
        "> Lembrete: cite as fontes na legenda e não use imagens das matérias originais.\n",
        encoding="utf-8",
    )
    slides = "\n".join(f"{i}. {s}" for i, s in enumerate(resp.get("instagram_slides", []), 1))
    (pasta / "instagram.md").write_text(
        f"# Carrossel Instagram — {momento.strftime('%d/%m/%Y')}\n\n## Slides\n\n{slides}\n\n"
        f"## Legenda\n\n{resp.get('instagram_legenda', '').strip()}\n",
        encoding="utf-8",
    )
    revisao = ["## O que conferir antes de aprovar", ""]
    revisao += [f"- [ ] {a}" for a in alertas] or ["- [ ] Nenhum alerta automático."]
    revisao += [
        "", "### Checklist geral", "",
        "- [ ] Nenhuma notícia policial (crimes, prisões, ocorrências)",
        "- [ ] Nenhum nome de vítima ou menor de idade",
        "- [ ] Textos com palavras próprias (nada copiado das fontes)",
        "- [ ] Números de vagas, datas e prazos conferem com a fonte",
        "- [ ] Política descrita de forma neutra",
    ]
    if feitas:
        revisao += ["", "### Matérias completas (fontes oficiais) — conferir cada uma", ""]
        revisao += [f"- [ ] {f['titulo']} — `{f['arquivo']}`" for f in feitas]
        revisao += ["", "Em cada matéria: fatos, números e datas batem com a fonte; nada copiado; tom neutro."]
    (pasta / "revisao.md").write_text("\n".join(revisao) + "\n", encoding="utf-8")
    return {"post": str(PASTA_POSTS / f"{dia}.md"), "pasta": str(pasta), "alertas": alertas}


def gerar(momento: datetime | None = None, usar_ia: bool = True, usar_materias: bool = True, navegador=None) -> dict:
    site = config_site()
    momento = momento or agora(site)
    noticias = selecionar(momento)
    if not noticias:
        log.warning("Nenhuma notícia nas últimas 24 horas; nada a fazer.")
        return {"post": None, "noticias": 0}

    resp, com_ia = None, False
    if usar_ia:
        try:
            resp = gerar_json(montar_prompt(noticias, site, momento), site.get("gemini", {}).get("modelo", "gemini-3.5-flash"))
            com_ia = True
        except ErroGemini as e:
            log.warning("Gemini indisponível (%s); gerando rascunho sem IA.", e)
    feitas, alertas_materias = [], []
    if resp is None:
        resp = rascunho_sem_ia(noticias, site, momento)
    elif usar_materias:
        # matérias próprias só para fontes oficiais, a partir do texto da página (não guardado)
        from .fetch import Navegador
        feitas, alertas_materias = materias.gerar_materias(
            escolhidas_pela_ia(resp, noticias), site, momento, navegador or Navegador(),
            lambda prompt, indice: gerar_ia(prompt, "materias", indice, site), config_fontes())
    # previsão do tempo de amanhã (números da API Open-Meteo, nunca da IA)
    tempo_md = tempo.frase(momento, tempo.buscar())
    resultado = escrever_arquivos(resp, noticias, site, momento, com_ia, feitas, alertas_materias, tempo_md)
    resultado["materias"] = [f["arquivo"] for f in feitas]
    registro = ler_json(ARQ_OFERECIDAS, {"ids": []})
    registro["ids"] = sorted(set(registro["ids"]) | {n["id"] for n in noticias})[-3000:]
    gravar_json(ARQ_OFERECIDAS, registro)
    resultado["noticias"] = len(noticias)
    resultado["com_ia"] = com_ia
    return resultado


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    p = argparse.ArgumentParser()
    p.add_argument("--sem-ia", action="store_true")
    args = p.parse_args()
    r = gerar(usar_ia=not args.sem_ia)
    print(json.dumps(r, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
