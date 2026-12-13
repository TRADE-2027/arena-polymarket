"""Evolución: mueren los peores, los prósperos tienen hijos con reglas parecidas."""
import random

from .estrategias import ENTEROS, PARAMS_BASE
from .simulador import Bot, valor

FAMILIAS_COMPITEN = [f for f in PARAMS_BASE if f not in ("aleatorio", "cazador_final")]
FRACCION_MUERE = 0.25
PROSPERO = 750.0
MINIMO = 24          # población mínima
POR_FAMILIA = 2      # nunca menos de 2 bots de cada familia
POBLACION = 24


def _nuevo_id(familia: str, gen: int, rng: random.Random) -> str:
    return f"{familia[:4]}-g{gen}-{rng.getrandbits(24):06x}"


def _ajustar(k, x, lo, hi):
    x = min(hi, max(lo, x))
    return int(round(x)) if k in ENTEROS else round(x, 4)


def _params_al_azar(familia: str, rng: random.Random) -> dict:
    return {k: _ajustar(k, rng.uniform(lo, hi), lo, hi) for k, (lo, hi) in PARAMS_BASE[familia].items()}


def poblacion_inicial(rng: random.Random, nacido: str = "") -> list[Bot]:
    """24 bots repartidos entre las familias. El aleatorio no compite, es referencia."""
    bots = []
    for f in FAMILIAS_COMPITEN:
        for _ in range(max(POR_FAMILIA, POBLACION // len(FAMILIAS_COMPITEN))):
            bots.append(Bot(_nuevo_id(f, 0, rng), f, _params_al_azar(f, rng), [], 0, nacido))
    return bots


def mutar(bot: Bot, rng: random.Random, fuerza: float = 0.15, nacido: str = "") -> Bot:
    p = {}
    for k, (lo, hi) in PARAMS_BASE[bot.familia].items():
        x = bot.params.get(k, (lo + hi) / 2)
        p[k] = _ajustar(k, x + rng.uniform(-fuerza, fuerza) * (hi - lo), lo, hi)
    g = bot.generacion + 1
    return Bot(_nuevo_id(bot.familia, g, rng), bot.familia, p, [bot.id], g, nacido)


def cruzar(a: Bot, b: Bot, rng: random.Random, nacido: str = "") -> Bot:
    if a.familia != b.familia:
        return mutar(a, rng, nacido=nacido)
    p = {k: (a.params if rng.random() < 0.5 else b.params)[k] for k in PARAMS_BASE[a.familia]}
    hijo = mutar(Bot(a.id, a.familia, p, [], max(a.generacion, b.generacion), nacido), rng,
                 fuerza=0.05, nacido=nacido)
    hijo.padres = [a.id, b.id]
    return hijo


def siguiente_generacion(bots: list[Bot], libros: dict, rng: random.Random, tope: int = POBLACION,
                         nacido: str = "", familias: list[str] | None = None,
                         minimo: int | None = None) -> tuple[list[Bot], list[dict]]:
    familias = FAMILIAS_COMPITEN if familias is None else familias
    minimo = MINIMO if minimo is None else minimo
    orden = sorted(bots, key=lambda b: valor(libros[b.id]))
    n_matar = round(len(orden) * FRACCION_MUERE)
    matar = {b.id for b in orden[:n_matar]} | {b.id for b in orden if libros[b.id].muerto}
    cementerio = []
    for b in orden:
        if b.id in matar:
            lib = libros[b.id]
            causa = lib.muerto or "último 25 % de su generación"
            cementerio.append({"id": b.id, "familia": b.familia, "generacion": b.generacion,
                               "causa": causa, "valor_final": round(valor(lib), 2),
                               "padres": b.padres, "params": b.params})
    vivos = [b for b in reversed(orden) if b.id not in matar]   # mejor primero
    hijos = []
    # Variedad: cada familia conserva al menos POR_FAMILIA bots (hijos de su mejor miembro).
    for f in familias:
        de_f = [b for b in vivos if b.familia == f]
        mejor_f = de_f[0] if de_f else next((b for b in reversed(orden) if b.familia == f), None)
        if mejor_f is None:
            continue
        for _ in range(POR_FAMILIA - len(de_f)):
            hijos.append(mutar(mejor_f, rng, nacido=nacido))
    prosperos = [b for b in vivos if valor(libros[b.id]) > PROSPERO]
    if prosperos:
        i = 0
        while len(vivos) + len(hijos) < tope:
            padre = prosperos[i % len(prosperos)]
            pareja = [x for x in prosperos if x.familia == padre.familia and x.id != padre.id]
            if pareja and rng.random() < 0.5:
                hijos.append(cruzar(padre, rng.choice(pareja), rng, nacido))
            else:
                hijos.append(mutar(padre, rng, nacido=nacido))
            i += 1
    # La población nunca baja de MINIMO: los mejores vivos reponen a los muertos.
    i = 0
    while vivos and len(vivos) + len(hijos) < min(minimo, tope):
        hijos.append(mutar(vivos[i % max(1, min(3, len(vivos)))], rng, nacido=nacido))
        i += 1
    return vivos + hijos, cementerio
