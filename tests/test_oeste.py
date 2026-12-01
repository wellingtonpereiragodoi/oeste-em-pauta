"""Testes com dados de exemplo (não acessam a internet)."""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from oeste import build, collect, draft, util
from oeste.classify import classificar_editoria, detectar_cidades, e_regional
from oeste.robots import Robots

FUSO = ZoneInfo("America/Sao_Paulo")
SITE = util.config_site()

ROBOTS_BARUERI = """User-agent: *
Disallow: /
Allow: /cidadao
Allow: /noticia
Allow: /Noticia
"""

RSS = b"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>Jornal</title>
<item><title>Barueri abre 300 vagas de emprego na Casa do Trabalhador</title>
<link>https://jornal.exemplo/barueri-vagas</link>
<description>&lt;p&gt;A prefeitura de Barueri anunciou...&lt;/p&gt; O post X apareceu primeiro em Jornal.</description>
<pubDate>Mon, 23 Nov 2026 12:00:00 +0000</pubDate></item>
<item><title>Lenovo recebe pr\xc3\xaamio internacional de tecnologia</title>
<link>https://jornal.exemplo/lenovo</link><description>Empresa chinesa...</description></item>
<item><title>PM prende suspeito de roubo em Alphaville</title>
<link>https://jornal.exemplo/pm-alphaville</link><description>Ocorr\xc3\xaancia...</description></item>
</channel></rss>"""

HTML_BARUERI = """<html><body>
<div class="card"><a href="/Noticia/23-11-2026-semurb-promove-acoes"><img src="x.jpg"></a></div>
<div class="card"><a href="/Noticia/23-11-2026-semurb-promove-acoes">23.11 Semurb promove ações de educação para o trânsito</a></div>
<div class="card"><a href="/Noticia/21-11-2026-barueri-disponibiliza-53-vagas">21.11.2026 Barueri disponibiliza 53 vagas de emprego a partir de terça</a></div>
<a href="/Noticia/VerTodas">Ver todas</a>
</body></html>"""

HTML_CARAPICUIBA = """<html><body>
<a href="/portal/noticias/0/3/11356/prefeitura-promove-processo-seletivo/"><div>
<img src="/fotos/a.jpg" alt="Prefeitura promove processo seletivo móvel com 300 vagas_foto1">
<div>Há 9 horas NOV 23 DESENV. ECONÔMICO</div></div></a>
</body></html>"""

HTML_SANTANA = """<html><body>
<a href="/Plataforma/noticia/detalhe-noticia/natal-de-luz-inicia-em-27-de-novembro"><img src="a.jpg"></a>
<a href="/Plataforma/noticia/detalhe-noticia/santana-de-parnaiba-celebra-446-anos">Santana de Parnaíba celebra 446 anos com grande show</a>
</body></html>"""


# ---------------------------------------------------------------- robots

def test_robots_barueri_libera_noticias_e_bloqueia_resto():
    r = Robots(ROBOTS_BARUERI)
    assert r.permite("https://portal.barueri.sp.gov.br/Noticia/VerTodas")
    assert not r.permite("https://portal.barueri.sp.gov.br/")
    assert not r.permite("https://portal.barueri.sp.gov.br/admin")


def test_robots_vazio_libera_tudo():
    assert Robots(None).permite("https://x.com/qualquer")
    assert Robots("User-agent: *\nDisallow:").permite("https://x.com/a")


def test_robots_grupo_especifico():
    texto = "User-agent: *\nDisallow: /\n\nUser-agent: OesteEmPautaBot\nAllow: /"
    assert Robots(texto, "OesteEmPautaBot/1.0").permite("https://x.com/a")


# ---------------------------------------------------------------- classificação

@pytest.mark.parametrize("titulo,esperado", [
    ("Barueri disponibiliza 53 vagas de emprego", "empregos"),
    ("Senai abre inscrições para cursos gratuitos em Jandira", "cursos"),
    ("PM prende suspeito de roubo em Osasco", "policial"),
    ("Câmara Municipal aprova orçamento de 2027", "politica"),
    ("Natal de Luz começa dia 27 com show", "eventos"),
    ("Teatro Municipal de Cotia recebe espetáculo infantil", "eventos"),
    ("Senai abre curso de teatro em Barueri", "cursos"),
    ("Corrida do Peru abre inscrições", "geral"),
    ("Carapicuíba realiza final do Festival de Natação", "geral"),
    ("Famílias recebem matrículas de imóveis no Teatro de Cotia", "geral"),
])
def test_editorias(titulo, esperado):
    assert classificar_editoria(titulo) == esperado


def test_cidades_e_filtro_regional():
    cidades = SITE["cidades"]
    assert detectar_cidades("Obra em Alphaville e na Granja Viana", cidades) == ["Barueri", "Cotia"]
    assert e_regional("Trânsito na Castello Branco", cidades, SITE["termos_regiao"])
    assert not e_regional("Lenovo recebe prêmio internacional", cidades, SITE["termos_regiao"])
    # "Parnaíba" sozinho (cidade do Piauí) não deve contar
    assert not detectar_cidades("Enchente em Parnaíba (PI)", cidades)


# ---------------------------------------------------------------- leitura das fontes

FONTES = {f["id"]: f for f in util.config_fontes()}


def test_ler_html_barueri():
    itens = collect.ler_html(FONTES["pref-barueri"], HTML_BARUERI, FUSO)
    titulos = {i["titulo"] for i in itens}
    assert titulos == {"Semurb promove ações de educação para o trânsito",
                       "Barueri disponibiliza 53 vagas de emprego a partir de terça"}
    vagas = next(i for i in itens if "vagas" in i["titulo"])
    assert vagas["publicado"].date().isoformat() == "2026-11-21"


def test_ler_html_carapicuiba_usa_alt_da_imagem():
    itens = collect.ler_html(FONTES["pref-carapicuiba"], HTML_CARAPICUIBA, FUSO)
    assert itens[0]["titulo"] == "Prefeitura promove processo seletivo móvel com 300 vagas"


def test_ler_html_santana_link_sem_texto_usa_endereco():
    itens = collect.ler_html(FONTES["pref-santana-de-parnaiba"], HTML_SANTANA, FUSO)
    titulos = sorted(i["titulo"] for i in itens)
    assert titulos == ["Natal de luz inicia em 27 de novembro",
                       "Santana de Parnaíba celebra 446 anos com grande show"]


def test_ler_rss_limpa_rodape_wordpress():
    itens = collect.ler_rss(FONTES["jornal-barueri"], RSS, FUSO)
    assert itens[0]["resumo"] == "A prefeitura de Barueri anunciou..."
    assert itens[0]["publicado"].hour == 9  # 12h UTC = 9h em Brasília


# ---------------------------------------------------------------- coleta completa

class RespostaFalsa:
    def __init__(self, conteudo):
        self.content = conteudo if isinstance(conteudo, bytes) else conteudo.encode()
        self.text = self.content.decode()


class NavegadorFalso:
    def __init__(self, paginas):
        self.paginas = paginas

    def baixar(self, url):
        if url not in self.paginas:
            raise RuntimeError("fora do ar")
        return RespostaFalsa(self.paginas[url])


@pytest.fixture
def pasta_temporaria(tmp_path, monkeypatch):
    for modulo in (util, collect, draft, build):
        if hasattr(modulo, "PASTA_DADOS"):
            monkeypatch.setattr(modulo, "PASTA_DADOS", tmp_path / "data")
        if hasattr(modulo, "PASTA_POSTS"):
            monkeypatch.setattr(modulo, "PASTA_POSTS", tmp_path / "posts")
        if hasattr(modulo, "PASTA_RASCUNHOS"):
            monkeypatch.setattr(modulo, "PASTA_RASCUNHOS", tmp_path / "rascunhos")
    monkeypatch.setattr(build, "SAIDA", tmp_path / "_site")
    monkeypatch.setattr(draft, "ARQ_OFERECIDAS", tmp_path / "oferecidas.json")
    return tmp_path


def _paginas():
    return {
        FONTES["jornal-barueri"]["url"]: RSS,
        FONTES["pref-barueri"]["url"]: HTML_BARUERI,
        FONTES["pref-carapicuiba"]["url"]: HTML_CARAPICUIBA,
        FONTES["pref-santana-de-parnaiba"]["url"]: HTML_SANTANA,
        # a Folha de Alphaville repete a notícia de vagas com título quase igual
        FONTES["folha-alphaville"]["url"]: RSS.replace(
            b"https://jornal.exemplo/barueri-vagas", b"https://folha.exemplo/vagas"
        ).replace(b"300 vagas de emprego na Casa", b"300 vagas de emprego na casa"),
    }


def test_coleta_completa(pasta_temporaria):
    momento = datetime(2026, 11, 23, 15, 0, tzinfo=FUSO)
    rel = collect.coletar(NavegadorFalso(_paginas()), momento)
    noticias = util.ler_json(pasta_temporaria / "data" / "2026-11-23.json", [])
    titulos = [n["titulo"] for n in noticias]

    assert not any("Lenovo" in t for t in titulos), "notícia sem relação com a região deveria ser filtrada"
    assert sum("300 vagas de emprego" in t for t in titulos) == 1, "duplicata entre fontes deveria ser unida"
    vagas = next(n for n in noticias if "300 vagas de emprego" in n["titulo"])
    assert {vagas["fonte"], vagas["outras_fontes"][0]["fonte"]} == {"Folha de Alphaville", "Jornal de Barueri"}
    assert vagas["editoria"] == "empregos" and vagas["cidades"] == ["Barueri"]
    assert "erro" in rel["fontes"]["pref-osasco"]  # fonte fora do ar não derruba a coleta

    # segunda rodada: nada novo
    rel2 = collect.coletar(NavegadorFalso(_paginas()), momento)
    assert rel2["novas"] == 0


def test_rascunho_e_site(pasta_temporaria, monkeypatch):
    momento = datetime(2026, 11, 23, 15, 0, tzinfo=FUSO)
    collect.coletar(NavegadorFalso(_paginas()), momento)
    noticias = draft.selecionar(datetime(2026, 11, 24, 6, 12, tzinfo=FUSO))
    ids = {n["titulo"]: n["id"] for n in noticias}
    id_vagas = next(v for k, v in ids.items() if "300 vagas de emprego" in k)
    # notícias policiais são descartadas na coleta: o site não as publica
    assert not any("PM prende" in k for k in ids)

    resposta_ia = {
        "titulo": "Barueri tem 300 vagas e mais destaques da região",
        "descricao": "Vagas de emprego e agenda cultural na Região Oeste.",
        "abertura": "Bom dia! Veja o que aconteceu na região.",
        "secoes": [
            {"editoria": "empregos", "itens": [{"id": id_vagas, "titulo": "300 vagas em Barueri", "texto": "A Casa do Trabalhador abriu 300 vagas."}]},
            {"editoria": "policial", "itens": [{"id": id_vagas, "titulo": "Suspeito detido em Alphaville", "texto": "A PM deteve um suspeito de roubo."}]},
            {"editoria": "geral", "itens": [{"id": "inventado", "titulo": "X", "texto": "Y"}]},
        ],
        "newsletter_assunto": "Região Oeste hoje",
        "newsletter_abertura": "Olá!",
        "tiktok_roteiro": "Gancho...",
        "instagram_slides": ["Capa", "Vagas"],
        "instagram_legenda": "Fonte: Jornal de Barueri #barueri",
        "alertas": ["Conferir o número de vagas"],
    }
    monkeypatch.setattr(draft, "gerar_json", lambda prompt, modelo: resposta_ia)
    r = draft.gerar(datetime(2026, 11, 24, 6, 12, tzinfo=FUSO))
    assert r["com_ia"]

    post = (pasta_temporaria / "posts" / "2026-11-24.md").read_text()
    # se a IA inventar uma seção policial, ela é descartada
    assert "## Segurança" not in post and "Suspeito detido" not in post
    assert "https://jornal.exemplo/barueri-vagas" in post and "https://folha.exemplo/vagas" in post
    assert "inventado" not in post
    revisao = (pasta_temporaria / "rascunhos" / "2026-11-24" / "revisao.md").read_text()
    assert "notícia inexistente" in revisao and "seção policial" in revisao
    assert "PM prende suspeito" not in revisao

    build.construir()
    pagina = (pasta_temporaria / "_site" / "posts" / "2026-11-24.html").read_text()
    assert "300 vagas em Barueri" in pagina and 'target="_blank"' in pagina
    assert (pasta_temporaria / "_site" / "feed.xml").exists()
    assert "wa.me" in pagina  # botão de compartilhar
    site = pasta_temporaria / "_site"
    assert "300 vagas em Barueri" in (site / "cidade" / "barueri.html").read_text()
    assert "300 vagas em Barueri" in (site / "editoria" / "empregos.html").read_text()
    assert (site / "cidade" / "cajamar.html").exists() and (site / "arquivo.html").exists()
    import json
    indice = json.loads((site / "busca.json").read_text())
    assert not any(n["e"] == "Segurança" for n in indice)
    assert not (site / "editoria" / "seguranca.html").exists()
    assert "Segurança" not in (site / "index.html").read_text()
    assert "/editoria/seguranca.html / 301" in (site / "_redirects").read_text()


def test_rascunho_sem_ia(pasta_temporaria):
    collect.coletar(NavegadorFalso(_paginas()), datetime(2026, 11, 23, 15, 0, tzinfo=FUSO))
    r = draft.gerar(datetime(2026, 11, 24, 6, 12, tzinfo=FUSO), usar_ia=False)
    assert not r["com_ia"]
    assert "[ESCREVER]" in (pasta_temporaria / "posts" / "2026-11-24.md").read_text()


def test_ler_wordpress():
    dados = b'[{"date":"2026-11-23T18:50:26","link":"https://cotia.sp.gov.br/pat-de-cotia/","title":{"rendered":"PAT de Cotia oferece mais de 150 vagas"},"excerpt":{"rendered":"<p>Cotia est\\u00e1 com vagas [&hellip;]</p>"}}]'
    itens = collect.ler_wordpress(FONTES["pref-cotia"], dados, FUSO)
    assert itens[0]["titulo"] == "PAT de Cotia oferece mais de 150 vagas"
    assert itens[0]["publicado"].hour == 18
    assert classificar_editoria(itens[0]["titulo"]) == "empregos"


def test_ignora_noticia_antiga_e_edital(pasta_temporaria):
    momento = datetime(2026, 11, 23, 15, 0, tzinfo=FUSO)
    antiga = {"titulo": "Barueri abre vagas", "link": "https://x/a", "resumo": "",
              "publicado": datetime(2026, 11, 1, 12, tzinfo=FUSO)}
    edital = {"titulo": "Edital de Convocação - Assembleia Geral", "link": "https://x/b", "resumo": "",
              "publicado": None}
    fonte = FONTES["pref-barueri"]
    assert collect.enriquecer(antiga, fonte, SITE, momento) is None
    assert collect.enriquecer(edital, fonte, SITE, momento) is None


def test_data_no_texto_carapicuiba():
    html = ('<a href="/portal/noticias/0/3/1/a/"><img alt="Noticia antiga de Carapicuiba_foto1">'
            '<div>09 NOV 2026 - 14h37 NOV 09</div></a>')
    itens = collect.ler_html(FONTES["pref-carapicuiba"], html, FUSO)
    assert itens[0]["publicado"].day == 9


def test_nao_repete_noticia_ja_publicada(pasta_temporaria):
    collect.coletar(NavegadorFalso(_paginas()), datetime(2026, 11, 23, 15, 0, tzinfo=FUSO))
    (pasta_temporaria / "posts").mkdir(parents=True, exist_ok=True)
    (pasta_temporaria / "posts" / "2026-11-23.md").write_text(
        "- **x** *Fonte: [J](https://jornal.exemplo/barueri-vagas)*", encoding="utf-8")
    titulos = [n["titulo"] for n in draft.selecionar(datetime(2026, 11, 24, 6, 12, tzinfo=FUSO))]
    assert not any("300 vagas de emprego" in t for t in titulos)
    assert titulos  # as demais notícias continuam disponíveis


def test_policial_nao_por_orgao_no_resumo():
    assert classificar_editoria("Corrida Pela Vida reúne famílias em Cotia",
                                "Promovida pela Guarda Civil Municipal") == "geral"
    assert classificar_editoria("Ação em Osasco", "Suspeito foi preso pela GCM") == "policial"


def test_nao_repete_noticia_ja_oferecida(pasta_temporaria, monkeypatch):
    collect.coletar(NavegadorFalso(_paginas()), datetime(2026, 11, 23, 15, 0, tzinfo=FUSO))
    draft.gerar(datetime(2026, 11, 23, 20, 0, tzinfo=FUSO), usar_ia=False)
    assert draft.selecionar(datetime(2026, 11, 24, 6, 12, tzinfo=FUSO)) == []


def test_fonte_estadual_so_cursos_e_vagas():
    momento = datetime(2026, 11, 25, 15, 0, tzinfo=FUSO)
    fonte = FONTES["agencia-sp"]
    curso = {"titulo": "Qualifica SP abre 2,5 mil vagas em cursos gratuitos", "link": "https://x/c",
             "resumo": "", "publicado": momento}
    outro = {"titulo": "Nascimento de ararinha-azul no Zoológico", "link": "https://x/d",
             "resumo": "", "publicado": momento}
    n = collect.enriquecer(curso, fonte, SITE, momento)
    assert n["editoria"] == "cursos" and n["cidades"] == ["Estado de SP"]
    assert collect.enriquecer(outro, fonte, SITE, momento) is None
    assert classificar_editoria("Vestibulinho registra mais de 255 mil inscritos") == "cursos"


def test_centro_paula_souza_so_oportunidades():
    momento = datetime(2026, 11, 25, 15, 0, tzinfo=FUSO)
    fonte = FONTES["centro-paula-souza"]
    item = lambda t: {"titulo": t, "link": "https://x/" + t[:5], "resumo": "", "publicado": momento}
    assert collect.enriquecer(item("Estudantes da Etec de Atibaia criam sistema"), fonte, SITE, momento) is None
    assert collect.enriquecer(item("Vestibulinho das Etecs recebe inscrições até sexta"), fonte, SITE, momento)


# ---------------------------------------------------------------- integração social

def test_social_utm_e_perfis():
    from oeste import social
    url = social.com_utm("https://oesteempauta.com/posts/x?utm_source=velho&a=1", "whatsapp", "share_button", "resumo_x")
    assert url == "https://oesteempauta.com/posts/x?a=1&utm_source=whatsapp&utm_medium=share_button&utm_campaign=resumo_x"
    site = {"url": "https://oesteempauta.com", "redes": {"instagram": "@oesteempauta", "tiktok": "", "youtube": "oeste",
                                                          "whatsapp_canal": "https://whatsapp.com/channel/ABC"}}
    redes = {r["chave"]: r["url"] for r in social.redes_ativas(site)}
    assert redes == {"instagram": "https://www.instagram.com/oesteempauta/", "youtube": "https://www.youtube.com/@oeste",
                     "whatsapp_canal": "https://whatsapp.com/channel/ABC"}
    assert social.url_publica(site, "index.html") == "https://oesteempauta.com/"
    assert social.url_publica(site, "posts/2026-11-28.html") == "https://oesteempauta.com/posts/2026-11-28"


def test_social_videos_e_metricas(monkeypatch):
    from oeste import social
    vs = social.videos({"videos": [{"url": "https://www.youtube.com/shorts/abcDEF123"},
                                   {"url": "https://www.tiktok.com/@oeste/video/7300000000000000000"},
                                   {"url": "https://www.instagram.com/reel/XyZ_1/"}]})
    assert [v["rede"] for v in vs] == ["youtube", "tiktok", "instagram"]
    assert "youtube-nocookie.com/embed/abcDEF123" in vs[0]["embed"] and "i.ytimg.com" in vs[0]["capa"]
    monkeypatch.setenv("GA4_ID", "G-ABC1234")
    monkeypatch.delenv("META_PIXEL_ID", raising=False)
    m = social.metricas({"metricas": {"ga4": "G-IGNORADO", "meta_pixel": "1234\"><script>"}})
    assert m == {"ga4": "G-ABC1234"}  # variável de ambiente vence; ID estranho é ignorado
    assert "<\\/script>" in social.json_ld({"x": "</script>"})


def test_site_social_completo(pasta_temporaria, monkeypatch):
    (pasta_temporaria / "posts").mkdir()
    (pasta_temporaria / "posts" / "2026-11-24.md").write_text(
        '---\ntitulo: "Vagas em Barueri"\ndata: 2026-11-24\ndescricao: "300 vagas abertas."\n---\n\n'
        "## Empregos\n\n- **300 vagas em Barueri** (Barueri) — A Casa do Trabalhador abriu vagas. "
        "*Fonte: [Jornal de Barueri](https://jornal.exemplo/vagas)*\n", encoding="utf-8")
    original = util.config_site

    def cfg():
        c = original()
        c["redes"] = {"instagram": "oesteempauta", "tiktok": "oesteempauta", "whatsapp_canal": "https://whatsapp.com/channel/ABC"}
        return c
    monkeypatch.setattr(build, "config_site", cfg)
    build.construir()
    site = pasta_temporaria / "_site"
    post = (site / "posts" / "2026-11-24.html").read_text()
    assert '<meta property="og:type" content="article">' in post
    assert '<meta property="og:url" content="https://oesteempauta.com/posts/2026-11-24">' in post
    assert '"@type":"NewsArticle"' in post and '"sameAs":["https://www.instagram.com/oesteempauta/"' in post
    assert "utm_source%3Dwhatsapp%26utm_medium%3Dshare_button" in post
    assert "utm_source=social_copy" in post and "data-compartilhar-nativo" in post
    assert 'class="siga"' in post and "https://www.tiktok.com/@oesteempauta" in post
    links = (site / "links.html").read_text()
    assert "Últimas Notícias e Vagas de Hoje" in links and "posts/2026-11-24.html" in links and "data-preservar-utm" in links
    assert "/redes /links 301" in (site / "_redirects").read_text()
    import xml.dom.minidom
    for nome in ("rss.xml", "feed.xml"):
        xml.dom.minidom.parse(str(site / nome))
    rss = (site / "rss.xml").read_text()
    assert '<category domain="https://oesteempauta.com/cidade">Barueri</category>' in rss
    # fonte: nome como crédito e o link no "Saiba mais →"
    assert '<span class="fonte-nome">Jornal de Barueri</span> <a class="saiba-mais" href="https://jornal.exemplo/vagas"' in post
    assert "Saiba mais →</a>" in (site / "index.html").read_text()
    assert '<enclosure url="https://oesteempauta.com/static/marca/og-padrao.jpg"' in rss


# ---------------------------------------------------------------- futebol

from oeste import futebol  # noqa: E402

RSS_SPFC = b"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>SPFC</title>
<item><title>Tricolor realiza penultimo treino antes do Athletico</title>
<link>https://www.saopaulofc.net/tricolor-treino</link>
<description>&lt;p&gt;O elenco treinou no CT da Barra Funda...&lt;/p&gt;</description>
<pubDate>Mon, 30 Nov 2026 18:00:00 +0000</pubDate></item>
<item><title>Futsal sub-20 vence classico</title>
<link>https://www.saopaulofc.net/futsal</link><description>x</description>
<pubDate>Mon, 30 Nov 2026 17:00:00 +0000</pubDate></item>
<item><title>Noticia antiga de outubro</title>
<link>https://www.saopaulofc.net/antiga</link><description>x</description>
<pubDate>Thu, 01 Oct 2026 12:00:00 +0000</pubDate></item>
</channel></rss>"""

