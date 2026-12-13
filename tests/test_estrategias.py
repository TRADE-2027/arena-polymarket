from arena.estrategias import FAMILIAS, PARAMS_BASE, debe_vender
from arena.vista import VistaMercado
from tests.helpers import mercado, serie, H


def v(precios, t_idx=None, fin_t=10_000 * H, vol=100000.0):
    s = serie(*precios)
    t = (t_idx if t_idx is not None else len(precios) - 1) * 3 * H
    return VistaMercado(mercado(fin_t=fin_t, vol=vol), s, t)


def test_familias_completas():
    assert set(FAMILIAS) == {"favorito", "sorpresa", "impulso", "reversion", "cierre_cercano", "volumen", "aleatorio",
                                "contra_favorito", "favorito_largo", "cazador_final", "azar_final"}
    assert "azar_final" not in PARAMS_BASE      # control: no evoluciona ni compite
    for f, rangos in PARAMS_BASE.items():
        for k in ("tam_pct", "max_abiertas", "tomar_ganancia", "cortar_perdida", "horas_max"):
            assert k in rangos, (f, k)


def test_favorito():
    p = {"p_min": 0.80, "p_max": 0.95}
    assert FAMILIAS["favorito"](p, v([0.85])) == "SI"
    assert FAMILIAS["favorito"](p, v([0.12])) == "NO"
    assert FAMILIAS["favorito"](p, v([0.50])) is None


def test_sorpresa():
    p = {"p_max": 0.15, "act_min": 0.0}
    assert FAMILIAS["sorpresa"](p, v([0.2, 0.1])) == "SI"
    assert FAMILIAS["sorpresa"](p, v([0.5, 0.5])) is None


def test_impulso():
    p = {"horas": 12, "salto": 0.05}
    assert FAMILIAS["impulso"](p, v([0.40, 0.42, 0.44, 0.50])) == "SI"
    assert FAMILIAS["impulso"](p, v([0.50, 0.50, 0.50, 0.50])) is None


def test_reversion():
    p = {"horas": 12, "caida": 0.10}
    assert FAMILIAS["reversion"](p, v([0.60, 0.55, 0.50, 0.45])) == "SI"
    assert FAMILIAS["reversion"](p, v([0.60, 0.55, 0.50, 0.45], fin_t=12 * H)) is None


def test_cierre_cercano():
    p = {"horas_cierre": 48, "p_min": 0.70}
    assert FAMILIAS["cierre_cercano"](p, v([0.80], fin_t=24 * H)) == "SI"
    assert FAMILIAS["cierre_cercano"](p, v([0.80], fin_t=500 * H)) is None


def test_volumen():
    p = {"act_min": 10000.0, "p_min": 0.6}
    assert FAMILIAS["volumen"](p, v([0.6, 0.7, 0.65, 0.75], fin_t=20 * H, vol=10**6)) == "SI"
    assert FAMILIAS["volumen"](p, v([0.6, 0.7, 0.65, 0.75], fin_t=20 * H, vol=1000.0)) is None


def test_aleatorio_reproducible():
    p = {"semilla": 7, "p_entrada": 0.5}
    vistas = [VistaMercado(mercado(id=f"m{i}"), serie(0.5), 0) for i in range(30)]
    a = [FAMILIAS["aleatorio"](p, x) for x in vistas]
    b = [FAMILIAS["aleatorio"](p, x) for x in vistas]
    assert a == b and {"SI", "NO", None} >= set(a) and a.count(None) < 30


def test_debe_vender_tomar_ganancia():
    p = {"tomar_ganancia": 0.50, "cortar_perdida": 0.30, "horas_max": 100}
    assert debe_vender(p, 0.40, 0.62, 5) == "tomar_ganancia"
    assert debe_vender(p, 0.40, 0.25, 5) == "cortar_perdida"
    assert debe_vender(p, 0.40, 0.41, 150) == "horas_max"
    assert debe_vender(p, 0.40, 0.41, 5) is None


