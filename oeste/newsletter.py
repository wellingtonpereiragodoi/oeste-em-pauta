"""Newsletter diária por e-mail (Brevo).

Roda depois do Merge do Pull Request do resumo do dia (.github/workflows/newsletter.yml):
pega o rascunho já revisado em rascunhos/AAAA-MM-DD/newsletter.md, monta o e-mail e
envia para a lista de inscritos do Brevo.

Variáveis (secrets do GitHub):
  BREVO_API_KEY     chave da API (Brevo → SMTP & API → API Keys)
  BREVO_LISTA_ID    número da lista de inscritos (Brevo → Contatos → Listas)
  BREVO_REMETENTE   e-mail remetente já verificado no Brevo (ex.: oesteempauta@gmail.com)

Sem essas variáveis o script só avisa e sai sem erro: o resto do site não depende dele.

Uso:
  python -m oeste.newsletter montar AAAA-MM-DD   # grava _newsletter/AAAA-MM-DD.html para conferir
  python -m oeste.newsletter enviar AAAA-MM-DD   # cria a campanha no Brevo e envia
"""
from __future__ import annotations

import html
import os
import re
import sys
from pathlib import Path

import markdown
import requests

from .util import PASTA_RASCUNHOS, RAIZ, config_site

API = "https://api.brevo.com/v3"
CORAL = "#E63946"
GRAFITE = "#181A1F"


def ler_rascunho(dia: str) -> tuple[str, str]:
    """(assunto, corpo em Markdown) de rascunhos/<dia>/newsletter.md."""
    arq = PASTA_RASCUNHOS / dia / "newsletter.md"
    texto = arq.read_text(encoding="utf-8").strip()
    assunto = ""
    m = re.match(r"\*\*Assunto:\*\*\s*(.+)", texto)
    if m:
        assunto = m[1].strip()
        texto = texto[m.end():].strip()
    # o link "Leia no site" do rascunho vira o botão do e-mail
    texto = re.sub(r"\n-{3,}\s*\nLeia no site:.*$", "", texto, flags=re.S).strip()
    return assunto, texto


def montar_html(dia: str, site: dict | None = None) -> tuple[str, str]:
    """(assunto, HTML do e-mail) com estilos inline (os programas de e-mail ignoram <style>)."""
    site = site or config_site()
    assunto, corpo = ler_rascunho(dia)
    url = site["url"].rstrip("/")
    utm = f"utm_source=newsletter&utm_medium=email&utm_campaign=resumo_{dia}"
    link_post = f"{url}/posts/{dia}.html?{utm}"
    miolo = markdown.markdown(corpo, extensions=["extra", "sane_lists"])
    estilos = {
        "<h2>": f'<h2 style="font:700 19px Georgia,serif;color:{GRAFITE};border-top:2px solid {GRAFITE};padding-top:12px;margin:26px 0 10px">',
        "<ul>": '<ul style="padding:0;margin:0;list-style:none">',
        "<li>": '<li style="margin:0 0 14px;padding-left:12px;border-left:3px solid #E2E8F0">',
        "<p>": '<p style="margin:0 0 12px">',
    }
    for antes, depois in estilos.items():
        miolo = miolo.replace(antes, depois)
    miolo = re.sub(r'<a href="', f'<a style="color:{CORAL}" href="', miolo)
    nome = html.escape(site["nome"])
    corpo_html = f"""<!DOCTYPE html>
<html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(assunto or site['nome'])}</title></head>
<body style="margin:0;background:#F4F5F7;font:16px/1.55 Arial,Helvetica,sans-serif;color:{GRAFITE}">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#F4F5F7"><tr><td align="center" style="padding:20px 10px">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:620px;background:#fff;border-radius:12px;overflow:hidden">
<tr><td style="background:{GRAFITE};padding:18px 24px">
  <a href="{url}/?{utm}" style="color:#fff;text-decoration:none;font:900 22px Georgia,serif">Oeste em Pauta <span style="color:{CORAL}">SP</span></a>
  <div style="color:#b8bcc6;font-size:13px;margin-top:2px">{html.escape(site.get('slogan', ''))}</div>
</td></tr>
<tr><td style="padding:22px 24px 8px">
{miolo}
<p style="text-align:center;margin:24px 0 8px"><a href="{link_post}" style="display:inline-block;background:{CORAL};color:#fff;text-decoration:none;font-weight:bold;padding:12px 22px;border-radius:8px">Ler o resumo completo no site</a></p>
</td></tr>
<tr><td style="padding:16px 24px 22px;border-top:1px solid #E2E8F0;font-size:12px;color:#5A606D">
  Você recebe este e-mail porque se inscreveu na newsletter do {nome}.
  Cada notícia traz o link para a fonte original.<br>
  <a href="{{{{ unsubscribe }}}}" style="color:#5A606D">Cancelar a inscrição</a> · <a href="{url}/?{utm}" style="color:#5A606D">{url.split('//')[-1]}</a>
</td></tr>
</table></td></tr></table></body></html>"""
    return assunto or f"Resumo do dia · {site['nome']}", corpo_html


