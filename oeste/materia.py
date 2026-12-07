"""Matérias próprias: o Gemini reescreve, com palavras próprias, notícias de FONTES OFICIAIS
(prefeituras, câmaras, órgãos públicos) a partir do texto da página original.

Regras (ver CLAUDE.md):
- só fontes oficiais (jornais nunca: em config/sources.yaml eles têm `jornal: true`);
- o texto da fonte é lido na hora e NÃO é guardado em lugar nenhum;
- a matéria é descartada (a notícia fica só com o resumo curto) se tiver número que não está na
  fonte ou sequência de palavras copiada da fonte;
- o link da fonte vem dos dados coletados, nunca da IA;
- tudo passa pelo Pull Request do rascunho e pela aprovação do editor.
"""
from __future__ import annotations

import logging
import re
from datetime import datetime
from pathlib import Path

from bs4 import BeautifulSoup

from .classify import EDITORIAS
from .util import RAIZ, normalizar

log = logging.getLogger("materia")

PASTA_MATERIAS = RAIZ / "conteudo" / "materias"
MAX_MATERIAS = 8           # por dia (custo, tempo do workflow e tempo de revisão)
PARALELO = 2               # matérias geradas ao mesmo tempo (cada uma leva 1-2 min no Gemini)
TEXTO_MINIMO = 350         # página com menos texto que isso: fica só o resumo curto
TEXTO_MAXIMO = 7000        # o que vai para o Gemini (o resto da página é ignorado)
PALAVRAS_COPIA = 12        # 12 palavras seguidas iguais às da fonte = trecho copiado (listas de cargos, nomes de programas e endereços costumam repetir 6-10)

NUMEROS_POR_EXTENSO = {
    "um": "1", "uma": "1", "dois": "2", "duas": "2", "tres": "3", "quatro": "4", "cinco": "5",
    "seis": "6", "sete": "7", "oito": "8", "nove": "9", "dez": "10", "onze": "11", "doze": "12",
    "vinte": "20", "trinta": "30", "cem": "100", "mil": "1000",
}

PROMPT = """
Você é repórter do site "{nome}", da Região Oeste da Grande São Paulo.
Abaixo está o texto de uma notícia publicada por um órgão oficial ({fonte}). Escreva uma
MATÉRIA PRÓPRIA sobre o mesmo fato, para o morador comum, em português do Brasil.

REGRAS OBRIGATÓRIAS
1. Escreva TUDO com suas próprias palavras e com outra estrutura. Nunca copie frases da fonte,
   nem trechos de 6 palavras seguidas. Citações entre aspas da fonte NÃO podem ser usadas.
2. Use SOMENTE fatos do texto da fonte. Não invente nem calcule números, datas, horários,
   valores, nomes, endereços ou telefones. Escreva números exatamente como aparecem na fonte.
   Se algo não estiver claro, deixe vago.
3. Tom jornalístico e neutro: sem opinião, sem elogios ao governo ou a políticos, sem
   adjetivos de propaganda ("histórico", "grandioso"). Política: só os fatos.
4. Nunca escreva nomes de vítimas, suspeitos ou menores de idade. Em notícias com crianças ou
   adolescentes (escola, esporte, projetos), não cite o nome de nenhum aluno ou atleta: escreva
   "as atletas", "os alunos". Não liste nomes de pessoas em sequência. Se a notícia for policial
   (crime, prisão, ocorrência), responda {{"pular": true}}.
5. Se o texto for só propaganda, convite sem informação útil ou não tiver fato novo, responda
   {{"pular": true}}.
6. Comece pelo que mais interessa ao leitor (o quê, quando, onde, quem pode participar).
7. Não escreva links nem "clique aqui". O site coloca o link da fonte automaticamente.

Responda APENAS com JSON:
{{
  "titulo": "título próprio, até 90 caracteres",
  "chamada": "chamada para a capa do site: UMA frase curta (até 120 caracteres), viva e chamativa, que dá vontade de ler — mas fiel aos fatos: sem exagero, sem sensacionalismo, sem prometer o que a matéria não traz",
  "linha_fina": "uma frase de até 160 caracteres que complementa o título",
  "paragrafos": ["3 a 5 parágrafos curtos (2 a 4 frases cada)"],
  "servico": ["opcional: itens curtos de serviço (data, local, inscrição, documentos), só se estiverem na fonte"]
}}

Cidade(s): {cidades}
Editoria: {editoria}
Título original: {titulo}

TEXTO DA FONTE:
{texto}
"""

