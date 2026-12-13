"""Estructuras de datos compartidas por toda la arena."""
from dataclasses import dataclass, field
from datetime import datetime


@dataclass(frozen=True)
class Punto:
    t: int      # segundos epoch (UTC)
    p: float    # precio del token SÍ


@dataclass
class Mercado:
    id: str
    event_id: str
    pregunta: str
    token_si: str
    token_no: str
    fin: datetime
    resuelto_si: bool | None   # True=ganó SÍ, False=ganó NO, None=abierto/anulado
    volumen: float
    categoria: str = ""
    inicio: datetime | None = None   # fecha de apertura del mercado (dato conocido de antemano)
    cerrado: bool = False            # Polymarket ya lo cerró (resuelto o anulado)
    cierre: datetime | None = None   # cuándo Polymarket lo cerró de verdad (closedTime)
    termino_en: datetime | None = None   # cuándo terminó el partido/evento (finishedTimestamp)
    pago_si: float | None = None     # al cerrar: lo que paga el SÍ (1, 0, 0.5 si se anuló 50-50…)
