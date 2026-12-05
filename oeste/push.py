"""Notificação no navegador quando sai o resumo do dia (OneSignal).

Roda depois do Merge do Pull Request do resumo (.github/workflows/push.yml), quando a página
do resumo já está no ar. Secrets do GitHub:
  ONESIGNAL_APP_ID    App ID (OneSignal → Settings → Keys & IDs)
  ONESIGNAL_API_KEY   App API Key (mesma tela; guarde só no GitHub)
Sem eles, só avisa e sai sem erro.

Uso: python -m oeste.push AAAA-MM-DD
"""
from __future__ import annotations

import os
import sys
import uuid

import requests

from .build import ler_post
from .social import UUID
from .util import PASTA_POSTS, config_site

API = "https://api.onesignal.com/notifications?c=push"
SEGMENTO = "Total Subscriptions"  # segmento padrão do OneSignal com todos os inscritos


def mensagem(dia: str, site: dict) -> dict:
    post = ler_post(PASTA_POSTS / f"{dia}.md")
    url = f"{site['url'].rstrip('/')}/posts/{dia}.html?utm_source=push&utm_medium=notificacao&utm_campaign=resumo_{dia}"
    texto = post["descricao"] or "Vagas, cursos, eventos e o que mudou nas 9 cidades da Região Oeste."
    return {
        "target_channel": "push",
        "included_segments": [os.environ.get("ONESIGNAL_SEGMENTO") or SEGMENTO],
        "headings": {"en": f"Resumo do dia · {post['data_curta']}", "pt": f"Resumo do dia · {post['data_curta']}"},
        "contents": {"en": texto[:170], "pt": texto[:170]},
        "web_url": url,
        # o mesmo dia nunca gera duas notificações, mesmo se o workflow rodar de novo
        "idempotency_key": str(uuid.uuid5(uuid.NAMESPACE_URL, f"oesteempauta-resumo-{dia}")),
    }


def enviar(dia: str) -> int:
    app_id = os.environ.get("ONESIGNAL_APP_ID", "").strip().lower()
    chave = os.environ.get("ONESIGNAL_API_KEY", "").strip()
    if not (UUID.match(app_id) and chave):
        print("Push: ONESIGNAL_APP_ID ou ONESIGNAL_API_KEY não configurados; nada enviado.")
        return 0
    if not (PASTA_POSTS / f"{dia}.md").exists():
        print(f"Push: não há resumo de {dia}; nada enviado.")
        return 0
    corpo = {"app_id": app_id, **mensagem(dia, config_site())}
    r = requests.post(API, json=corpo, timeout=30,
                      headers={"Authorization": f"Key {chave}", "accept": "application/json"})
    if r.status_code >= 400:
        print(f"Push: OneSignal respondeu {r.status_code}: {r.text[:300]}")
        return 1
    print(f"Push do resumo de {dia} enviado: {r.text[:200]}")
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print(__doc__)
        sys.exit(2)
    sys.exit(enviar(sys.argv[1]))