AVISO_RETENTATIVA = """
ATENÇÃO: a versão anterior repetiu trechos da fonte ({trechos}). Reescreva tudo com palavras
diferentes e outra ordem de frases.
"""


# ---------------------------------------------------------------- leitura da página

def extrair_texto(html: str) -> str:
    """Texto principal de uma página de notícia (sem menu, rodapé, scripts)."""
    sopa = BeautifulSoup(html, "html.parser")
    for tag in sopa(["script", "style", "noscript", "nav", "header", "footer", "aside", "form", "iframe", "svg"]):
        tag.decompose()
    candidatos = sopa.find_all(["article", "main"]) + sopa.find_all(
        class_=re.compile(r"(entry-content|post-content|conteudo|content|noticia|texto|materia|single)", re.I))
    candidatos = candidatos or [sopa.body or sopa]

    def paragrafos(el) -> list[str]:
        saida = []
        for p in el.find_all(["p", "li"]):
            if p.name == "li" and p.find(["p", "li"]):
                continue  # item de menu com submenu: o texto já aparece nos filhos
            t = re.sub(r"\s+", " ", p.get_text(" ", strip=True))
            em_links = sum(len(a.get_text(" ", strip=True)) for a in p.find_all("a"))
            if em_links > 0.5 * len(t):
                continue  # parágrafo que é quase só link = menu, "veja também", rodapé
            if len(t) >= 40 and not re.search(r"(compartilh|cookies|todos os direitos|leia também)", t, re.I):
                saida.append(t)
        return saida

    melhor = max((paragrafos(c) for c in candidatos), key=lambda ps: sum(map(len, ps)), default=[])
    vistos, unicos = set(), []
    for p in melhor:
        if p not in vistos:
            vistos.add(p)
            unicos.append(p)
    return "\n\n".join(unicos)[:TEXTO_MAXIMO]


# ---------------------------------------------------------------- checagens

def _texto_da_materia(m: dict) -> str:
    return " ".join([m.get("titulo", ""), m.get("chamada", ""), m.get("linha_fina", "")] + list(m.get("paragrafos", []))
                    + list(m.get("servico", []) or []))


def _numeros(texto: str, por_extenso: bool = True) -> set[str]:
    """Números do texto, sem separadores (1.500 = 1500; 14 mil = 14000).
    `por_extenso`: inclui palavras como "três" (na fonte sim; na matéria não, porque contagens
    como "trio" -> "três atletas" são reformulações, não números inventados)."""
    alvo = normalizar(texto)
    achados = set()
    for m in re.finditer(r"\d[\d.,]*(?:\s*mil\b)?", alvo):
        bruto = m[0]
        mil = bruto.endswith("mil")
        n = re.sub(r"[^\d,]", "", bruto.replace(" mil", ""))
        n = n.split(",")[0] if "," in n else n
        if not n:
            continue
        achados.add(n)
        if mil:
            achados.add(str(int(n) * 1000))
    if por_extenso:
        for palavra, digito in NUMEROS_POR_EXTENSO.items():
            if re.search(rf"\b{palavra}\b", alvo):
                achados.add(digito)
    return achados


def numeros_inventados(materia: dict, fonte: str, extras: str = "") -> list[str]:
    """Números da matéria que não aparecem na fonte (nem no título/data da notícia)."""
    permitidos = _numeros(fonte + " " + extras)
    return sorted(n for n in _numeros(_texto_da_materia(materia), por_extenso=False) if n not in permitidos)


LIGACOES = {"a", "o", "as", "os", "e", "de", "da", "do", "das", "dos", "em", "na", "no", "nas", "nos", "ao", "aos",
            "com", "para", "por", "pela", "pelo", "um", "uma", "dias", "dia", "mes", "ano", "h", "às"}


