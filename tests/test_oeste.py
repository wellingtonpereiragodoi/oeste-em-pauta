"""Testes com dados de exemplo (não acessam a internet)."""
import json
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from oeste import build, collect, draft, materia, tempo, util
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
    monkeypatch.setattr(materia, "PASTA_MATERIAS", tmp_path / "materias")
    monkeypatch.setattr(tempo, "buscar", lambda sessao=None: PREVISAO)
    monkeypatch.setattr(build, "PASTA_MATERIAS", tmp_path / "materias")
    # os testes de coleta usam os jornais como fonte completa (sem o limite "só eventos"),
    # para exercitar filtro de região, duplicatas entre fontes e descarte de policiais
    fontes = [{k: v for k, v in f.items() if not (k == "so_editorias" and f.get("filtrar_regiao") and not f.get("abrangencia"))}
              for f in util.config_fontes()]
    monkeypatch.setattr(collect, "config_fontes", lambda: fontes)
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
    r = draft.gerar(datetime(2026, 11, 24, 6, 12, tzinfo=FUSO), navegador=NavegadorFalso({}))
    assert r["com_ia"]

    post = (pasta_temporaria / "posts" / "2026-11-24.md").read_text()
    # se a IA inventar uma seção policial, ela é descartada
    assert "## Segurança" not in post and "Suspeito detido" not in post
    assert "https://jornal.exemplo/barueri-vagas" in post and "https://folha.exemplo/vagas" in post
    assert "inventado" not in post
    assert "Tempo amanhã" in post and "temporais" in post  # previsão entra no resumo
    assert "Tempo amanhã" in (pasta_temporaria / "rascunhos" / "2026-11-24" / "newsletter.md").read_text()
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
    # botões de compartilhar em todas as redes (resumo completo e cada notícia dos cards)
    for rede in ("facebook.com/sharer", "x.com/intent/post", "t.me/share/url", "linkedin.com/sharing",
                 "threads.net/intent/post", "mailto:?subject=", "data-instagram"):
        assert rede in post, rede
    assert "utm_source=instagram" in post and "utm_source%3Dtelegram" in post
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
    assert "Saiba mais em Jornal de Barueri →</a>" in (site / "index.html").read_text()
    # home: carrossel com as notícias em destaque; avisos (cidade, resumo, app, anuncie) discretos no rodapé
    home = (site / "index.html").read_text()
    assert "data-carrossel" in home and 'href="posts/2026-11-24.html"' in home and "banner-noticia" in home
    assert "rodape-extra" in home and "Escolher minha cidade" not in home
    assert 'static/style.css?v=' in home and 'static/social.js?v=' in home
    assert "data-instalar" in home and "https://wa.me/" in home and "Resumo mais recente" not in home
    assert home.count("t.me/share/url") == home.count('class="card ')
    assert home.count('class="banner-slide banner-noticia') >= 1
    # cada resumo tem o próprio cartão de compartilhamento (1200x630) com a manchete
    assert '<enclosure url="https://oesteempauta.com/static/og/2026-11-24.jpg?v=' in rss
    assert '<meta property="og:image" content="https://oesteempauta.com/static/og/2026-11-24.jpg?v=' in post
    from PIL import Image
    assert Image.open(site / "static" / "og" / "2026-11-24.jpg").size == (1200, 630)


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


# ---------------------------------------------------------------- Instagram

def test_instagram_le_rascunho_e_gera_imagens(tmp_path, monkeypatch):
    from oeste import instagram

    pasta = tmp_path / "rascunhos" / "2026-12-01"
    pasta.mkdir(parents=True)
    (pasta / "instagram.md").write_text(
        "# Carrossel Instagram — 01/12/2026\n\n## Slides\n\n"
        "1. RESUMO DO DIA\n1º de dezembro de 2026\nManchete da capa\n"
        "2. BARUERI — Texto do segundo slide.\n"
        "3. Siga @oesteempauta2026 e leia em oesteempauta.com\n\n"
        "## Legenda\n\nLegenda do dia #Barueri\n", encoding="utf-8")
    monkeypatch.setattr(instagram, "RAIZ", tmp_path)

    slides, legenda = instagram.ler_rascunho("2026-12-01")
    assert slides[0] == "RESUMO DO DIA\n1º de dezembro de 2026\nManchete da capa"
    assert slides[1].startswith("BARUERI — ")
    assert legenda == "Legenda do dia #Barueri"

    arquivos = instagram.gerar("2026-12-01")
    assert [a.name for a in arquivos] == ["01.jpg", "02.jpg", "03.jpg"]


def test_instagram_recusa_rascunho_incompleto(tmp_path, monkeypatch):
    from oeste import instagram

    pasta = tmp_path / "rascunhos" / "2026-12-02"
    pasta.mkdir(parents=True)
    (pasta / "instagram.md").write_text("## Slides\n\n1. [ESCREVER]\n\n## Legenda\n\n[ESCREVER]\n", encoding="utf-8")
    monkeypatch.setattr(instagram, "RAIZ", tmp_path)
    with pytest.raises(ValueError):
        instagram.ler_rascunho("2026-12-02")


def test_instagram_escolhe_host_pelo_token():
    from oeste import instagram

    assert instagram._host("IGAAxyz") == "https://graph.instagram.com"
    assert instagram._host("EAAxyz") == "https://graph.facebook.com"


def test_instagram_slides_escuros_com_capa_completa():
    from oeste import instagram

    assert instagram._separar_cidade("OSASCO — Feirão de empregos") == ("OSASCO", "Feirão de empregos")
    assert instagram._nome_cidade("CARAPICUÍBA") == "Carapicuíba"
    total = 3
    for n, texto in enumerate(["RESUMO DO DIA — 02/12\nManchete do dia", "COTIA — Vacinação no sábado",
                               "Siga @oesteempauta2026"], 1):
        img = instagram.desenhar_slide(texto, n, total)
        assert img.size == (instagram.LARGURA, instagram.ALTURA)
        # fundo grafite no rodapé (nada de slide branco)
        assert img.getpixel((540, instagram.ALTURA - 20))[0] < 60


def test_push_monta_aviso_do_resumo_e_nao_envia_sem_chave(monkeypatch, capsys):
    from oeste import push, social

    dia = sorted(util.PASTA_POSTS.glob("*.md"))[-1].stem
    msg = push.mensagem(dia, util.config_site())
    assert msg["web_url"].endswith(f"/posts/{dia}.html?utm_source=push&utm_medium=notificacao&utm_campaign=resumo_{dia}")
    assert msg["idempotency_key"] == push.mensagem(dia, util.config_site())["idempotency_key"]
    monkeypatch.delenv("ONESIGNAL_API_KEY", raising=False)
    assert push.enviar(dia) == 0 and "não configurados" in capsys.readouterr().out
    monkeypatch.setenv("ONESIGNAL_APP_ID", "nao-e-um-id")
    assert social.push_app_id({}) == ""
    monkeypatch.setenv("ONESIGNAL_APP_ID", "8E0F2E3A-1111-4222-8333-123456789ABC")
    assert social.push_app_id({}) == "8e0f2e3a-1111-4222-8333-123456789abc"


def test_newsletter_monta_email_do_rascunho(tmp_path, monkeypatch):
    from oeste import newsletter

    pasta = tmp_path / "2026-12-04"
    pasta.mkdir()
    (pasta / "newsletter.md").write_text(
        "**Assunto:** Vagas e eventos da região\n\nOlá!\n\n## Empregos\n\n- **Vagas no Assaí** (Barueri) — 13 vagas. "
        "*Fonte: [Jornal de Barueri](https://jornaldebarueri.com.br/x)*\n\n---\nLeia no site: https://oesteempauta.com/posts/2026-12-04.html\n",
        encoding="utf-8")
    monkeypatch.setattr(newsletter, "PASTA_RASCUNHOS", tmp_path)
    assunto, corpo = newsletter.montar_html("2026-12-04", util.config_site())
    assert assunto == "Vagas e eventos da região"
    assert "Vagas no Assaí" in corpo and "https://jornaldebarueri.com.br/x" in corpo
    assert "{{ unsubscribe }}" in corpo and "Leia no site:" not in corpo
    assert "/posts/2026-12-04.html?utm_source=newsletter" in corpo


