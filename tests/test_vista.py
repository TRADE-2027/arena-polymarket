from arena.vista import VistaMercado
from arena.modelos import Punto
from tests.helpers import mercado, serie, H


def test_no_ve_futuro():
    s = serie(0.40, 0.42, 0.99)  # t=0, 3h, 6h
    v = VistaMercado(mercado(), s, t=3 * H)
    assert v.precio() == 0.42
    assert all(p.t <= 3 * H for p in v.historia(1000))
    assert 0.99 not in [p.p for p in v.historia(1000)]


def test_hueco_devuelve_none():
    v = VistaMercado(mercado(), [Punto(0, 0.5)], t=25 * H)
    assert v.precio() is None


def test_sin_puntos_devuelve_none():
    v = VistaMercado(mercado(), [], t=5 * H)
    assert v.precio() is None and v.historia(10) == [] and v.actividad() == 0


def test_actividad_crece_con_movimiento():
    s = serie(0.5, 0.5, 0.5, 0.5, 0.6, 0.4, 0.6, 0.4)
    quieto = VistaMercado(mercado(), s, t=3 * 3 * H).actividad(9)
    movido = VistaMercado(mercado(), s, t=7 * 3 * H).actividad(9)
    assert movido > quieto


def test_horas_para_cierre():
    v = VistaMercado(mercado(fin_t=50 * H), serie(0.5), t=20 * H)
    assert v.horas_para_cierre() == 30


def test_actividad_mercado_plano_no_es_cero():
    # Un mercado sin movimiento sigue teniendo volumen: reparte por tiempo.
    v = VistaMercado(mercado(fin_t=30 * H, vol=1000.0), serie(0.5, 0.5, 0.5), t=6 * H)
    assert v.actividad(72) > 0