def _so_fatos(trecho: str, nomes: set[str]) -> bool:
    """Trecho feito só de nomes próprios, números e datas (lista de cidades, de dias, de cargos com nome):
    é fato, não redação copiada."""
    meses = {"janeiro", "fevereiro", "marco", "abril", "maio", "junho", "julho", "agosto", "setembro",
             "outubro", "novembro", "dezembro"}
    comuns = [w for w in trecho.split() if not w.isdigit() and w not in LIGACOES and w not in meses and w not in nomes]
    return len(comuns) < 5


def trechos_copiados(materia: dict, fonte: str, tamanho: int = PALAVRAS_COPIA) -> list[str]:
    """Sequências de `tamanho` palavras iguais às da fonte (ignora listas de nomes, números e datas)."""
    def palavras(t: str) -> list[str]:
        return re.findall(r"\w+", normalizar(t))

    pf = palavras(fonte)
    da_fonte = {" ".join(pf[i:i + tamanho]) for i in range(len(pf) - tamanho + 1)}
    pm = palavras(_texto_da_materia(materia))
    trechos: list[list[int]] = []  # [início, fim] de cada trecho copiado (janelas sobrepostas viram uma só)
    for i in range(len(pm) - tamanho + 1):
        if " ".join(pm[i:i + tamanho]) in da_fonte:
            if trechos and i <= trechos[-1][1]:
                trechos[-1][1] = i + tamanho
            else:
                trechos.append([i, i + tamanho])
    bruto = _texto_da_materia(materia)
    # palavras com maiúscula fora do início de frase = nomes próprios (cidades, pessoas, programas)
    nomes = {normalizar(w) for w in re.findall(r"(?<![.!?:]\s)(?<!^)\b[A-ZÁÉÍÓÚÂÊÔÃÕÇ][\wÀ-ú]+", bruto)}
    return [t for t in (" ".join(pm[a:b]) for a, b in trechos) if not _so_fatos(t, nomes)]


def valida(m: dict) -> bool:
    return (isinstance(m, dict) and not m.get("pular") and isinstance(m.get("titulo"), str) and m["titulo"].strip()
            and isinstance(m.get("paragrafos"), list) and len([p for p in m["paragrafos"] if str(p).strip()]) >= 2)


# ---------------------------------------------------------------- arquivos

