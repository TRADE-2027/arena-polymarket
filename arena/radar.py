"""Radar de casi-seguros (solo en vivo, reglas fijas, cartera de papel de 500 USD).

1. Propuestos: Polymarket ya propuso el resultado (umaResolutionStatus = "proposed") y el lado
   propuesto todavía cotiza ≤ 0.99. Supuesto: el lado propuesto es el que cotiza ≥ 0.5
   (Gamma no publica el lado propuesto).
2. Sumas ≠ 100 %: en eventos de varias opciones (negRisk, NO aumentados, cierran en ≤ 30 días)
   - si comprar el SÍ de todas cuesta < 0.99 con comisiones → canasta SÍ (paga 1),
   - si comprar el NO de todas cuesta < (n − 1) − 0.01 → canasta NO (paga n − 1).
   Solo mira la mejor oferta visible (sin profundidad): por eso cada canasta se limita a 50 USD.
"""
import json
from datetime import datetime, timedelta

from .api import parse_fecha

CAPITAL = 500.0
SPREAD = 0.005
PRECIO_MAX = 0.99
PRECIO_MIN_PROPUESTO = 0.90   # entre 0.5 y 0.9 suele ser señal de disputa, no casi-seguro
PCT_PROPUESTO = 0.05
TOPE_CANASTA = 50.0
PCT_CANASTA = 0.20
DIAS_MAX = 30


def comision(p: float, tasa: float) -> float:
    return tasa * p * (1 - p)


def _tasa(raw: dict) -> float:
    if not raw.get("feesEnabled"):
        return 0.0
    fs = raw.get("feeSchedule") or {}
    try:
        return float(fs.get("rate") or 0.0)
    except (TypeError, ValueError):
        return 0.0


def _precio_si(raw: dict):
    try:
        v = raw.get("outcomePrices")
        v = json.loads(v) if isinstance(v, str) else v
        return float(v[0])
    except (TypeError, ValueError, IndexError):
        return None


def buscar_propuestos(mercados_raw: list[dict]) -> list[dict]:
    out = []
    for m in mercados_raw:
        if m.get("closed") or m.get("umaResolutionStatus") != "proposed":
            continue
        if m.get("bestBid") is None or m.get("bestAsk") is None:
            continue                                   # sin libro de órdenes no hay precio real
        p = _precio_si(m)
        if p is None:
            continue
        lado, precio = ("SI", p) if p >= 0.5 else ("NO", 1 - p)
        if PRECIO_MIN_PROPUESTO <= precio <= PRECIO_MAX:
            out.append({"tipo": "propuesto", "mercado_id": str(m["id"]), "pregunta": m.get("question", ""),
                        "evento": str((m.get("events") or [{}])[0].get("id", "")), "lado": lado,
                        "precio": precio, "tasa": _tasa(m)})
    return out


def buscar_sumas(eventos_raw: list[dict], ahora: datetime) -> list[dict]:
    out = []
    for e in eventos_raw:
        if not e.get("negRisk") or e.get("negRiskAugmented"):
            continue
        fin = parse_fecha(e.get("endDate"))
        if fin is None or not (ahora < fin <= ahora + timedelta(days=DIAS_MAX)):
            continue
        ms = [m for m in e.get("markets") or [] if not m.get("closed")]
        if len(ms) < 2 or any(not m.get("active") or m.get("bestAsk") is None or m.get("bestBid") is None
                              for m in ms):
            continue
        n = len(ms)
        asks = [(m, float(m["bestAsk"])) for m in ms]
        bids = [(m, float(m["bestBid"])) for m in ms]
        costo_si = sum(a + comision(a, _tasa(m)) for m, a in asks)
        costo_no = sum((1 - b) + comision(1 - b, _tasa(m)) for m, b in bids)
        base = {"evento": str(e.get("id")), "titulo": e.get("title", ""), "fin": fin.isoformat()}
        if costo_si < 1 - 0.01:
            out.append({**base, "tipo": "canasta_si", "costo_unidad": costo_si, "pago_unidad": 1.0,
                        "legs": [{"mercado_id": str(m["id"]), "lado": "SI", "precio": a} for m, a in asks]})
        elif costo_no < (n - 1) - 0.01:
            out.append({**base, "tipo": "canasta_no", "costo_unidad": costo_no, "pago_unidad": float(n - 1),
                        "legs": [{"mercado_id": str(m["id"]), "lado": "NO", "precio": 1 - b} for m, b in bids]})
    return out