def test_newsletter_sem_chaves_nao_envia(monkeypatch, capsys):
    from oeste import newsletter

    for v in ("BREVO_API_KEY", "BREVO_LISTA_ID", "BREVO_REMETENTE"):
        monkeypatch.delenv(v, raising=False)
    assert newsletter.enviar("2026-12-04") == 0
    assert "não configurados" in capsys.readouterr().out


class _RespostaFalsa:
    def __init__(self, status, dados):
        self.status_code, self._dados, self.text = status, dados, json.dumps(dados)

    def json(self):
        return self._dados


def _brevo_falso(monkeypatch, tmp_path, resposta_campanha):
    """Brevo simulado. A chave não tem permissão de contatos: ler listas dá 403, como na conta real."""
    from oeste import newsletter

    (tmp_path / "2026-12-12").mkdir()
    (tmp_path / "2026-12-12" / "newsletter.md").write_text("**Assunto:** Teste\n\nOlá!\n", encoding="utf-8")
    monkeypatch.setattr(newsletter, "PASTA_RASCUNHOS", tmp_path)
    monkeypatch.setenv("BREVO_API_KEY", "chave-falsa")
    monkeypatch.setenv("BREVO_LISTA_ID", "3")
    monkeypatch.setenv("BREVO_REMETENTE", "teste@exemplo.com")
    chamadas = []
    sem_permissao = _RespostaFalsa(403, {"message": "api key is not authorized for resource \"contacts\"",
                                         "code": "permission_denied"})

    def falso_get(url, **kw):
        chamadas.append(("GET", url))
        return sem_permissao

    def falso_request(metodo, url, **kw):
        chamadas.append((metodo, url))
        if "/contacts" in url:
            return sem_permissao
        if url.endswith("/emailCampaigns") and metodo == "GET":
            return _RespostaFalsa(200, {"campaigns": []})
        if url.endswith("/emailCampaigns"):
            return resposta_campanha
        return _RespostaFalsa(204, {})

    monkeypatch.setattr(newsletter.requests, "get", falso_get)
    monkeypatch.setattr(newsletter.requests, "request", falso_request)
    return newsletter, chamadas


def test_newsletter_lista_vazia_avisa_sem_falhar(tmp_path, monkeypatch, capsys):
    vazia = _RespostaFalsa(400, {"code": "invalid_parameter",
                                 "message": "There are no contacts associated with the given recipients info"})
    newsletter, chamadas = _brevo_falso(monkeypatch, tmp_path, vazia)
    assert newsletter.enviar("2026-12-12") == 0
    assert "::warning" in capsys.readouterr().out
    assert not any(u.endswith("/sendNow") for _, u in chamadas)


def test_newsletter_outro_erro_do_brevo_continua_falhando(tmp_path, monkeypatch):
    erro = _RespostaFalsa(400, {"code": "invalid_parameter", "message": "Sender is not valid"})
    newsletter, _ = _brevo_falso(monkeypatch, tmp_path, erro)
    with pytest.raises(RuntimeError, match="Sender is not valid"):
        newsletter.enviar("2026-12-12")


def test_newsletter_envia_sem_precisar_ler_contatos(tmp_path, monkeypatch, capsys):
    newsletter, chamadas = _brevo_falso(monkeypatch, tmp_path, _RespostaFalsa(201, {"id": 7}))
    assert newsletter.enviar("2026-12-12") == 0
    assert "enviada (campanha 7)" in capsys.readouterr().out
    assert ("POST", "https://api.brevo.com/v3/emailCampaigns/7/sendNow") in chamadas
    assert not any("/contacts" in u for _, u in chamadas)


def test_fundo_social_so_aproveita_inscricoes_em_cursos():
    fonte = FONTES["fundo-social-sp"]
    site = util.config_site()
    agora = datetime(2026, 12, 5, 10, tzinfo=FUSO)
    curso = {"titulo": "Fundo Social de SP abre inscrições para cursos gratuitos de panificação",
             "resumo": "São 600 vagas na Escola de Qualificação.", "link": "https://www.fundosocial.sp.gov.br/a/",
             "publicado": agora}
    entrega = {"titulo": "Fundo Social de SP equipa Fundos Sociais Municipais com veículos 0 km",
               "resumo": "Entrega de 92 picapes.", "link": "https://www.fundosocial.sp.gov.br/b/", "publicado": agora}
    nova = collect.enriquecer(curso, fonte, site, agora)
    assert nova["editoria"] == "cursos" and nova["cidades"] == ["Estado de SP"]
    assert collect.enriquecer(entrega, fonte, site, agora) is None


def test_fotos_leves_gera_webp_nos_tres_tamanhos(tmp_path):
    from PIL import Image

    Image.new("RGB", (960, 540), "red").save(tmp_path / "foto.jpg")
    assert build.fotos_leves(tmp_path) == 3
    for largura in (480, 720, 960):
        with Image.open(tmp_path / f"foto-{largura}.webp") as im:
            assert im.size[0] == largura


def test_servicos_uteis_tem_so_links_https():
    import yaml
    from oeste.util import RAIZ

    dados = yaml.safe_load((RAIZ / "config" / "servicos.yaml").read_text(encoding="utf-8"))
    sites = [s["site"] for s in dados["transporte"] if s.get("site")] + [p["site"] for p in dados["prefeituras"].values()]
    assert sites and all(s.startswith("https://") for s in sites)
    assert set(dados["prefeituras"]) == set(util.config_site()["cidades"])


def test_agenda_da_semana_pega_so_os_ultimos_7_dias():
    from datetime import date
    from oeste.build import agenda_da_semana

    def n(titulo, editoria, dia):
        return {"titulo": titulo, "editoria": editoria, "data": date(2026, 12, dia), "cidades": []}

    secoes = agenda_da_semana([
        n("Vagas no Assaí", "Empregos", 10), n("Vagas antigas", "Empregos", 3),
        n("Curso de informática", "Cursos gratuitos", 4), n("Show", "Eventos", 9), n("Obra", "Geral", 10),
        n("Vagas no Assaí", "Empregos", 9),  # repetida
    ])
    assert [s["ancora"] for s in secoes] == ["empregos", "cursos", "eventos"]
    assert [[x["titulo"] for x in s["itens"]] for s in secoes] == [["Vagas no Assaí"], ["Curso de informática"], ["Show"]]


def test_minha_cidade_lista_as_mais_recentes_de_cada_cidade():
    from oeste.build import minha_cidade

    noticias = [
        {"titulo": f"N{i}", "cidades": ["Cotia"] if i % 2 else ["Osasco"], "editoria": "Cursos Gratuitos",
         "data_curta": "1 dez 2026", "post": "2026-12-01"} for i in range(10)
    ]
    cidades = [{"nome": "Cotia", "slug": "cotia"}, {"nome": "Jandira", "slug": "jandira"}]
    saida = minha_cidade(cidades, noticias)
    assert [n["t"] for n in saida["cotia"]["itens"]] == ["N1", "N3", "N5", "N7"]
    assert saida["cotia"]["itens"][0]["es"] == "cursos-gratuitos"
    assert saida["jandira"] == {"nome": "Jandira", "itens": []}


