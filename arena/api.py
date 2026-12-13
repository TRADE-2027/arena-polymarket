"""Lectura de datos PÚBLICOS de Polymarket (sin cuenta, sin claves).

- Gamma API: lista de mercados y resultado final.
- Data API v2: historial de precios por token.
Todo se guarda en caché en data/cache/ para no repetir descargas.
"""
import re
import hashlib
import json
import time
from datetime import timezone, date, datetime
from pathlib import Path

import requests

from .modelos import Mercado, Punto

GAMMA = "https://gamma-api.polymarket.com/markets"
HISTORIA = "https://data-api.polymarket.com/v2/prices-history"
CACHE = Path("data/cache")
ESPERA_BASE = 2.0
INTENTOS = 3


class ApiError(RuntimeError):
    pass


def _get(sesion, url, params):
    """GET con reintentos ante 429/5xx. Lanza ApiError si se agotan."""
    sesion = sesion or requests.Session()
    ultimo = None
    for i in range(INTENTOS):
        try:
            r = sesion.get(url, params=params, timeout=30)
        except requests.RequestException as e:  # red caída
            ultimo = str(e)
        else:
            if r.status_code == 200:
                return r.json()
            ultimo = f"HTTP {r.status_code}"
            if r.status_code < 500 and r.status_code != 429:
                break
        if i < INTENTOS - 1:
            time.sleep(ESPERA_BASE * (2 ** i))
    raise ApiError(f"{url} falló: {ultimo}")


def _lista(v):
    if isinstance(v, str):
        try:
            return json.loads(v)
        except json.JSONDecodeError:
            return []
    return v or []


# Se revisan en este orden; cada término se busca como palabra completa.
_PALABRAS = [
    ("deportes", (r"vs\.?", "nba", "nfl", "mlb", "nhl", "ufc", "fifa", "uefa", "premier league", "champions league",
                  "grand prix", "super bowl", "world cup", "playoffs?", "o/u", "win on", "stanley cup", "finals",
                  "warriors", "lakers", "celtics", "pirates", "yankees", "tennis", "golf", "f1", "match")),
    ("cripto", ("bitcoin", "btc", "ethereum", "eth", "solana", "sol", "crypto", "xrp", "doge", "dogecoin",
                "memecoin", "stablecoin", "binance", "coinbase")),
    ("economia", ("fed", "interest rates?", "cpi", "inflation", "gdp", "recession", "bank of", "central bank",
                  "unemployment", "s&p", "nasdaq", "stocks?", "tariffs?", "earnings", "rate cut", "rate hike")),
    ("politica", ("election", "president", "presidential", "trump", "biden", "senate", "congress", "minister",
                  "governor", "vote", "parliament", "mayor", "ceasefire", "war", "invade", "nominee", "primary",
                  "democrat", "republican", "warren", "putin", "zelensky", "netanyahu",
                  # geopolítica (13-dic-2026, analista de noticias)
                  "iran", "israel", "gaza", "ukraine", "russia", "china", "taiwan", "venezuela", "north korea",
                  "airspace", "strait", "hormuz", "strikes?", "attack", "military", "sanctions?", "nato",
                  "nuclear", "missile", "troops", "invasion", "coup", "regime", "government shutdown")),
]
_REGEX = [(cat, re.compile(r"(?<![\w])(" + "|".join(t if "\\" in t or "?" in t else re.escape(t) for t in ts)
                            + r")(?![\w])", re.I)) for cat, ts in _PALABRAS]


def categorizar(raw: dict) -> str:
    """Tipo de mercado, con datos conocidos desde que el mercado abre."""
    if raw.get("sportsMarketType") or raw.get("gameStartTime"):
        return "deportes"
    q = raw.get("question") or ""
    for cat, rx in _REGEX:
        if rx.search(q):
            return cat
    return "otros"


