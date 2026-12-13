"""Cazador de casi-seguros: arena propia para los bots `cazador_final`.

Compran el lado ya decidido DESPUÉS de que termina el partido (dato público de
Polymarket: finishedTimestamp) y ANTES de que Polymarket pague (closedTime).

Diferencias con la arena general (ver docs/superpowers/specs/2026-12-13-cazador-design.md):
- Paso de 1 h; el mercado sigue visible hasta `cierre` (no hasta `fin`) y se paga en `cierre`.
- Costo real de Polymarket por acción: comisión 0.05·p·(1−p) + spread 0.005 (×2 en la prueba dura).
- Hasta 3 apuestas por evento, con exposición por evento ≤ 2 × tam_pct.
"""
from bisect import bisect_right

from .estrategias import FAMILIAS, debe_vender
from .simulador import (LIMITE_MUERTE, MINIMO, TOPE_ACTIVIDAD, Libro, _cerrar, factor_memoria,
                        nivel_vida, precio_lado, valor)
from .vista import VistaMercado

H = 3600
TASA = 0.05
SPREAD = 0.005
POR_EVENTO = 3
EXPOSICION_EVENTO = 2.0   # × tam_pct del valor: con apuestas completas caben 2; la 3.ª solo si queda espacio
MAX_EDAD_PRECIO = 2 * H


def costo_real(p: float, tasa: float = TASA, spread: float = SPREAD) -> float:
    """Costo por acción al comprar o vender a precio p: comisión de Polymarket + medio spread."""
    return tasa * p * (1 - p) + spread


def _fin_mercado(m) -> float:
    return (m.cierre or m.fin).timestamp()


def paso_cazador(bot, lib: Libro, vistas: dict, t: int, factor_costo: float = 1.0) -> list[dict]:
    """Salidas, entradas y revisión de muerte de un bot cazador en el momento t."""
    if lib.muerto:
        return []
    p = bot.params
    ordenes = []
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
            venta = max(0.0, actual - factor_costo * costo_real(actual))
            _cerrar(lib, mid, venta, t, motivo)
            ordenes.append({"accion": "VENDER", "mercado_id": mid, "lado": pos["lado"], "motivo": motivo})
    decide = FAMILIAS[bot.familia]
    por_evento: dict[str, list[float]] = {}
    for x in lib.posiciones.values():
        por_evento.setdefault(x["event_id"], []).append(x["monto"])
    for mid in sorted(vistas):
        if len(lib.posiciones) >= p["max_abiertas"]:
            break
        v = vistas[mid]
        ev = v.mercado.event_id
        if mid in lib.posiciones or mid in lib.operados or len(por_evento.get(ev, [])) >= POR_EVENTO:
            continue
        if v.edad_precio() is None or v.edad_precio() > MAX_EDAD_PRECIO:
            continue
        lado = decide(p, v)
        if lado is None:
            continue
        precio = precio_lado(v.precio(), lado)
        val = valor(lib)
        tam = p["tam_pct"] * (0.5 if nivel_vida(val) == "apretado" else 1.0)
        tam *= factor_memoria(p, lib, v.mercado.categoria)
        tope_evento = EXPOSICION_EVENTO * p["tam_pct"] * val - sum(por_evento.get(ev, []))
        monto = min(val * tam, lib.efectivo, TOPE_ACTIVIDAD * v.actividad(), tope_evento)
        if monto < MINIMO:
            continue
        compra = min(0.999, precio + factor_costo * costo_real(precio))
        lib.efectivo -= monto
        lib.n_entradas += 1
        lib.operados.add(mid)
        lib.posiciones[mid] = {"lado": lado, "acciones": monto / compra, "entrada": compra, "monto": monto,
                               "t_abre": t, "event_id": ev, "ultimo": precio, "pregunta": v.mercado.pregunta,
                               "categoria": v.mercado.categoria}
        por_evento.setdefault(ev, []).append(monto)
        ordenes.append({"accion": "COMPRAR", "mercado_id": mid, "lado": lado, "precio": round(precio, 4),
                        "monto": round(monto, 2), "pregunta": v.mercado.pregunta})
    val = valor(lib)
    lib.curva.append((t, round(val, 2)))
    if val < LIMITE_MUERTE:
        lib.muerto = f"capital < 150 en t={t} (valor {val:.2f})"
    return ordenes


