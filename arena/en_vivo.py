"""Fase 2: los bots apuestan "de mentira" en mercados ABIERTOS, cada 6 horas.

  python -m arena.en_vivo --iniciar   # toma a los aprobados del historial
  python -m arena.en_vivo --paso      # lo corre GitHub cada 6 h

La graduación se decide el 2-ene-2027 (UTC). Nada aquí coloca apuestas reales.
"""
import argparse
import json
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from statistics import median

from . import api, salida
from .evolucion import siguiente_generacion
from .simulador import CAPITAL_INICIAL, Bot, Libro, liquidar, nivel_vida, paso, valor
from .suerte import COMUNES, color, prueba_sin_top3
from .vista import VistaMercado

RUTA_HIST = Path("data/estado_historial.json")
RUTA_VIVO = Path("data/estado_vivo.json")
RUTA_PANEL = Path("panel/estado.json")
RUTA_BITACORA = Path("panel/bitacora.xlsx")
FECHA_GRADUACION = datetime(2027, 1, 2, tzinfo=timezone.utc)
N_AZAR = 100
MAX_MERCADOS = 150
MAX_CORTOS = 100
DIAS_EVOLUCION = 7


# ---------- (de)serialización
def _libro_a_dict(l: Libro) -> dict:
    return {"efectivo": l.efectivo, "posiciones": l.posiciones, "cerradas": l.cerradas, "curva": l.curva,
            "muerto": l.muerto, "n_entradas": l.n_entradas, "operados": sorted(l.operados)}


def _libro_de_dict(d: dict) -> Libro:
    return Libro(efectivo=d["efectivo"], posiciones=d["posiciones"], cerradas=d["cerradas"],
                 curva=[tuple(x) for x in d["curva"]], muerto=d["muerto"], n_entradas=d["n_entradas"],
                 operados=set(d["operados"]))


def _bot_de_dict(d: dict) -> Bot:
    return Bot(d["id"], d["familia"], d["params"], d.get("padres", []), d.get("generacion", 0),
               d.get("nacido", ""), d.get("etiqueta", ""))


def _bot_a_dict(b: Bot) -> dict:
    return {"id": b.id, "familia": b.familia, "params": b.params, "padres": b.padres,
            "generacion": b.generacion, "nacido": b.nacido, "etiqueta": b.etiqueta}


def _azar_bots(bots: list[Bot], p_entrada: float) -> list[Bot]:
    """Bots al azar de referencia con la mediana de tamaño/salidas de la población viva."""
    base = {k: median(b.params.get(k, 0.0) for b in bots) if bots else 0.05 for k in COMUNES}
    base["max_abiertas"] = int(round(base["max_abiertas"]))
    return [Bot(f"azar{k}", "aleatorio", {**base, "p_entrada": p_entrada, "semilla": k}, [], 0, "")
            for k in range(N_AZAR)]


# ---------- inicio
def iniciar(ahora: datetime | None = None) -> dict:
    ahora = ahora or datetime.now(timezone.utc)
    h = json.loads(RUTA_HIST.read_text(encoding="utf-8"))
    por_id = {b["id"]: b for b in h["bots"]}
    if h.get("aprobados"):
        elegidos = [{**por_id[i], "etiqueta": "aprobó historial"} for i in h["aprobados"]]
    else:
        mejores = sorted(h["bots"], key=lambda b: -b.get("valor", 0))[:5]
        elegidos = [{**b, "etiqueta": "en prueba (no aprobó historial)"} for b in mejores]
    bots = [_bot_de_dict(b) for b in elegidos]
    est = {
        "inicio": ahora.isoformat(timespec="seconds"), "ultima_evolucion": ahora.isoformat(timespec="seconds"),
        "bots": [_bot_a_dict(b) for b in bots],
        "libros": {b.id: _libro_a_dict(Libro()) for b in bots},
        "azar": {"p_entrada": 0.002, "libros": {}},
        "cementerio": [], "arbol": [{**_bot_a_dict(b), "estado": "vivo"} for b in bots],
        "senales": [], "mercados": {},
        "graduacion": {"fecha": FECHA_GRADUACION.date().isoformat(), "resultado": None},
    }
    salida.escribir_estado(est, RUTA_VIVO)
    return est


