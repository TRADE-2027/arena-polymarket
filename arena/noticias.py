"""Universo de mercados de noticias y búsqueda de noticias públicas (sin claves).

- universo(): ~25 mercados de política, geopolítica y economía, con libro de órdenes,
  que cierran en ≤ 6 meses; sin cripto, deportes ni conteos de tweets.
- buscar_noticias(): Google News RSS de las últimas 48 h, sin noticias "circulares"
  (las que solo repiten momios de Polymarket/Kalshi).
"""
import json
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import quote_plus

import requests

from .api import categorizar, parse_fecha

DIAS_MAX = 183
POR_EVENTO = 3
MAX_NOTICIAS = 12
RSS = "https://news.google.com/rss/search?q={q}+when:2d&hl=en-US&gl=US&ceid=US:en"

_CIRCULAR = re.compile(r"\b(polymarket|kalshi|odds|momios|betting|bettors?|prediction markets?)\b", re.I)
_TWEETS = re.compile(r"\btweets?\b|#\s*tweets", re.I)
# Geopolítica: solo para elegir el universo del analista (no cambia las categorías de la arena).
_GEO = re.compile(r"\b(iran|israel|gaza|ukraine|russia|china|taiwan|venezuela|north korea|airspace|strait|hormuz|"
                  r"military|sanctions?|nato|missile|troops|invasion|coup|government shutdown|ceasefire|nuclear deal)\b",
                  re.I)


def es_tema(m: dict) -> bool:
    cat = categorizar(m)
    if cat in ("politica", "economia"):
        return True
    return cat == "otros" and bool(_GEO.search(m.get("question") or ""))


_DEPORTES_TAGS = {"sports", "nba", "nfl", "soccer", "esports", "tennis", "nhl", "mlb", "ufc", "cricket", "golf", "f1"}


def es_circular(titulo: str) -> bool:
    return bool(_CIRCULAR.search(titulo or ""))


def _precio_si(m: dict):
    try:
        v = m.get("outcomePrices")
        v = json.loads(v) if isinstance(v, str) else v
        return float(v[0])
    except (TypeError, ValueError, IndexError):
        return None


def _tasa(m: dict) -> float:
    if not m.get("feesEnabled"):
        return 0.0
    try:
        return float((m.get("feeSchedule") or {}).get("rate") or 0.0)
    except (TypeError, ValueError):
        return 0.0


def universo(eventos_raw: list[dict], ahora: datetime, n: int = 25) -> list[dict]:
    out = []
    for e in sorted(eventos_raw, key=lambda e: -(e.get("volume24hr") or 0)):
        if len(out) >= n:
            break
        if {t.get("slug") for t in e.get("tags") or []} & _DEPORTES_TAGS:
            continue
        fin = parse_fecha(e.get("endDate"))
        if fin is None or not (ahora < fin <= ahora + timedelta(days=DIAS_MAX)):
            continue
        candidatos = []
        for m in e.get("markets") or []:
            if m.get("closed") or not m.get("active", True):
                continue
            if m.get("bestBid") is None or m.get("bestAsk") is None:
                continue
            q = m.get("question") or ""
            if _TWEETS.search(q) or not es_tema(m):
                continue
            p = _precio_si(m)
            if p is None:
                continue
            candidatos.append((p, m))
        candidatos.sort(key=lambda x: -x[0])
        for p, m in candidatos[:POR_EVENTO]:
            if len(out) >= n:
                break
            out.append({"mercado_id": str(m["id"]), "evento": str(e.get("id")), "pregunta": m.get("question", ""),
                        "reglas": (m.get("description") or "")[:1500], "precio_si": p,
                        "bid": float(m["bestBid"]), "ask": float(m["bestAsk"]),
                        "volumen24h": float(e.get("volume24hr") or 0), "fin": fin.isoformat(), "tasa": _tasa(m),
                        "url": f"https://polymarket.com/event/{e.get('slug', '')}"})
    return out


_RELLENO = re.compile(r"\b(will|the|a|an|be|by|in|on|of|to|have|has|before|after|end|of|\d{4}|\d{1,2}|"
                      r"january|february|march|april|may|june|july|august|september|october|november|december)\b",
                      re.I)


def consulta_de(pregunta: str) -> str:
    t = re.sub(r"[^\w\s&-]", " ", pregunta or "")
    t = _RELLENO.sub(" ", t)
    return " ".join(t.split()[:8])


def buscar_noticias(consulta: str, ahora: datetime, horas: int = 48, sesion=None) -> list[dict]:
    sesion = sesion or requests.Session()
    try:
        r = sesion.get(RSS.format(q=quote_plus(consulta)), timeout=20)
        if r.status_code != 200:
            return []
        raiz = ET.fromstring(r.text)
    except (requests.RequestException, ET.ParseError):
        return []
    out = []
    for it in raiz.iter("item"):
        titulo = (it.findtext("title") or "").strip()
        fuente = (it.findtext("source") or "").strip()
        if fuente and titulo.endswith(" - " + fuente):
            titulo = titulo[: -len(" - " + fuente)]
        try:
            hora = parsedate_to_datetime(it.findtext("pubDate") or "")
        except (TypeError, ValueError):
            continue
        if hora.tzinfo is None:
            hora = hora.replace(tzinfo=timezone.utc)
        if not titulo or es_circular(titulo) or hora < ahora - timedelta(hours=horas) or hora > ahora:
            continue
        out.append({"titulo": titulo, "fuente": fuente, "hora_iso": hora.isoformat(), "url": it.findtext("link") or ""})
    out.sort(key=lambda x: x["hora_iso"], reverse=True)
    return out[:MAX_NOTICIAS]