def parse_fecha(txt) -> datetime | None:
    """Fechas de Polymarket en sus distintos formatos ("...Z", "... +00", con o sin microsegundos)."""
    if not txt or not isinstance(txt, str):
        return None
    t = txt.strip().replace("Z", "+00:00").replace(" ", "T", 1)
    if t.endswith("+00"):
        t += ":00"
    try:
        d = datetime.fromisoformat(t)
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def parse_mercado(raw: dict) -> Mercado | None:
    tokens = _lista(raw.get("clobTokenIds"))
    if len(tokens) != 2:
        return None
    precios = [str(x) for x in _lista(raw.get("outcomePrices"))]
    resuelto = None
    if raw.get("closed"):
        if precios == ["1", "0"]:
            resuelto = True
        elif precios == ["0", "1"]:
            resuelto = False
    pago_si = None
    if raw.get("closed") and precios:
        try:
            pago_si = float(precios[0])
        except ValueError:
            pago_si = None
    eventos = raw.get("events") or [{}]
    fin_txt = raw.get("endDate") or "1970-01-01T00:00:00Z"
    try:
        fin = datetime.fromisoformat(fin_txt.replace("Z", "+00:00"))
    except ValueError:
        return None
    inicio = None
    if raw.get("startDate"):
        try:
            inicio = datetime.fromisoformat(raw["startDate"].replace("Z", "+00:00"))
        except ValueError:
            inicio = None
    return Mercado(
        id=str(raw.get("id")),
        event_id=str(eventos[0].get("id") or raw.get("id")),
        pregunta=raw.get("question", ""),
        token_si=str(tokens[0]),
        token_no=str(tokens[1]),
        fin=fin,
        resuelto_si=resuelto,
        volumen=float(raw.get("volumeNum") or raw.get("volume") or 0),
        categoria=categorizar(raw),
        inicio=inicio,
        cerrado=bool(raw.get("closed")),
        cierre=parse_fecha(raw.get("closedTime")),
        pago_si=pago_si,
    )


def _cache_json(nombre: str):
    f = CACHE / nombre
    if f.exists():
        return json.loads(f.read_text(encoding="utf-8"))
    return None


def _guardar(nombre: str, data):
    f = CACHE / nombre
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(data), encoding="utf-8")


def bajar_mercados(cerrados: bool, desde: date, hasta: date, vol_min: float,
                   limite: int, sesion=None, usar_cache: bool = True,
                   orden: str = "endDate", ascendente: bool = True) -> list[Mercado]:
    """Mercados con fecha de cierre entre desde y hasta y volumen >= vol_min."""
    salida, offset, pag = [], 0, 100
    while len(salida) < limite:
        params = {"closed": str(cerrados).lower(), "limit": pag, "offset": offset,
                  "end_date_min": desde.isoformat(), "end_date_max": hasta.isoformat(),
                  "volume_num_min": vol_min, "order": orden, "ascending": str(ascendente).lower()}
        clave = "gamma_" + hashlib.md5(json.dumps(params, sort_keys=True).encode()).hexdigest() + ".json"
        datos = _cache_json(clave) if usar_cache else None
        if datos is None:
            datos = _get(sesion, GAMMA, params)
            if usar_cache:
                _guardar(clave, datos)
        if not datos:
            break
        for raw in datos:
            m = parse_mercado(raw)
            if m is not None:
                salida.append(m)
        if len(datos) < pag:
            break
        offset += pag
    return salida[:limite]


def bajar_serie(token_id: str, sesion=None, usar_cache: bool = True,
                intervalo: str = "max", bucket: int = 10800) -> list[Punto]:
    """Historial de precios (cada `bucket` segundos; 3 h por omisión) de un token, del más viejo al más nuevo."""
    llave = f"{token_id}_{intervalo}" + ("" if bucket == 10800 else f"_{bucket}")
    nombre = "series/" + hashlib.md5(llave.encode()).hexdigest() + ".json"
    if usar_cache:
        c = _cache_json(nombre)
        if c is not None:
            return [Punto(t, p) for t, p in c]
    puntos, cursor, vistos = [], None, set()
    while True:
        params = {"token_id": token_id, "interval": intervalo, "bucket_seconds": bucket, "limit": 1000}
        if cursor:
            params["cursor"] = cursor
        datos = _get(sesion, HISTORIA, params)
        puntos += [Punto(int(d["timestamp"]), float(d["price"])) for d in datos.get("data", [])]
        pagina = datos.get("pagination") or {}
        cursor = pagina.get("next_cursor")
        if not pagina.get("has_more") or not cursor or cursor in vistos or len(vistos) > 50:
            break
        vistos.add(cursor)
    puntos = sorted({x.t: x for x in puntos}.values(), key=lambda x: x.t)
    if usar_cache:
        _guardar(nombre, [[x.t, x.p] for x in puntos])
    return puntos


EVENTOS = "https://gamma-api.polymarket.com/events"


def bajar_evento(event_id: str, sesion=None, usar_cache: bool = True) -> dict:
    """Un evento por id (trae ended / finishedTimestamp / score de los partidos)."""
    nombre = f"eventos/{event_id}.json"
    if usar_cache:
        c = _cache_json(nombre)
        if c is not None:
            return c
    datos = _get(sesion, f"{EVENTOS}/{event_id}", None)
    if usar_cache:
        _guardar(nombre, datos)
    return datos


def bajar_mercado(mercado_id: str, sesion=None) -> Mercado | None:
    """Un mercado por id (para saber si ya se resolvió). Sin caché."""
    return parse_mercado(_get(sesion, f"{GAMMA}/{mercado_id}", None))
