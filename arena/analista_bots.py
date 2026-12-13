"""Bots de papel del analista de noticias (GitHub Actions, cada hora). Solo papel.

- Abren las señales del análisis más reciente (< 24 h): 5 % del valor (10 % con confianza alta),
  costo = comisión real del mercado + 0.005 de diferencia de precios.
- Cierran al resolverse el mercado (pago real, incluido 50-50) o si la estimación más nueva cruza el precio.
- Miden: (B) si el precio se movió hacia la estimación a las 24 h y 7 días; (A) Brier del analista
  contra el del mercado al resolverse; y un control al azar (mismas señales, lado al azar, mismo tamaño).
"""
import argparse
import hashlib
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import api, salida

DIR = Path("data/analisis")
RUTA = Path("data/estado_analista.json")
RUTA_PANEL = Path("panel/analista.json")
CAPITAL = 500.0
SPREAD = 0.005
TAM = 0.05
TAM_ALTA = 0.10
VIGENCIA = timedelta(hours=24)
DIAS_SEGUIMIENTO = 8
N_AZAR = 20


class FuenteApi:
    def mercado(self, mid: str) -> dict:
        return api._get(None, f"{api.GAMMA}/{mid}", None)


def _libro():
    return {"efectivo": CAPITAL, "posiciones": {}, "cerradas": []}


def _estado_nuevo(ahora):
    return {"inicio": ahora.isoformat(), "libro": _libro(), "azar": [_libro() for _ in range(N_AZAR)],
            "seguimiento": {}, "brier": [], "usados": [], "precios": {}}


def _valor(lib) -> float:
    return lib["efectivo"] + sum(p["acciones"] * p["ultimo"] for p in lib["posiciones"].values())


def _costo(p: float, tasa: float) -> float:
    return tasa * p * (1 - p) + SPREAD


def _precio(raw: dict):
    try:
        if raw.get("bestBid") is not None and raw.get("bestAsk") is not None:
            return (float(raw["bestBid"]) + float(raw["bestAsk"])) / 2
        v = raw.get("outcomePrices")
        v = json.loads(v) if isinstance(v, str) else v
        return float(v[0])
    except (TypeError, ValueError, IndexError):
        return None


def _abrir(lib, fila, lado, base_valor, ahora, archivo):
    if fila["mercado_id"] in lib["posiciones"]:
        return
    p_si = fila["precio_si"]
    precio = p_si if lado == "SI" else 1 - p_si
    compra = precio + _costo(precio, fila.get("tasa") or 0.0)
    if compra >= 1.0:
        return
    monto = min(base_valor * (TAM_ALTA if fila["confianza"] == "alta" else TAM), lib["efectivo"])
    if monto < 1:
        return
    lib["efectivo"] -= monto
    lib["posiciones"][fila["mercado_id"]] = {
        "lado": lado, "acciones": monto / compra, "entrada": compra, "monto": monto, "ultimo": precio,
        "abre": ahora.isoformat(), "pregunta": fila["pregunta"], "url": fila.get("url", ""),
        "prob": fila["prob_si"], "tasa": fila.get("tasa") or 0.0, "analisis": archivo}


def _cerrar(lib, mid, precio_salida, ahora, motivo, restar_costo=True):
    pos = lib["posiciones"].pop(mid)
    venta = max(0.0, precio_salida - (_costo(precio_salida, pos["tasa"]) if restar_costo else 0.0))
    cobro = pos["acciones"] * venta
    lib["efectivo"] += cobro
    lib["cerradas"].append({"mercado_id": mid, "pregunta": pos["pregunta"], "url": pos["url"], "lado": pos["lado"],
                            "entrada": round(pos["entrada"], 4), "salida": round(venta, 4),
                            "acciones": pos["acciones"], "monto": round(pos["monto"], 2), "cobro": round(cobro, 4),
                            "pnl": round(cobro - pos["monto"], 4), "abre": pos["abre"], "cierra": ahora.isoformat(),
                            "motivo": motivo})


def _lado_azar(k: int, mid: str, archivo: str) -> str:
    h = hashlib.md5(f"{k}|{mid}|{archivo}".encode()).digest()
    return "SI" if h[0] % 2 == 0 else "NO"


def _ultimo_analisis(ahora):
    archivos = sorted(DIR.glob("2*.json"))
    if not archivos:
        return None, None
    a = archivos[-1]
    d = json.loads(a.read_text(encoding="utf-8"))
    creado = datetime.fromisoformat(d["creado"])
    if ahora - creado > VIGENCIA or creado > ahora:
        return None, None
    return a.name, d


def _hacia(prob, precio0, p) -> bool:
    return (p - precio0) * (prob - precio0) > 0