def test_leia_tambem_prefere_mesma_cidade_e_nao_repete_o_dia():
    from datetime import date
    from oeste.build import leia_tambem

    def n(titulo, post, cidades, editoria, dia):
        return {"titulo": titulo, "post": post, "cidades": cidades, "editoria": editoria, "data": date(2026, 12, dia)}

    atual = {"slug": "2026-12-04", "noticias": [n("Vagas em Cotia", "2026-12-04", ["Cotia"], "Empregos", 4)]}
    todas = atual["noticias"] + [
        n("Show em Osasco", "2026-12-03", ["Osasco"], "Eventos", 3),
        n("Curso em Cotia", "2026-12-01", ["Cotia"], "Cursos Gratuitos", 1),
        n("Vagas em Osasco", "2026-12-02", ["Osasco"], "Empregos", 2),
        n("Vagas em Cotia", "2026-12-03", ["Cotia"], "Empregos", 3),  # título repetido: fica de fora
    ]
    titulos = [x["titulo"] for x in leia_tambem(atual, todas)]
    assert titulos == ["Curso em Cotia", "Vagas em Osasco"]


def test_jornais_so_trazem_eventos():
    """Desde 06/12/2026 os jornais só alimentam a editoria Eventos; o resto vem de fontes oficiais."""
    site = util.config_site()
    momento = datetime(2026, 12, 6, 15, 0, tzinfo=FUSO)
    jornal = FONTES["jornal-barueri"]
    assert jornal["so_editorias"] == ["eventos"]

    def item(titulo):
        return {"titulo": titulo, "link": "https://jornal.exemplo/" + str(abs(hash(titulo))), "resumo": "", "publicado": momento}

    assert collect.enriquecer(item("Barueri abre 300 vagas de emprego na Casa do Trabalhador"), jornal, site, momento) is None
    show = collect.enriquecer(item("Barueri recebe show gratuito de Natal no Parque"), jornal, site, momento)
    assert show and show["editoria"] == "eventos"
    # evento de fora da região continua barrado
    assert collect.enriquecer(item("Campinas recebe show gratuito de Natal"), jornal, site, momento) is None


def test_html_com_data_numerica_e_exigir_data():
    fonte = {"id": "camara", "nome": "Câmara", "url": "https://camara.exemplo/", "padrao_link": r"^/noticia/\d+/[^/?#]+$",
             "remover_do_titulo": r"^\d{2}/\d{2}/\d{4}\s+\d{2}:\d{2}\s+",
             "data_no_texto": r"(?P<dia>\d{2})/(?P<mes>\d{2})/(?P<ano>\d{4})", "exigir_data": True}
    html = """<a href="/noticia/1101/sessao">03/12/2026 16:30 Câmara Municipal realiza 38ª Sessão Ordinária</a>
              <a href="/noticia/900/antiga">Câmara Municipal realiza a 30ª Sessão Ordinária de 2026</a>"""
    itens = collect.ler_html(fonte, html, FUSO)
    assert [i["titulo"] for i in itens] == ["Câmara Municipal realiza 38ª Sessão Ordinária"]
    assert itens[0]["publicado"].date().isoformat() == "2026-12-03"


# ---------------------------------------------------------------- matérias próprias (fontes oficiais)

PAGINA_OFICIAL = """<html><body><nav><p>Menu principal da prefeitura com muitos links e serviços para o cidadão</p></nav>
<article><ul class="menu"><li><a href="/a">Credencial de Estacionamento em Vagas Especiais da prefeitura</a></li></ul><h1>Barueri disponibiliza 53 vagas</h1>
<p>A Casa do Trabalhador de Barueri divulgou nesta segunda-feira uma nova lista com 53 vagas de emprego para moradores.</p>
<p>As oportunidades são para auxiliar de limpeza, operador de empilhadeira e vendedor, com salários a partir de R$ 1.800.</p>
<p>Os interessados devem comparecer à unidade na avenida principal a partir de terça-feira, das 8h às 17h, com documento e carteira de trabalho.</p>
</article><footer><p>Prefeitura de Barueri - todos os direitos reservados 2026</p></footer></body></html>"""

MATERIA_OK = {
    "titulo": "Casa do Trabalhador de Barueri oferece 53 vagas",
    "chamada": "Procurando emprego? Barueri tem 53 vagas abertas a partir de terça",
    "linha_fina": "Há chances para limpeza, logística e vendas; atendimento começa na terça.",
    "paragrafos": [
        "Moradores de Barueri em busca de trabalho têm 53 novas oportunidades na Casa do Trabalhador.",
        "Entre as funções estão auxiliar de limpeza, operador de empilhadeira e vendedor. A remuneração parte de R$ 1.800.",
        "O atendimento acontece a partir de terça, das 8h às 17h. É preciso levar documento com foto e a carteira de trabalho.",
    ],
    "servico": ["Horário: das 8h às 17h"],
}


def test_extrair_texto_ignora_menu_e_rodape():
    texto = materia.extrair_texto(PAGINA_OFICIAL)
    assert "53 vagas de emprego" in texto and "8h às 17h" in texto
    assert "Menu principal" not in texto and "direitos reservados" not in texto and "Credencial" not in texto


def test_checagens_de_numeros_e_copia():
    fonte = materia.extrair_texto(PAGINA_OFICIAL)
    assert materia.numeros_inventados(MATERIA_OK, fonte) == []
    assert materia.trechos_copiados(MATERIA_OK, fonte) == []
    inventada = dict(MATERIA_OK, paragrafos=MATERIA_OK["paragrafos"] + ["São 120 vagas no total, com salário de R$ 2.500."])
    assert materia.numeros_inventados(inventada, fonte) == ["120", "2500"]
    copiada = dict(MATERIA_OK, paragrafos=MATERIA_OK["paragrafos"] + [
        "Os interessados devem comparecer à unidade na avenida principal a partir de terça-feira."])
    assert materia.trechos_copiados(copiada, fonte) == [
        "os interessados devem comparecer a unidade na avenida principal a partir de terca feira"]


def test_copia_ignora_listas_de_fatos():
    fonte = ("Os passeios acontecem nos dias 11, 12, 13, 18, 19, 20, 26 e 27 de dezembro. As turmas serão em "
             "Poá, Ribeirão Pires, Rio Grande da Serra, Salesópolis, Santo André e Suzano, na capital.")
    m = {"titulo": "Passeios", "paragrafos": [
        "O trem roda nos dias 11, 12, 13, 18, 19, 20, 26 e 27 de dezembro.",
        "Há turmas em Poá, Ribeirão Pires, Rio Grande da Serra, Salesópolis, Santo André e Suzano, na capital."]}
    assert materia.trechos_copiados(m, fonte) == []
    # "trio" virou "três atletas": contagem por extenso não é número inventado
    assert materia.numeros_inventados({"titulo": "x", "paragrafos": ["As três atletas venceram."]}, "O trio venceu.") == []


PREVISAO = {"time": ["2026-11-24", "2026-11-25", "2026-11-26"], "weather_code": [3, 95, 0],
            "temperature_2m_max": [27.4, 29.6, 31], "temperature_2m_min": [17.2, 18.4, 19],
            "precipitation_probability_max": [10, 85, 0]}


def test_frase_do_tempo():
    momento = datetime(2026, 11, 24, 18, 40, tzinfo=FUSO)
    f = tempo.frase(momento, PREVISAO)
    assert "amanhã (quarta, 25/11)" in f and "temporais" in f and "mínima de 18°C e máxima de 30°C" in f
    assert "85%" in f and "guarda-chuva" in f and "open-meteo.com" in f
    assert tempo.frase(momento, None) == "" and tempo.frase(momento, {"time": []}) == ""


def _noticia_oficial():
    return {"id": "abc123", "titulo": "Barueri disponibiliza 53 vagas de emprego a partir de terça",
            "link": "https://portal.barueri.sp.gov.br/Noticia/21-11-2026-barueri-disponibiliza-53-vagas",
            "resumo": "", "fonte": "Prefeitura de Barueri", "fonte_id": "pref-barueri", "cidades": ["Barueri"],
            "editoria": "empregos"}