def _chamar(metodo: str, caminho: str, chave: str, **kw) -> requests.Response:
    r = requests.request(metodo, f"{API}{caminho}", headers={"api-key": chave, "accept": "application/json"},
                         timeout=30, **kw)
    if r.status_code >= 400:
        raise RuntimeError(f"Brevo respondeu {r.status_code} em {caminho}: {r.text[:300]}")
    return r


def inscritos_na_lista(lista: int, chave: str) -> int:
    """Quantos contatos a lista do Brevo tem. Erro claro se o número da lista não existir na conta."""
    r = requests.get(f"{API}/contacts/lists/{lista}", headers={"api-key": chave, "accept": "application/json"},
                     timeout=30)
    if r.status_code == 404:
        raise RuntimeError(f"A lista {lista} não existe no Brevo. Confira o número em Contatos → Listas "
                           "e atualize o secret BREVO_LISTA_ID.")
    if r.status_code >= 400:
        raise RuntimeError(f"Brevo respondeu {r.status_code} em /contacts/lists/{lista}: {r.text[:300]}")
    dados = r.json()
    return int(dados.get("uniqueSubscribers") or dados.get("totalSubscribers") or 0)


def ja_enviada(nome: str, chave: str) -> bool:
    """Evita mandar o mesmo resumo duas vezes (por exemplo, se o workflow rodar de novo)."""
    r = _chamar("GET", "/emailCampaigns", chave, params={"limit": 50, "sort": "desc", "excludeHtmlContent": "true"})
    return any(c.get("name") == nome for c in r.json().get("campaigns", []))


def enviar(dia: str) -> int:
    chave = os.environ.get("BREVO_API_KEY", "").strip()
    lista = os.environ.get("BREVO_LISTA_ID", "").strip()
    remetente = os.environ.get("BREVO_REMETENTE", "").strip()
    if not (chave and lista.isdigit() and remetente):
        print("Newsletter: BREVO_API_KEY, BREVO_LISTA_ID ou BREVO_REMETENTE não configurados; nada enviado.")
        return 0
    if not (PASTA_RASCUNHOS / dia / "newsletter.md").exists():
        print(f"Newsletter: sem rascunho para {dia}; nada enviado.")
        return 0
    site = config_site()
    nome = f"Resumo {dia}"
    if ja_enviada(nome, chave):
        print(f"Newsletter de {dia} já foi enviada.")
        return 0
    total = inscritos_na_lista(int(lista), chave)
    if total == 0:
        # Lista vazia não é erro do site: ainda não há inscritos (ou o formulário grava em outra lista).
        # Avisa no resumo da execução, sem marcar falha e sem mandar e-mail de "Run failed" todo dia.
        print(f"::warning title=Newsletter não enviada::A lista {lista} do Brevo está sem contatos; "
              f"nada enviado em {dia}. Confira se o formulário de inscrição grava nessa lista.")
        return 0
    assunto, corpo = montar_html(dia, site)
    campanha = _chamar("POST", "/emailCampaigns", chave, json={
        "name": nome, "subject": assunto, "sender": {"name": site["nome"], "email": remetente},
        "htmlContent": corpo, "recipients": {"listIds": [int(lista)]},
    }).json()["id"]
    _chamar("POST", f"/emailCampaigns/{campanha}/sendNow", chave)
    print(f"Newsletter de {dia} enviada (campanha {campanha}) para {total} inscrito(s).")
    return 0


def main(argv: list[str]) -> int:
    if len(argv) != 2 or argv[0] not in ("montar", "enviar"):
        print(__doc__)
        return 2
    acao, dia = argv
    if acao == "montar":
        assunto, corpo = montar_html(dia)
        destino = RAIZ / "_newsletter" / f"{dia}.html"
        destino.parent.mkdir(exist_ok=True)
        destino.write_text(corpo, encoding="utf-8")
        print(f"Assunto: {assunto}\nPrévia em {destino}")
        return 0
    return enviar(dia)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
