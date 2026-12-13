import pytest
from arena.simulador import Bot, Libro, paso, liquidar, correr, nivel_vida, valor
from arena.vista import VistaMercado
from tests.helpers import mercado, serie, H

BASE = {"tam_pct": 0.2, "max_abiertas": 10, "tomar_ganancia": 9, "cortar_perdida": 9, "horas_max": 10**6}


def bot(familia="favorito", **extra):
    params = {**BASE, "p_min": 0.45, "p_max": 0.97, **extra}
    return Bot(id="b1", familia=familia, params=params, padres=[], generacion=0, nacido="t0")


def vistas(mercados_series, t):
    return {m.id: VistaMercado(m, s, t) for m, s in mercados_series}


def test_nivel_vida():
    assert nivel_vida(299) == "apretado" and nivel_vida(500) == "normal" and nivel_vida(751) == "próspero"


def test_costo_en_compra_y_venta():
    m = mercado(vol=10**9)
    s = serie(0.5, 0.5, 0.5, 0.6, 0.6)
    b, lib = bot(tam_pct=0.2), Libro()
    paso(b, lib, vistas([(m, s)], 2 * 3 * H), 2 * 3 * H)
    pos = lib.posiciones["m1"]
    assert pos["acciones"] == pytest.approx(100 / 0.52)
    b.params["tomar_ganancia"] = 0.05
    paso(b, lib, vistas([(m, s)], 4 * 3 * H), 4 * 3 * H)
    assert "m1" not in lib.posiciones
    assert lib.efectivo == pytest.approx(400 + (100 / 0.52) * 0.58)
    assert lib.cerradas[0]["motivo"] == "tomar_ganancia"


def test_muere_bajo_150():
    m = mercado(vol=10**9)
    s = serie(0.5, 0.5, 0.5, 0.02)
    b, lib = bot(tam_pct=1.0, p_min=0.45), Libro()
    paso(b, lib, vistas([(m, s)], 2 * 3 * H), 2 * 3 * H)
    paso(b, lib, vistas([(m, s)], 3 * 3 * H), 3 * 3 * H)
    assert lib.muerto and "150" in lib.muerto


def test_una_posicion_por_evento():
    m1, m2 = mercado(id="a", ev="E"), mercado(id="b", ev="E")
    s = serie(0.5, 0.5, 0.5)
    b, lib = bot(), Libro()
    paso(b, lib, vistas([(m1, s), (m2, s)], 2 * 3 * H), 2 * 3 * H)
    assert len(lib.posiciones) == 1


def test_no_efectivo_negativo_y_minimo_5():
    ms = [(mercado(id=f"m{i}", vol=10**9), serie(0.5, 0.5, 0.5)) for i in range(20)]
    b, lib = bot(tam_pct=0.9, max_abiertas=20), Libro()
    paso(b, lib, vistas(ms, 2 * 3 * H), 2 * 3 * H)
    assert lib.efectivo >= 0
    assert all(p["monto"] >= 5 for p in lib.posiciones.values())


def test_tope_por_actividad():
    m = mercado(vol=1000.0)   # poco volumen
    s = serie(0.5, 0.52, 0.5)
    b, lib = bot(tam_pct=0.5), Libro()
    paso(b, lib, vistas([(m, s)], 2 * 3 * H), 2 * 3 * H)
    assert all(p["monto"] <= 0.05 * 1000.0 + 1e-9 for p in lib.posiciones.values())


def test_liquidacion_ganador_paga_1():
    m = mercado(resuelto=True, vol=10**9)
    s = serie(0.5, 0.5, 0.5)
    b, lib = bot(), Libro()
    paso(b, lib, vistas([(m, s)], 2 * 3 * H), 2 * 3 * H)
    acciones = lib.posiciones["m1"]["acciones"]
    ef = lib.efectivo
    liquidar(lib, m, 3 * 3 * H)
    assert lib.efectivo == pytest.approx(ef + acciones * 1.0) and not lib.posiciones