def sumar_variedad() -> dict:
    """Suma a la fase en vivo el mejor bot de cada familia que no esté representada.

    Busca entre los bots del examen y, si su familia se extinguió, en el cementerio
    del historial (por su valor final). Entran con 500 y la etiqueta de variedad.
    """
    h = json.loads(RUTA_HIST.read_text(encoding="utf-8"))
    est = json.loads(RUTA_VIVO.read_text(encoding="utf-8"))
    presentes = {b["familia"] for b in est["bots"]}
    candidatos = [(b.get("valor", 0), b) for b in h.get("bots", [])]
    candidatos += [(c.get("valor_final", 0), c) for c in h.get("cementerio", []) if c.get("params")]
    mejor = {}
    for v, b in candidatos:
        f = b["familia"]
        if f in presentes or f == "aleatorio":
            continue
        if f not in mejor or v > mejor[f][0]:
            mejor[f] = (v, b)
    for f, (v, b) in sorted(mejor.items()):
        bot = _bot_de_dict({**b, "etiqueta": f"variedad: mejor de {f} en el historial ({v:.0f} USD)"})
        est["bots"].append(_bot_a_dict(bot))
        est["libros"][bot.id] = _libro_a_dict(Libro())
        est["arbol"].append({**_bot_a_dict(bot), "estado": "vivo"})
    salida.escribir_estado(est, RUTA_VIVO)
    return est


def sumar_entrenados() -> dict:
    """Suma a la fase en vivo el mejor bot del examen de cada familia (por capital final),
    solo si hizo apuestas en el examen. No repite bots que ya estén en vivo."""
    h = json.loads(RUTA_HIST.read_text(encoding="utf-8"))
    est = json.loads(RUTA_VIVO.read_text(encoding="utf-8"))
    ya = {b["id"] for b in est["bots"]}
    hechas = {b["familia"] for b in h.get("bots", []) if b["id"] in ya}   # familia de este examen ya en vivo
    mejor = {}
    for b in h.get("bots", []):
        if b["familia"] in hechas or b["familia"] == "aleatorio" or not (b.get("suerte") or {}).get("n_cerradas"):
            continue
        if b["familia"] not in mejor or b.get("valor", 0) > mejor[b["familia"]].get("valor", 0):
            mejor[b["familia"]] = b
    for f, b in sorted(mejor.items(), key=lambda x: -x[1].get("valor", 0)):
        bot = _bot_de_dict({**b, "etiqueta": f"entrenado 4 años: mejor de {f} en el examen ({b.get('valor', 0):.0f} USD)"})
        est["bots"].append(_bot_a_dict(bot))
        est["libros"][bot.id] = _libro_a_dict(Libro())
        est["arbol"].append({**_bot_a_dict(bot), "estado": "vivo"})
    salida.escribir_estado(est, RUTA_VIVO)
    return est


def decidir_graduacion(s: dict, vivo: bool) -> tuple[str, str]:
    if not vivo:
        return "no se gradúa", "murió"
    if s["n_cerradas"] < 30:
        return "sin datos suficientes", f"solo {s['n_cerradas']} apuestas cerradas (mínimo 30); sigue en prueba"
    if s["pnl"] <= 0:
        return "no se gradúa", "no ganó en vivo después de costos"
    if s["color"] != "verde":
        return "no se gradúa", "su resultado se parece al de los bots al azar"
    return "GRADUADO", "ganó en vivo, barra verde y ≥ 30 apuestas"


def _suerte_vivo(lib: Libro, pnls_azar: list[float]) -> dict:
    pnl = valor(lib) - CAPITAL_INICIAL
    gano = sum(1 for x in pnls_azar if x < pnl)
    pct = gano / len(pnls_azar) if pnls_azar else 0.0
    sin3, sigue = prueba_sin_top3(lib.cerradas)
    n = len(lib.cerradas)
    return {"percentil": round(pct, 4), "color": color(pct, n), "n_cerradas": n, "pnl": round(pnl, 2),
            "pnl_sin_top3": sin3, "sigue_ganando_sin_top3": sigue, "le_gano_a": gano, "de": len(pnls_azar)}


