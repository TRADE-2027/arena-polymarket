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
        # Sin tope por actividad: en vivo muchos submercados no traen volumen, y las apuestas
        # (≤ ~$75) son chicas frente a mercados deportivos de ≥ $50k de volumen.
        monto = min(val * tam, lib.efectivo, tope_evento)
        compra = precio + factor_costo * costo_real(precio)
        if monto < MINIMO or compra >= 1.0:          # si con costos cuesta ≥ 1, no hay nada que ganar
            continue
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
        pago = getattr(m, "pago_si", None)
        if pago is None:
            cobro = pos["ultimo"]
        else:
            cobro = pago if pos["lado"] == "SI" else 1.0 - pago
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
from .suerte import COMUNES, color, prueba_sin_top3  # noqa: E402
from .simulador import CAPITAL_INICIAL, Bot  # noqa: E402

from .estrategias import azar_final  # noqa: E402,F401  (control post-final)


_MEMO_OPORT: dict = {}


def _oportunidades(mercados, series, t_ini, t_fin, paso):
    """Horas-mercado en las que el control al azar PODRÍA entrar (mismo filtro que azar_final)."""
    total = 0
    t = t_ini
    activos = [(m, series[m.id], [x.t for x in series[m.id]]) for m in mercados
               if series.get(m.id) and m.termino_en is not None]
    while t <= t_fin:
        for m, s, ts in activos:
            if not (m.termino_en.timestamp() <= t < _fin_mercado(m)) or s[0].t > t:
                continue
            v = VistaMercado(m, s, t, ts=ts)
            p, e = v.precio(), v.edad_precio()
            if p is None or e is None or e > MAX_EDAD_PRECIO:
                continue
            if azar_final({"p_entrada": 1.0, "semilla": 0}, v) is not None:
                total += 1
        t += paso
    return total


def evaluar_cazador(bot, libro, mercados, series, t_ini, t_fin, n_aleatorios=100, paso=H,
                    factor_costo=1.0) -> dict:
    pnl = valor(libro) - CAPITAL_INICIAL
    clave = (id(mercados), len(mercados), t_ini, t_fin, paso)
    if clave not in _MEMO_OPORT:
        _MEMO_OPORT[clave] = _oportunidades(mercados, series, t_ini, t_fin, paso)
    p_entrada = min(1.0, max(1e-6, libro.n_entradas / max(1, _MEMO_OPORT[clave])))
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


# --- Examen con historial ------------------------------------------------------------------
import random  # noqa: E402

from . import salida  # noqa: E402
from .evolucion import _nuevo_id, _params_al_azar, siguiente_generacion  # noqa: E402
from .historial import aprueba, periodos_ganados  # noqa: E402

D = 86400
FAMILIA = "cazador_final"


def _bot_dict(b):
    return {"id": b.id, "familia": b.familia, "generacion": b.generacion, "padres": b.padres,
            "params": b.params, "nacido": b.nacido}


def poblacion_cazadores(rng, n: int = 12, nacido: str = ""):
    return [Bot(_nuevo_id(FAMILIA, 0, rng), FAMILIA, _params_al_azar(FAMILIA, rng), [], 0, nacido)
            for _ in range(n)]


def examen_cazador(mercados, series, t_ini: int, t_corte: int, t_fin: int, rng: random.Random,
                   n_aleatorios: int = 100, generacion_dias: float = 5, poblacion: int = 12, log=print) -> dict:
    """Entrena por generaciones hasta t_corte; examen con reglas congeladas de t_corte a t_fin."""
    bots = poblacion_cazadores(rng, poblacion, salida.iso(t_ini))
    arbol = {b.id: {**_bot_dict(b), "estado": "vivo"} for b in bots}
    cementerio, libros = [], {}
    g_ini, gen = t_ini, 0
    while g_ini < t_corte:
        g_fin = min(g_ini + int(generacion_dias * D), t_corte)
        correr_cazador(bots, mercados, series, g_ini, g_fin - H, H, libros=libros)
        gen += 1
        bots, muertos = siguiente_generacion(bots, libros, rng, tope=poblacion, nacido=salida.iso(g_fin),
                                             familias=[FAMILIA], minimo=poblacion)
        for c in muertos:
            c["fase"] = f"entrenamiento (generación {gen})"
            arbol[c["id"]]["estado"] = "muerto"
            cementerio.append(c)
        for b in bots:
            arbol.setdefault(b.id, {**_bot_dict(b), "estado": "vivo"})
        log(f"  generación {gen}: {len(bots)} cazadores, {len(muertos)} murieron")
        g_ini = g_fin
    examen = correr_cazador(bots, mercados, series, t_corte, t_fin, H)
    doble = correr_cazador(bots, mercados, series, t_corte, t_fin, H, factor_costo=2.0)
    salida_bots, aprobados, filas = [], [], []
    for b in bots:
        lib = examen[b.id]
        s = evaluar_cazador(b, lib, mercados, series, t_corte, t_fin, n_aleatorios)
        pnl_doble = round(valor(doble[b.id]) - CAPITAL_INICIAL, 2)
        ganados = periodos_ganados(lib.curva, t_corte, t_fin)
        s["pnl_costo_doble"], s["tramos_ganados"] = pnl_doble, ganados
        ok = aprueba(s, not lib.muerto, pnl_doble, ganados)
        if ok:
            aprobados.append(b.id)
        v = valor(lib)
        filas += salida.filas_de_libro(b.id, "examen", lib)
        salida_bots.append({**_bot_dict(b), "valor": round(v, 2), "nivel_vida": nivel_vida(v),
                            "vivo": not lib.muerto, "curva": salida.reducir_curva(lib.curva), "suerte": s,
                            "aprobado": ok, "n_entradas": lib.n_entradas,
                            "ultimas_cerradas": salida.filas_de_libro(b.id, "examen", lib)[-15:]})
        log(f"  examen {b.id}: valor {v:.2f}, {s['n_cerradas']} cerradas, le ganó a {s['le_gano_a']}/{s['de']} "
            f"(azar post-final), {s['color']}, costo doble {pnl_doble:+.2f}, tramos {ganados}/3")
    salida_bots.sort(key=lambda x: -x["valor"])
    return {"actualizado": salida.ahora_iso(), "fase": "historial_cazador",
            "periodo": {"desde": salida.iso(t_ini), "corte_examen": salida.iso(t_corte), "hasta": salida.iso(t_fin)},
            "n_mercados": len(mercados), "generaciones": gen,
            "aviso_sesgos": ["Costo real de Polymarket: comisión 0.05·p·(1−p) + spread 0.005 por lado; "
                             "costo doble = 2× eso.",
                             "Precios cada hora: entre corridas se pierde parte del hueco real."],
            "bots": salida_bots, "cementerio": cementerio, "arbol": list(arbol.values()),
            "aprobados": aprobados, "senales": [], "graduacion": {"fecha": "2027-01-02", "resultado": None},
            "_filas_bitacora": filas}


