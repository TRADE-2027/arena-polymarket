"""Cazador en vivo (cada hora, GitHub Actions). Solo papel: datos públicos, sin dinero real.

  python -m arena.cazador_vivo --iniciar   # toma los bots del examen del cazador
  python -m arena.cazador_vivo --paso      # una hora: cazadores + radar + panel
"""
import argparse
import json
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path
from statistics import median

from . import api, salida
from .cazador import FAMILIA, liquidar_cazador, paso_cazador
from .evolucion import siguiente_generacion
from .modelos import Punto
from .radar import Radar, buscar_propuestos, buscar_sumas
from .simulador import CAPITAL_INICIAL, Bot, Libro, valor
from .suerte import N_MIN, color
from .vista import VistaMercado

RUTA_HIST = Path("data/estado_cazador_hist.json")
RUTA = Path("data/estado_cazador.json")
RUTA_PANEL = Path("panel/cazador.json")
FECHA_GRADUACION = datetime(2027, 1, 2, tzinfo=timezone.utc)
HORAS_RECIENTES = 24
N_AZAR = 50
P_AZAR = 0.3
DIAS_EVOLUCION = 7
MAX_SENALES = 300


class FuenteApi:
    """Lecturas públicas de Gamma (sin claves, sin caché: el estado cambia cada hora)."""

    def eventos_terminados(self, ahora: datetime) -> list[dict]:
        out = []
        for offset in range(0, 500, 100):
            lote = api._get(None, api.EVENTOS, {"closed": "false", "limit": 100, "offset": offset,
                                                "order": "finishedTimestamp", "ascending": "false"})
            if not lote:
                break
            out += lote
            ult = api.parse_fecha(lote[-1].get("finishedTimestamp"))
            if ult is None or ult < ahora - timedelta(hours=HORAS_RECIENTES):
                break
        return out

    def mercados_vencidos(self, ahora: datetime) -> list[dict]:
        return api._get(None, api.GAMMA, {"closed": "false", "limit": 100, "end_date_max": ahora.isoformat(),
                                          "order": "volumeNum", "ascending": "false"}) or []

    def eventos_sumas(self, ahora: datetime) -> list[dict]:
        out = []
        for offset in (0, 100, 200):
            out += api._get(None, api.EVENTOS, {"closed": "false", "limit": 100, "offset": offset,
                                                "end_date_min": ahora.isoformat(),
                                                "end_date_max": (ahora + timedelta(days=30)).isoformat(),
                                                "order": "volume24hr", "ascending": "false"}) or []
        return out

    def mercado(self, mid: str) -> dict:
        return api._get(None, f"{api.GAMMA}/{mid}", None)


# --- (de)serialización -----------------------------------------------------------------------
def _bot_a_dict(b: Bot) -> dict:
    return {"id": b.id, "familia": b.familia, "params": b.params, "padres": b.padres,
            "generacion": b.generacion, "nacido": b.nacido, "etiqueta": b.etiqueta}


def _bot_de_dict(d: dict) -> Bot:
    return Bot(d["id"], d["familia"], d["params"], d.get("padres", []), d.get("generacion", 0),
               d.get("nacido", ""), d.get("etiqueta", ""))


def _libro_a_dict(l: Libro) -> dict:
    return {"efectivo": l.efectivo, "posiciones": l.posiciones, "cerradas": l.cerradas, "curva": l.curva,
            "muerto": l.muerto, "n_entradas": l.n_entradas, "operados": sorted(l.operados)}


def _libro_de_dict(d: dict) -> Libro:
    return Libro(d["efectivo"], d["posiciones"], d["cerradas"], [tuple(x) for x in d["curva"]],
                 d.get("muerto"), d.get("n_entradas", 0), set(d.get("operados", [])))


def _precio_medio(raw: dict):
    try:
        if raw.get("bestBid") is not None and raw.get("bestAsk") is not None:
            return (float(raw["bestBid"]) + float(raw["bestAsk"])) / 2
        v = raw.get("outcomePrices")
        v = json.loads(v) if isinstance(v, str) else v
        return float(v[0])
    except (TypeError, ValueError, IndexError):
        return None


def _mercado_de_evento(raw: dict, ev: dict):
    m = api.parse_mercado({**raw, "events": [{"id": ev.get("id")}]})
    if m is None:
        return None
    from dataclasses import replace
    return replace(m, termino_en=api.parse_fecha(ev.get("finishedTimestamp")), categoria="deportes")


