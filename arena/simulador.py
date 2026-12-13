"""Simulador: lleva el libro (dinero y apuestas) de cada bot con dinero ficticio."""
from dataclasses import dataclass, field

from .estrategias import FAMILIAS, Orden, debe_vender
from .modelos import Mercado, Punto
from .vista import VistaMercado

CAPITAL_INICIAL = 500.0
LIMITE_MUERTE = 150.0   # −70 %
COSTO = 0.02            # castigo por diferencia compra/venta + comisión, en cada operación
MINIMO = 5.0            # orden mínima de Polymarket (USD)
TOPE_ACTIVIDAD = 0.05   # no más del 5 % del volumen proxy
H = 3600


@dataclass
class Bot:
    id: str
    familia: str
    params: dict
    padres: list
    generacion: int
    nacido: str
    etiqueta: str = ""


@dataclass
class Libro:
    efectivo: float = CAPITAL_INICIAL
    posiciones: dict = field(default_factory=dict)
    cerradas: list = field(default_factory=list)
    curva: list = field(default_factory=list)
    muerto: str | None = None
    n_entradas: int = 0
    operados: set = field(default_factory=set)   # mercados ya operados: no se reentra


def nivel_vida(v: float) -> str:
    if v < 300:
        return "apretado"
    if v > 750:
        return "próspero"
    return "normal"


def factor_memoria(params: dict, lib: Libro, categoria: str) -> float:
    """Aprende de sus errores: apuesta menos (o nada) donde le ha ido mal.

    - memoria: si en las últimas 10 apuestas de esta categoría perdió más de la
      mitad, reduce el tamaño (con memoria=1 y todo perdido, ya no entra).
    - freno_racha: tras varias pérdidas seguidas (en cualquier mercado), apuesta menos.
    """
    memoria = params.get("memoria", 0.0)
    freno = params.get("freno_racha", 0.0)
    f = 1.0
    if memoria:
        ult = [c["pnl"] for c in lib.cerradas if c.get("categoria") == categoria][-10:]
        if len(ult) >= 3:
            frac_perdida = sum(1 for x in ult if x < 0) / len(ult)
            f *= 1 - memoria * max(0.0, (frac_perdida - 0.5) * 2)
    if freno:
        racha = 0
        for c in reversed(lib.cerradas):
            if c["pnl"] >= 0:
                break
            racha += 1
        f *= max(0.25, 1 - freno * 0.15 * racha)
    return max(0.0, f)


def _clip(p):
    return min(0.99, max(0.01, p))


def precio_lado(p_si: float, lado: str) -> float:
    return p_si if lado == "SI" else 1 - p_si


def valor(lib: Libro) -> float:
    return lib.efectivo + sum(x["acciones"] * x["ultimo"] for x in lib.posiciones.values())


def _cerrar(lib: Libro, mid: str, precio_cobro: float, t: int, motivo: str):
    pos = lib.posiciones.pop(mid)
    cobro = pos["acciones"] * precio_cobro
    lib.efectivo += cobro
    lib.cerradas.append({"mercado_id": mid, "pregunta": pos.get("pregunta", ""), "lado": pos["lado"],
                         "categoria": pos.get("categoria", ""),
                         "entrada": pos["entrada"], "salida": precio_cobro, "monto": pos["monto"],
                         "pnl": cobro - pos["monto"], "motivo": motivo,
                         "t_abre": pos["t_abre"], "t_cierra": t})


