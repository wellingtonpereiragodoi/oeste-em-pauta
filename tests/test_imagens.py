"""Imagens das notícias: foto da prefeitura liberada, banco de imagens livres e arte padrão."""
from oeste import banco_imagens, build, collect, imagens
from oeste.util import config_fontes

from test_oeste import FUSO, HTML_CARAPICUIBA, RSS, pasta_temporaria  # noqa: F401

FONTES = {f["id"]: f for f in config_fontes()}

CFG = {
    "prefeituras": {
        "Prefeitura de Carapicuíba": {"liberado": True, "credito": "Foto: Prefeitura de Carapicuíba"},
        "Prefeitura de Osasco": {"liberado": False, "credito": "Foto: Prefeitura de Osasco"},
    },
    "temas": {"saude": ["upa", "vacina", "vacinacao", "saude"], "transito": ["rodovia", "onibus"]},
    "tema_por_editoria": {"politica": "politica", "empregos": "empregos"},
    "temas_depois_da_cidade": ["politica"],
}


def foto(nome, temas, cidade=""):
    return {"arquivo": f"static/imagens/banco/{nome}.jpg", "temas": temas, "cidade": cidade,
            "descricao": nome, "autor": "Fulano", "licenca": "CC BY-SA 4.0",
            "licenca_url": "https://creativecommons.org/licenses/by-sa/4.0", "origem": f"https://commons.wikimedia.org/wiki/File:{nome}.jpg"}


BANCO = [foto("upa-1", ["saude"]), foto("upa-2", ["saude"]), foto("upa-3", ["saude"]),
         foto("barueri-1", ["cidade"], "Barueri"), foto("urna", ["politica"])]


def noticia(titulo, cidades=(), fontes=(), texto=""):
    return {"titulo": titulo, "texto": texto, "cidades": list(cidades), "fontes": list(fontes)}


def test_tema_pelo_titulo_e_pela_editoria():
    assert imagens.tema_da_noticia("Cotia faz mutirão de vacinação", "", "geral", CFG) == "saude"
    assert imagens.tema_da_noticia("Interdição na Rodovia Castello Branco", "", "geral", CFG) == "transito"
    assert imagens.tema_da_noticia("Feirão oferece mil vagas", "", "empregos", CFG) == "empregos"
    assert imagens.tema_da_noticia("Prefeitura lança aplicativo", "", "geral", CFG) is None
    # palavra inteira: "upa" não bate em "ocupação"
    assert imagens.tema_da_noticia("Ocupação de vagas", "", "geral", CFG) is None


def test_banco_varia_e_nao_repete_vizinhas():
    esc = imagens.Escolhedor(CFG, BANCO, {})
    escolhas = [esc.para_noticia(noticia(f"Nova UPA número {i}"), "geral")["src"] for i in range(3)]
    assert len(set(escolhas)) == 3, "três notícias de saúde seguidas devem ter três fotos diferentes"
    # a mesma sequência de notícias dá sempre as mesmas fotos
    esc2 = imagens.Escolhedor(CFG, BANCO, {})
    assert [esc2.para_noticia(noticia(f"Nova UPA número {i}"), "geral")["src"] for i in range(3)] == escolhas


def test_credito_e_ilustrativa():
    img = imagens.Escolhedor(CFG, BANCO, {}).para_noticia(noticia("Vacinação contra gripe"), "geral")
    assert img["tipo"] == "banco" and img["ilustrativa"]
    assert img["autor"] == "Fulano" and img["licenca"] == "CC BY-SA 4.0" and img["origem"].startswith("https://commons")


def test_cidade_e_arte_padrao():
    esc = imagens.Escolhedor(CFG, BANCO, {})
    assert esc.para_noticia(noticia("Barueri inaugura praça", ["Barueri"]), "geral")["src"].endswith("barueri-1.jpg")
    # sem tema e sem foto da cidade: arte da marca da editoria
    padrao = esc.para_noticia(noticia("Cotia inaugura praça", ["Cotia"]), "eventos")
    assert padrao == {"tipo": "padrao", "src": "static/imagens/padrao/eventos.svg", "alt": "", "ilustrativa": False}


