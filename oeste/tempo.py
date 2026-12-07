"""Previsão do tempo da Região Oeste para o resumo do dia (Open-Meteo: gratuito, sem chave, CC BY 4.0).

Os números vêm direto da API, nunca da IA. Se a API falhar, o resumo sai sem o bloco do tempo.
"""
from __future__ import annotations

import logging
from datetime import date, datetime, timedelta

import requests

log = logging.getLogger("tempo")

API = "https://api.open-meteo.com/v1/forecast"
# ponto central da região (Barueri/Alphaville); a previsão vale como referência para as cidades vizinhas
LATITUDE, LONGITUDE = -23.511, -46.876
CREDITO = "[Open-Meteo](https://open-meteo.com/)"

DIAS = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"]

# códigos WMO usados pelo Open-Meteo
CONDICOES = [
    ({0}, "☀️", "céu limpo"),
    ({1, 2}, "🌤️", "sol entre nuvens"),
    ({3}, "☁️", "tempo nublado"),
    ({45, 48}, "🌫️", "neblina"),
    ({51, 53, 55, 56, 57}, "🌦️", "garoa"),
    ({61, 63, 80, 81}, "🌧️", "chuva"),
    ({65, 66, 67, 82}, "🌧️", "chuva forte"),
    ({95, 96, 99}, "⛈️", "temporais"),
]


def condicao(codigo: int) -> tuple[str, str]:
    for codigos, emoji, texto in CONDICOES:
        if codigo in codigos:
            return emoji, texto
    return "🌡️", "tempo variável"


def buscar(sessao: requests.Session | None = None) -> dict | None:
    """Previsão diária (hoje e próximos dias) ou None se a API não responder."""
    params = {
        "latitude": LATITUDE, "longitude": LONGITUDE, "timezone": "America/Sao_Paulo", "forecast_days": 3,
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max",
    }
    try:
        r = (sessao or requests).get(API, params=params, timeout=20,
                                     headers={"User-Agent": "OesteEmPautaBot/1.0 (+https://oesteempauta.com/sobre.html)"})
        r.raise_for_status()
        return r.json().get("daily")
    except Exception as e:  # noqa: BLE001 — sem previsão, o resumo sai normalmente
        log.warning("Previsão do tempo indisponível: %s", e)
        return None


def dia_da_previsao(diario: dict, dia: date) -> dict | None:
    try:
        i = diario["time"].index(dia.isoformat())
        return {
            "codigo": int(diario["weather_code"][i]),
            "max": round(diario["temperature_2m_max"][i]),
            "min": round(diario["temperature_2m_min"][i]),
            "chuva": diario["precipitation_probability_max"][i],
        }
    except (KeyError, ValueError, IndexError, TypeError):
        return None


def frase(momento: datetime, diario: dict | None) -> str:
    """Linha em Markdown com a previsão de amanhã (o resumo sai à noite e é lido no dia seguinte)."""
    if not diario:
        return ""
    amanha = (momento + timedelta(days=1)).date()
    p = dia_da_previsao(diario, amanha)
    if not p:
        return ""
    emoji, texto = condicao(p["codigo"])
    chuva = f", chance de chuva de {p['chuva']}%" if p.get("chuva") is not None and p["chuva"] >= 20 else ""
    alerta = " Leve guarda-chuva." if (p.get("chuva") or 0) >= 60 else ""
    return (f"{emoji} **Tempo amanhã ({DIAS[amanha.weekday()]}, {amanha.day}/{amanha.month}) na Região Oeste:** "
            f"{texto}, mínima de {p['min']}°C e máxima de {p['max']}°C{chuva}.{alerta} *Previsão: {CREDITO}*")