# --- inicio ----------------------------------------------------------------------------------
def iniciar(ahora: datetime | None = None) -> dict:
    ahora = ahora or datetime.now(timezone.utc)
    h = json.loads(RUTA_HIST.read_text(encoding="utf-8"))
    por_id = {b["id"]: b for b in h["bots"]}
    if h.get("aprobados"):
        elegidos = [dict(por_id[i], etiqueta="aprobó el examen del cazador") for i in h["aprobados"]]
    else:
        elegidos = [dict(b, etiqueta="en prueba (no aprobó el examen)") for b in h["bots"][:3]]
    bots = [_bot_de_dict(b) for b in elegidos]
    tam = median(b.params["tam_pct"] for b in bots) if bots else 0.05
    azar = [Bot(f"azar{k}", "azar_final", {**bots[0].params, "tam_pct": tam, "p_entrada": P_AZAR, "semilla": k},
                [], 0, "") for k in range(N_AZAR)] if bots else []
    est = {"inicio": ahora.isoformat(), "ultima_evolucion": ahora.isoformat(),
           "bots": [_bot_a_dict(b) for b in bots], "libros": {b.id: _libro_a_dict(Libro()) for b in bots},
           "azar": [_bot_a_dict(b) for b in azar], "libros_azar": {b.id: _libro_a_dict(Libro()) for b in azar},
           "radar": Radar().a_dict(), "mercados": {}, "senales": [], "cementerio": [],
           "graduacion": {"fecha": FECHA_GRADUACION.date().isoformat(), "resultado": None}}
    salida.escribir_estado(est, RUTA)
    return est


# --- un paso ---------------------------------------------------------------------------------
def paso(ahora: datetime | None = None, fuente=None) -> dict:
    ahora = ahora or datetime.now(timezone.utc)
    fuente = fuente or FuenteApi()
    est = json.loads(RUTA.read_text(encoding="utf-8"))
    t = int(ahora.timestamp())
    bots = [_bot_de_dict(d) for d in est["bots"]]
    libros = {k: _libro_de_dict(v) for k, v in est["libros"].items()}
    azar = [_bot_de_dict(d) for d in est.get("azar", [])]
    libros_azar = {k: _libro_de_dict(v) for k, v in est.get("libros_azar", {}).items()}
    radar = Radar(est.get("radar"))
    meta = est.get("mercados", {})

    # 1) Universo: mercados abiertos de partidos terminados en las últimas 24 h
    vistas, crudos = {}, {}
    for ev in fuente.eventos_terminados(ahora):
        te = api.parse_fecha(ev.get("finishedTimestamp"))
        if te is None or te > ahora or te < ahora - timedelta(hours=HORAS_RECIENTES):
            continue
        for raw in ev.get("markets") or []:
            if raw.get("closed"):
                continue
            m, p = _mercado_de_evento(raw, ev), _precio_medio(raw)
            if m is None or p is None:
                continue
            crudos[m.id] = raw
            vistas[m.id] = VistaMercado(m, [Punto(t, p)], t)
            meta[m.id] = {"pregunta": m.pregunta, "evento": m.event_id}

    # 2) Mercados retenidos fuera del universo: ¿ya se resolvieron?
    retenidos = {mid for lib in list(libros.values()) + list(libros_azar.values()) for mid in lib.posiciones}
    for mid in sorted(retenidos - set(vistas)):
        try:
            raw = fuente.mercado(mid)
        except api.ApiError:
            continue                                  # se reintenta en la próxima hora
        m = api.parse_mercado(raw) if raw else None
        if m is None:
            continue
        if m.cerrado:
            for lib in list(libros.values()) + list(libros_azar.values()):
                liquidar_cazador(lib, m, t)
        else:
            p = _precio_medio(raw)
            if p is not None:
                for lib in list(libros.values()) + list(libros_azar.values()):
                    if mid in lib.posiciones:
                        lib.posiciones[mid]["ultimo"] = p if lib.posiciones[mid]["lado"] == "SI" else 1 - p

    # 3) Decisiones de los cazadores (y de sus controles al azar)
    for b in bots:
        for o in paso_cazador(b, libros[b.id], vistas, t):
            est["senales"].append({"t": salida.iso(t), "bot": b.id, **o})
    for b in azar:
        paso_cazador(b, libros_azar[b.id], vistas, t)
    est["senales"] = est["senales"][-MAX_SENALES:]

    # 4) Radar: liquidar lo abierto, buscar nuevos
    for mid in sorted(radar.ids_abiertos()):
        try:
            m = api.parse_mercado(fuente.mercado(mid))
        except api.ApiError:
            continue
        if m is not None and m.cerrado:
            radar.liquidar(mid, m.resuelto_si, ahora, pago_si=m.pago_si)
    try:
        candidatos = buscar_propuestos(list(crudos.values()) + fuente.mercados_vencidos(ahora))
        candidatos += buscar_sumas(fuente.eventos_sumas(ahora), ahora)
    except api.ApiError:
        candidatos = []
    for c in candidatos:
        a = radar.abrir(c, ahora)
        if a:
            est["senales"].append({"t": salida.iso(t), "bot": "radar", "accion": "COMPRAR", "tipo": c["tipo"],
                                   "pregunta": a["titulo"], "monto": round(a["monto"], 2)})

    # 5) Evolución semanal
    if ahora - datetime.fromisoformat(est["ultima_evolucion"]) >= timedelta(days=DIAS_EVOLUCION) and bots:
        n = len(bots)
        nuevos, muertos = siguiente_generacion(bots, libros, random.Random(t), tope=n, nacido=salida.iso(t),
                                               familias=[FAMILIA], minimo=n)
        for c in muertos:
            c["fase"] = "en vivo"
        est["cementerio"] += muertos
        vivos_ids = {b.id for b in nuevos}
        for b in nuevos:
            libros.setdefault(b.id, Libro())
        libros = {k: v for k, v in libros.items() if k in vivos_ids or v.posiciones}
        bots = nuevos
        est["ultima_evolucion"] = ahora.isoformat()

    # 6) Graduación
    if ahora >= FECHA_GRADUACION and est["graduacion"]["resultado"] is None:
        est["graduacion"]["resultado"] = graduar(bots, libros, libros_azar)

    est.update({"bots": [_bot_a_dict(b) for b in bots], "libros": {k: _libro_a_dict(v) for k, v in libros.items()},
                "libros_azar": {k: _libro_a_dict(v) for k, v in libros_azar.items()},
                "radar": radar.a_dict(), "mercados": {k: v for k, v in meta.items() if k in retenidos | set(vistas)},
                "actualizado": ahora.isoformat()})
    salida.escribir_estado(est, RUTA)
    salida.escribir_estado(panel(est, libros, libros_azar, bots, radar), RUTA_PANEL)
    return est


