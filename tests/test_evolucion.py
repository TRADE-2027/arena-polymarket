import random
from arena.evolucion import FAMILIAS_COMPITEN, poblacion_inicial, mutar, cruzar, siguiente_generacion
from arena.estrategias import PARAMS_BASE
from arena.simulador import Libro


def libros_con(bots, valores):
    out = {}
    for b, v in zip(bots, valores):
        out[b.id] = Libro(efectivo=v)
    return out


def test_poblacion_inicial():
    bots = poblacion_inicial(random.Random(1))
    fams = {b.familia for b in bots}
    assert len(bots) == 24 and "aleatorio" not in fams
    assert fams == set(FAMILIAS_COMPITEN)
    assert len({b.id for b in bots}) == 24


def test_hijos_dentro_de_rangos():
    rng = random.Random(2)
    for b in poblacion_inicial(rng):
        h = mutar(b, rng)
        for k, (lo, hi) in PARAMS_BASE[h.familia].items():
            assert lo <= h.params[k] <= hi, (k, h.params[k])
        assert h.padres == [b.id] and h.generacion == b.generacion + 1


def test_cruzar_misma_familia():
    rng = random.Random(3)
    bots = poblacion_inicial(rng)
    a = [b for b in bots if b.familia == "favorito"][0]
    h = cruzar(a, a, rng)
    assert h.familia == "favorito" and len(h.padres) == 2


def test_mata_25_pct_y_muertos():
    rng = random.Random(4)
    bots = poblacion_inicial(rng)
    vals = [100 + 30 * i for i in range(24)]   # el primero valió 100 (<150)
    libros = libros_con(bots, vals)
    libros[bots[0].id].muerto = "capital < 150"
    nuevos, cementerio = siguiente_generacion(bots, libros, rng)
    muertos = {c["id"] for c in cementerio}
    assert bots[0].id in muertos and len(muertos) == 6     # 25 % de 24
    assert bots[-1].id in {b.id for b in nuevos}


def test_siempre_quedan_2_por_familia():
    rng = random.Random(7)
    bots = poblacion_inicial(rng)
    # todos los de "impulso" van al fondo y mueren
    vals = [100.0 if b.familia == "impulso" else 600.0 + i for i, b in enumerate(bots)]
    libros = libros_con(bots, vals)
    nuevos, _ = siguiente_generacion(bots, libros, rng)
    from collections import Counter
    c = Counter(b.familia for b in nuevos)
    assert all(c[f] >= 2 for f in set(FAMILIAS_COMPITEN)), c
    assert len(nuevos) == 24


def test_tope_20_y_hijos_registran_padres():
    rng = random.Random(5)
    bots = poblacion_inicial(rng)
    libros = libros_con(bots, [900.0] * 24)           # todos prósperos
    nuevos, _ = siguiente_generacion(bots, libros, rng, tope=30)
    assert len(nuevos) == 30
    hijos = [b for b in nuevos if b.padres]
    assert hijos and all(b.generacion >= 1 for b in hijos)


def test_sin_prosperos_los_mejores_reponen_hasta_24():
    rng = random.Random(6)
    bots = poblacion_inicial(rng)
    libros = libros_con(bots, [400.0 + i for i in range(24)])
    nuevos, _ = siguiente_generacion(bots, libros, rng)
    assert len(nuevos) == 24 and len([b for b in nuevos if b.padres]) == 6


def test_generacion_solo_cazadores():
    from arena.evolucion import _params_al_azar
    from arena.simulador import Bot
    rng = random.Random(9)
    bots = [Bot(f"c{i}", "cazador_final", _params_al_azar("cazador_final", rng), [], 0, "") for i in range(12)]
    libros = libros_con(bots, [400.0 + 10 * i for i in range(12)])
    nuevos, muertos = siguiente_generacion(bots, libros, rng, tope=12, familias=["cazador_final"], minimo=12)
    assert len(nuevos) == 12 and len(muertos) == 3
    assert {b.familia for b in nuevos} == {"cazador_final"}