def test_gerar_materias_so_fontes_oficiais_e_com_checagem(tmp_path):
    site = util.config_site()
    momento = datetime(2026, 11, 24, 6, 12, tzinfo=FUSO)
    oficial = _noticia_oficial()
    do_jornal = dict(oficial, id="jor1", link="https://jornal.exemplo/vagas", fonte="Jornal de Barueri", fonte_id="jornal-barueri")
    navegador = NavegadorFalso({oficial["link"]: PAGINA_OFICIAL, do_jornal["link"]: PAGINA_OFICIAL})
    chamadas = []

    def ia(prompt, modelo):
        chamadas.append(prompt)
        return MATERIA_OK

    feitas, alertas = materia.gerar_materias([(do_jornal, "empregos"), (oficial, "empregos")], site, momento,
                                             navegador, ia, util.config_fontes(), tmp_path)
    assert len(chamadas) == 1 and "Prefeitura de Barueri" in chamadas[0]  # jornal nunca vira matéria
    assert len(feitas) == 1 and alertas == []
    texto = (tmp_path / (feitas[0]["slug"] + ".md")).read_text()
    assert "Casa do Trabalhador de Barueri oferece 53 vagas" in texto
    assert oficial["link"] in texto and "### Serviço" in texto
    assert "53 vagas de emprego para moradores" not in texto  # o texto da fonte não é guardado

    # IA inventa número: matéria descartada, editor avisado
    inventa = dict(MATERIA_OK, paragrafos=MATERIA_OK["paragrafos"] + ["Serão 900 contratações até março."])
    feitas, alertas = materia.gerar_materias([(dict(oficial, id="x2"), "empregos")], site, momento, navegador,
                                             lambda p, m: inventa, util.config_fontes(), tmp_path / "b")
    assert feitas == [] and "900" in alertas[0]


def test_materia_vira_pagina_e_resumo_aponta_para_ela(pasta_temporaria):
    site_cfg = util.config_site()
    momento = datetime(2026, 11, 24, 6, 12, tzinfo=FUSO)
    oficial = _noticia_oficial()
    feitas, _ = materia.gerar_materias([(oficial, "empregos")], site_cfg, momento,
                                       NavegadorFalso({oficial["link"]: PAGINA_OFICIAL}), lambda p, m: MATERIA_OK,
                                       util.config_fontes())
    (pasta_temporaria / "posts").mkdir()
    (pasta_temporaria / "posts" / "2026-11-24.md").write_text(
        "---\ntitulo: Resumo\ndata: 2026-11-24\n---\n\nAbertura.\n\n## Empregos\n\n"
        f"- **53 vagas em Barueri** (Barueri) — A Casa do Trabalhador tem vagas. *Fonte: [Prefeitura de Barueri]({oficial['link']})*\n",
        encoding="utf-8")
    build.construir()
    site = pasta_temporaria / "_site"
    slug = feitas[0]["slug"]
    pagina = (site / "noticias" / f"{slug}.html").read_text()
    assert "Casa do Trabalhador de Barueri oferece 53 vagas" in pagina and oficial["link"] in pagina
    assert "Ver o original" in pagina and "NewsArticle" in pagina
    resumo = (site / "posts" / "2026-11-24.html").read_text()
    assert f"../noticias/{slug}.html" in resumo and "Leia a matéria completa" in resumo
    assert f"noticias/{slug}.html" in (site / "cidade" / "barueri.html").read_text()
    capa = (site / "index.html").read_text()
    assert "Matérias do" in capa and f'href="noticias/{slug}.html"' in capa
    assert "Procurando emprego? Barueri tem 53 vagas abertas" in capa and "Continuar lendo" in capa


def test_ler_json_api_jandira_e_enel():
    jandira = FONTES["pref-jandira"]
    corpo = b"""{"statusCode":200,"data":[{"titulo":"Casa do Trabalhador de Jandira anuncia processos seletivos ",
      "descricao":"<p><em>Sele&ccedil;&otilde;es na quarta para vagas com sal&aacute;rios de at&eacute; R$ 2.500</em></p>",
      "data_publicacao":"2026-12-04T00:00:00.000Z","imagem":"https://apisite.jandira.sp.gov.br/uploads/a.png","id":"219"}]}"""
    [i] = collect.ler_json_api(jandira, corpo, FUSO)
    assert i["link"] == "https://portal.jandira.sp.gov.br/noticias-separada/219"
    assert i["titulo"] == "Casa do Trabalhador de Jandira anuncia processos seletivos"
    assert "Seleções na quarta" in i["resumo"] and i["publicado"].date().isoformat() == "2026-12-04"
    enel = FONTES["enel-sp"]
    corpo = b"""{"results":[{"type":"news","content":{"title":"Bandeira tarif\\u00e1ria de dezembro \\u00e9 verde",
      "date":"dezembro 01, 2026 ","url":"/pt-saopaulo/midia/news/d202612-bandeira.html","description":"","image":"/x.jpg"}}]}"""
    [i] = collect.ler_json_api(enel, corpo, FUSO)
    assert i["link"] == "https://www.enel.com.br/pt-saopaulo/midia/news/d202612-bandeira.html"
    assert i["publicado"].date().isoformat() == "2026-12-01" and i["titulo"].startswith("Bandeira tarifária")


def test_sitemap_viaoeste_com_titulo_da_pagina(pasta_temporaria, monkeypatch):
    fonte = dict(FONTES["viaoeste"])
    sitemap = b"""<?xml version="1.0"?><urlset>
      <url><loc>https://rodovias.motiva.com.br/viaoeste/noticias/2026/dezembro/viaoeste-interdita-acesso-a-alphaville/</loc><lastmod>2026-12-05T10:00:00Z</lastmod></url>
      <url><loc>https://rodovias.motiva.com.br/viaoeste/noticias/2025/abril/pagina-antiga-editada/</loc><lastmod>2026-12-05T10:00:00Z</lastmod></url>
      <url><loc>https://rodovias.motiva.com.br/viaoeste/servicos/</loc><lastmod>2026-12-05T10:00:00Z</lastmod></url>
    </urlset>"""
    artigo = """<html><head><meta property="og:title" content="ViaOeste interdita acesso a Alphaville na Castello Branco neste sábado"/>
      <meta property="og:description" content="Bloqueio noturno no km 23 para obras."/></head></html>"""
    monkeypatch.setattr(collect, "config_fontes", lambda: [fonte])
    nav = NavegadorFalso({fonte["url"]: sitemap,
                          "https://rodovias.motiva.com.br/viaoeste/noticias/2026/dezembro/viaoeste-interdita-acesso-a-alphaville/": artigo})
    rel = collect.coletar(nav, datetime(2026, 12, 6, 15, 0, tzinfo=FUSO))
    noticias = util.ler_json(pasta_temporaria / "data" / "2026-12-06.json", [])
    assert [n["titulo"] for n in noticias] == ["ViaOeste interdita acesso a Alphaville na Castello Branco neste sábado"]
    assert noticias[0]["resumo"] == "Bloqueio noturno no km 23 para obras." and rel["novas"] == 1


