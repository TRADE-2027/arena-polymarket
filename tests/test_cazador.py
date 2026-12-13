from dataclasses import replace
from datetime import datetime, timezone
from arena.cazador import costo_real, correr_cazador
from arena.simulador import Bot, valor
from tests.helpers import mercado, serie, H


def dt(h):
    return datetime.fromtimestamp(h * H, timezone.utc)


P = {"tam_pct": 0.1, "max_abiertas": 10, "tomar_ganancia": 5.0, "cortar_perdida": 0.99, "horas_max": 2000,
     "p_min": 0.90, "p_max": 0.99, "min_horas_desde_fin": 0.0, "horas_max_desde_fin": 6.0}


def bot(**k):
    return Bot("c1", "cazador_final", {**P, **k}, [], 0, "")


def mk(id="m1", ev=None, termino=2, fin=1, cierre=8, resuelto=True, vol=10**9):
    m = mercado(id=id, ev=ev, fin_t=fin * H, resuelto=resuelto, vol=vol)
    return replace(m, termino_en=dt(termino) if termino is not None else None,
                   cierre=dt(cierre) if cierre is not None else None)


def test_costo_real():
    assert abs(costo_real(0.5) - (0.05 * 0.25 + 0.005)) < 1e-12
    assert abs(costo_real(0.98) - (0.05 * 0.98 * 0.02 + 0.005)) < 1e-12


def test_liquida_en_cierre_no_en_fin():
    m = mk(fin=1, termino=2, cierre=8)
    s = serie(*[0.97] * 12, paso=H)
    libs = correr_cazador([bot()], [m], {"m1": s}, 0, 11 * H)
    lib = libs["c1"]
    assert len(lib.cerradas) == 1
    c = lib.cerradas[0]
    assert c["t_abre"] == 2 * H and c["t_cierra"] == 8 * H and c["salida"] == 1.0
    compra = 0.97 + costo_real(0.97)
    assert abs(c["pnl"] - c["monto"] * (1 / compra - 1)) < 1e-9


def test_sin_cierre_usa_fin():
    m = mk(fin=5, termino=2, cierre=None)
    libs = correr_cazador([bot()], [m], {"m1": serie(*[0.97] * 12, paso=H)}, 0, 11 * H)
    assert libs["c1"].cerradas[0]["t_cierra"] == 5 * H


def test_costo_doble_peor():
    m = mk()
    s = {"m1": serie(*[0.97] * 12, paso=H)}
    a = valor(correr_cazador([bot()], [m], s, 0, 11 * H)["c1"])
    b = valor(correr_cazador([bot()], [m], s, 0, 11 * H, factor_costo=2.0)["c1"])
    assert b < a


def test_tres_por_evento(monkeypatch):
    import arena.cazador as cz
    monkeypatch.setattr(cz, "POR_EVENTO", 3)
    ms = [mk(id=f"m{i}", ev="e1", vol=10**9) for i in range(5)]
    ss = {m.id: serie(*[0.97] * 12, paso=H) for m in ms}
    # con tope de exposición amplio, el límite de 3 por evento es el que manda
    monkeypatch.setattr(cz, "EXPOSICION_EVENTO", 10.0)
    lib = correr_cazador([bot(tam_pct=0.05)], ms, ss, 0, 3 * H)["c1"]
    assert len(lib.posiciones) == 3


def test_exposicion_por_evento():
    ms = [mk(id=f"m{i}", ev="e1") for i in range(5)]
    ss = {m.id: serie(*[0.97] * 12, paso=H) for m in ms}
    lib = correr_cazador([bot(tam_pct=0.15)], ms, ss, 0, 3 * H)["c1"]
    assert sum(p["monto"] for p in lib.posiciones.values()) <= 2 * 0.15 * 500 + 1e-9


def test_no_ve_resultado():
    gana, pierde = mk(id="a", ev="ea", resuelto=True), mk(id="b", ev="eb", resuelto=False)
    ss = {"a": serie(*[0.97] * 12, paso=H), "b": serie(*[0.97] * 12, paso=H)}
    la = correr_cazador([bot()], [gana], ss, 0, 7 * H)["c1"]
    lb = correr_cazador([bot()], [pierde], ss, 0, 7 * H)["c1"]
    assert la.posiciones["a"]["monto"] == lb.posiciones["b"]["monto"]


def test_no_entra_sin_fin_de_partido():
    m = mk(termino=None)
    lib = correr_cazador([bot()], [m], {"m1": serie(*[0.97] * 12, paso=H)}, 0, 11 * H)["c1"]
    assert lib.n_entradas == 0


def test_precio_viejo_no_entra():
    m = mk(termino=5, cierre=20)
    s = serie(0.97, 0.97, paso=H)          # último precio a la hora 1
    lib = correr_cazador([bot()], [m], {"m1": s}, 0, 10 * H)["c1"]
    assert lib.n_entradas == 0


