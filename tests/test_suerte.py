from arena import suerte
from arena.suerte import color, prueba_sin_top3, evaluar
from arena.simulador import Bot, Libro
from tests.helpers import mercado, serie, H


def cerradas(pnls):
    return [{"pnl": x} for x in pnls]


def test_colores_por_percentil():
    assert color(0.79, 40) == "rojo"
    assert color(0.90, 40) == "amarillo"
    assert color(0.96, 40) == "verde"


def test_gris_con_menos_de_30():
    assert color(0.99, 29) == "gris"


def test_sin_top3():
    pnl, sigue = prueba_sin_top3(cerradas([100, 50, 30, -10, -5, 2]))
    assert pnl == -13 and sigue is False
    assert prueba_sin_top3(cerradas([10, 9, 8, 7, 6]))[1] is True


def test_evaluar_percentil_contra_aleatorios(monkeypatch):
    # 100 aleatorios con pnl 0..99; el bot gana 96.5 → percentil 0.97
    monkeypatch.setattr(suerte, "_pnls_aleatorios", lambda *a, **k: list(range(100)))
    b = Bot("x", "favorito", {"tam_pct": 0.1, "max_abiertas": 5, "tomar_ganancia": 1, "cortar_perdida": 0.5, "horas_max": 100}, [], 0, "t")
    lib = Libro(efectivo=596.5)
    lib.cerradas = cerradas([1] * 40)
    r = evaluar(b, lib, [], {}, 0, 10)
    assert r["percentil"] == 0.97 and r["color"] == "verde" and r["n_cerradas"] == 40


def test_aleatorios_emparejados_corren_de_verdad():
    ms = [mercado(id=f"m{i}", fin_t=30 * 3 * H, resuelto=i % 2 == 0, vol=10**6) for i in range(4)]
    ss = {m.id: serie(*[0.5] * 30) for m in ms}
    b = Bot("x", "favorito", {"tam_pct": 0.1, "max_abiertas": 5, "tomar_ganancia": 1, "cortar_perdida": 0.5, "horas_max": 100}, [], 0, "t")
    lib = Libro(); lib.n_entradas = 4
    pnls = suerte._pnls_aleatorios(b, lib, ms, ss, 0, 31 * 3 * H, n=5)
    assert len(pnls) == 5 and len(set(round(x, 6) for x in pnls)) > 1