# ---------- paso de 6 h
def paso_vivo(ahora: datetime | None = None, fuente=api) -> dict:
    """Un paso completo. Si la API falla, lanza ApiError y NO escribe nada."""
    ahora = ahora or datetime.now(timezone.utc)
    t = int(ahora.timestamp())
    est = json.loads(RUTA_VIVO.read_text(encoding="utf-8"))
    bots = [_bot_de_dict(b) for b in est["bots"]]
    libros = {k: _libro_de_dict(v) for k, v in est["libros"].items()}
    azar = _azar_bots([b for b in bots if not libros[b.id].muerto], est["azar"]["p_entrada"])
    libros_azar = {k: _libro_de_dict(v) for k, v in est["azar"]["libros"].items()}
    for b in azar:
        libros_azar.setdefault(b.id, Libro())

    # 1) Mercados abiertos (toda la red primero: si algo falla, no se toca el estado)
    hoy = ahora.date()
    grandes = fuente.bajar_mercados(False, hoy, hoy + timedelta(days=60), 50000, MAX_MERCADOS,
                                    usar_cache=False, orden="volumeNum", ascendente=False)
    # También los que cierran en los próximos 7 días (deportes, eventos cortos):
    # sin ellos, en 3 semanas casi no cerrarían apuestas.
    cortos = fuente.bajar_mercados(False, hoy, hoy + timedelta(days=7), 10000, MAX_CORTOS,
                                   usar_cache=False, orden="volumeNum", ascendente=False)
    abiertos = list({m.id: m for m in grandes + cortos}.values())
    abiertos = [m for m in abiertos if m.fin.timestamp() > t]
    ids_abiertos = {m.id for m in abiertos}
    tenidos = {mid for l in list(libros.values()) + list(libros_azar.values()) for mid in l.posiciones}
    por_liquidar = []
    for mid in sorted(tenidos - ids_abiertos):
        m = fuente.bajar_mercado(mid)
        if m is None:
            continue
        if m.resuelto_si is not None or m.cerrado:
            por_liquidar.append(m)          # resuelto, o cerrado y anulado
        else:
            abiertos.append(m)              # sigue abierto aunque salió del top: se sigue revisando
    series = {}
    for m in abiertos:
        try:
            series[m.id] = fuente.bajar_serie(m.token_si, usar_cache=False, intervalo="1w")
        except api.ApiError:
            if m.id in tenidos:
                raise                       # sin precio de algo que tenemos: mejor no tocar nada
            continue                        # un mercado nuevo con datos malos no detiene todo
    abiertos = [m for m in abiertos if m.id in series]

    # 2) Liquidar lo que ya se resolvió (o se anuló). Vencido pero sin resolver: se espera.
    for m in por_liquidar:
        for l in list(libros.values()) + list(libros_azar.values()):
            liquidar(l, m, t)

    # 3) Decisiones
    vistas = {m.id: VistaMercado(m, series[m.id], t) for m in sorted(abiertos, key=lambda x: x.id)}
    hora = ahora.strftime("%Y-%m-%d %H:%M")
    info = {m.id: {"pregunta": m.pregunta, "slug": getattr(m, "slug", "")} for m in abiertos}
    graduados = {r["id"] for r in (est["graduacion"]["resultado"] or []) if r["resultado"] == "GRADUADO"}
    for b in bots:
        for o in paso(b, libros[b.id], vistas, t):
            v = vistas.get(o.mercado_id)
            p = v.precio() if v else None
            est["senales"].append({"hora": hora, "bot": b.id, "accion": o.accion, "lado": o.lado,
                                   "mercado": info.get(o.mercado_id, {}).get("pregunta") or o.mercado_id,
                                   "mercado_id": o.mercado_id, "monto": round(o.monto, 2),
                                   "precio": None if p is None else round(p if o.lado == "SI" else 1 - p, 3),
                                   "motivo": o.motivo, "graduado": b.id in graduados})
    for b in azar:
        paso(b, libros_azar[b.id], vistas, t)
    # recalibra el ritmo de los bots al azar con el ritmo real de la población
    oportunidades = max(1, len(vistas)) * max(1, len(est["libros"][bots[0].id]["curva"]) + 1) if bots else 1
    vivos = [b for b in bots if not libros[b.id].muerto]
    if vivos:
        est["azar"]["p_entrada"] = min(0.2, max(0.0005, median(libros[b.id].n_entradas for b in vivos) / oportunidades))

    # 4) Evolución semanal
    ult = datetime.fromisoformat(est["ultima_evolucion"])
    if ahora - ult >= timedelta(days=DIAS_EVOLUCION) and len(bots) > 1:
        import random
        rng = random.Random(t)
        nuevos, muertos = siguiente_generacion(bots, libros, rng, nacido=hora)
        for c in muertos:
            c["fase"] = "en vivo"
            est["cementerio"].append(c)
        vivos_ids = {b.id for b in nuevos}
        for a in est["arbol"]:
            if a["id"] not in vivos_ids:
                a["estado"] = "muerto"
        for b in nuevos:
            if b.id not in libros:
                libros[b.id] = Libro()
                b.etiqueta = "nació en vivo"
                est["arbol"].append({**_bot_a_dict(b), "estado": "vivo"})
        bots = nuevos
        est["ultima_evolucion"] = ahora.isoformat(timespec="seconds")
    else:
        for b in bots:
            if libros[b.id].muerto and not any(c["id"] == b.id for c in est["cementerio"]):
                est["cementerio"].append({"id": b.id, "familia": b.familia, "generacion": b.generacion,
                                          "causa": libros[b.id].muerto, "valor_final": round(valor(libros[b.id]), 2),
                                          "fase": "en vivo"})
                for a in est["arbol"]:
                    if a["id"] == b.id:
                        a["estado"] = "muerto"

    # 5) Suerte vs habilidad y graduación
    pnls_azar = [valor(l) - CAPITAL_INICIAL for l in libros_azar.values()]
    suerte = {b.id: _suerte_vivo(libros[b.id], pnls_azar) for b in bots}
    if ahora >= FECHA_GRADUACION and est["graduacion"]["resultado"] is None:
        est["graduacion"]["resultado"] = [
            {"id": b.id, "resultado": r, "motivo": m}
            for b in bots for r, m in [decidir_graduacion(suerte[b.id], not libros[b.id].muerto)]]

    # 6) Guardar (atómico) y panel
    est["bots"] = [_bot_a_dict(b) for b in bots]
    est["libros"] = {b.id: _libro_a_dict(libros[b.id]) for b in bots}
    est["azar"]["libros"] = {k: _libro_a_dict(v) for k, v in libros_azar.items()}
    est["senales"] = est["senales"][-500:]
    graduados = {r["id"] for r in (est["graduacion"]["resultado"] or []) if r["resultado"] == "GRADUADO"}
    panel = _panel(est, bots, libros, suerte, graduados, ahora)
    salida.escribir_estado(est, RUTA_VIVO)
    salida.escribir_estado(panel, RUTA_PANEL)
    filas = []
    for b in bots:
        filas += salida.filas_de_libro(b.id, "en vivo", libros[b.id])
    salida.escribir_bitacora(filas, RUTA_BITACORA)
    return est