def test_politica_prefere_foto_da_cidade():
    esc = imagens.Escolhedor(CFG, BANCO, {})
    assert esc.para_noticia(noticia("Câmara de Barueri vota orçamento", ["Barueri"]), "politica")["src"].endswith("barueri-1.jpg")
    assert esc.para_noticia(noticia("Câmara de Cotia vota orçamento", ["Cotia"]), "politica")["src"].endswith("urna.jpg")


def test_foto_da_prefeitura_so_se_liberada():
    link_c = "https://www.carapicuiba.sp.gov.br/portal/noticias/0/3/1/x/"
    link_o = "https://osasco.sp.gov.br/y/"
    fotos = {imagens._chave_link(link_c): "https://www.carapicuiba.sp.gov.br/fotos/a.jpg",
             imagens._chave_link(link_o): "https://osasco.sp.gov.br/wp-content/uploads/b.jpg"}
    esc = imagens.Escolhedor(CFG, BANCO, fotos)
    c = esc.para_noticia(noticia("Procon itinerante", ["Carapicuíba"], [{"nome": "Prefeitura de Carapicuíba", "url": link_c}]), "geral")
    assert c["tipo"] == "fonte" and c["credito"] == "Foto: Prefeitura de Carapicuíba"
    assert c["src"] == "https://www.carapicuiba.sp.gov.br/fotos/a.jpg"
    o = esc.para_noticia(noticia("Nova UPA", ["Osasco"], [{"nome": "Prefeitura de Osasco", "url": link_o}]), "geral")
    assert o["tipo"] == "banco", "prefeitura sem permissão não tem a foto usada"


def test_coleta_guarda_endereco_da_foto():
    itens = collect.ler_html(FONTES["pref-carapicuiba"], HTML_CARAPICUIBA, FUSO)
    assert itens[0]["imagem"] == "https://www.carapicuiba.sp.gov.br/fotos/a.jpg"
    rss = RSS.replace(b"<description>&lt;p&gt;A prefeitura",
                      b'<enclosure url="https://jornal.exemplo/foto.jpg" type="image/jpeg"/><description>&lt;p&gt;A prefeitura')
    itens = collect.ler_rss(FONTES["jornal-barueri"], rss, FUSO)
    assert itens[0]["imagem"] == "https://jornal.exemplo/foto.jpg"


def test_site_mostra_imagem_e_creditos(pasta_temporaria):  # noqa: F811
    import json
    (pasta_temporaria / "data").mkdir()
    (pasta_temporaria / "data" / "2026-11-23.json").write_text(json.dumps([{
        "id": "x", "titulo": "Procon itinerante", "fonte": "Prefeitura de Carapicuíba",
        "link": "https://www.carapicuiba.sp.gov.br/portal/noticias/0/3/1/procon/",
        "imagem": "https://www.carapicuiba.sp.gov.br/fotos/a.jpg"}]), encoding="utf-8")
    (pasta_temporaria / "posts").mkdir()
    (pasta_temporaria / "posts" / "2026-11-24.md").write_text(
        "---\ntitulo: Teste\n---\n\n## Geral\n\n"
        "- **Procon itinerante em dois bairros** (Carapicuíba) — Atendimento ao consumidor. "
        "*Fonte: [Prefeitura de Carapicuíba](https://www.carapicuiba.sp.gov.br/portal/noticias/0/3/1/procon/)*\n"
        "- **Câmara vota orçamento** (Cotia) — Sessão na terça. *Fonte: [Jornal](https://jornal.exemplo/a)*\n",
        encoding="utf-8")
    assert build.construir() == 0
    html = (pasta_temporaria / "_site" / "index.html").read_text(encoding="utf-8")
    assert 'src="https://www.carapicuiba.sp.gov.br/fotos/a.jpg"' in html
    assert "Foto: Prefeitura de Carapicuíba" in html
    assert html.count('class="card-foto ') == 2
    creditos = (pasta_temporaria / "_site" / "creditos-imagens.html").read_text(encoding="utf-8")
    assert "Créditos das imagens" in creditos and "Prefeitura de Carapicuíba" in creditos