def test_ia_divide_materias_e_usa_reserva(monkeypatch):
    from oeste import ia
    from oeste.gemini import ErroGemini
    monkeypatch.setenv("GEMINI_API_KEY", "x")
    monkeypatch.setenv("GROQ_API_KEY", "y")
    chamados = []

    def falso(nome, prov, prompt):
        chamados.append(nome)
        if prompt == "limite" and nome == "groq":
            raise ErroGemini("HTTP 429")
        return {"ok": nome}

    monkeypatch.setattr(ia, "_chamar", falso)
    site = util.config_site()
    # matérias alternam: 0 -> groq, 1 -> gemini, 2 -> groq
    assert [ia.gerar("p", "materias", i, site)["_ia"] for i in range(3)] == ["groq", "gemini", "groq"]
    # Groq no limite: a mesma matéria vai para o Gemini
    chamados.clear()
    assert ia.gerar("limite", "materias", 0, site)["_ia"] == "gemini" and chamados == ["groq", "gemini"]
    # resumo do dia: Gemini primeiro
    assert ia.gerar("p", "resumo", 0, site)["_ia"] == "gemini"
    # sem a chave da Groq, tudo vai para o Gemini
    monkeypatch.delenv("GROQ_API_KEY")
    assert [ia.gerar("p", "materias", i, site)["_ia"] for i in range(2)] == ["gemini", "gemini"]


# ---------------------------------------------------------------- Facebook

def _rascunho_facebook(tmp_path, dia="2026-12-07"):
    pasta = tmp_path / "rascunhos" / dia
    pasta.mkdir(parents=True)
    (pasta / "instagram.md").write_text(
        "## Slides\n\n1. Capa\n2. Vagas\n\n## Legenda\n\nLegenda do dia #Barueri\n", encoding="utf-8")
    imgs = tmp_path / "static" / "instagram" / dia
    imgs.mkdir(parents=True)
    for n in (2, 1):
        (imgs / f"{n:02d}.jpg").write_bytes(b"x")


def test_facebook_sem_secrets_nao_publica(tmp_path, monkeypatch, capsys):
    from oeste import facebook

    monkeypatch.delenv("FACEBOOK_PAGE_TOKEN", raising=False)
    monkeypatch.delenv("FACEBOOK_PAGE_ID", raising=False)
    monkeypatch.setattr(facebook, "RAIZ", tmp_path)
    assert facebook.publicar("2026-12-07", "https://oesteempauta.com") is None
    assert "Facebook desligado" in capsys.readouterr().out


def test_facebook_publica_album_com_legenda_e_registra(tmp_path, monkeypatch):
    from oeste import facebook, instagram

    _rascunho_facebook(tmp_path)
    monkeypatch.setattr(facebook, "RAIZ", tmp_path)
    monkeypatch.setattr(facebook, "REGISTRO", tmp_path / "data" / "facebook.json")
    monkeypatch.setattr(instagram, "RAIZ", tmp_path)
    monkeypatch.setenv("FACEBOOK_PAGE_TOKEN", "EAAteste")
    monkeypatch.setenv("FACEBOOK_PAGE_ID", "123")
    chamadas = []

    def falso(url, params):
        chamadas.append((url, params))
        return {"id": f"f{len(chamadas)}"} if url.endswith("/photos") else {"id": "123_999"}

    monkeypatch.setattr(facebook, "_post", falso)
    assert facebook.publicar("2026-12-07", "https://oesteempauta.com/") == "123_999"

    fotos = [p for u, p in chamadas if u.endswith("/123/photos")]
    assert [p["url"] for p in fotos] == ["https://oesteempauta.com/static/instagram/2026-12-07/01.jpg",
                                        "https://oesteempauta.com/static/instagram/2026-12-07/02.jpg"]
    assert all(p["published"] == "false" for p in fotos)
    url, feed = chamadas[-1]
    assert url.endswith("/123/feed") and feed["message"] == "Legenda do dia #Barueri"
    assert feed["attached_media[0]"] == '{"media_fbid": "f1"}' and feed["attached_media[1]"] == '{"media_fbid": "f2"}'
    assert facebook.registro() == {"2026-12-07": "123_999"}

    chamadas.clear()  # segunda vez: já registrado, não posta de novo
    assert facebook.publicar("2026-12-07", "https://oesteempauta.com") == "123_999"
    assert chamadas == []


def test_curiosidades_tem_fonte_e_todas_as_cidades():
    import yaml
    from oeste.util import RAIZ

    dados = yaml.safe_load((RAIZ / "config" / "curiosidades.yaml").read_text(encoding="utf-8"))
    cidades = set(util.config_site()["cidades"])
    for c in dados["curiosidades"]:
        assert c["cidade"] in cidades
        assert c["chamada"].startswith("...") and c["chamada"].endswith("?")
        assert 40 <= len(c["texto"]) <= 260, c["chamada"]
        assert c["fonte"]["url"].startswith("https://") and c["fonte"]["nome"]
    assert {c["cidade"] for c in dados["curiosidades"]} == cidades


def test_curiosidade_do_dia_alterna_cidades_e_itens():
    from datetime import date, timedelta

    lista = [{"cidade": "A", "chamada": "a1"}, {"cidade": "A", "chamada": "a2"}, {"cidade": "B", "chamada": "b1"}]
    inicio = date(2026, 12, 11)
    dias = [build.curiosidade_do_dia(inicio + timedelta(d), ["A", "B", "C"], lista)["cidade"] for d in range(6)]
    assert all(dias[i] != dias[i + 1] for i in range(5))  # nunca a mesma cidade dois dias seguidos
    chamadas_a = {build.curiosidade_do_dia(inicio + timedelta(d), ["A", "B"], lista)["chamada"]
                  for d in range(8)} - {"b1"}
    assert chamadas_a == {"a1", "a2"}
    assert build.curiosidade_do_dia(inicio, ["A"], []) is None


def test_renovar_token_da_pagina_so_confere(monkeypatch):
    from oeste import instagram

    chamadas = []

    def falso(metodo, url, **params):
        chamadas.append(url)
        return {"data": {"is_valid": True, "expires_at": 0}} if "debug_token" in url else {"id": "1"}

    monkeypatch.setenv("INSTAGRAM_ACCESS_TOKEN", "EAAteste")
    monkeypatch.setattr(instagram, "_chamar", falso)
    assert instagram.renovar() == ""
    assert not any("refresh_access_token" in u for u in chamadas)


def test_renovar_token_facebook_perto_de_vencer_falha(monkeypatch):
    import time as _time

    import pytest

    from oeste import instagram

    def falso(metodo, url, **params):
        if "debug_token" in url:
            return {"data": {"expires_at": int(_time.time()) + 5 * 86400}}
        return {"id": "1"}

    monkeypatch.setenv("INSTAGRAM_ACCESS_TOKEN", "EAAteste")
    monkeypatch.setattr(instagram, "_chamar", falso)
    with pytest.raises(SystemExit):
        instagram.renovar()


class _RespostaFalsa:
    def __init__(self, status, dados, headers=None):
        import json as _json
        self.status_code, self._dados, self.headers = status, dados, headers or {}
        self.content = _json.dumps(dados).encode()
        self.text = self.content.decode()

    def json(self):
        return self._dados


def test_meta_limite_nao_repete(monkeypatch):
    """Desde 14/12/2026: limite de chamadas da Meta = uma tentativa só, sem esperar nem repetir."""
    import pytest
    import requests

    from oeste import instagram

    chamadas, esperas = [], []

    def falso(*a, **k):
        chamadas.append(1)
        return _RespostaFalsa(403, {"error": {"code": 4, "message": "Application request limit reached"}},
                              {"X-App-Usage": '{"call_count":100}'})

    monkeypatch.setattr(requests, "request", falso)
    monkeypatch.setattr(instagram.time, "sleep", esperas.append)
    with pytest.raises(RuntimeError, match="código 4"):
        instagram._chamar("POST", "https://graph.facebook.com/x/media_publish", creation_id="9")
    assert len(chamadas) == 1 and esperas == []