def paso(ahora: datetime | None = None, fuente=None) -> dict:
    ahora = ahora or datetime.now(timezone.utc)
    fuente = fuente or FuenteApi()
    est = json.loads(RUTA.read_text(encoding="utf-8")) if RUTA.exists() else _estado_nuevo(ahora)
    libros = [est["libro"]] + est["azar"]

    # 1) Análisis nuevo: abrir señales y empezar a medir todos sus mercados
    archivo, an = _ultimo_analisis(ahora)
    vigente = {}
    if an:
        vigente = {f["mercado_id"]: f for f in an.get("analisis", [])}
        if archivo not in est["usados"]:
            est["usados"].append(archivo)
            bases = [_valor(l) for l in libros]
            for f in an.get("analisis", []):
                est["seguimiento"].setdefault(f["mercado_id"], []).append(
                    {"t": an["creado"], "prob": f["prob_si"], "precio0": f["precio_si"],
                     "pregunta": f["pregunta"], "mov_24h": None, "mov_7d": None})
                if f.get("senal") and f.get("lado"):
                    _abrir(est["libro"], f, f["lado"], bases[0], ahora, archivo)
                    for k, lib in enumerate(est["azar"]):
                        _abrir(lib, f, _lado_azar(k, f["mercado_id"], archivo), bases[k + 1], ahora, archivo)

    # 2) Revisar mercados abiertos y en seguimiento
    ids = set(est["seguimiento"]) | {m for l in libros for m in l["posiciones"]}
    for mid in sorted(ids):
        try:
            raw = fuente.mercado(mid)
        except api.ApiError:
            continue
        m = api.parse_mercado(raw) if raw else None
        if m is None:
            continue
        if m.cerrado:
            pago = 1.0 if m.resuelto_si is True else 0.0 if m.resuelto_si is False else m.pago_si
            if pago is None:
                continue                                    # cerrado sin precio final: se reintenta luego
            for lib in libros:
                if mid in lib["posiciones"]:
                    lado = lib["posiciones"][mid]["lado"]
                    _cerrar(lib, mid, pago if lado == "SI" else 1 - pago, ahora, "resolucion", restar_costo=False)
            for s in est["seguimiento"].pop(mid, []):
                est["brier"].append({"mercado_id": mid, "pregunta": s["pregunta"], "t": s["t"], "prob": s["prob"],
                                     "precio": s["precio0"], "resultado": pago,
                                     "b_analista": round((s["prob"] - pago) ** 2, 6),
                                     "b_mercado": round((s["precio0"] - pago) ** 2, 6)})
            continue
        p = _precio(raw)
        if p is None:
            continue
        est["precios"][mid] = p
        for s in est["seguimiento"].get(mid, []):
            edad = ahora - datetime.fromisoformat(s["t"])
            if s["mov_24h"] is None and edad >= timedelta(hours=24):
                s["mov_24h"] = _hacia(s["prob"], s["precio0"], p)
            if s["mov_7d"] is None and edad >= timedelta(days=7):
                s["mov_7d"] = _hacia(s["prob"], s["precio0"], p)
        for lib in libros:
            pos = lib["posiciones"].get(mid)
            if not pos:
                continue
            pos["ultimo"] = p if pos["lado"] == "SI" else 1 - p
            f = vigente.get(mid)
            if lib is est["libro"] and f is not None:
                cruzo = f["prob_si"] <= p if pos["lado"] == "SI" else f["prob_si"] >= p
                if cruzo:
                    _cerrar(lib, mid, pos["ultimo"], ahora, "estimacion_cruzo")
    # Seguimiento viejo ya medido a 7 días y sin resolver: se deja de consultar
    for mid in list(est["seguimiento"]):
        est["seguimiento"][mid] = [s for s in est["seguimiento"][mid]
                                   if ahora - datetime.fromisoformat(s["t"]) <= timedelta(days=DIAS_SEGUIMIENTO)]
        if not est["seguimiento"][mid]:
            del est["seguimiento"][mid]
    for lib in est["azar"]:          # el control al azar sale cuando sale el bot principal
        for mid in list(lib["posiciones"]):
            if mid not in est["libro"]["posiciones"] and any(
                    c["mercado_id"] == mid and c["motivo"] == "estimacion_cruzo" for c in est["libro"]["cerradas"]):
                _cerrar(lib, mid, lib["posiciones"][mid]["ultimo"], ahora, "estimacion_cruzo")

    est["actualizado"] = ahora.isoformat()
    RUTA.parent.mkdir(parents=True, exist_ok=True)
    salida.escribir_estado(est, RUTA)
    salida.escribir_estado(panel(est), RUTA_PANEL)
    return est


def _pct(xs):
    xs = [x for x in xs if x is not None]
    return {"n": len(xs), "pct": round(100 * sum(xs) / len(xs), 1) if xs else None}


def panel(est) -> dict:
    segs = [s for v in est["seguimiento"].values() for s in v]
    hist = segs + [{"mov_24h": None, "mov_7d": None}]
    br = est["brier"]
    v = _valor(est["libro"])
    azar = sorted(_valor(l) for l in est["azar"])
    return {"actualizado": est.get("actualizado"), "inicio": est["inicio"], "valor": round(v, 2),
            "azar_valores": [round(x, 2) for x in azar], "le_gano_a": sum(1 for x in azar if x < v), "de": len(azar),
            "mov_24h": _pct([s["mov_24h"] for s in hist]), "mov_7d": _pct([s["mov_7d"] for s in hist]),
            "brier": {"n": len(br), "analista": round(sum(b["b_analista"] for b in br) / len(br), 4) if br else None,
                      "mercado": round(sum(b["b_mercado"] for b in br) / len(br), 4) if br else None,
                      "ultimos": br[-15:][::-1]},
            "abiertas": list(est["libro"]["posiciones"].items()), "cerradas": est["libro"]["cerradas"][-30:][::-1]}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--paso", action="store_true", required=True)
    ap.parse_args(argv)
    est = paso()
    print(f"Analista (papel): valor {_valor(est['libro']):.2f}, {len(est['libro']['posiciones'])} abiertas, "
          f"{len(est['seguimiento'])} mercados en seguimiento")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