class Radar:
    def __init__(self, d: dict | None = None):
        d = d or {}
        self.efectivo = d.get("efectivo", CAPITAL)
        self.abiertas = d.get("abiertas", [])     # propuestos y canastas
        self.cerradas = d.get("cerradas", [])
        self.operados = set(d.get("operados", []))

    def a_dict(self) -> dict:
        return {"efectivo": self.efectivo, "abiertas": self.abiertas, "cerradas": self.cerradas,
                "operados": sorted(self.operados)}

    def valor(self) -> float:
        return self.efectivo + sum(a["monto"] for a in self.abiertas)

    def ids_abiertos(self) -> set[str]:
        return {leg["mercado_id"] for a in self.abiertas for leg in a["legs"] if leg.get("pago") is None}

    def abrir(self, c: dict, ahora: datetime) -> dict | None:
        clave = c.get("mercado_id") or "ev:" + c["evento"]
        if clave in self.operados:
            return None
        if c["tipo"] == "propuesto":
            compra = min(0.999, c["precio"] + comision(c["precio"], c["tasa"]) + SPREAD)
            monto = min(PCT_PROPUESTO * self.valor(), self.efectivo)
            legs = [{"mercado_id": c["mercado_id"], "lado": c["lado"], "precio": c["precio"],
                     "acciones": monto / compra, "pago": None}]
            pago_max = monto / compra
        else:
            monto = min(TOPE_CANASTA, PCT_CANASTA * self.valor(), self.efectivo)
            unidades = monto / c["costo_unidad"]
            legs = [{**leg, "acciones": unidades, "pago": None} for leg in c["legs"]]
            pago_max = unidades * c["pago_unidad"]
        if monto < 1:
            return None
        self.efectivo -= monto
        self.operados.add(clave)
        a = {"tipo": c["tipo"], "clave": clave, "titulo": c.get("pregunta") or c.get("titulo", ""),
             "monto": monto, "pago_esperado": round(pago_max, 4), "abre": ahora.isoformat(), "legs": legs}
        self.abiertas.append(a)
        return a

    def liquidar(self, mercado_id: str, gano_si: bool | None, ahora: datetime, ultimo: float | None = None,
                 pago_si: float | None = None):
        """gano_si: True/False si se resolvió; None si no quedó 1/0: paga pago_si (p. ej. 0.5),
        o el último precio, o el de compra."""
        for a in list(self.abiertas):
            for leg in a["legs"]:
                if leg["mercado_id"] != mercado_id or leg.get("pago") is not None:
                    continue
                if gano_si is None and pago_si is not None:
                    leg["pago"] = leg["acciones"] * (pago_si if leg["lado"] == "SI" else 1.0 - pago_si)
                elif gano_si is None:
                    precio = ultimo if ultimo is not None else leg["precio"]
                    leg["pago"] = leg["acciones"] * precio
                else:
                    leg["pago"] = leg["acciones"] * (1.0 if (leg["lado"] == "SI") == gano_si else 0.0)
            if all(leg.get("pago") is not None for leg in a["legs"]):
                cobro = sum(leg["pago"] for leg in a["legs"])
                self.efectivo += cobro
                self.abiertas.remove(a)
                self.cerradas.append({"tipo": a["tipo"], "titulo": a["titulo"], "monto": round(a["monto"], 2),
                                      "cobro": round(cobro, 2), "pnl": cobro - a["monto"], "abre": a["abre"],
                                      "cierra": ahora.isoformat()})

    def resumen(self) -> dict:
        c = self.cerradas
        return {"valor": round(self.valor(), 2), "abiertas": len(self.abiertas), "cerradas": len(c),
                "ganadas": sum(1 for x in c if x["pnl"] > 0), "perdidas": sum(1 for x in c if x["pnl"] < 0),
                "pnl": round(sum(x["pnl"] for x in c), 2),
                "peor": round(min((x["pnl"] for x in c), default=0.0), 2)}