def test_meta_imagem_ainda_nao_no_ar_tenta_de_novo(monkeypatch):
    import requests

    from oeste import instagram

    recusa = {"error": {"code": 9004, "message": "The image format is not supported."}}
    respostas = [_RespostaFalsa(400, recusa), _RespostaFalsa(400, recusa), _RespostaFalsa(200, {"id": "7"})]
    esperas = []
    monkeypatch.setattr(requests, "request", lambda *a, **k: respostas.pop(0))
    monkeypatch.setattr(instagram.time, "sleep", esperas.append)
    assert instagram._chamar("POST", "https://graph.facebook.com/x/media", image_url="https://s/01.jpg") == {"id": "7"}
    assert esperas == [30, 60]


def test_meta_outros_erros_nao_repetem(monkeypatch):
    import pytest
    import requests

    from oeste import instagram

    chamadas = []

    def falso(*a, **k):
        chamadas.append(1)
        return _RespostaFalsa(400, {"error": {"code": 190, "message": "Invalid OAuth access token"}})

    monkeypatch.setattr(requests, "request", falso)
    monkeypatch.setattr(instagram.time, "sleep", lambda s: None)
    with pytest.raises(RuntimeError, match="código 190"):
        instagram._chamar("POST", "https://graph.facebook.com/x/media", image_url="https://s/01.jpg")
    assert len(chamadas) == 1


AGORA_PUBLICAR = 1797289620.0  # 2026-12-14T23:07:00Z


def _meta_falsa(status, post_ts, chamadas=None, erro="API da Meta recusou (403, código 4): Application request limit reached"):
    def falso(metodo, url, _repetir=True, **params):
        if chamadas is not None:
            chamadas.append((metodo, url.rsplit("/", 1)[-1]))
        if url.endswith("media_publish"):
            raise RuntimeError(erro)
        if url.endswith("/77"):
            return {"status_code": status}
        return {"data": [{"id": "999", "timestamp": post_ts}] if post_ts else []}
    return falso


def test_publicar_container_meta_erra_mas_publicou(monkeypatch):
    from oeste import instagram

    chamadas = []
    monkeypatch.setattr(instagram, "_chamar", _meta_falsa("PUBLISHED", "2026-12-14T23:07:10+0000", chamadas))
    monkeypatch.setattr(instagram.time, "time", lambda: AGORA_PUBLICAR)
    assert instagram._publicar_container("https://g/v", "1", "77", "EAA") == "999"
    assert [c for c in chamadas if c[1] == "media_publish"] == [("POST", "media_publish")]


def test_publicar_container_status_error_mas_post_saiu(monkeypatch):
    """14/12/2026: a Meta recusou por limite, o container ficou ERROR e o carrossel saiu mesmo assim."""
    from oeste import instagram

    chamadas = []
    monkeypatch.setattr(instagram, "_chamar", _meta_falsa("ERROR", "2026-12-14T23:07:10+0000", chamadas))
    monkeypatch.setattr(instagram.time, "time", lambda: AGORA_PUBLICAR)
    assert instagram._publicar_container("https://g/v", "1", "77", "EAA") == "999"
    assert [c for c in chamadas if c[1] == "media_publish"] == [("POST", "media_publish")]


def test_publicar_container_published_sem_lista_de_posts(monkeypatch):
    from oeste import instagram

    monkeypatch.setattr(instagram, "_chamar", _meta_falsa("PUBLISHED", None))
    monkeypatch.setattr(instagram.time, "time", lambda: AGORA_PUBLICAR)
    assert instagram._publicar_container("https://g/v", "1", "77", "EAA") == "publicado-container-77"


def test_publicar_container_ainda_nao_publicado_nao_repete(monkeypatch):
    """Recusa, container FINISHED e o último post é antigo: uma tentativa só, e o erro sobe."""
    import pytest

    from oeste import instagram

    chamadas, esperas = [], []
    monkeypatch.setattr(instagram, "_chamar", _meta_falsa("FINISHED", "2026-12-13T23:07:00+0000", chamadas,
                                                          "API da Meta recusou (403, código 4): limite"))
    monkeypatch.setattr(instagram.time, "time", lambda: AGORA_PUBLICAR)
    monkeypatch.setattr(instagram.time, "sleep", esperas.append)
    with pytest.raises(RuntimeError, match="código 4"):
        instagram._publicar_container("https://g/v", "1", "77", "EAA")
    assert [c for c in chamadas if c[1] == "media_publish"] == [("POST", "media_publish")] and esperas == []


def test_publicar_container_erro_no_container_desiste(monkeypatch):
    import pytest

    from oeste import instagram

    monkeypatch.setattr(instagram, "_chamar", _meta_falsa("ERROR", "2026-12-13T23:07:00+0000",
                                                          erro="API da Meta recusou (400, código -1): Fatal"))
    monkeypatch.setattr(instagram.time, "time", lambda: AGORA_PUBLICAR)
    with pytest.raises(RuntimeError, match="Fatal"):
        instagram._publicar_container("https://g/v", "1", "77", "EAA")



# ------------------------------------------------------------------ vídeo curto (oeste/video.py)
POST_VIDEO = """---
titulo: "Destaques"
data: 2026-12-16
---

## Política

- **Câmara de Jandira entra em recesso de fim de ano** (Jandira) — Texto. *Fonte: [Câmara](https://camara.exemplo/a)*

## Eventos

- **Quebra-Nozes gratuito no sábado** (Carapicuíba) — Texto. *Fonte: [Jornal](https://jornal.exemplo/b)*

## Cursos gratuitos

- **Butantan cria curso técnico em biofármacos** (Estado de SP) — Texto. *Fonte: [Governo](https://gov.exemplo/c)*
"""


def _post_video(tmp_path):
    from oeste import video
    caminho = tmp_path / "2026-12-16.md"
    caminho.write_text(POST_VIDEO, encoding="utf-8")
    post = build.ler_post(caminho)
    post["noticias"] = build.extrair_noticias(caminho, post)
    return video, post, video.roteiro(post, build.destaques_do_dia(post, 6))


def test_video_roteiro_so_repete_cidade_e_titulo(tmp_path):
    video, post, trechos = _post_video(tmp_path)
    assert [t["tipo"] for t in trechos] == ["capa", "noticia", "noticia", "noticia", "fecho"]
    assert "Quarta-feira, 16 de dezembro" in trechos[0]["texto"]
    textos = {t["noticia"]["titulo"]: t["texto"] for t in trechos if t["tipo"] == "noticia"}
    # a cidade já está no título: não repete
    assert textos["Câmara de Jandira entra em recesso de fim de ano"] == "Câmara de Jandira entra em recesso de fim de ano."
    assert textos["Quebra-Nozes gratuito no sábado"] == "Carapicuíba. Quebra-Nozes gratuito no sábado."
    assert textos["Butantan cria curso técnico em biofármacos"].startswith("Estado de São Paulo. ")


def test_video_sem_enfeites(tmp_path):
    video, post, trechos = _post_video(tmp_path)
    # pedido do Wellington em 18/12: sem confete, brilho ou outros enfeites nas cenas
    assert not hasattr(video, "Particulas")
    assert all("efeito" not in t for t in trechos)


def test_video_fecho_sem_botao_falso(tmp_path):
    # pedido do Wellington em 18/12: o "Seguir" desenhado no fim do vídeo parecia botão e não abria nada
    video, post, trechos = _post_video(tmp_path)
    q = video.CenaFecho(3.0, 3, "oesteempauta2026").quadro(2.5).convert("RGB")
    # onde ficava o botão coral (x 80-440, y 1290-1386) agora só há o fundo escuro
    assert all(sum(q.getpixel((x, 1338))) < 200 for x in range(100, 420, 20))