def test_liquidacion_anulado_usa_ultimo_precio():
    m = mercado(resuelto=None, vol=10**9)
    s = serie(0.5, 0.5, 0.5)
    b, lib = bot(), Libro()
    paso(b, lib, vistas([(m, s)], 2 * 3 * H), 2 * 3 * H)
    acc, ef = lib.posiciones["m1"]["acciones"], lib.efectivo
    liquidar(lib, m, 3 * 3 * H)
    assert lib.efectivo == pytest.approx(ef + acc * 0.5)


def test_correr_es_deterministico():
    ms = [mercado(id=f"m{i}", fin_t=40 * 3 * H, resuelto=i % 2 == 0, vol=10**6) for i in range(6)]
    ss = {m.id: serie(*[0.5 + 0.01 * ((k * (i + 1)) % 7) for k in range(40)]) for i, m in enumerate(ms)}
    bots = [bot(familia="favorito"), Bot("r", "aleatorio", {**BASE, "p_entrada": 0.3, "semilla": 1}, [], 0, "t0")]
    a = correr(bots, ms, ss, 0, 45 * 3 * H)
    b = correr(bots, ms, ss, 0, 45 * 3 * H)
    assert {k: round(valor(v), 6) for k, v in a.items()} == {k: round(valor(v), 6) for k, v in b.items()}
    assert all(not v.posiciones for v in a.values())   # todo liquidado al final


from dataclasses import replace
from arena.simulador import factor_memoria


def perdidas(cat, n, pnl=-10):
    return [{"categoria": cat, "pnl": pnl} for _ in range(n)]


def test_memoria_reduce_apuesta_en_categoria_perdedora():
    lib = Libro(); lib.cerradas = perdidas("deportes", 5)
    p = {"memoria": 1.0, "freno_racha": 0.0}
    assert factor_memoria(p, lib, "deportes") == 0.0
    assert factor_memoria(p, lib, "politica") == 1.0


def test_memoria_cero_no_cambia():
    lib = Libro(); lib.cerradas = perdidas("deportes", 5)
    assert factor_memoria({"memoria": 0.0, "freno_racha": 0.0}, lib, "deportes") == 1.0
    assert factor_memoria({}, lib, "deportes") == 1.0       # bots viejos sin estos parámetros


def test_racha_frena():
    lib = Libro(); lib.cerradas = perdidas("politica", 1, 5) + perdidas("deportes", 1) + perdidas("cripto", 1) + perdidas("otros", 1)
    f = factor_memoria({"memoria": 0.0, "freno_racha": 1.0}, lib, "economia")
    assert 0.25 <= f < 1.0


def test_memoria_aplicada_en_paso():
    m = replace(mercado(vol=10**9), categoria="deportes")
    s = serie(0.5, 0.5, 0.5)
    b, lib = bot(tam_pct=0.2, memoria=1.0, freno_racha=0.0), Libro()
    lib.cerradas = perdidas("deportes", 5)
    paso(b, lib, vistas([(m, s)], 2 * 3 * H), 2 * 3 * H)
    assert not lib.posiciones


def test_aleatorio_entra_al_ritmo_pedido_y_rapido():
    import time
    ms = [(mercado(id=f"m{i:04d}", vol=10**9), serie(0.5, 0.5, 0.5)) for i in range(2000)]
    vs = vistas(ms, 2 * 3 * H)
    b = Bot("r", "aleatorio", {**BASE, "tam_pct": 0.0001, "max_abiertas": 10**6, "p_entrada": 0.05, "semilla": 3}, [], 0, "t0")
    t0 = time.time()
    for k in range(20):
        lib = Libro(efectivo=10**9)
        b.params["semilla"] = k
        paso(b, lib, vs, 2 * 3 * H)
    dur = time.time() - t0
    assert 50 <= len(lib.posiciones) <= 150      # ~5 % de 2000
    assert dur < 1.0, dur
