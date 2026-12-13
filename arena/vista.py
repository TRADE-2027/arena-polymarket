"""Lo único que un bot puede ver de un mercado: precios hasta el momento t.

Regla anti-trampa: nada de esta clase devuelve información posterior a t,
salvo el volumen final como escala (sesgo documentado en el diseño).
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

    def edad_precio(self) -> int | None:
        """Segundos desde el último precio visible (None si no hay)."""
        if self._n == 0:
            return None
        return self.t - self._serie[self._n - 1].t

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
        """Proxy de volumen en la ventana (USD aprox.), usando SOLO datos hasta t.

        Base: volumen final repartido por tiempo de vida del mercado (el volumen
        final es el único sesgo documentado). Se ajusta ×0.5–×2 según si el precio
        se movió más o menos que su ritmo pasado (solo puntos ≤ t).
        """
        h = self.historia(horas)
        if not h:
            return 0.0
        inicio = self.mercado.inicio.timestamp() if self.mercado.inicio else self._serie[0].t
        vida_h = max((self.mercado.fin.timestamp() - inicio) / H, 1.0)
        ventana_h = min(horas, max((self.t - inicio) / H, 0.0) + 3)
        base = self.mercado.volumen * min(ventana_h / vida_h, 1.0)
        pasado = self._serie[:self._n]
        mov_pasado = sum(abs(b.p - a.p) for a, b in zip(pasado, pasado[1:]))
        if mov_pasado == 0:
            return base
        horas_pasado = max((self.t - pasado[0].t) / H, 3.0)
        mov_ventana = sum(abs(b.p - a.p) for a, b in zip(h, h[1:]))
        ritmo = (mov_ventana / max(ventana_h, 3.0)) / (mov_pasado / horas_pasado)
        return base * min(2.0, max(0.5, ritmo))

    def ya_termino(self) -> bool:
        """¿El partido/evento ya terminó en el momento t? (dato público de Polymarket)."""
        te = self.mercado.termino_en
        return te is not None and te.timestamp() <= self.t

    def horas_desde_fin(self) -> float | None:
        if not self.ya_termino():
            return None
        return (self.t - self.mercado.termino_en.timestamp()) / H

    def horas_para_cierre(self) -> float:
        return (self.mercado.fin.timestamp() - self.t) / H