def _panel(est, bots, libros, suerte, graduados, ahora) -> dict:
    salida_bots = []
    for b in bots:
        l = libros[b.id]
        v = valor(l)
        salida_bots.append({
            **_bot_a_dict(b), "valor": round(v, 2), "nivel_vida": nivel_vida(v), "vivo": not l.muerto,
            "curva": salida.reducir_curva(l.curva), "suerte": suerte[b.id], "aprobado": b.etiqueta == "aprobó historial",
            "graduado": b.id in graduados, "n_entradas": l.n_entradas,
            "abiertas": [{"mercado": p.get("pregunta", mid), "lado": p["lado"], "entrada": round(p["entrada"], 3),
                          "monto": round(p["monto"], 2), "abre": salida.iso(p["t_abre"])} for mid, p in l.posiciones.items()],
            "ultimas_cerradas": salida.filas_de_libro(b.id, "en vivo", l)[-10:],
        })
    salida_bots.sort(key=lambda x: -x["valor"])
    return {"actualizado": ahora.isoformat(timespec="seconds"), "fase": "en_vivo", "inicio_vivo": est["inicio"][:16],
            "aviso_sesgos": list(salida.AVISO_SESGOS), "bots": salida_bots, "cementerio": est["cementerio"],
            "arbol": est["arbol"], "aprobados": [b.id for b in bots if b.etiqueta == "aprobó historial"],
            "senales": est["senales"][-60:], "graduacion": est["graduacion"]}


def main(argv=None):
    ap = argparse.ArgumentParser(description="Fase 2: en vivo")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--iniciar", action="store_true")
    g.add_argument("--paso", action="store_true")
    g.add_argument("--variedad", action="store_true", help="suma el mejor bot de cada familia faltante")
    g.add_argument("--entrenados", action="store_true", help="suma el mejor de cada familia del examen")
    a = ap.parse_args(argv)
    if a.iniciar:
        est = iniciar()
        print(f"En vivo iniciado con {len(est['bots'])} bots.")
        return 0
    if a.entrenados:
        est = sumar_entrenados()
        print(f"Ahora hay {len(est['bots'])} bots en vivo.")
        return 0
    if a.variedad:
        est = sumar_variedad()
        print(f"Ahora hay {len(est['bots'])} bots en vivo.")
        return 0
    if not RUTA_VIVO.exists():
        print("La fase en vivo todavía no se ha iniciado (falta --iniciar). No hago nada.")
        return 0
    try:
        est = paso_vivo()
    except api.ApiError as e:
        print("La API falló; no se modificó nada:", e, file=sys.stderr)
        return 1
    print(f"Paso listo: {len(est['bots'])} bots, {len(est['senales'])} señales en total.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
