import random
from arena.evolucion import poblacion_inicial, mutar, cruzar, siguiente_generacion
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
    assert len(bots) == 12 and "aleatorio" not in fams
    assert fams == set(PARAMS_BASE) - {"aleatorio"}
    assert len({b.id for b in bots}) == 12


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
    vals = [100 + 60 * i for i in range(12)]   # el primero valió 100 (<150)
    libros = libros_con(bots, vals)
    libros[bots[0].id].muerto = "capital < 150"
    nuevos, cementerio = siguiente_generacion(bots, libros, rng)
    muertos = {c["id"] for c in cementerio}
    assert bots[0].id in muertos and bots[1].id in muertos and bots[2].id in muertos
    assert len(muertos) == 3                          # 25 % de 12 = 3, incluye al ya muerto
    assert bots[-1].id in {b.id for b in nuevos}


def test_tope_20_y_hijos_registran_padres():
    rng = random.Random(5)
    bots = poblacion_inicial(rng)
    libros = libros_con(bots, [900.0] * 12)           # todos prósperos
    nuevos, _ = siguiente_generacion(bots, libros, rng, tope=20)
    assert len(nuevos) == 20
    hijos = [b for b in nuevos if b.padres]
    assert hijos and all(b.generacion >= 1 for b in hijos)


def test_sin_prosperos_los_mejores_reponen_hasta_12():
    rng = random.Random(6)
    bots = poblacion_inicial(rng)
    libros = libros_con(bots, [400.0 + i for i in range(12)])
    nuevos, _ = siguiente_generacion(bots, libros, rng)
    hijos = [b for b in nuevos if b.padres]
    assert len(nuevos) == 12 and len(hijos) == 3
    mejores = {b.id for b in bots[-3:]}
    assert {h.padres[0] for h in hijos} <= mejores