def paso(bot: Bot, lib: Libro, vistas: dict, t: int, costo: float = COSTO) -> list[Orden]:
    """Un paso de tiempo: primero ventas, luego compras, luego revisa la muerte."""
    if lib.muerto:
        return []
    ordenes = []
    p = bot.params
    # 1) Salidas
    for mid in sorted(lib.posiciones):
        pos = lib.posiciones[mid]
        v = vistas.get(mid)
        precio = v.precio() if v else None
        if precio is None:
            continue
        actual = precio_lado(precio, pos["lado"])
        pos["ultimo"] = actual
        motivo = debe_vender(p, pos["entrada"], actual, (t - pos["t_abre"]) / H)
        if motivo:
            _cerrar(lib, mid, _clip(actual - costo), t, motivo)
            ordenes.append(Orden(mid, pos["event_id"], pos["lado"], "VENDER", pos["monto"], motivo))
    # 2) Entradas
    decide = FAMILIAS[bot.familia]
    eventos = {x["event_id"] for x in lib.posiciones.values()}
    for mid in sorted(vistas):
        if len(lib.posiciones) >= p["max_abiertas"]:
            break
        v = vistas[mid]
        if mid in lib.posiciones or mid in lib.operados or v.mercado.event_id in eventos:
            continue
        lado = decide(p, v)
        if lado is None:
            continue
        precio = v.precio()
        tam = p["tam_pct"] * (0.5 if nivel_vida(valor(lib)) == "apretado" else 1.0)
        tam *= factor_memoria(p, lib, v.mercado.categoria)
        monto = min(valor(lib) * tam, lib.efectivo, TOPE_ACTIVIDAD * v.actividad())
        if monto < MINIMO:
            continue
        compra = _clip(precio_lado(precio, lado) + costo)
        lib.efectivo -= monto
        lib.n_entradas += 1
        lib.operados.add(mid)
        lib.posiciones[mid] = {"lado": lado, "acciones": monto / compra, "entrada": compra,
                               "monto": monto, "t_abre": t, "event_id": v.mercado.event_id,
                               "ultimo": precio_lado(precio, lado), "pregunta": v.mercado.pregunta,
                               "categoria": v.mercado.categoria}
        eventos.add(v.mercado.event_id)
        ordenes.append(Orden(mid, v.mercado.event_id, lado, "COMPRAR", monto, bot.familia))
    # 3) Muerte
    val = valor(lib)
    lib.curva.append((t, round(val, 2)))
    if val < LIMITE_MUERTE:
        lib.muerto = f"capital < 150 en t={t} (valor {val:.2f})"
    return ordenes


def liquidar(lib: Libro, mercado: Mercado, t: int):
    """Paga 1.0 por acción del lado ganador; si el mercado se anuló, al último precio."""
    pos = lib.posiciones.get(mercado.id)
    if not pos:
        return
    if mercado.resuelto_si is None:
        cobro = pos["ultimo"]
    else:
        gano = (pos["lado"] == "SI") == mercado.resuelto_si
        cobro = 1.0 if gano else 0.0
    _cerrar(lib, mercado.id, cobro, t, "resolucion")


def correr(bots: list[Bot], mercados: list[Mercado], series: dict[str, list[Punto]],
           t_ini: int, t_fin: int, paso_seg: int = 10800, libros: dict | None = None,
           al_paso=None, costo: float = COSTO) -> dict[str, Libro]:
    """Corre todos los bots del tiempo t_ini a t_fin. Liquida al pasar la fecha de cierre."""
    libros = libros if libros is not None else {}
    for b in bots:
        libros.setdefault(b.id, Libro())
    info = []
    for m in mercados:
        s = series.get(m.id) or []
        if not s:
            continue
        ts = [x.t for x in s]
        mov = sum(abs(b.p - a.p) for a, b in zip(s, s[1:]))
        info.append((m, s, ts, mov, s[0].t, m.fin.timestamp()))
    liquidados = set()
    t = t_ini
    while t <= t_fin:
        vistas = {}
        for m, s, ts, mov, inicio, fin in info:
            if fin <= t:
                if m.id not in liquidados:
                    for b in bots:
                        liquidar(libros[b.id], m, t)
                    liquidados.add(m.id)
                continue
            if inicio <= t:
                vistas[m.id] = VistaMercado(m, s, t, ts=ts, mov_total=mov)
        for b in bots:
            paso(b, libros[b.id], vistas, t, costo)
        if al_paso:
            al_paso(t, libros)
        t += paso_seg
    return libros