# --- Datos del último mes y línea de comandos ------------------------------------------------
import json  # noqa: E402
import time  # noqa: E402
from dataclasses import replace as _replace  # noqa: E402
from datetime import date, datetime, timedelta, timezone  # noqa: E402
from pathlib import Path  # noqa: E402

from . import api  # noqa: E402


def cargar_mes(desde: date, hasta: date, vol_min: float = 50000, n: int = 5000, hilos: int = 6, log=print):
    """Mercados resueltos del periodo (caché de Gamma, día por día), los n de mayor volumen,
    con `cierre`, y para los deportivos la hora real de fin del partido (`termino_en`)."""
    from concurrent.futures import ThreadPoolExecutor
    ms, vistos, d = [], set(), desde
    while d < hasta:
        for m in api.bajar_mercados(True, d, d + timedelta(days=1), vol_min, 1900):
            if m.pago_si is not None and m.id not in vistos:
                vistos.add(m.id)
                ms.append(m)
        d += timedelta(days=1)
    ms = sorted(ms, key=lambda m: -m.volumen)[:n]
    eventos = sorted({m.event_id for m in ms if m.categoria == "deportes"})
    log(f"{len(ms)} mercados; {len(eventos)} eventos deportivos por revisar")

    def ev(eid):
        try:
            return eid, api.bajar_evento(eid)
        except api.ApiError:
            return eid, {}
    with ThreadPoolExecutor(hilos) as ex:
        info = dict(ex.map(ev, eventos))
    salida_ms = []
    for m in ms:
        e = info.get(m.event_id) or {}
        te = api.parse_fecha(e.get("finishedTimestamp")) if e.get("ended") else None
        salida_ms.append(_replace(m, termino_en=te))

    def serie(m):
        try:
            return m.id, api.bajar_serie(m.token_si, bucket=3600)
        except api.ApiError:
            return m.id, []
    with ThreadPoolExecutor(hilos) as ex:
        series = dict(ex.map(serie, salida_ms))
    return salida_ms, series


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description="Cazador de casi-seguros")
    ap.add_argument("--historial", action="store_true", help="entrena y examina con el último mes")
    ap.add_argument("--desde", default="2026-11-13")
    ap.add_argument("--corte", default="2026-12-03")
    ap.add_argument("--hasta", default="2026-12-13")
    ap.add_argument("--aleatorios", type=int, default=100)
    a = ap.parse_args(argv)
    if not a.historial:
        ap.print_help()
        return 0
    t0 = time.time()
    desde, corte, hasta = (date.fromisoformat(x) for x in (a.desde, a.corte, a.hasta))
    ms, series = cargar_mes(desde - timedelta(days=1), hasta + timedelta(days=1))
    con_fin = [m for m in ms if m.termino_en is not None and series.get(m.id)]
    print(f"{len(con_fin)} mercados con hora de fin del partido ({time.time()-t0:.0f}s)", flush=True)
    ts = lambda d_: int(datetime(d_.year, d_.month, d_.day, tzinfo=timezone.utc).timestamp())  # noqa: E731
    est = examen_cazador(con_fin, series, ts(desde), ts(corte), ts(hasta), random.Random(42), a.aleatorios)
    filas = est.pop("_filas_bitacora")
    Path("data").mkdir(exist_ok=True)
    salida.escribir_estado(est, "data/estado_cazador_hist.json")
    salida.escribir_estado(est, "panel/cazador_hist.json")
    salida.escribir_bitacora(filas, "panel/bitacora_cazador.xlsx")
    print(f"Listo en {time.time()-t0:.0f}s. Aprobados: {est['aprobados'] or 'ninguno'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
