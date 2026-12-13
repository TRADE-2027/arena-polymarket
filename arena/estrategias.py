"""Familias de estrategia: cuándo entra un bot y cuándo vende.

Cada familia es una función (params, vista) -> "SI" | "NO" | None.
"SI"/"NO" es el lado que compraría; None = no entra.
"""
import hashlib
from dataclasses import dataclass

from .vista import VistaMercado

# Parámetros comunes a todas las familias (rango mínimo, máximo)
COMUNES = {
    "tam_pct": (0.02, 0.15),        # % del capital por apuesta
    "max_abiertas": (3, 15),        # apuestas abiertas a la vez
    "tomar_ganancia": (0.05, 1.50), # vende si gana este % sobre lo invertido
    "cortar_perdida": (0.05, 0.90), # vende si pierde este %
    "horas_max": (12, 2000),        # vende tras tantas horas abierta
    "memoria": (0.0, 1.0),          # cuánto aprende de sus pérdidas por categoría
    "freno_racha": (0.0, 1.0),      # cuánto frena tras pérdidas seguidas
}

PARAMS_BASE: dict[str, dict] = {
    "favorito": {**COMUNES, "p_min": (0.60, 0.90), "p_max": (0.90, 0.97)},
    "sorpresa": {**COMUNES, "p_max": (0.03, 0.20), "act_min": (0, 50000)},
    "impulso": {**COMUNES, "horas": (6, 72), "salto": (0.03, 0.20)},
    "reversion": {**COMUNES, "horas": (6, 72), "caida": (0.05, 0.30)},
    "cierre_cercano": {**COMUNES, "horas_cierre": (12, 168), "p_min": (0.55, 0.92)},
    "volumen": {**COMUNES, "act_min": (1000, 200000), "p_min": (0.50, 0.90)},
    "aleatorio": {**COMUNES, "p_entrada": (0.001, 0.2), "semilla": (0, 10**6)},
}

ENTEROS = {"max_abiertas", "semilla"}


@dataclass
class Orden:
    mercado_id: str
    event_id: str
    lado: str     # "SI" | "NO"
    accion: str   # "COMPRAR" | "VENDER"
    monto: float
    motivo: str


def _lado_en_rango(p, lo, hi):
    if lo <= p <= hi:
        return "SI"
    if lo <= 1 - p <= hi:
        return "NO"
    return None


def favorito(params, v: VistaMercado):
    p = v.precio()
    return None if p is None else _lado_en_rango(p, params["p_min"], params["p_max"])


def sorpresa(params, v: VistaMercado):
    p = v.precio()
    if p is None or v.actividad() < params["act_min"]:
        return None
    return _lado_en_rango(p, 0.01, params["p_max"])


def impulso(params, v: VistaMercado):
    c = v.cambio(params["horas"])
    if c is None or v.precio() is None:
        return None
    if c >= params["salto"]:
        return "SI"
    if c <= -params["salto"]:
        return "NO"
    return None


def reversion(params, v: VistaMercado):
    c = v.cambio(params["horas"])
    if c is None or v.precio() is None or v.horas_para_cierre() <= 48:
        return None
    if c <= -params["caida"]:
        return "SI"   # el SÍ cayó: apuesta a que rebota
    if c >= params["caida"]:
        return "NO"
    return None


def cierre_cercano(params, v: VistaMercado):
    p = v.precio()
    if p is None or not (0 < v.horas_para_cierre() <= params["horas_cierre"]):
        return None
    return _lado_en_rango(p, params["p_min"], 0.97)


def volumen(params, v: VistaMercado):
    p = v.precio()
    if p is None or v.actividad() < params["act_min"]:
        return None
    return _lado_en_rango(p, params["p_min"], 0.97)


def aleatorio(params, v: VistaMercado):
    """Control: entra al azar, pero reproducible (misma semilla → mismas apuestas)."""
    if v.precio() is None:
        return None
    h = hashlib.md5(f"{params['semilla']}|{v.mercado.id}|{v.t}".encode()).digest()
    u = int.from_bytes(h[:8], "big") / 2**64
    if u >= params["p_entrada"]:
        return None
    return "SI" if h[8] % 2 == 0 else "NO"


FAMILIAS = {
    "favorito": favorito, "sorpresa": sorpresa, "impulso": impulso, "reversion": reversion,
    "cierre_cercano": cierre_cercano, "volumen": volumen, "aleatorio": aleatorio,
}


def debe_vender(params: dict, pos_precio_entrada: float, precio_actual: float,
                horas_abierta: float) -> str | None:
    """Regla de salida. Precios del lado que el bot tiene (no siempre el SÍ)."""
    rend = (precio_actual - pos_precio_entrada) / pos_precio_entrada
    if rend >= params["tomar_ganancia"]:
        return "tomar_ganancia"
    if -rend >= params["cortar_perdida"]:
        return "cortar_perdida"
    if horas_abierta >= params["horas_max"]:
        return "horas_max"
    return None