from dataclasses import replace as _replace
GATES_ON = {f"cat_{c}": 1.0 for c in ("deportes", "politica", "economia", "cripto", "otros")}


def vc(p, horas_cierre, cat="politica", **gates):
    m = _replace(mercado(fin_t=6 * H + horas_cierre * H), categoria=cat)
    return VistaMercado(m, serie(p, p, p), 6 * H)


def test_contra_favorito_compra_al_de_abajo():
    f = FAMILIAS["contra_favorito"]
    p = {**GATES_ON, "f_min": 0.80, "f_max": 0.95, "h_min": 2, "h_max": 48}
    assert f(p, vc(0.85, 24)) == "NO"      # favorito es SÍ → compra NO
    assert f(p, vc(0.15, 24)) == "SI"
    assert f(p, vc(0.60, 24)) is None      # no hay favorito claro
    assert f(p, vc(0.85, 100)) is None     # demasiado lejos del cierre
    assert f(p, vc(0.85, 1)) is None       # demasiado cerca


def test_puerta_de_categoria():
    f = FAMILIAS["contra_favorito"]
    p = {**GATES_ON, "cat_politica": 0.2, "f_min": 0.80, "f_max": 0.95, "h_min": 2, "h_max": 48}
    assert f(p, vc(0.85, 24, cat="politica")) is None
    assert f(p, vc(0.85, 24, cat="otros")) == "NO"


def test_favorito_largo():
    f = FAMILIAS["favorito_largo"]
    p = {**GATES_ON, "p_min": 0.80, "p_max": 0.95, "h_min": 100, "h_max": 300}
    assert f(p, vc(0.88, 168)) == "SI"
    assert f(p, vc(0.12, 168)) == "NO"
    assert f(p, vc(0.88, 24)) is None


def test_familias_nuevas_tienen_parametros():
    for fam in ("contra_favorito", "favorito_largo"):
        assert {"cat_politica", "cat_otros", "tam_pct"} <= set(PARAMS_BASE[fam])


from datetime import datetime as _dt, timezone as _tz


def vf(p, termino_h, t_h=10):
    """Mercado cuyo partido terminó en termino_h (None = no ha terminado); vista en t_h."""
    m = _replace(mercado(fin_t=5 * H), termino_en=None if termino_h is None
                 else _dt.fromtimestamp(termino_h * H, _tz.utc))
    return VistaMercado(m, serie(*[p] * 30, paso=H), t_h * H)


PC = {"p_min": 0.90, "p_max": 0.99, "min_horas_desde_fin": 0.5, "horas_max_desde_fin": 6}


def test_cazador_no_entra_antes_del_final():
    f = FAMILIAS["cazador_final"]
    assert f(PC, vf(0.97, None)) is None
    assert f(PC, vf(0.97, 12)) is None            # termina después de t: no se sabe todavía
    assert vf(0.97, 12).horas_desde_fin() is None and not vf(0.97, 12).ya_termino()


def test_cazador_rango_precio_y_horas():
    f = FAMILIAS["cazador_final"]
    assert f(PC, vf(0.97, 8)) == "SI"             # 2 h después del final
    assert f(PC, vf(0.03, 8)) == "NO"
    assert f(PC, vf(0.995, 8)) is None            # demasiado caro
    assert f(PC, vf(0.80, 8)) is None             # no está decidido
    assert f(PC, vf(0.97, 9.8)) is None           # 0.2 h: todavía no se asienta
    assert f(PC, vf(0.97, 2)) is None             # 8 h: demasiado tarde


def test_arena_general_no_incluye_cazador():
    from arena.evolucion import FAMILIAS_COMPITEN, poblacion_inicial
    import random
    assert "cazador_final" in PARAMS_BASE and "cazador_final" not in FAMILIAS_COMPITEN
    assert all(b.familia != "cazador_final" for b in poblacion_inicial(random.Random(1)))
