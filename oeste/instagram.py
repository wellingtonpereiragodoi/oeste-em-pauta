"""Carrossel "Resumo do Dia" no Instagram: gera as imagens e publica pela API da Meta.

Só roda depois do Merge do Pull Request do rascunho (ver .github/workflows/instagram.yml):
nada vai para o Instagram sem a aprovação do editor.

Uso:
    python -m oeste.instagram gerar   [AAAA-MM-DD]   # imagens em static/instagram/AAAA-MM-DD/
    python -m oeste.instagram publicar [AAAA-MM-DD]  # posta o carrossel (precisa dos secrets)
    python -m oeste.instagram renovar                # renova o token e imprime o novo (só no Actions)

Variáveis de ambiente (secrets do GitHub):
    INSTAGRAM_ACCESS_TOKEN  token de longa duração
    INSTAGRAM_USER_ID       ID numérico da conta @oesteempauta2026
O token nunca é impresso no log (exceto em `renovar`, que o passa mascarado ao `gh secret set`).
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

RAIZ = Path(__file__).resolve().parent.parent
FUSO = ZoneInfo("America/Sao_Paulo")
REGISTRO = RAIZ / "data" / "instagram.json"
VERSAO_API = "v23.0"

# Marca (docs/marca.md)
GRAFITE = "#181A1F"
GRAFITE_2 = "#24272E"
CORAL = "#E63946"
GELO = "#F4F5F7"
BRANCO = "#FFFFFF"
SECUNDARIO = "#5A606D"
LARGURA, ALTURA = 1080, 1350  # retrato 4:5, o maior formato aceito no feed


# ---------------------------------------------------------------- leitura do rascunho

def ler_rascunho(dia: str) -> tuple[list[str], str]:
    """Lê rascunhos/<dia>/instagram.md e devolve (slides, legenda)."""
    arquivo = RAIZ / "rascunhos" / dia / "instagram.md"
    if not arquivo.exists():
        raise FileNotFoundError(f"Não achei {arquivo.relative_to(RAIZ)}")
    texto = arquivo.read_text(encoding="utf-8")
    partes = re.split(r"^##\s+", texto, flags=re.M)
    secoes = {p.split("\n", 1)[0].strip().lower(): p.split("\n", 1)[1] if "\n" in p else "" for p in partes[1:]}

    slides: list[str] = []
    for linha in secoes.get("slides", "").splitlines():
        if m := re.match(r"^\s*\d+[.)]\s+(.*)", linha):
            slides.append(m[1].strip())
        elif linha.strip() and slides:
            slides[-1] += "\n" + linha.strip()
    legenda = secoes.get("legenda", "").strip()

    if not slides or any("[ESCREVER]" in s for s in slides):
        raise ValueError("O rascunho do Instagram está vazio ou incompleto ([ESCREVER]).")
    return slides[:10], legenda[:2200]  # limites do Instagram: 10 itens, 2.200 caracteres


# ---------------------------------------------------------------- imagens

def _fonte(tamanho: int, titulo: bool = False):
    from PIL import ImageFont

    candidatos = (
        [RAIZ / "static/fontes/merriweather-latin-900-normal.woff2",
         "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf"]
        if titulo else
        [RAIZ / "static/fontes/inter-latin-wght-normal.woff2",
         "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"]
    )
    for c in candidatos:
        try:
            return ImageFont.truetype(str(c), tamanho)
        except OSError:
            continue
    return ImageFont.load_default(tamanho)


def _quebrar(texto: str, fonte, largura: int) -> list[str]:
    linhas = []
    for paragrafo in texto.split("\n"):
        atual = ""
        for palavra in paragrafo.split():
            teste = f"{atual} {palavra}".strip()
            if fonte.getlength(teste) <= largura:
                atual = teste
            else:
                if atual:
                    linhas.append(atual)
                atual = palavra
        linhas.append(atual)
    return linhas


def _texto_que_cabe(desenho, texto, x, y, largura, altura_max, tamanho, minimo, titulo, cor, entre=1.35):
    """Escreve o texto no maior tamanho (até `tamanho`) que caiba na área. Devolve o y final."""
    while True:
        fonte = _fonte(tamanho, titulo)
        linhas = _quebrar(texto, fonte, largura)
        passo = int(tamanho * entre)
        if len(linhas) * passo <= altura_max or tamanho <= minimo:
            break
        tamanho -= 4
    for linha in linhas:
        desenho.text((x, y), linha, font=fonte, fill=cor)
        y += passo
    return y


def _rodape(img, desenho, n: int, total: int, escuro: bool):
    cor = BRANCO if escuro else GRAFITE
    desenho.rectangle([80, ALTURA - 140, 92, ALTURA - 62], fill=CORAL)
    titulo = _fonte(36, True)
    desenho.text((116, ALTURA - 146), "Oeste em Pauta", font=titulo, fill=cor)
    desenho.text((116 + titulo.getlength("Oeste em Pauta "), ALTURA - 146), "SP", font=titulo, fill=CORAL)
    desenho.text((116, ALTURA - 96), "oesteempauta.com", font=_fonte(28), fill=SECUNDARIO if not escuro else "#C9CCD3")
    contador = f"{n}/{total}"
    f = _fonte(30)
    desenho.text((LARGURA - 80 - f.getlength(contador), ALTURA - 118), contador, font=f,
                 fill=BRANCO if escuro else SECUNDARIO)


CIDADES = ["Santana de Parnaíba", "Pirapora do Bom Jesus", "Barueri", "Osasco", "Carapicuíba",
           "Itapevi", "Jandira", "Cotia", "Cajamar"]
FOTO_ALT = 700  # altura da faixa de foto nos slides de notícia


def _separar_cidade(texto: str) -> tuple[str, str]:
    """"CIDADE — texto" → ("CIDADE", "texto"); sem cidade → ("", texto)."""
    if m := re.match(r"^([A-ZÀ-Ü][A-ZÀ-Ü\s']{1,40})\s+[—–-]\s+(.*)$", texto, flags=re.S):
        return m[1].strip(), m[2].strip()
    return "", texto


def _nome_cidade(cidade: str) -> str | None:
    from oeste.util import normalizar

    alvo = normalizar(cidade)
    return next((c for c in CIDADES if normalizar(c) == alvo), None)


def _cobrir(foto, largura: int, altura: int):
    """Recorta a foto no centro para preencher largura × altura (como object-fit: cover)."""
    from PIL import Image

    escala = max(largura / foto.width, altura / foto.height)
    foto = foto.resize((round(foto.width * escala), round(foto.height * escala)), Image.LANCZOS)
    x, y = (foto.width - largura) // 2, (foto.height - altura) // 2
    return foto.crop((x, y, x + largura, y + altura))


def _degrade(img, y0: int, y1: int, cor=GRAFITE, de: int = 0, ate: int = 255):
    """Escurece a imagem de y0 a y1, indo de transparente (`de`) até a cor sólida (`ate`)."""
    from PIL import Image, ImageDraw

    camada = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(camada)
    r, g, b = (int(cor[i:i + 2], 16) for i in (1, 3, 5))
    for y in range(y0, y1):
        a = int(de + (ate - de) * ((y - y0) / max(1, y1 - y0)) ** 1.4)
        d.line([(0, y), (img.width, y)], fill=(r, g, b, a))
    img.paste(Image.alpha_composite(img.convert("RGBA"), camada).convert("RGB"))


def _credito(desenho, foto: dict | None, y: int):
    """Crédito da foto do banco (exigido pelas licenças CC BY/BY-SA)."""
    if not foto or foto.get("tipo") != "banco":
        return
    partes = ["Imagem ilustrativa", foto.get("autor") or foto.get("atribuicao"), foto.get("licenca")]
    texto = " · ".join(p for p in partes if p)[:90]
    f = _fonte(20)
    x = LARGURA - 40 - f.getlength(texto)
    desenho.rounded_rectangle([x - 12, y - 6, LARGURA - 28, y + 28], radius=8, fill=GRAFITE)
    desenho.text((x, y), texto, font=f, fill="#C9CCD3")


class _Fotos:
    """Escolhe a foto de cada slide no banco de imagens (mesma regra das notícias do site)."""

    def __init__(self):
        try:
            from oeste import imagens
            self.escolhedor = imagens.Escolhedor(fotos_fontes={})
        except Exception:  # sem banco/config: slides sem foto
            self.escolhedor = None

    def para(self, texto: str, cidade: str) -> dict | None:
        if not self.escolhedor:
            return None
        nome = _nome_cidade(cidade) if cidade else None
        foto = self.escolhedor.para_noticia({"titulo": texto, "texto": "", "cidades": [nome] if nome else []}, "geral")
        return foto if foto.get("tipo") == "banco" else None

    def capa(self, cidade: str = "") -> dict | None:
        """Foto geral de uma cidade (a da primeira notícia, se houver)."""
        if not self.escolhedor:
            return None
        nome = _nome_cidade(cidade) if cidade else None
        da_cidade = [i for i in self.escolhedor.banco if "cidade" in i.get("temas", [])]
        grupos = [(f"capa|{nome}", [i for i in da_cidade if i.get("cidade") == nome])] if nome else []
        foto = self.escolhedor._primeira(grupos + [("capa", da_cidade)])
        from oeste import imagens
        return imagens.credito_banco(foto) if foto else None


def _abrir_foto(foto: dict | None):
    from PIL import Image

    if not foto:
        return None
    try:
        return Image.open(RAIZ / foto["src"]).convert("RGB")
    except OSError:
        return None


def _tarja(desenho, texto: str, x: int, y: int, tamanho: int = 34) -> int:
    f = _fonte(tamanho, True)
    w = f.getlength(texto)
    desenho.rounded_rectangle([x, y, x + w + 44, y + tamanho + 30], radius=10, fill=CORAL)
    desenho.text((x + 22, y + 11), texto, font=f, fill=BRANCO)
    return y + tamanho + 30


def _capa(texto: str, n: int, total: int, foto: dict | None):
    from PIL import Image, ImageDraw

    margem = 80
    img = Image.new("RGB", (LARGURA, ALTURA), GRAFITE)
    if (f := _abrir_foto(foto)) is not None:
        img.paste(_cobrir(f, LARGURA, ALTURA), (0, 0))
        _degrade(img, 0, ALTURA, de=150, ate=255)
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, LARGURA, 18], fill=CORAL)

    linhas = [l.strip() for l in texto.split("\n") if l.strip()]
    primeira = linhas[0] if linhas else "RESUMO DO DIA"
    resto = linhas[1:]
    # "RESUMO DO DIA — 02/12" na mesma linha: separa chapéu e data
    if m := re.match(r"^(.*?)\s+[—–-]\s+(\d{1,2}/\d{1,2}(?:/\d{2,4})?)$", primeira):
        chapeu, data = m[1], m[2]
    elif resto and re.fullmatch(r"\d{1,2}/\d{1,2}(?:/\d{2,4})?", resto[0]):
        chapeu, data, resto = primeira, resto[0], resto[1:]
    else:
        chapeu, data = primeira, ""
    manchete = " ".join(resto)

    y = 230
    y = _tarja(d, chapeu.upper(), margem, y, 40) + 28
    if data:
        d.text((margem, y), data, font=_fonte(96, True), fill=BRANCO)
        y += 150
    d.rectangle([margem, y, margem + 120, y + 8], fill=CORAL)
    y += 60
    if manchete:
        _texto_que_cabe(d, manchete, margem, y, LARGURA - 2 * margem, ALTURA - 300 - y, 72, 44, True, BRANCO, 1.3)
    d.text((margem, ALTURA - 250), "Arraste para o lado  »", font=_fonte(32), fill="#C9CCD3")
    _credito(d, foto, ALTURA - 190)
    _rodape(img, d, n, total, escuro=True)
    return img


def _final(texto: str, n: int, total: int):
    from PIL import Image, ImageDraw

    margem = 80
    img = Image.new("RGB", (LARGURA, ALTURA), GRAFITE)
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, LARGURA, 18], fill=CORAL)
    try:
        simbolo = Image.open(RAIZ / "static/marca/simbolo-negativo.png").convert("RGBA")
        simbolo = simbolo.resize((300, round(300 * simbolo.height / simbolo.width)), Image.LANCZOS)
        img.paste(simbolo, (margem - 10, 170), simbolo)
    except OSError:
        pass
    titulo = _fonte(84, True)
    d.text((margem, 400), "Oeste em Pauta", font=titulo, fill=BRANCO)
    d.text((margem + titulo.getlength("Oeste em Pauta "), 400), "SP", font=titulo, fill=CORAL)
    d.rectangle([margem, 540, margem + 120, 548], fill=CORAL)
    _texto_que_cabe(d, texto, margem, 600, LARGURA - 2 * margem, 520, 60, 36, False, "#E6E8EC", 1.4)
    _rodape(img, d, n, total, escuro=True)
    return img


def _noticia(texto: str, n: int, total: int, foto: dict | None):
    from PIL import Image, ImageDraw

    margem = 80
    img = Image.new("RGB", (LARGURA, ALTURA), GRAFITE)
    cidade, texto = _separar_cidade(texto)
    if (f := _abrir_foto(foto)) is not None:
        img.paste(_cobrir(f, LARGURA, FOTO_ALT), (0, 0))
        _degrade(img, FOTO_ALT - 320, FOTO_ALT, de=0, ate=255)
        topo_texto = FOTO_ALT - 90
    else:  # sem foto: faixa grafite com o símbolo do mapa ao fundo
        d0 = ImageDraw.Draw(img)
        d0.rectangle([0, 0, LARGURA, 420], fill=GRAFITE_2)
        topo_texto = 260
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, LARGURA, 18], fill=CORAL)
    _credito(d, foto, 40)
    y = topo_texto
    if cidade:
        y = _tarja(d, cidade, margem, y) + 36
    _texto_que_cabe(d, texto, margem, y, LARGURA - 2 * margem, ALTURA - 190 - y, 60, 34, True, BRANCO, 1.3)
    _rodape(img, d, n, total, escuro=True)
    return img


def desenhar_slide(texto: str, n: int, total: int, fotos: "_Fotos | None" = None, cidade_capa: str = ""):
    fotos = fotos or _Fotos()
    if n == 1:
        return _capa(texto, n, total, fotos.capa(cidade_capa))
    if n == total and re.search(r"\bsiga\b", texto, flags=re.I):
        return _final(texto, n, total)
    cidade, resto = _separar_cidade(texto)
    return _noticia(texto, n, total, fotos.para(resto, cidade))


def gerar(dia: str) -> list[Path]:
    slides, _ = ler_rascunho(dia)
    pasta = RAIZ / "static" / "instagram" / dia
    pasta.mkdir(parents=True, exist_ok=True)
    arquivos = []
    fotos = _Fotos()
    cidade_capa = next((c for c in (_separar_cidade(t)[0] for t in slides[1:]) if c), "")
    for n, texto in enumerate(slides, 1):
        destino = pasta / f"{n:02d}.jpg"
        desenhar_slide(texto, n, len(slides), fotos, cidade_capa).save(destino, "JPEG", quality=90, optimize=True)
        arquivos.append(destino)
    print(f"{len(arquivos)} imagens em {pasta.relative_to(RAIZ)}")
    return arquivos


# ---------------------------------------------------------------- API da Meta

def _host(token: str) -> str:
    # Token de "Login do Instagram" começa com IG; o de "Login do Facebook", com EAA.
    return "https://graph.instagram.com" if token.startswith("IG") else "https://graph.facebook.com"


# Erros da Meta que passam sozinhos se a gente esperar um pouco:
# - limite de chamadas do app (códigos 4, 17, 32 e 613, "Application request limit reached");
# - imagem que a Meta foi buscar no site antes de a Cloudflare espalhar a nova versão por todos os
#   servidores ("The image format is not supported": ela recebeu a página HTML no lugar do JPEG).
CODIGOS_LIMITE = {4, 17, 32, 613}
# Desde 14/12/2026 (pedido do Wellington): uma tentativa só. Quando a Meta recusa por limite, o
# workflow falha na hora e o revisor avisa; repetir só gastava mais chamadas e piorava o bloqueio.
ESPERAS_LIMITE: tuple[int, ...] = ()
ESPERAS_IMAGEM = (30, 60, 90)      # segundos; somam 3 minutos


def _erro_de_imagem(erro: dict) -> bool:
    return erro.get("code") in (9004, 36000, 36001, 36003) or "image" in str(erro.get("message", "")).lower()


def _chamar(metodo: str, url: str, _repetir: bool = True, **params) -> dict:
    """Chama a API da Meta. Com _repetir=False, não espera nem repete quando a Meta recusa."""
    import requests

    esperas_limite = list(ESPERAS_LIMITE) if _repetir else []
    esperas_imagem = list(ESPERAS_IMAGEM) if _repetir else []
    while True:
        for tentativa in range(3 if _repetir else 1):
            r = requests.request(metodo, url, data=params if metodo == "POST" else None,
                                 params=params if metodo == "GET" else None, timeout=60)
            if r.status_code < 500:
                break
            time.sleep(5 * (tentativa + 1))
        try:
            dados = r.json() if r.content else {}
        except ValueError:
            dados = {}
        if r.status_code < 400 and "error" not in dados:
            return dados
        erro = dados.get("error", {}) if isinstance(dados.get("error"), dict) else {}
        if erro.get("code") in CODIGOS_LIMITE and esperas_limite:
            espera = esperas_limite.pop(0)
            uso = r.headers.get("X-App-Usage") or r.headers.get("X-Business-Use-Case-Usage") or "sem detalhes"
            print(f"::warning::Meta: limite de chamadas atingido (uso: {uso}). Tentando de novo em {espera}s.",
                  file=sys.stderr)
            time.sleep(espera)
            continue
        if "image_url" in params and r.status_code == 400 and _erro_de_imagem(erro) and esperas_imagem:
            espera = esperas_imagem.pop(0)
            print(f"::warning::Meta não leu a imagem {params['image_url']} ({erro.get('message')}). "
                  f"Tentando de novo em {espera}s.", file=sys.stderr)
            time.sleep(espera)
            continue
        codigo = f", código {erro['code']}" if "code" in erro else ""
        raise RuntimeError(f"API da Meta recusou ({r.status_code}{codigo}): {erro.get('message', r.text[:300])}")


def _esperar_pronto(base: str, container: str, token: str):
    # a cada 10 s, por até 3 min: metade das consultas de antes, para gastar menos do limite de chamadas
    for _ in range(18):
        time.sleep(10)
        status = _chamar("GET", f"{base}/{container}", fields="status_code", access_token=token)
        if status.get("status_code") == "FINISHED":
            return
        if status.get("status_code") == "ERROR":
            raise RuntimeError(f"O Instagram não conseguiu processar a mídia {container}.")
    raise TimeoutError("O Instagram demorou demais para processar o carrossel.")




def _post_recente(base: str, usuario: str, token: str, desde: float) -> str | None:
    """Id do post mais recente da conta, se ele saiu depois de `desde` (com 5 min de folga)."""
    try:
        recentes = _chamar("GET", f"{base}/{usuario}/media", fields="id,timestamp", limit="1",
                           _repetir=False, access_token=token).get("data") or []
    except RuntimeError:
        return None
    if not recentes:
        return None
    try:
        quando = datetime.strptime(recentes[0]["timestamp"], "%Y-%m-%dT%H:%M:%S%z").timestamp()
    except (KeyError, ValueError):
        return None
    return recentes[0]["id"] if quando >= desde - 300 else None


def _publicar_container(base: str, usuario: str, criacao: str, token: str) -> str:
    """Faz o media_publish UMA vez, sem publicar duas vezes.

    A Meta às vezes responde erro ("Application request limit reached", "Fatal") mesmo tendo publicado,
    e o status do container pode vir PUBLISHED ou até ERROR (14/12/2026: veio ERROR e o post saiu).
    Por isso, depois do erro, só lê: o status do container e o post mais recente da conta. Se o post
    mais recente é de agora (ou o container diz PUBLISHED), conta como publicado; senão o erro sobe e
    o workflow falha. media_publish nunca é chamado de novo."""
    inicio = time.time()
    try:
        return _chamar("POST", f"{base}/{usuario}/media_publish", _repetir=False,
                       creation_id=criacao, access_token=token)["id"]
    except RuntimeError as erro:
        try:
            status = _chamar("GET", f"{base}/{criacao}", fields="status_code", _repetir=False,
                             access_token=token).get("status_code")
        except RuntimeError:
            status = "desconhecido"
        print(f"::warning::media_publish recusado ({erro}); status do container: {status}.", file=sys.stderr)
        post = _post_recente(base, usuario, token, inicio)
        if post:
            print("::warning::A Meta respondeu erro, mas o carrossel foi publicado.", file=sys.stderr)
            return post
        if status == "PUBLISHED":
            print("::warning::A Meta respondeu erro, mas o carrossel foi publicado.", file=sys.stderr)
            return f"publicado-container-{criacao}"
        raise


def registro() -> dict:
    return json.loads(REGISTRO.read_text(encoding="utf-8")) if REGISTRO.exists() else {}


def publicar(dia: str, base_url: str) -> str:
    token = os.environ.get("INSTAGRAM_ACCESS_TOKEN", "").strip()
    usuario = os.environ.get("INSTAGRAM_USER_ID", "").strip()
    if not token or not usuario:
        raise SystemExit("Faltam os secrets INSTAGRAM_ACCESS_TOKEN e/ou INSTAGRAM_USER_ID.")
    if dia in registro():
        print(f"O carrossel de {dia} já foi publicado; nada a fazer.")
        return registro()[dia]

    slides, legenda = ler_rascunho(dia)
    base = f"{_host(token)}/{VERSAO_API}"
    urls = [f"{base_url.rstrip('/')}/static/instagram/{dia}/{n:02d}.jpg" for n in range(1, len(slides) + 1)]

    if len(urls) == 1:
        criacao = _chamar("POST", f"{base}/{usuario}/media", image_url=urls[0], caption=legenda,
                          access_token=token)["id"]
    else:
        filhos = [_chamar("POST", f"{base}/{usuario}/media", image_url=u, is_carousel_item="true",
                          access_token=token)["id"] for u in urls]
        for filho in filhos:
            _esperar_pronto(base, filho, token)
        criacao = _chamar("POST", f"{base}/{usuario}/media", media_type="CAROUSEL",
                          children=",".join(filhos), caption=legenda, access_token=token)["id"]
    _esperar_pronto(base, criacao, token)
    post = _publicar_container(base, usuario, criacao, token)

    dados = registro()
    dados[dia] = post
    REGISTRO.write_text(json.dumps(dados, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Carrossel de {dia} publicado no Instagram (id {post}).")
    return post


def conferir_token_facebook(token: str) -> int | None:
    """Confere um token de Login do Facebook (EAA). Devolve em quantos dias vence (None = não vence, -1 = não deu para ver).

    O token da Página (pego em me/accounts) não vence e não precisa de renovação."""
    base = f"https://graph.facebook.com/{VERSAO_API}"
    _chamar("GET", f"{base}/me", fields="id", access_token=token)  # falha se o token já não vale
    try:
        info = _chamar("GET", f"{base}/debug_token", input_token=token, access_token=token).get("data", {})
    except RuntimeError as erro:
        print(f"::warning::Token válido, mas não deu para ver a validade: {erro}", file=sys.stderr)
        return -1
    vence = int(info.get("expires_at") or 0)
    if not vence:
        return None
    return max(0, int((vence - time.time()) // 86400))


def renovar() -> str:
    """Renova o token de Login do Instagram (IG..., mais 60 dias) e devolve o novo token.

    Com token de Login do Facebook (EAA...) não há o que renovar: só confere e devolve ""."""
    token = os.environ.get("INSTAGRAM_ACCESS_TOKEN", "").strip()
    if not token:
        raise SystemExit("Falta o secret INSTAGRAM_ACCESS_TOKEN.")
    if not token.startswith("IG"):
        dias = conferir_token_facebook(token)
        if dias is None:
            print("Token da Página: válido e não vence. Nada a renovar.", file=sys.stderr)
        elif dias < 0:
            pass
        elif dias <= 15:
            raise SystemExit(f"O token do Instagram vence em {dias} dias. Troque pelo token da Página "
                             "(passos em docs/redes-sociais.md).")
        else:
            print(f"::warning::O token do Instagram vence em {dias} dias. Troque pelo token da Página "
                  "(passos em docs/redes-sociais.md).", file=sys.stderr)
        return ""
    dados = _chamar("GET", "https://graph.instagram.com/refresh_access_token",
                    grant_type="ig_refresh_token", access_token=token)
    dias = int(dados.get("expires_in", 0)) // 86400
    print(f"Token renovado; vale por mais {dias} dias.", file=sys.stderr)
    return dados["access_token"]


def main(argv: list[str]) -> None:
    acao = argv[1] if len(argv) > 1 else ""
    dia = argv[2] if len(argv) > 2 else datetime.now(FUSO).strftime("%Y-%m-%d")
    if acao == "gerar":
        gerar(dia)
    elif acao == "publicar":
        from oeste import util
        publicar(dia, util.config_site()["url"])
    elif acao == "renovar":
        novo = renovar()
        if not novo:
            return
        print(f"::add-mask::{novo}")
        Path(os.environ.get("NOVO_TOKEN_ARQUIVO", "/tmp/novo_token")).write_text(novo, encoding="utf-8")
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main(sys.argv)
