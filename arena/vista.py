"""Lo único que un bot puede ver de un mercado: precios hasta el momento t.

Regla anti-trampa: nada de esta clase devuelve información posterior a t,
salvo la escala de volumen (volumen final), sesgo documentado en el diseño.
"""
from bisect import bisect_right

from .modelos import Mercado, Punto

H = 3600
MAX_VIEJO = 24 * H  # si el último precio tiene más de 24 h, no hay precio


class VistaMercado:
    def __init__(self, mercado: Mercado, serie: list[Punto], t: int, ts: list[int] | None = None,
                 mov_total: float | None = None):
        self.mercado = mercado
        self.t = t
        self._serie = serie
        ts = ts if ts is not None else [p.t for p in serie]
        self._n = bisect_right(ts, t)  # puntos visibles: serie[:_n]
        self._ts = ts
        self._mov_total = mov_total

    def precio(self) -> float | None:
        if self._n == 0:
            return None
        ult = self._serie[self._n - 1]
        if self.t - ult.t > MAX_VIEJO:
            return None
        return ult.p

    def historia(self, horas: int) -> list[Punto]:
        ini = bisect_right(self._ts, self.t - horas * H - 1, 0, self._n)
        return self._serie[ini:self._n]

    def cambio(self, horas: int) -> float | None:
        """Cambio de precio en las últimas `horas` (None si no hay datos)."""
        h = self.historia(horas)
        if len(h) < 2:
            return None
        return h[-1].p - h[0].p

    def actividad(self, horas: int = 72) -> float:
        """Proxy de volumen en la ventana (USD aprox.).

        Mitad según el movimiento de precio en la ventana (forma ≤ t) y mitad
        repartida por tiempo, escalado al volumen final (sesgo documentado).
        """
        h = self.historia(horas)
        if not h:
            return 0.0
        vida_h = max((self.mercado.fin.timestamp() - self._serie[0].t) / H, 1.0)
        ventana_h = min(horas, max((self.t - self._serie[0].t) / H, 0.0) + 3)
        parte_tiempo = min(ventana_h / vida_h, 1.0)
        mov = sum(abs(b.p - a.p) for a, b in zip(h, h[1:]))
        total = self._mov_total
        if total is None:
            total = sum(abs(b.p - a.p) for a, b in zip(self._serie, self._serie[1:]))
        parte_mov = mov / total if total else parte_tiempo
        return self.mercado.volumen * (0.5 * parte_mov + 0.5 * parte_tiempo)

    def horas_para_cierre(self) -> float:
        return (self.mercado.fin.timestamp() - self.t) / H