HTML_PALMEIRAS = """<html><body>
<a href="https://palmeiras.com.br/noticias/palmeiras-recebe-coritiba-no-nubank-parque/">Palmeiras recebe o Coritiba no Nubank Parque pelo Brasileirão</a>
<a href="https://palmeiras.com.br/noticias/esportes/futsal-sub-20-se-despede/">Notícia velha de 2009</a>
<a href="/category/noticias/">Ver todas</a>
</body></html>"""

CFG_FUTEBOL = {
    "max_por_clube": 6, "idade_maxima_dias": 10, "tamanho_trecho": 240,
    "ignorar_termos": ["futsal"],
    "clubes": [
        {"id": "palmeiras", "nome": "Palmeiras", "site": "https://www.palmeiras.com.br",
         "fontes": [{"tipo": "html", "url": "https://www.palmeiras.com.br/",
                     "padrao_link": "^/(pt-br/)?noticias/(?!esportes/)[^/?#]+/?$"}]},
        {"id": "sao-paulo", "nome": "São Paulo", "site": "https://www.saopaulofc.net",
         "fontes": [{"tipo": "rss", "url": "https://fora.do.ar/feed"},
                    {"tipo": "rss", "url": "https://www.saopaulofc.net/feed/"}]},
        {"id": "santos", "nome": "Santos", "site": "https://www.santosfc.com.br",
         "fontes": [{"tipo": "rss", "url": "https://www.santosfc.com.br/feed/"}]},
    ],
}