def test_video_legenda_tem_creditos(tmp_path):
    video, post, trechos = _post_video(tmp_path)
    cfg = video.config_video({"video": {"musica": "midia/musica/inspired.mp3"}})
    img = {"tipo": "banco", "autor": "Fulano", "licenca": "CC BY-SA 4.0", "acervo": "Wikimedia Commons"}
    texto = video.legenda(post, {"url": "https://oesteempauta.com"}, cfg, trechos, [img, img])
    assert "https://oesteempauta.com/posts/2026-12-16.html" in texto
    assert '"Inspired" Kevin MacLeod (incompetech.com)' in texto
    assert texto.count("Fulano (CC BY-SA 4.0, Wikimedia Commons)") == 1
    with pytest.raises(SystemExit):
        video.credito_musica({"musica": "midia/musica/outra.mp3", "musica_credito": ""})


def test_video_musicas_existem():
    from oeste import video
    for arquivo in video.MUSICAS_LIVRES:
        assert (util.RAIZ / "midia" / "musica" / arquivo).is_file()
    assert (util.RAIZ / video.config_video()["musica"]).is_file()


def test_video_quadro_vertical(tmp_path):
    video, post, trechos = _post_video(tmp_path)
    cena = video.CenaNoticia(trechos[1], {"tipo": "padrao"}, 1, 3, 3.0, "Quarta-feira, 16 de dezembro")
    for t in (0.0, 1.5):
        assert cena.quadro(t).size == (1080, 1920)
    assert video.CenaCapa(2.0, 3, "Quarta-feira").quadro(1.0).size == (1080, 1920)
    assert video.CenaFecho(2.0, 3, "oesteempauta2026").quadro(1.5).size == (1080, 1920)


def test_reels_publica_uma_vez_e_registra(tmp_path, monkeypatch):
    from oeste import instagram as ig
    from oeste import reels

    monkeypatch.setattr(reels, "REGISTRO", tmp_path / "reels.json")
    monkeypatch.setattr(reels, "PASTA_VIDEO", tmp_path / "_video")
    pasta = tmp_path / "_video" / "2026-12-17"
    pasta.mkdir(parents=True)
    (pasta / "resumo-do-dia.mp4").write_bytes(b"mp4")
    (pasta / "legenda.txt").write_text("Resumo do dia\n", encoding="utf-8")
    monkeypatch.setenv("INSTAGRAM_ACCESS_TOKEN", "IGtoken")
    monkeypatch.setenv("INSTAGRAM_USER_ID", "123")
    monkeypatch.setattr(reels.time, "sleep", lambda s: None)
    chamadas = []

    def chamar(metodo, url, _repetir=True, **params):
        chamadas.append((metodo, url, params))
        if url.endswith("/media"):
            return {"id": "c1"}
        if url.endswith("/media_publish"):
            return {"id": "p1"}
        return {"status_code": "FINISHED"}

    monkeypatch.setattr(ig, "_chamar", chamar)
    assert reels.publicar_instagram("2026-12-17", "https://oesteempauta.com") == "p1"
    criar = chamadas[0][2]
    assert criar["media_type"] == "REELS"
    assert criar["video_url"] == "https://oesteempauta.com/static/videos/2026-12-17.mp4"
    assert criar["caption"] == "Resumo do dia"
    assert chamadas[0][1].startswith("https://graph.instagram.com/")
    # segunda vez: já registrado, não chama a Meta de novo
    n = len(chamadas)
    assert reels.publicar_instagram("2026-12-17", "https://oesteempauta.com") == "p1"
    assert len(chamadas) == n
    # Facebook sem secrets: só avisa
    monkeypatch.delenv("FACEBOOK_PAGE_TOKEN", raising=False)
    assert reels.publicar_facebook("2026-12-17") is None


def test_video_narracao_reaproveita_trecho_ja_gravado(tmp_path, monkeypatch):
    from oeste import video

    chamadas = []

    def falar(texto, voz, modelo, chave, tentativas=4):
        chamadas.append(texto)
        return b"\0\0" * 24000

    monkeypatch.setenv("GEMINI_API_KEY", "teste")
    monkeypatch.setattr(video, "falar", falar)
    monkeypatch.setattr(video, "aparar", lambda origem, destino: destino.write_bytes(origem.read_bytes()))
    monkeypatch.setattr(video.time, "sleep", lambda s: None)
    cfg = video.config_video()
    trechos = [{"id": "00-capa", "tipo": "capa", "texto": "Olá."},
               {"id": "01", "tipo": "noticia", "texto": "Notícia um."}]
    video.narrar(trechos, tmp_path, cfg)
    assert len(chamadas) == 2
    # segunda tentativa no mesmo dia: nada é narrado de novo
    video.narrar(trechos, tmp_path, cfg)
    assert len(chamadas) == 2
    # texto mudou: narra só esse trecho
    trechos[1]["texto"] = "Notícia corrigida."
    video.narrar(trechos, tmp_path, cfg)
    assert len(chamadas) == 3
    # prévia sem voz nunca vira narração
    mudos = video.narrar([{"id": "02", "tipo": "noticia", "texto": "Outra."}], tmp_path, cfg, sem_voz=True)
    assert mudos["02"].name == "02.mudo.wav"


def test_capa_mostra_video_do_resumo_recente(tmp_path):
    from datetime import date
    pasta = tmp_path / "static" / "videos"
    pasta.mkdir(parents=True)
    posts = [{"slug": "2026-12-18", "data": date(2026, 12, 18)}, {"slug": "2026-12-17", "data": date(2026, 12, 17)},
             {"slug": "2026-12-16", "data": date(2026, 12, 16)}]
    assert build.video_do_resumo(posts, tmp_path) is None
    # vídeo de 3 dias atrás não aparece na capa
    (pasta / "2026-12-16.mp4").write_bytes(b"mp4")
    assert build.video_do_resumo(posts, tmp_path) is None
    # o de ontem aparece enquanto o de hoje não chega
    (pasta / "2026-12-17.mp4").write_bytes(b"mp4")
    (pasta / "2026-12-17.jpg").write_bytes(b"jpg")
    v = build.video_do_resumo(posts, tmp_path)
    assert v["src"] == "static/videos/2026-12-17.mp4" and v["capa"] == "static/videos/2026-12-17.jpg"
    assert v["dia"] == "quinta-feira, 17 de dezembro"
    (pasta / "2026-12-18.mp4").write_bytes(b"mp4")
    v = build.video_do_resumo(posts, tmp_path)
    assert v["slug"] == "2026-12-18" and v["capa"] == ""


def test_imagem_nao_sai_fora_de_contexto():
    # 18/12/2026: "remédios controlados em cinco UBSs" de Barueri saiu no Instagram com foto de mata,
    # porque "Parque Imperial" (bairro) no texto fazia o tema virar "parque"
    from oeste import imagens
    banco = [
        {"arquivo": "mata.jpg", "temas": ["cidade", "ambiente"], "cidade": "Barueri", "descricao": "Mata em Barueri"},
        {"arquivo": "vista.jpg", "temas": ["cidade"], "cidade": "Barueri", "descricao": "Vista de Barueri"},
        {"arquivo": "ubs.jpg", "temas": ["saude"], "descricao": "Unidade Básica de Saúde"},
    ]
    esc = imagens.Escolhedor(itens_banco=banco, fotos_fontes={})
    remedios = {"titulo": "Barueri leva entrega de remédios controlados a cinco UBSs", "cidades": ["Barueri"],
                "texto": "Moradores podem retirar nas unidades do Jardim Tupã, Vila Boa Vista e Parque Imperial."}
    assert esc.para_noticia(remedios, "geral")["src"] == "ubs.jpg"
    # nome de bairro no texto não escolhe tema
    assert imagens.tema_da_noticia("Barueri faz balanço do ano", "Evento no Parque Imperial e no Jardim Tupã.",
                                   "geral") is None
    # notícia sem tema leva só a vista neutra da cidade, nunca a foto de mata
    outra = {"titulo": "Barueri registra aumento na abertura de empresas", "texto": "", "cidades": ["Barueri"]}
    assert all(esc.para_noticia(outra, "geral")["src"] == "vista.jpg" for _ in range(3))
    # sem vista neutra: fundo escuro da marca, e não uma foto qualquer
    so_mata = imagens.Escolhedor(itens_banco=banco[:1], fotos_fontes={})
    assert so_mata.para_noticia(outra, "geral")["tipo"] == "padrao"
    # a foto de mata continua indo para notícia de meio ambiente da cidade
    verde = {"titulo": "Barueri faz plantio de árvores no Dia do Meio Ambiente", "texto": "", "cidades": ["Barueri"]}
    assert so_mata.para_noticia(verde, "geral")["src"] == "mata.jpg"
    # no título (e no texto do slide do carrossel) o nome do bairro também não conta
    assert imagens.tema_da_noticia("Parque Dom José recebe ação de doação de sangue", "", "geral") == "saude"
    assert imagens.tema_da_noticia("Feira no Parque Imperial neste sábado", "", "geral") is None


