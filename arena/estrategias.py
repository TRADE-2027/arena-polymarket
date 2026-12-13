"""Familias de estrategia: cuándo entra un bot y cuándo vende.

Cada familia es una función (params, vista) -> "SI" | "NO" | None.
"SI"/"NO" es el lado que compraría; None = no entra.
"""
import hashlib
from dataclasses import dataclass

from .vista import VistaMercado

CATEGORIAS = ("deportes", "politica", "economia", "cripto", "otros")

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
    # Familias del entrenador (13-dic-2026), salidas del análisis de calibración del periodo
    # de entrenamiento. Las "puertas" cat_* (0–1) evolucionan: >0.5 = entra en esa categoría.
    "contra_favorito": {**COMUNES, **{f"cat_{c}": (0.0, 1.0) for c in CATEGORIAS},
                        "f_min": (0.70, 0.90), "f_max": (0.88, 0.97), "h_min": (2, 48), "h_max": (24, 168)},
    "favorito_largo": {**COMUNES, **{f"cat_{c}": (0.0, 1.0) for c in CATEGORIAS},
                       "p_min": (0.75, 0.90), "p_max": (0.90, 0.98), "h_min": (72, 168), "h_max": (168, 400)},
    # Cazador de casi-seguros (13-dic-2026): compra el lado ya decidido tras el final del partido.
    # Compite en su propia arena (arena/cazador.py), no en la general.
    "cazador_final": {**COMUNES, "p_min": (0.85, 0.97), "p_max": (0.97, 0.995),
                      "min_horas_desde_fin": (0.0, 2.0), "horas_max_desde_fin": (1.0, 24.0)},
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


def _puerta(params, v: VistaMercado) -> bool:
    return params.get(f"cat_{v.mercado.categoria or 'otros'}", 1.0) > 0.5


def contra_favorito(params, v: VistaMercado):
    """Compra al de abajo cuando el favorito parece sobrevalorado cerca del cierre.
    (Entrenamiento: en política y "otros" el favorito de 0.70–0.95 ganó menos de lo que costaba.)"""
    p = v.precio()
    if p is None or not _puerta(params, v):
        return None
    h = v.horas_para_cierre()
    if not (params["h_min"] <= h <= params["h_max"]):
        return None
    fav = _lado_en_rango(p, params["f_min"], params["f_max"])
    return None if fav is None else ("NO" if fav == "SI" else "SI")


def favorito_largo(params, v: VistaMercado):
    """Compra al favorito claro con días de anticipación y lo aguanta.
    (Entrenamiento: a 7 días, favoritos de 0.80–0.95 ganaron un poco más que su precio.)"""
    p = v.precio()
    if p is None or not _puerta(params, v):
        return None
    if not (params["h_min"] <= v.horas_para_cierre() <= params["h_max"]):
        return None
    return _lado_en_rango(p, params["p_min"], params["p_max"])


def cazador_final(params, v: VistaMercado):
    """El partido ya terminó y el favorito cotiza en [p_min, p_max]: compra el favorito."""
    h = v.horas_desde_fin()
    p = v.precio()
    if h is None or p is None:
        return None
    if not (params["min_horas_desde_fin"] <= h <= params["horas_max_desde_fin"]):
        return None
    return _lado_en_rango(p, params["p_min"], params["p_max"])


def aleatorio(params, v: VistaMercado):
    """Control: entra al azar, pero reproducible (misma semilla → mismas apuestas)."""
    if v.precio() is None:
        return None
    h = hashlib.md5(f"{params['semilla']}|{v.mercado.id}|{v.t}".encode()).digest()
    u = int.from_bytes(h[:8], "big") / 2**64
    if u >= params["p_entrada"]:
        return None
    return "SI" if h[8] % 2 == 0 else "NO"


P_FAVORITO_AZAR = 0.85
P_MAX_AZAR = 0.995   # mismo techo que el cazador más caro posible


def azar_final(params, v: VistaMercado):
    """Control: tras el final, si hay favorito claro (≥ 0.85), entra al azar comprando el favorito."""
    p = v.precio()
    if p is None or not v.ya_termino():
        return None
    h = hashlib.md5(f"{params['semilla']}|{v.mercado.id}|{v.t}".encode()).digest()
    if int.from_bytes(h[:8], "big") / 2**64 >= params["p_entrada"]:
        return None
    if P_FAVORITO_AZAR <= p <= P_MAX_AZAR:
        return "SI"
    if P_FAVORITO_AZAR <= 1 - p <= P_MAX_AZAR:
        return "NO"
    return None




FAMILIAS = {
    "favorito": favorito, "sorpresa": sorpresa, "impulso": impulso, "reversion": reversion,
    "cierre_cercano": cierre_cercano, "volumen": volumen, "aleatorio": aleatorio,
    "contra_favorito": contra_favorito, "favorito_largo": favorito_largo,
    "cazador_final": cazador_final, "azar_final": azar_final,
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