@pytest.fixture
def pasta_futebol(pasta_temporaria, monkeypatch):
    monkeypatch.setattr(futebol, "ARQ_DADOS", pasta_temporaria / "data" / "futebol.json")
    monkeypatch.setattr(futebol, "ARQ_PUBLICADO", pasta_temporaria / "conteudo" / "futebol.json")
    monkeypatch.setattr(futebol, "PASTA_RASCUNHOS", pasta_temporaria / "rascunhos")
    return pasta_temporaria


def _paginas_futebol():
    return {"https://www.palmeiras.com.br/": HTML_PALMEIRAS, "https://www.saopaulofc.net/feed/": RSS_SPFC}


def test_futebol_coleta(pasta_futebol):
    momento = datetime(2026, 12, 1, 9, 0, tzinfo=FUSO)
    dados = futebol.coletar(NavegadorFalso(_paginas_futebol()), momento, CFG_FUTEBOL)
    clubes = {c["id"]: c for c in dados["clubes"]}

    spfc = clubes["sao-paulo"]
    assert [n["titulo"] for n in spfc["noticias"]] == ["Tricolor realiza penultimo treino antes do Athletico"]
    assert "saopaulofc.net/feed/" in spfc["status"]  # caiu para a 2ª fonte
    assert len(spfc["noticias"][0]["resumo"]) <= 240

    palm = clubes["palmeiras"]
    assert [n["link"] for n in palm["noticias"]] == [
        "https://palmeiras.com.br/noticias/palmeiras-recebe-coritiba-no-nubank-parque/"]
    assert palm["noticias"][0]["visto_em"] == momento.isoformat(timespec="seconds")

    assert clubes["santos"]["noticias"] == [] and "erro" in clubes["santos"]["status"]

    # site fora do ar na rodada seguinte: as notícias já coletadas continuam
    dados2 = futebol.coletar(NavegadorFalso({}), momento + timedelta(hours=2), CFG_FUTEBOL)
    palm2 = next(c for c in dados2["clubes"] if c["id"] == "palmeiras")
    assert palm2["noticias"][0]["visto_em"] == momento.isoformat(timespec="seconds")
    # ...até ficarem velhas
    dados3 = futebol.coletar(NavegadorFalso({}), momento + timedelta(days=11), CFG_FUTEBOL)
    assert all(not c["noticias"] for c in dados3["clubes"])