def test_capa_video_em_destaque_sem_botoes_de_seguir():
    from jinja2 import Environment, FileSystemLoader, select_autoescape
    from oeste import social
    env = Environment(loader=FileSystemLoader(util.RAIZ / "templates"), autoescape=select_autoescape(["html"]))
    site = {"nome": "Oeste em Pauta", "redes": {"instagram": "oesteempauta2026",
                                                "facebook": "https://www.facebook.com/oesteempauta"}}
    redes = social.redes_ativas(site)
    vr = {"src": "static/videos/2026-12-18.mp4", "capa": "", "slug": "2026-12-18",
          "dia": "sexta-feira, 18 de dezembro", "versao": "1"}
    html = env.get_template("_video_resumo.html").render(video_resumo=vr, redes=redes, site=site)
    # título vem antes do vídeo
    assert html.index('id="video-resumo-titulo"') < html.index('class="vr-fachada"')
    # os botões de seguir ficam só no topo da página, não repetem abaixo do vídeo
    assert "vr-seguir" not in html and 'data-local="video_resumo"' not in html
    assert "instagram.com" not in html and "facebook.com" not in html


def test_tiktok_pedacos_link_e_conexao(monkeypatch, tmp_path):
    from oeste import tiktok
    mb = 1024 * 1024
    assert tiktok.pedacos(8 * mb) == (8 * mb, 1)          # vídeo do dia: vai inteiro
    assert tiktok.pedacos(100 * mb) == (10 * mb, 10)      # grande: o resto vai no último pedaço
    # sem secrets, só avisa e não posta
    for n in ("TIKTOK_CLIENT_KEY", "TIKTOK_CLIENT_SECRET", "TIKTOK_REFRESH_TOKEN"):
        monkeypatch.delenv(n, raising=False)
    assert tiktok.publicar("2026-12-20") is None
    # link de autorização pede publicar vídeo e volta para o site
    monkeypatch.setenv("TIKTOK_CLIENT_KEY", "chave123")
    url = tiktok.link()
    assert "client_key=chave123" in url and "video.publish" in url and "oesteempauta.com%2Flinks.html" in url
    # conectar aceita o endereço inteiro colado do navegador e guarda o refresh token num arquivo
    monkeypatch.setenv("TIKTOK_CLIENT_SECRET", "segredo")
    arq = tmp_path / "refresh"
    monkeypatch.setenv("NOVO_REFRESH_ARQUIVO", str(arq))
    pedidos = []
    monkeypatch.setattr(tiktok, "_token", lambda d: pedidos.append(d) or {
        "access_token": "a", "refresh_token": "r-novo", "scope": "user.info.basic,video.publish"})
    tiktok.conectar("https://oesteempauta.com/links.html?code=abc%2A123&scopes=video.publish&state=oesteempauta")
    assert pedidos[0]["code"] == "abc*123" and pedidos[0]["grant_type"] == "authorization_code"
    assert arq.read_text() == "r-novo"


def test_materia_junto_com_espera_o_resumo_do_dia(tmp_path):
    materias, posts = tmp_path / "materias", tmp_path / "posts"
    materias.mkdir(); posts.mkdir()
    (materias / "2026-12-23-nota.md").write_text(
        '---\ntitulo: "Nota"\ndata: 2026-12-23\nresumo_do_dia: avulsa\njunto_com: 2026-12-23\n---\nTexto.\n',
        encoding="utf-8")
    (materias / "2026-12-23-outra.md").write_text('---\ntitulo: "Outra"\ndata: 2026-12-23\n---\nTexto.\n',
                                                  encoding="utf-8")
    # sem o resumo de 23/12 aprovado, só a matéria comum entra
    assert [m["titulo"] for m in build.ler_materias(materias, posts)] == ["Outra"]
    # com o resumo aprovado (post na pasta), a nota avulsa entra junto
    (posts / "2026-12-23.md").write_text("---\ntitle: x\n---\n", encoding="utf-8")
    assert [m["titulo"] for m in build.ler_materias(materias, posts)] == ["Nota", "Outra"]


def test_materia_le_foto_propria_do_frontmatter(tmp_path):
    (tmp_path / "2026-12-23-nota.md").write_text(
        '---\ntitulo: "Nota"\ndata: 2026-12-23\nfoto: https://commons.wikimedia.org/wiki/File:X.jpg\n---\nTexto.\n',
        encoding="utf-8")
    (m,) = build.ler_materias(tmp_path, tmp_path)
    assert m["foto_origem"] == "https://commons.wikimedia.org/wiki/File:X.jpg"


def test_sobre_fontes_sem_repeticao_e_por_categoria():
    ativas = [f for f in util.config_fontes() if f.get("ativo", True)]
    grupos = build.fontes_por_categoria(ativas, list(SITE["cidades"]))
    assert [g["titulo"] for g in grupos] == ["Jornais e portais regionais", "Prefeituras", "Câmaras Municipais",
                                             "Empregos e educação", "Estado e utilidade pública"]
    nomes = [f["nome"] for g in grupos for f in g["itens"]]
    assert len(nomes) == len(set(nomes)), "fonte repetida na página Sobre"
    por = {g["chave"]: [f["nome"] for f in g["itens"]] for g in grupos}
    assert por["prefeituras"][0] == "Prefeitura de Santana de Parnaíba" and len(por["prefeituras"]) == 8
    assert por["camaras"] == ["Câmara de Santana de Parnaíba", "Câmara de Jandira", "Câmara de Cotia",
                              "Câmara de Pirapora do Bom Jesus"]
    assert por["empregos"][:2] == ["Centro Paula Souza (Etec/Fatec)", "SENAI-SP"] and "Emprega SP" in por["empregos"]
    assert "Agência SP (Governo do Estado)" in por["estado"] and "Enel SP" in por["estado"]
    assert "Agência Brasil (EBC)" in por["estado"]
    # o leitor vai para a página da fonte, não para o feed ou a API
    urls = [f["url"] for g in grupos for f in g["itens"] if f["url"]]
    assert not any("/feed" in u or "wp-json" in u or u.split("/")[2].startswith("api") for u in urls)


def test_agencia_brasil_so_entra_com_a_regiao():
    fonte = FONTES["agencia-brasil"]
    assert fonte["filtrar_regiao"] and not fonte.get("abrangencia") and not fonte.get("jornal")
    momento = datetime(2026, 12, 26, 15, 0, tzinfo=FUSO)
    fora = {"titulo": "Governo anuncia novo programa nacional de habitação", "link": "https://agenciabrasil.exemplo/1",
            "resumo": "Medida vale para todo o país.", "publicado": None}
    dentro = {"titulo": "Ministério libera recursos para obras em Barueri", "link": "https://agenciabrasil.exemplo/2",
              "resumo": "Verba vai para drenagem em Barueri.", "publicado": None}
    assert collect.enriquecer(fora, fonte, SITE, momento) is None
    assert collect.enriquecer(dentro, fonte, SITE, momento) is not None