def test_banco_recusa_licenca_nao_livre():
    for livre in ("CC BY-SA 4.0", "CC BY 2.0", "CC0", "Public domain", "CC BY-SA 3.0 br", "Attribution"):
        assert banco_imagens.LIVRES.search(livre), livre
    for fechada in ("CC BY-NC 2.0", "CC BY-ND 4.0", "All rights reserved", "Fair use", "Attribution-NonCommercial"):
        assert not banco_imagens.LIVRES.search(fechada), fechada
    assert banco_imagens.titulo_do_arquivo("https://commons.wikimedia.org/wiki/File:Upa_(4387655306).jpg") == "File:Upa (4387655306).jpg"


def test_banco_nomes_diferentes_para_fotos_da_mesma_serie():
    a = banco_imagens.nome_arquivo({"origem": "https://commons.wikimedia.org/wiki/File:Alphaville_Industrial,_Barueri_-_SP,_Brazil_-_panoramio_(1).jpg", "temas": ["cidade"], "cidade": "Barueri"})
    b = banco_imagens.nome_arquivo({"origem": "https://commons.wikimedia.org/wiki/File:Alphaville_Industrial,_Barueri_-_SP,_Brazil_-_panoramio_(2).jpg", "temas": ["cidade"], "cidade": "Barueri"})
    assert a != b and a.startswith("static/imagens/banco/cidade/barueri-")


def test_editoria_vem_antes_do_texto():
    cfg = {**CFG, "tema_por_editoria": {"cursos-gratuitos": "cursos"}}
    # o texto fala em "exame", mas a notícia é de cursos: vale a editoria
    assert imagens.tema_da_noticia("Locais de prova do Vestibulinho saem hoje", "exame de seleção", "cursos-gratuitos", cfg) == "cursos"


def test_modalidade_nao_leva_foto_de_outra_modalidade():
    """11/12/2026: final de futebol em Cotia saiu com foto de passeio ciclístico (tema único "esporte")."""
    cfg = {**CFG, "temas": {"futebol": ["futebol", "futsal"], "ciclismo": ["ciclistico", "bicicleta"],
                            "corrida": ["corrida"], "esporte": ["esporte", "campeonato", "ginasio"]},
           "tema_reserva": {"futebol": "esporte", "ciclismo": "esporte", "corrida": "esporte"}}
    banco = [foto("bicicleta", ["ciclismo"]), foto("corrida", ["corrida"]), foto("ginasio", ["esporte"]),
             foto("cotia", ["cidade"], "Cotia")]
    esc = imagens.Escolhedor(cfg, banco, {})
    titulo = "Estádio Euclidão em Cotia recebe finais do Campeonato Municipal de Futebol"
    assert imagens.tema_da_noticia(titulo, "", "eventos", cfg) == "futebol"
    for i in range(4):  # várias notícias de futebol seguidas: nunca bicicleta nem corrida
        src = esc.para_noticia(noticia(f"{titulo} {i}", ["Cotia"]), "eventos")["src"]
        assert src.endswith(("ginasio.jpg", "cotia.jpg")), src
    # com foto de futebol no banco, ela vem primeiro
    esc = imagens.Escolhedor(cfg, banco + [foto("campo", ["futebol"])], {})
    assert esc.para_noticia(noticia(titulo, ["Cotia"]), "eventos")["src"].endswith("campo.jpg")
    # a foto de bicicleta continua indo para passeio ciclístico
    assert esc.para_noticia(noticia("Passeio ciclístico no domingo"), "eventos")["src"].endswith("bicicleta.jpg")


def test_config_real_separa_modalidades():
    cfg = imagens.config()
    assert imagens.tema_da_noticia("Estádio Euclidão em Cotia recebe finais do Campeonato Municipal de Futebol", "", "eventos", cfg) == "futebol"
    assert imagens.tema_da_noticia("Barueri realiza passeio ciclístico aberto no Parque da Juventude", "", "eventos", cfg) == "ciclismo"
    assert imagens.tema_da_noticia("Carapicuíba abre inscrições para a 43ª Corrida do Peru", "", "eventos", cfg) == "corrida"
    for img in imagens.banco():  # fotos de uma modalidade não ficam no tema geral "esporte"
        if {"ciclismo", "corrida", "futebol"} & set(img.get("temas", [])):
            assert "esporte" not in img["temas"], img["arquivo"]
