from datetime import date
import pytest
from arena import api
from arena.api import parse_mercado, bajar_serie, ApiError
from arena.modelos import Punto

RAW = {
    "id": "1", "question": "¿Pasa X?", "endDate": "2025-07-01T00:00:00Z",
    "outcomes": '["Yes", "No"]', "outcomePrices": '["1", "0"]',
    "clobTokenIds": '["111", "222"]', "volumeNum": 80000, "closed": True,
    "events": [{"id": "ev9"}], "category": "Politics",
}


def test_parse_resuelto_si():
    m = parse_mercado(RAW)
    assert m.resuelto_si is True and m.token_si == "111" and m.token_no == "222"
    assert m.event_id == "ev9" and m.volumen == 80000


def test_parse_anulado_devuelve_none_en_resuelto():
    m = parse_mercado({**RAW, "outcomePrices": '["0.5", "0.5"]'})
    assert m.resuelto_si is None


def test_parse_sin_dos_tokens_es_none():
    assert parse_mercado({**RAW, "clobTokenIds": '["111"]'}) is None


def test_bajar_serie_usa_cache(tmp_path, monkeypatch, sesion_falsa):
    monkeypatch.setattr(api, "CACHE", tmp_path)
    s = sesion_falsa([(200, {"data": [{"timestamp": 10, "price": 0.4}, {"timestamp": 20, "price": 0.5}], "pagination": {"has_more": False}})])
    a = bajar_serie("111", sesion=s)
    b = bajar_serie("111", sesion=s)
    assert a == b == [Punto(10, 0.4), Punto(20, 0.5)]
    assert len(s.llamadas) == 1


def test_reintenta_429_y_falla(tmp_path, monkeypatch, sesion_falsa):
    monkeypatch.setattr(api, "CACHE", tmp_path)
    monkeypatch.setattr(api, "ESPERA_BASE", 0)
    s = sesion_falsa([(429, {})])
    with pytest.raises(ApiError):
        bajar_serie("111", sesion=s)
    assert len(s.llamadas) == 3


def test_bajar_serie_pagina_con_cursor(tmp_path, monkeypatch, sesion_falsa):
    monkeypatch.setattr(api, "CACHE", tmp_path)
    s = sesion_falsa([
        (200, {"data": [{"timestamp": 10, "price": 0.4}], "pagination": {"has_more": True, "next_cursor": "c1"}}),
        (200, {"data": [{"timestamp": 20, "price": 0.6}], "pagination": {"has_more": False}}),
    ])
    assert bajar_serie("333", sesion=s) == [Punto(10, 0.4), Punto(20, 0.6)]
    assert s.llamadas[1][1]["cursor"] == "c1"


def test_nombre_cache_corto_para_tokens_largos(tmp_path, monkeypatch, sesion_falsa):
    # Windows limita rutas a ~260 caracteres; los tokens tienen ~77 dígitos.
    monkeypatch.setattr(api, "CACHE", tmp_path)
    s = sesion_falsa([(200, {"data": [{"timestamp": 1, "price": 0.5}], "pagination": {}})])
    bajar_serie("9" * 77, sesion=s)
    nombres = [f.name for f in (tmp_path / "series").iterdir()]
    assert len(nombres) == 1 and len(nombres[0]) <= 40


def test_cursor_repetido_no_cicla(tmp_path, monkeypatch, sesion_falsa):
    monkeypatch.setattr(api, "CACHE", tmp_path)
    s = sesion_falsa([(200, {"data": [{"timestamp": 1, "price": 0.5}], "pagination": {"has_more": True, "next_cursor": "igual"}})])
    puntos = bajar_serie("444", sesion=s)
    assert len(s.llamadas) <= 2 and puntos == [Punto(1, 0.5)]


def test_categoria_por_tipo_y_palabras():
    from arena.api import categorizar
    assert categorizar({"sportsMarketType": "moneyline", "question": "Bears vs. Dolphins"}) == "deportes"
    assert categorizar({"question": "Will Bitcoin reach $150k by March?"}) == "cripto"
    assert categorizar({"question": "Will the Fed cut interest rates in March?"}) == "economia"
    assert categorizar({"question": "Will Trump win the 2028 election?"}) == "politica"
    assert categorizar({"question": "Will it snow in Paris?"}) == "otros"


def test_parse_incluye_categoria():
    m = parse_mercado({**RAW, "question": "Lakers vs. Celtics", "sportsMarketType": "moneyline"})
    assert m.categoria == "deportes"


def test_categoria_palabras_completas():
    from arena.api import categorizar
    assert categorizar({"question": "Will Elizabeth Warren run for president?"}) == "politica"
    assert categorizar({"question": "Will Seth Rogen host SNL?"}) == "otros"
    assert categorizar({"question": "Will OpenAI release GPT-5?"}) == "otros"
    assert categorizar({"question": "Golden State Warriors to win NBA title?"}) == "deportes"
    assert categorizar({"question": "Will the Pirates make the playoffs?"}) == "deportes"
    assert categorizar({"question": "Will it be 20°C in Stockholm?"}) == "otros"
    assert categorizar({"question": "Will ETH reach $5k?"}) == "cripto"


def test_parse_cierre_dos_formatos():
    from datetime import datetime, timezone
    a = parse_mercado({**RAW, "closedTime": "2026-11-14 05:44:54.338946+00"})
    b = parse_mercado({**RAW, "closedTime": "2026-11-19T07:45:11Z"})
    assert a.cierre == datetime(2026, 11, 14, 5, 44, 54, 338946, tzinfo=timezone.utc)
    assert b.cierre == datetime(2026, 11, 19, 7, 45, 11, tzinfo=timezone.utc)
    assert parse_mercado(RAW).cierre is None and parse_mercado(RAW).termino_en is None
    assert api.parse_fecha("basura") is None


def test_bajar_evento_cache(tmp_path, monkeypatch, sesion_falsa):
    monkeypatch.setattr(api, "CACHE", tmp_path)
    s = sesion_falsa([(200, {"id": "ev9", "ended": True, "finishedTimestamp": "2026-11-19T02:34:40.967501Z"})])
    a = api.bajar_evento("ev9", sesion=s)
    b = api.bajar_evento("ev9", sesion=s)
    assert a == b and a["ended"] is True and len(s.llamadas) == 1
    assert "events/ev9" in s.llamadas[0][0]


def test_pago_si_numerico_al_cerrar():
    a = parse_mercado({**RAW, "closed": True, "outcomePrices": '["0.5", "0.5"]'})
    assert a.resuelto_si is None and a.pago_si == 0.5
    b = parse_mercado({**RAW, "closed": True, "outcomePrices": '["1", "0"]'})
    assert b.resuelto_si is True and b.pago_si == 1.0
    assert parse_mercado({**RAW, "closed": False}).pago_si is None