def _valor_en(curva, t) -> float:
    """Valor de un libro al momento t (último punto ≤ t; 500 si aún no empezaba)."""
    v = CAPITAL_INICIAL
    for tt, x in curva:
        if tt > t:
            break
        v = x
    return v


def _suerte(lib: Libro, libros_azar: dict) -> dict:
    """Compara la ganancia del bot contra la de los bots al azar DESDE QUE NACIÓ el bot."""
    pnl = valor(lib) - CAPITAL_INICIAL
    desde = lib.curva[0][0] if lib.curva else None
    azar = [valor(x) - (CAPITAL_INICIAL if desde is None else _valor_en(x.curva, desde))
            for x in libros_azar.values()]
    pct = sum(1 for x in azar if x < pnl) / len(azar) if azar else 0.0
    return {"pnl": round(pnl, 2), "percentil": round(pct, 4), "color": color(pct, len(lib.cerradas)),
            "n_cerradas": len(lib.cerradas), "le_gano_a": sum(1 for x in azar if x < pnl), "de": len(azar)}


def graduar(bots, libros, libros_azar) -> dict:
    out = {}
    for b in bots:
        s = _suerte(libros[b.id], libros_azar)
        if s["n_cerradas"] < N_MIN:
            out[b.id] = "sin datos suficientes"
        elif s["pnl"] > 0 and s["color"] == "verde" and not libros[b.id].muerto:
            out[b.id] = "se gradúa"
        else:
            out[b.id] = "no se gradúa"
    return out


def panel(est, libros, libros_azar, bots, radar) -> dict:
    filas = []
    for b in bots:
        lib = libros[b.id]
        filas.append({"id": b.id, "etiqueta": b.etiqueta, "params": b.params, "valor": round(valor(lib), 2),
                      "abiertas": len(lib.posiciones), "cerradas": len(lib.cerradas),
                      "ganadas": sum(1 for c in lib.cerradas if c["pnl"] > 0),
                      "perdidas": sum(1 for c in lib.cerradas if c["pnl"] < 0),
                      "suerte": _suerte(lib, libros_azar), "muerto": lib.muerto,
                      "ultimas": salida.filas_de_libro(b.id, "en vivo", lib)[-10:]})
    filas.sort(key=lambda x: -x["valor"])
    return {"actualizado": est.get("actualizado"), "inicio": est["inicio"], "bots": filas,
            "senales": est["senales"][-60:][::-1], "radar": {**radar.resumen(), "abiertas_detalle": radar.abiertas[-20:],
                                                            "cerradas_detalle": radar.cerradas[-20:]},
            "cementerio": est.get("cementerio", []), "graduacion": est["graduacion"]}


def main(argv=None):
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--iniciar", action="store_true")
    g.add_argument("--paso", action="store_true")
    a = ap.parse_args(argv)
    if a.iniciar:
        est = iniciar()
        print(f"Cazador en vivo con {len(est['bots'])} bots.")
        return 0
    if not RUTA.exists():
        print("El cazador en vivo todavía no se inicia (falta --iniciar).")
        return 0
    est = paso()
    print(f"Paso listo: {len(est['bots'])} cazadores, radar {Radar(est['radar']).resumen()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