def liquidar_cazador(lib: Libro, m, t: int):
    pos = lib.posiciones.get(m.id)
    if not pos:
        return
    if m.resuelto_si is None:
        cobro = pos["ultimo"]
    else:
        cobro = 1.0 if (pos["lado"] == "SI") == m.resuelto_si else 0.0
    _cerrar(lib, m.id, cobro, t, "resolucion")


def correr_cazador(bots, mercados, series, t_ini: int, t_fin: int, paso: int = H,
                   factor_costo: float = 1.0, libros: dict | None = None, al_paso=None) -> dict:
    libros = libros if libros is not None else {}
    for b in bots:
        libros.setdefault(b.id, Libro())
    info = []
    for m in mercados:
        s = series.get(m.id) or []
        if s:
            info.append((m, s, [x.t for x in s], _fin_mercado(m)))
    liquidados = set()
    t = t_ini
    while t <= t_fin:
        vistas = {}
        for m, s, ts, fin in info:
            if fin <= t:
                if m.id not in liquidados:
                    for b in bots:
                        liquidar_cazador(libros[b.id], m, t)
                    liquidados.add(m.id)
                continue
            if s[0].t <= t and m.termino_en is not None and m.termino_en.timestamp() <= t:
                vistas[m.id] = VistaMercado(m, s, t, ts=ts)
        for b in bots:
            paso_cazador(b, libros[b.id], vistas, t, factor_costo)
        if al_paso:
            al_paso(t, libros)
        t += paso
    return libros


# --- ¿Suerte o habilidad? Control al azar DENTRO del mismo universo post-final ---------------
import hashlib  # noqa: E402

from .suerte import COMUNES, color, prueba_sin_top3  # noqa: E402
from .simulador import CAPITAL_INICIAL, Bot  # noqa: E402

P_FAVORITO_AZAR = 0.85


def azar_final(params, v: VistaMercado):
    """Control: tras el final, si hay favorito claro (≥ 0.85), entra al azar comprando el favorito."""
    p = v.precio()
    if p is None or not v.ya_termino():
        return None
    h = hashlib.md5(f"{params['semilla']}|{v.mercado.id}|{v.t}".encode()).digest()
    if int.from_bytes(h[:8], "big") / 2**64 >= params["p_entrada"]:
        return None
    if p >= P_FAVORITO_AZAR:
        return "SI"
    if 1 - p >= P_FAVORITO_AZAR:
        return "NO"
    return None


FAMILIAS["azar_final"] = azar_final


def _oportunidades(mercados, series, t_ini, t_fin, paso):
    total = 0
    for m in mercados:
        s = series.get(m.id) or []
        if not s or m.termino_en is None:
            continue
        a, b = max(t_ini, m.termino_en.timestamp(), s[0].t), min(t_fin, _fin_mercado(m))
        if b > a:
            total += int((b - a) // paso) + 1
    return total


def evaluar_cazador(bot, libro, mercados, series, t_ini, t_fin, n_aleatorios=100, paso=H,
                    factor_costo=1.0) -> dict:
    pnl = valor(libro) - CAPITAL_INICIAL
    p_entrada = min(1.0, max(1e-6, libro.n_entradas / max(1, _oportunidades(mercados, series, t_ini, t_fin, paso))))
    base = {k: bot.params.get(k, 0.0) for k in COMUNES}
    azar = [Bot(f"azar{k}", "azar_final", {**base, "p_entrada": p_entrada, "semilla": k}, [], 0, "")
            for k in range(n_aleatorios)]
    libs = correr_cazador(azar, mercados, series, t_ini, t_fin, paso, factor_costo)
    pnls = [valor(libs[b.id]) - CAPITAL_INICIAL for b in azar]
    percentil = sum(1 for x in pnls if x < pnl) / len(pnls) if pnls else 0.0
    sin3, sigue = prueba_sin_top3(libro.cerradas)
    return {"percentil": round(percentil, 4), "color": color(percentil, len(libro.cerradas)),
            "n_cerradas": len(libro.cerradas), "pnl": round(pnl, 2), "pnl_sin_top3": sin3,
            "sigue_ganando_sin_top3": sigue, "le_gano_a": sum(1 for x in pnls if x < pnl), "de": len(pnls)}
