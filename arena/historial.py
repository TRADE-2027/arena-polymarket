"""Fase 1: los bots compiten con mercados YA resueltos.

- Entrenamiento (primeros 2/3 del periodo): generaciones; mueren los peores,
  los prósperos tienen hijos.
- Examen (último 1/3): reglas congeladas, todos arrancan con 500, sin evolución.
  Aprueba quien termina con ganancia Y su barra de suerte/habilidad sale verde.

Uso:
  python -m arena.historial --desde 2025-06-01 --hasta 2026-11-30 --max-mercados 2000
"""
import argparse
import json
import random
import time
from datetime import date, datetime, timezone
from pathlib import Path

from . import api, salida
from .evolucion import poblacion_inicial, siguiente_generacion
from .simulador import CAPITAL_INICIAL, Libro, correr, nivel_vida, valor
from .suerte import evaluar

D = 86400
PASO = 21600   # 6 h: igual que la fase en vivo (los datos viejos vienen cada 12 h)


def periodos_ganados(curva, t_ini: int, t_fin: int, n: int = 3) -> int:
    """En cuántos de n tramos iguales del examen subió el capital."""
    if not curva:
        return 0
    def valor_en(t):
        v = curva[0][1]
        for tt, vv in curva:
            if tt > t:
                break
            v = vv
        return v
    cortes = [t_ini + (t_fin - t_ini) * i // n for i in range(n + 1)]
    return sum(1 for a, b in zip(cortes, cortes[1:]) if valor_en(b) > valor_en(a))


def aprueba(s: dict, vivo: bool, pnl_doble: float, ganados: int) -> bool:
    """Útil = gana, barra verde, sigue ganando con costos dobles y gana en ≥2 de 3 tramos."""
    return vivo and s["pnl"] > 0 and s["color"] == "verde" and pnl_doble > 0 and ganados >= 2


def _bot_dict(b):
    return {"id": b.id, "familia": b.familia, "generacion": b.generacion, "padres": b.padres,
            "params": b.params, "nacido": b.nacido}


def correr_historial(mercados, series, t_ini: int, t_fin: int, generacion_dias: int = 30,
                     rng: random.Random | None = None, n_aleatorios: int = 100, log=print) -> dict:
    rng = rng or random.Random(42)
    t_corte = t_ini + (t_fin - t_ini) * 2 // 3
    t_corte -= (t_corte - t_ini) % PASO
    bots = poblacion_inicial(rng, nacido=salida.iso(t_ini))
    arbol = {b.id: {**_bot_dict(b), "estado": "vivo"} for b in bots}
    cementerio = []
    libros: dict = {}
    # --- Entrenamiento por generaciones
    g_ini, gen = t_ini, 0
    while g_ini < t_corte:
        g_fin = min(g_ini + generacion_dias * D, t_corte)
        correr(bots, mercados, series, g_ini, g_fin - PASO, PASO, libros)
        gen += 1
        bots, muertos = siguiente_generacion(bots, libros, rng, nacido=salida.iso(g_fin))
        for c in muertos:
            c["fase"] = f"entrenamiento (generación {gen})"
            arbol[c["id"]]["estado"] = "muerto"
            cementerio.append(c)
        for b in bots:
            if b.id not in arbol:
                arbol[b.id] = {**_bot_dict(b), "estado": "vivo"}
        log(f"  generación {gen}: {len(bots)} bots vivos, {len(muertos)} murieron")
        g_ini = g_fin
    valor_entrenamiento = {b.id: round(valor(libros[b.id]), 2) if b.id in libros else CAPITAL_INICIAL
                           for b in bots}
    # --- Examen: reglas congeladas, todos con 500
    examen = {}
    correr(bots, mercados, series, t_corte, t_fin + PASO, PASO, examen)
    doble = correr(bots, mercados, series, t_corte, t_fin + PASO, PASO, costo=0.04)
    filas = []
    salida_bots, aprobados = [], []
    for b in bots:
        lib = examen[b.id]
        s = evaluar(b, lib, mercados, series, t_corte, t_fin + PASO, n_aleatorios=n_aleatorios, paso_seg=PASO)
        pnl_doble = round(valor(doble[b.id]) - CAPITAL_INICIAL, 2)
        ganados = periodos_ganados(lib.curva, t_corte, t_fin)
        s["pnl_costo_doble"] = pnl_doble
        s["tramos_ganados"] = ganados
        aprobado = aprueba(s, not lib.muerto, pnl_doble, ganados)
        if aprobado:
            aprobados.append(b.id)
        if lib.muerto:
            arbol[b.id]["estado"] = "muerto"
            cementerio.append({"id": b.id, "familia": b.familia, "generacion": b.generacion,
                               "causa": lib.muerto, "valor_final": round(valor(lib), 2),
                               "padres": b.padres, "params": b.params, "fase": "examen"})
        filas += salida.filas_de_libro(b.id, "examen", lib)
        v = valor(lib)
        salida_bots.append({
            **_bot_dict(b), "valor": round(v, 2), "nivel_vida": nivel_vida(v), "vivo": not lib.muerto,
            "valor_entrenamiento": valor_entrenamiento.get(b.id), "curva": salida.reducir_curva(lib.curva),
            "suerte": s, "aprobado": aprobado, "n_entradas": lib.n_entradas,
            "abiertas": [], "ultimas_cerradas": salida.filas_de_libro(b.id, "examen", lib)[-10:],
        })
        log(f"  examen {b.id} ({b.familia}): valor {v:.2f}, le ganó a {s['le_gano_a']}/{s['de']} al azar, "
            f"{s['color']}, {s['n_cerradas']} cerradas, costo doble {pnl_doble:+.2f}, tramos {ganados}/3")
    salida_bots.sort(key=lambda x: -x["valor"])
    return {
        "actualizado": salida.ahora_iso(), "fase": "historial",
        "periodo": {"desde": salida.iso(t_ini), "corte_examen": salida.iso(t_corte), "hasta": salida.iso(t_fin)},
        "n_mercados": len(mercados), "generaciones": gen,
        "aviso_sesgos": list(salida.AVISO_SESGOS),
        "bots": salida_bots, "cementerio": cementerio, "arbol": list(arbol.values()),
        "aprobados": aprobados, "senales": [], "graduacion": {"fecha": "2027-01-02", "resultado": None},
        "_filas_bitacora": filas,
    }


def descargar(desde: date, hasta: date, vol_min: float, max_mercados: int, hilos: int = 4):
    """Baja mercados resueltos repartidos mes a mes y sus precios (con caché)."""
    from concurrent.futures import ThreadPoolExecutor
    t0 = time.time()
    meses = max(1, (hasta.year - desde.year) * 12 + hasta.month - desde.month)
    por_mes = max(1, max_mercados // meses)
    mercados = []
    y, m = desde.year, desde.month
    while date(y, m, 1) <= hasta:
        ini = max(date(y, m, 1), desde)
        y2, m2 = (y + 1, 1) if m == 12 else (y, m + 1)
        fin = min(date(y2, m2, 1), hasta)
        lote = api.bajar_mercados(True, ini, fin, vol_min, por_mes)
        mercados += [x for x in lote if x.resuelto_si is not None]
        y, m = y2, m2
    vistos = set()
    mercados = [x for x in mercados if not (x.id in vistos or vistos.add(x.id))]
    print(f"{len(mercados)} mercados resueltos ({time.time()-t0:.0f}s). Bajando precios…", flush=True)

    def una(mk):
        try:
            return mk.id, api.bajar_serie(mk.token_si)
        except api.ApiError as e:
            print("  sin serie:", mk.id, e, flush=True)
            return mk.id, []

    series = {}
    with ThreadPoolExecutor(max_workers=hilos) as ex:
        for i, (mid, s_) in enumerate(ex.map(una, mercados)):
            series[mid] = s_
            if i % 250 == 0:
                print(f"  {i}/{len(mercados)} series ({time.time()-t0:.0f}s)", flush=True)
    return mercados, series


def main(argv=None):
    ap = argparse.ArgumentParser(description="Fase 1: historial")
    ap.add_argument("--desde", default="2025-06-01")
    ap.add_argument("--hasta", default="2026-11-30")
    ap.add_argument("--vol-min", type=float, default=50000)
    ap.add_argument("--max-mercados", type=int, default=2000)
    ap.add_argument("--generacion-dias", type=int, default=30)
    ap.add_argument("--aleatorios", type=int, default=100)
    ap.add_argument("--semilla", type=int, default=42)
    ap.add_argument("--hilos", type=int, default=4)
    ap.add_argument("--solo-descargar", action="store_true")
    a = ap.parse_args(argv)
    desde, hasta = date.fromisoformat(a.desde), date.fromisoformat(a.hasta)
    t0 = time.time()
    mercados, series = descargar(desde, hasta, a.vol_min, a.max_mercados, a.hilos)
    if a.solo_descargar:
        print(f"Descarga lista: {len(series)} series ({time.time()-t0:.0f}s)")
        return
    mercados = [mk for mk in mercados if len(series.get(mk.id) or []) >= 2]
    t_ini = int(datetime(desde.year, desde.month, desde.day, tzinfo=timezone.utc).timestamp())
    t_fin = int(datetime(hasta.year, hasta.month, hasta.day, tzinfo=timezone.utc).timestamp())
    print(f"Simulando con {len(mercados)} mercados…")
    est = correr_historial(mercados, series, t_ini, t_fin, a.generacion_dias,
                           random.Random(a.semilla), a.aleatorios)
    filas = est.pop("_filas_bitacora")
    Path("data").mkdir(exist_ok=True)
    salida.escribir_estado(est, "data/estado_historial.json")
    salida.escribir_estado(est, "panel/historial.json")
    salida.escribir_bitacora(filas, "panel/bitacora_historial.xlsx")
    print(f"Listo en {time.time()-t0:.0f}s. Aprobados: {est['aprobados'] or 'ninguno'}")


if __name__ == "__main__":
    main()
