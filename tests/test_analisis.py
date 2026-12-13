from dataclasses import replace
from arena.analisis import calibracion
from tests.helpers import mercado, serie, H


def test_calibracion_favorito_que_gana():
    # Favorito a 0.85 seis horas antes del cierre; gana 3 de 4 veces.
    ms, ss = [], {}
    for i, gana in enumerate([True, True, True, False]):
        m = replace(mercado(id=f"m{i}", fin_t=30 * H, resuelto=gana), categoria="deportes")
        ms.append(m)
        ss[m.id] = serie(*[0.85] * 11)      # puntos cada 3 h hasta t=30h
    filas = [f for f in calibracion(ms, ss, horizontes=(6,)) if f["categoria"] == "deportes"]
    assert len(filas) == 1
    f = filas[0]
    assert f["n"] == 4 and f["gana_pct"] == 0.75 and f["banda"] == "0.80-0.90"
    assert f["ventaja_tras_costo"] == round(0.75 / 0.87 - 1, 3)


def test_calibracion_ignora_anulados_y_futuro_sin_datos():
    m = mercado(id="x", fin_t=30 * H, resuelto=None)
    assert calibracion([m], {"x": serie(0.9, 0.9)}, horizontes=(6,)) == []