def test_azar_final_solo_post_final():
    from arena.cazador import azar_final
    from arena.vista import VistaMercado
    p = {"p_entrada": 1.0, "semilla": 1}
    antes = VistaMercado(mk(termino=5), serie(*[0.97] * 12, paso=H), 3 * H)
    despues = VistaMercado(mk(termino=2), serie(*[0.97] * 12, paso=H), 3 * H)
    reñido = VistaMercado(mk(termino=2), serie(*[0.6] * 12, paso=H), 3 * H)
    assert azar_final(p, antes) is None
    assert azar_final(p, despues) == "SI"          # compra el favorito
    assert azar_final(p, reñido) is None           # sin favorito claro (≥ 0.85) no entra
    assert azar_final({"p_entrada": 0.0, "semilla": 1}, despues) is None


def test_evaluar_cazador_campos():
    from arena.cazador import evaluar_cazador
    ms = [mk(id=f"m{i}", ev=f"e{i}", resuelto=(i % 2 == 0)) for i in range(6)]
    ss = {m.id: serie(*[0.97] * 12, paso=H) for m in ms}
    b = bot()
    lib = correr_cazador([b], ms, ss, 0, 11 * H)["c1"]
    r = evaluar_cazador(b, lib, ms, ss, 0, 11 * H, n_aleatorios=10)
    assert {"percentil", "color", "n_cerradas", "pnl", "le_gano_a", "de"} <= set(r)
    assert r["de"] == 10 and r["color"] == "gris"


def test_examen_cazador_pequeno():
    import random
    from arena.cazador import examen_cazador
    ms, ss = [], {}
    for d in range(12):                            # 12 partidos, uno cada 4 h, ganan casi todos
        base = d * 4
        m = mk(id=f"m{d}", ev=f"e{d}", fin=base, termino=base + 1, cierre=base + 4, resuelto=(d != 5))
        ms.append(m)
        ss[m.id] = serie(*[0.96] * (base + 6), paso=H)
    est = examen_cazador(ms, ss, 0, 24 * H, 50 * H, random.Random(1), n_aleatorios=5,
                         generacion_dias=0.5, poblacion=6, log=lambda *_: None)
    assert est["fase"] == "historial_cazador" and len(est["bots"]) == 6
    assert {"suerte", "aprobado", "valor", "curva"} <= set(est["bots"][0])
    assert {"pnl_costo_doble", "tramos_ganados"} <= set(est["bots"][0]["suerte"])
    assert est["generaciones"] >= 2 and isinstance(est["aprobados"], list)


# --- Arreglos de la revisión final ---------------------------------------------------------
def test_no_compra_si_el_costo_pasa_de_1():
    m = mk()
    s = {"m1": serie(*[0.995] * 12, paso=H)}
    assert correr_cazador([bot(p_max=0.995)], [m], s, 0, 3 * H)["c1"].n_entradas == 0
    s2 = {"m1": serie(*[0.99] * 12, paso=H)}          # 0.99 + 2×costo ≥ 1 → no entra con costo doble
    assert correr_cazador([bot()], [m], s2, 0, 3 * H, factor_costo=2.0)["c1"].n_entradas == 0


def test_azar_final_tope_0995():
    from arena.estrategias import azar_final
    from arena.vista import VistaMercado
    v = VistaMercado(mk(termino=2), serie(*[0.998] * 12, paso=H), 3 * H)
    assert azar_final({"p_entrada": 1.0, "semilla": 1}, v) is None


def test_oportunidades_solo_horas_aceptables():
    from arena.cazador import _oportunidades
    caro = mk(id="a", ev="ea", termino=2, cierre=8)       # favorito a 0.999: azar no entraría
    bueno = mk(id="b", ev="eb", termino=2, cierre=8)
    ss = {"a": serie(*[0.999] * 12, paso=H), "b": serie(*[0.96] * 12, paso=H)}
    assert _oportunidades([caro, bueno], ss, 0, 11 * H, H) == 6    # horas 2..7 de "b"


def test_entra_sin_volumen_reportado():
    m = replace(mk(), volumen=0.0)                        # en vivo muchos submercados no traen volumen
    lib = correr_cazador([bot()], [m], {"m1": serie(*[0.97] * 12, paso=H)}, 0, 3 * H)["c1"]
    assert lib.n_entradas == 1


def test_mercado_50_50_paga_medio():
    m = replace(mk(resuelto=None), pago_si=0.5)
    lib = correr_cazador([bot()], [m], {"m1": serie(*[0.97] * 12, paso=H)}, 0, 11 * H)["c1"]
    assert lib.cerradas[0]["salida"] == 0.5