def test_futebol_robots_bloqueia(pasta_futebol):
    class NavegadorBloqueado:
        def baixar(self, url):
            raise futebol.Bloqueado(url)

    dados = futebol.coletar(NavegadorBloqueado(), datetime(2026, 12, 1, 9, 0, tzinfo=FUSO), CFG_FUTEBOL)
    assert all("robots.txt" in c["status"] for c in dados["clubes"])


def test_futebol_so_vai_ao_ar_depois_do_rascunho(pasta_futebol):
    momento = datetime(2026, 12, 1, 9, 0, tzinfo=FUSO)
    futebol.coletar(NavegadorFalso(_paginas_futebol()), momento, CFG_FUTEBOL)
    build.construir()
    pagina = (pasta_futebol / "_site" / "futebol.html").read_text(encoding="utf-8")
    assert "Tricolor realiza" not in pagina, "coleta sem aprovação não pode ir ao ar"
    assert "estreia em breve" in pagina

    futebol.preparar_rascunho(momento)
    revisao = (pasta_futebol / "rascunhos" / "2026-12-01" / "revisao.md").read_text(encoding="utf-8")
    assert "Futebol" in revisao and "https://www.saopaulofc.net/tricolor-treino" in revisao

    build.construir()
    pagina = (pasta_futebol / "_site" / "futebol.html").read_text(encoding="utf-8")
    assert "Tricolor realiza penultimo treino" in pagina
    assert 'href="https://www.saopaulofc.net/tricolor-treino"' in pagina
    assert "30 nov" in pagina
    assert 'href="futebol.html"' in (pasta_futebol / "_site" / "index.html").read_text(encoding="utf-8")


def test_noticia_policial_descartada_na_coleta():
    momento = datetime(2026, 11, 23, 15, 0, tzinfo=FUSO)
    item = {"titulo": "PM prende suspeito de roubo em Barueri", "link": "https://x/pm", "resumo": "", "publicado": None}
    assert collect.enriquecer(item, FONTES["pref-barueri"], SITE, momento) is None


def test_selecionar_ignora_policiais_ja_coletadas(pasta_temporaria):
    momento = datetime(2026, 11, 24, 6, 12, tzinfo=FUSO)
    base = {"resumo": "", "fonte": "F", "fonte_id": "f", "cidades": ["Barueri"], "publicado_em": None,
            "coletado_em": momento.isoformat()}
    util.gravar_json(util.PASTA_DADOS / "2026-11-24.json", [
        {**base, "id": "a", "titulo": "Suspeito preso", "link": "https://x/a", "editoria": "policial"},
        {**base, "id": "b", "titulo": "Vagas em Barueri", "link": "https://x/b", "editoria": "empregos"},
    ])
    assert [n["id"] for n in draft.selecionar(momento)] == ["b"]