def slug_materia(dia: str, titulo: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", normalizar(titulo)).strip("-")[:70].rstrip("-")
    return f"{dia}-{base}"


def _aspas(texto: str) -> str:
    import json
    return json.dumps(texto or "", ensure_ascii=False)


def escrever(materia: dict, noticia: dict, editoria: str, dia: str, pasta: Path | None = None) -> Path:
    pasta = pasta or PASTA_MATERIAS
    pasta.mkdir(parents=True, exist_ok=True)
    slug = slug_materia(dia, materia["titulo"])
    destino = pasta / f"{slug}.md"
    n = 2
    while destino.exists():
        destino = pasta / f"{slug}-{n}.md"
        n += 1
    fontes = [{"nome": noticia["fonte"], "link": noticia["link"]}] + [
        {"nome": o["fonte"], "link": o["link"]} for o in noticia.get("outras_fontes", [])]
    linhas = [
        "---",
        f"titulo: {_aspas(materia['titulo'].strip())}",
        f"chamada: {_aspas(str(materia.get('chamada') or materia.get('linha_fina') or '').strip())}",
        f"linha_fina: {_aspas(materia.get('linha_fina', '').strip())}",
        f"data: {dia}",
        f"editoria: {_aspas(EDITORIAS.get(editoria, 'Geral'))}",
        f"cidades: [{', '.join(_aspas(c) for c in noticia.get('cidades', []))}]",
        f"noticia_id: {noticia['id']}",
        "fontes:",
        *[f"  - nome: {_aspas(f['nome'])}\n    link: {_aspas(f['link'])}" for f in fontes],
        f"resumo_do_dia: {dia}",
        f"gerado_por: {materia.get('_ia') or 'ia'}",
        "---",
        "",
    ]
    corpo = "\n\n".join(str(p).strip() for p in materia["paragrafos"] if str(p).strip())
    servico = [str(s).strip() for s in materia.get("servico") or [] if str(s).strip()]
    if servico:
        corpo += "\n\n### Serviço\n\n" + "\n".join(f"- {s}" for s in servico)
    destino.write_text("\n".join(linhas) + corpo + "\n", encoding="utf-8")
    return destino


# ---------------------------------------------------------------- principal

def fontes_oficiais(fontes_cfg: list[dict]) -> set[str]:
    return {f["id"] for f in fontes_cfg if not f.get("jornal")}


def _uma_materia(noticia: dict, editoria: str, site: dict, momento: datetime, navegador, gerar_json,
                 indice: int = 0) -> tuple[dict | None, str]:
    """Lê a página oficial e pede a matéria à IA. Devolve (matéria ou None, motivo da recusa).
    `gerar_json(prompt, indice)`: o índice faz o rodízio entre Gemini e Groq (ver oeste/ia.py)."""
    try:
        texto = extrair_texto(navegador.baixar(noticia["link"]).text)
    except Exception as e:  # noqa: BLE001 — página fora do ar ou bloqueada: fica só o resumo
        log.info("Matéria não gerada para %s: %s", noticia["link"], e)
        return None, ""
    if len(texto) < TEXTO_MINIMO:
        return None, ""
    prompt = PROMPT.format(nome=site["nome"], fonte=noticia["fonte"], cidades=", ".join(noticia.get("cidades", [])),
                           editoria=EDITORIAS.get(editoria, "Geral"), titulo=noticia["titulo"], texto=texto)
    dia = momento.date().isoformat()
    extras = f"{noticia['titulo']} {noticia.get('resumo', '')} {dia} {momento.year} {momento.day} {momento.month}"
    motivo = ""
    for _ in range(2):
        try:
            m = gerar_json(prompt, indice)
        except Exception as e:  # noqa: BLE001
            return None, f"erro da IA ({str(e)[:300]})"
        if isinstance(m, dict) and m.get("pular"):
            return None, ""  # propaganda, policial ou sem fato novo: não precisa avisar
        if not valida(m):
            motivo = "resposta da IA incompleta"
            continue
        copiados = trechos_copiados(m, texto)
        if copiados:
            motivo = f"trechos iguais aos da fonte: “{copiados[0]}”"
            prompt += AVISO_RETENTATIVA.format(trechos="; ".join(copiados[:3]))
            continue
        inventados = numeros_inventados(m, texto, extras)
        if inventados:
            motivo = f"números que não estão na fonte: {', '.join(inventados)}"
            continue
        return m, ""
    return None, motivo


def gerar_materias(escolhidas: list[tuple[dict, str]], site: dict, momento: datetime, navegador,
                   gerar_json, fontes_cfg: list[dict], pasta: Path | None = None) -> tuple[list[dict], list[str]]:
    """Escreve até MAX_MATERIAS matérias. `escolhidas` = [(notícia, editoria)] na ordem do resumo.
    Devolve ([{"arquivo", "titulo", "noticia_id", "slug"}], alertas para o editor)."""
    from concurrent.futures import ThreadPoolExecutor

    oficiais = fontes_oficiais(fontes_cfg)
    candidatas = [(n, ed) for n, ed in escolhidas if n.get("fonte_id") in oficiais][:MAX_MATERIAS]
    with ThreadPoolExecutor(max_workers=PARALELO) as grupo:
        resultados = list(grupo.map(
            lambda i: _uma_materia(candidatas[i][0], candidatas[i][1], site, momento, navegador, gerar_json, i),
            range(len(candidatas))))
    dia = momento.date().isoformat()
    feitas, alertas = [], []
    for (noticia, editoria), (materia, motivo) in zip(candidatas, resultados):  # na ordem do resumo
        if materia is None:
            if motivo:
                alertas.append(f"Matéria NÃO gerada para “{noticia['titulo'][:70]}” ({noticia['fonte']}): {motivo}. "
                               "Ficou só o resumo curto.")
            continue
        arquivo = escrever(materia, noticia, editoria, dia, pasta)
        caminho = arquivo.relative_to(RAIZ).as_posix() if arquivo.is_relative_to(RAIZ) else arquivo.name
        feitas.append({"arquivo": caminho, "titulo": materia["titulo"], "noticia_id": noticia["id"],
                       "slug": arquivo.stem})
    return feitas, alertas
