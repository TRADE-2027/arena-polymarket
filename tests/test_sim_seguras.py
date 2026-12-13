from arena.sim_seguras import simular
from tests.helpers import mercado, serie, H


def test_gana_y_pierde_con_20_pct():
    # m1: favorito SÍ a 0.975, cierra en t=10h y gana. m2: igual pero pierde (cierra a las 20h).
    m1 = mercado(id="m1", fin_t=10 * H, resuelto=True)
    m2 = mercado(id="m2", fin_t=20 * H, resuelto=False)
    s = serie(*[0.975] * 21, paso=H)
    r = simular([m1, m2], {"m1": s, "m2": s}, 0, 22 * H, capital=1000, pct=0.20, horas_max=24, costo=0.0)
    a1, a2 = r["apuestas"]
    assert a1["monto"] == 200 and abs(a1["pnl"] - 200 * (1 / 0.975 - 1)) < 1e-6
    assert a2["monto"] == 200 and a2["pnl"] == -200          # entró en t=0 con 20 % de 1000
    assert abs(r["capital_final"] - (1000 + a1["pnl"] - 200)) < 1e-6


def test_respeta_rango_de_pago_y_horas():
    caro = mercado(id="c", fin_t=10 * H)        # 0.99 paga 1 %: no entra
    lejos = mercado(id="l", fin_t=100 * H)      # cierra en 100 h: no entra
    r = simular([caro, lejos], {"c": serie(*[0.99] * 12, paso=H), "l": serie(*[0.975] * 12, paso=H)},
                0, 11 * H, capital=1000, horas_max=24)
    assert r["apuestas"] == []


def test_costo_reduce_ganancia_y_lado_no():
    m = mercado(id="m", fin_t=5 * H, resuelto=False)           # el NO es favorito (SÍ a 0.025)
    r = simular([m], {"m": serie(*[0.025] * 6, paso=H)}, 0, 6 * H, capital=1000, costo=0.01)
    a = r["apuestas"][0]
    assert a["lado"] == "NO" and abs(a["pnl"] - 200 * (1 / 0.985 - 1)) < 1e-6


def test_no_presta_dinero():
    ms = [mercado(id=f"m{i}", fin_t=10 * H) for i in range(8)]
    ss = {m.id: serie(*[0.975] * 11, paso=H) for m in ms}
    r = simular(ms, ss, 0, 1 * H, capital=1000)
    assert sum(a["monto"] for a in r["apuestas"]) <= 1000 + 1e-9
