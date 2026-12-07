"""Escolha da IA que escreve: divide o trabalho entre Gemini e Groq para não estourar o limite de uso.

Configuração em config/site.yaml (seção `ia`). Cada provedor precisa da sua chave numa variável de
ambiente / secret do GitHub (GEMINI_API_KEY, GROQ_API_KEY); provedor sem chave é simplesmente pulado.
- resumo do dia: tenta os provedores na ordem de `ia.resumo` (o primeiro que responder vale);
- matérias: alterna entre os provedores de `ia.materias` (matéria 1 num, matéria 2 no outro...) e,
  se um falhar ou bater no limite, tenta o outro.
"""
from __future__ import annotations

import json
import logging
import os
import re
import time

import requests

from .gemini import ErroGemini
from .gemini import gerar_json as gerar_gemini
from .util import config_site

log = logging.getLogger("ia")

PADRAO = {
    "resumo": ["gemini", "groq"],
    "materias": ["groq", "gemini"],
    "provedores": {
        "gemini": {"tipo": "gemini", "modelo": "gemini-3.5-flash", "chave": "GEMINI_API_KEY"},
        "groq": {"tipo": "openai", "modelo": "openai/gpt-oss-120b", "chave": "GROQ_API_KEY",
                 "url": "https://api.groq.com/openai/v1/chat/completions"},
    },
}


class ErroIA(ErroGemini):
    """Nenhum provedor conseguiu responder."""


def _config(site: dict | None) -> dict:
    site = site or config_site()
    cfg = {**PADRAO, **(site.get("ia") or {})}
    provs = {k: dict(v) for k, v in PADRAO["provedores"].items()}
    for nome, extra in ((site.get("ia") or {}).get("provedores") or {}).items():
        provs[nome] = {**provs.get(nome, {}), **extra}
    if site.get("gemini", {}).get("modelo"):  # compatibilidade com a configuração antiga
        provs["gemini"]["modelo"] = site["gemini"]["modelo"]
    cfg["provedores"] = provs
    return cfg


def disponiveis(tarefa: str, site: dict | None = None) -> list[tuple[str, dict]]:
    """Provedores da tarefa que têm chave configurada, na ordem preferida."""
    cfg = _config(site)
    saida = []
    for nome in cfg.get(tarefa) or []:
        p = cfg["provedores"].get(nome)
        if p and os.environ.get(p.get("chave", "")):
            saida.append((nome, p))
    return saida


def _json_da_resposta(texto: str) -> dict:
    try:
        return json.loads(texto)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", texto, re.S)  # alguns modelos põem texto antes/depois do JSON
        if not m:
            raise
        return json.loads(m[0])


def gerar_openai(prompt: str, prov: dict, tentativas: int = 3) -> dict:
    """APIs compatíveis com a da OpenAI (Groq e similares)."""
    chave = os.environ.get(prov["chave"], "")
    corpo = {"model": prov["modelo"], "temperature": 0.4, "response_format": {"type": "json_object"},
             "messages": [{"role": "system", "content": "Responda sempre e somente com um objeto JSON válido."},
                          {"role": "user", "content": prompt}]}
    ultimo = None
    for tentativa in range(tentativas):
        try:
            r = requests.post(prov["url"], json=corpo, timeout=120,
                              headers={"Authorization": f"Bearer {chave}", "Content-Type": "application/json"})
            if r.status_code == 429:
                espera = min(float(r.headers.get("retry-after", 20) or 20), 60)
                raise ErroGemini(f"HTTP 429 (limite) — esperar {espera:.0f}s")
            if not r.ok:
                raise ErroGemini(f"HTTP {r.status_code}: {r.text[:300]}")
            return _json_da_resposta(r.json()["choices"][0]["message"]["content"])
        except (ErroGemini, requests.RequestException, KeyError, IndexError, json.JSONDecodeError) as e:
            ultimo = e
            if isinstance(e, ErroGemini) and "HTTP 4" in str(e) and "429" not in str(e):
                break  # chave ou modelo errado: não adianta repetir
            time.sleep(min(60, 20 * (tentativa + 1)) if "429" in str(e) else 5 * (tentativa + 1))
    raise ErroGemini(str(ultimo))


def _chamar(nome: str, prov: dict, prompt: str) -> dict:
    if prov.get("tipo") == "gemini":
        return gerar_gemini(prompt, prov["modelo"], os.environ.get(prov["chave"]))
    return gerar_openai(prompt, prov)


def gerar(prompt: str, tarefa: str = "resumo", indice: int = 0, site: dict | None = None) -> dict:
    """Pede o JSON à IA. `indice` faz o rodízio entre provedores (matéria 0 -> 1º, matéria 1 -> 2º...)."""
    provs = disponiveis(tarefa, site)
    if not provs:
        raise ErroIA("nenhuma chave de IA configurada (GEMINI_API_KEY / GROQ_API_KEY)")
    if tarefa == "materias" and len(provs) > 1:
        k = indice % len(provs)
        provs = provs[k:] + provs[:k]
    erros = []
    for nome, prov in provs:
        try:
            resposta = _chamar(nome, prov, prompt)
            if isinstance(resposta, dict):
                resposta.setdefault("_ia", nome)
            return resposta
        except ErroGemini as e:
            log.warning("IA %s falhou (%s); tentando a próxima.", nome, e)
            erros.append(f"{nome}: {e}")
    raise ErroIA("; ".join(erros))


def gerar_json(prompt: str, modelo: str | None = None) -> dict:
    """Mesmo formato da função antiga do Gemini (usada pelo resumo do dia)."""
    return gerar(prompt, "resumo")
