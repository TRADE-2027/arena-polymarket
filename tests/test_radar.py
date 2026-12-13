from datetime import datetime, timezone, timedelta
from arena.radar import buscar_propuestos, buscar_sumas, Radar, comision

AHORA = datetime(2026, 12, 13, tzinfo=timezone.utc)


def mraw(id, ask=None, bid=None, uma=None, precio=None, tasa=0.05, closed=False, ev="e1", fin_dias=5):
    return {"id": id, "question": f"¿{id}?", "active": True, "closed": closed,
            "bestAsk": ask, "bestBid": bid, "umaResolutionStatus": uma,
            "outcomePrices": None if precio is None else f'["{precio}", "{1 - precio:.3f}"]',
            "clobTokenIds": '["s%s", "n%s"]' % (id, id), "events": [{"id": ev}],
            "endDate": (AHORA + timedelta(days=fin_dias)).isoformat().replace("+00:00", "Z"),
            "feesEnabled": tasa > 0, "feeSchedule": {"rate": tasa} if tasa else None, "volumeNum": 100000}


def test_comision():
    assert abs(comision(0.5, 0.05) - 0.0125) < 1e-12 and comision(0.5, 0) == 0


def test_propuestos_umbral():
    lb = {"ask": 0.5, "bid": 0.4}                      # con libro de órdenes
    c = buscar_propuestos([mraw("a", uma="proposed", precio=0.97, **lb), mraw("b", uma="proposed", precio=0.995, **lb),
                           mraw("c", uma=None, precio=0.97, **lb), mraw("d", uma="proposed", precio=0.02, **lb)])
    assert [(x["mercado_id"], x["lado"]) for x in c] == [("a", "SI"), ("d", "NO")]
    assert abs(c[1]["precio"] - 0.98) < 1e-9


def ev(ms, aumentado=False, neg=True, fin_dias=5):
    return {"id": "e1", "title": "¿Quién gana?", "negRisk": neg, "negRiskAugmented": aumentado,
            "endDate": (AHORA + timedelta(days=fin_dias)).isoformat().replace("+00:00", "Z"), "markets": ms}


def test_sumas_detecta_canasta_y_excluye_aumentados():
    ms = [mraw(x, ask=0.30, bid=0.28, tasa=0) for x in "abc"]          # Σask = 0.90
    assert buscar_sumas([ev(ms)], AHORA)[0]["tipo"] == "canasta_si"
    assert buscar_sumas([ev(ms, aumentado=True)], AHORA) == []
    assert buscar_sumas([ev(ms, neg=False)], AHORA) == []
    assert buscar_sumas([ev(ms, fin_dias=60)], AHORA) == []
    ms2 = [mraw(x, ask=0.36, bid=0.35, tasa=0) for x in "abc"]         # Σbid = 1.05
    assert buscar_sumas([ev(ms2)], AHORA)[0]["tipo"] == "canasta_no"
    justo = [mraw(x, ask=0.334, bid=0.33, tasa=0) for x in "abc"]
    assert buscar_sumas([ev(justo)], AHORA) == []


def test_canasta_paga_1():
    r = Radar()
    ms = [mraw(x, ask=0.30, bid=0.28, tasa=0) for x in "abc"]
    r.abrir(buscar_sumas([ev(ms)], AHORA)[0], AHORA)
    assert abs(r.efectivo - (500 - 50)) < 1e-9
    for mid, gano in (("a", True), ("b", False), ("c", False)):
        r.liquidar(mid, gano, AHORA)
    assert len(r.cerradas) == 1 and abs(r.cerradas[0]["pnl"] - (50 / 0.90 - 50)) < 1e-6


def test_no_todas_paga_n_menos_1():
    r = Radar()
    ms = [mraw(x, ask=0.36, bid=0.35, tasa=0) for x in "abc"]          # NO a 0.65 c/u: costo 1.95, paga 2
    r.abrir(buscar_sumas([ev(ms)], AHORA)[0], AHORA)
    for mid, gano in (("a", False), ("b", True), ("c", False)):        # gano = ganó el SÍ
        r.liquidar(mid, gano, AHORA)
    assert abs(r.cerradas[0]["pnl"] - (50 * 2 / 1.95 - 50)) < 1e-6


def test_propuesto_abre_y_liquida():
    r = Radar()
    c = buscar_propuestos([mraw("a", uma="proposed", precio=0.97, ask=0.975, bid=0.965, tasa=0)])[0]
    r.abrir(c, AHORA)
    assert abs(r.efectivo - 475) < 1e-9                          # 5 % de 500
    r.liquidar("a", True, AHORA)
    assert abs(r.cerradas[0]["pnl"] - (25 / (0.97 + 0.005) - 25)) < 1e-6
    r.abrir(c, AHORA)                                            # no repite un mercado ya operado
    assert r.efectivo == 500 + r.cerradas[0]["pnl"]


def test_propuesto_exige_090_y_libro():
    c = buscar_propuestos([mraw("a", uma="proposed", precio=0.7, ask=0.71, bid=0.69),
                           mraw("b", uma="proposed", precio=0.5),                      # sin libro
                           mraw("c", uma="proposed", precio=0.95),                     # sin bid/ask
                           mraw("d", uma="proposed", precio=0.95, ask=0.955, bid=0.945),
                           mraw("e", uma="disputed", precio=0.95, ask=0.955, bid=0.945)])
    assert [x["mercado_id"] for x in c] == ["d"]


def test_radar_liquida_50_50():
    r = Radar()
    c = buscar_propuestos([mraw("d", uma="proposed", precio=0.95, ask=0.955, bid=0.945, tasa=0)])[0]
    r.abrir(c, AHORA)
    r.liquidar("d", None, AHORA, pago_si=0.5)
    assert abs(r.cerradas[0]["cobro"] - 25 / (0.95 + 0.005) * 0.5) < 0.01
