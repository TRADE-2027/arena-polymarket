"""Análisis del entrenador: ¿los precios de Polymarket aciertan lo que dicen?

Usa SOLO mercados que cerraron antes de la fecha de corte (periodo de entrenamiento),
para no contaminar el examen. Para cada mercado mira el precio del favorito a varias
horas del cierre y compara la probabilidad que implicaba con lo que realmente pasó.

  python -m arena.analisis --desde 2022-11-20 --corte 2025-07-27   (corte del examen: 2025-07-27 12:00 UTC; usar el día anterior o ese mismo día a las 00:00)
"""
import argparse
from bisect import bisect_right
from collections import defaultdict
from datetime import date, datetime, timezone

from .simulador import COSTO

HORIZONTES = (6, 24, 72, 168)
BANDAS = ((0.50, 0.70), (0.70, 0.80), (0.80, 0.90), (0.90, 0.95), (0.95, 0.99))
H = 3600


def precio_antes(serie, t: int):
    ts = [p.t for p in serie]
    i = bisect_right(ts, t)
    if i == 0 or t - serie[i - 1].t > 24 * H:
        return None
    return serie[i - 1].p


def calibracion(mercados, series, horizontes=HORIZONTES, bandas=BANDAS) -> list[dict]:
    """Filas: categoría, horas antes del cierre, banda de precio del favorito,
    n, precio promedio, % que ganó el favorito y ganancia esperada por dólar tras costos."""
    grupos = defaultdict(list)
    for m in mercados:
        s = series.get(m.id) or []
        if m.resuelto_si is None or len(s) < 2:
            continue
        fin = int(m.fin.timestamp())
        for h in horizontes:
            p = precio_antes(s, fin - h * H)
            if p is None:
                continue
            fav_si = p >= 0.5
            pf = p if fav_si else 1 - p
            gano = (m.resuelto_si == fav_si)
            for lo, hi in bandas:
                if lo <= pf < hi:
                    for cat in (m.categoria or "otros", "TODAS"):
                        grupos[(cat, h, lo, hi)].append((pf, gano))
    filas = []
    for (cat, h, lo, hi), xs in sorted(grupos.items()):
        n = len(xs)
        precio = sum(x[0] for x in xs) / n
        gana = sum(1 for x in xs if x[1]) / n
        compra = min(0.99, precio + COSTO)
        filas.append({"categoria": cat, "horas_antes": h, "banda": f"{lo:.2f}-{hi:.2f}", "n": n,
                      "precio_prom": round(precio, 3), "gana_pct": round(gana, 3),
                      "ventaja_tras_costo": round(gana / compra - 1, 3)})
    return filas


def main(argv=None):
    from .historial import descargar
    ap = argparse.ArgumentParser()
    ap.add_argument("--desde", default="2022-11-20")
    ap.add_argument("--corte", required=True)
    ap.add_argument("--max-mercados", type=int, default=8000)
    ap.add_argument("--hasta", default="2026-11-30")
    a = ap.parse_args(argv)
    mercados, series = descargar(date.fromisoformat(a.desde), date.fromisoformat(a.hasta), 50000,
                                 a.max_mercados)
    corte = datetime.fromisoformat(a.corte).replace(tzinfo=timezone.utc)
    entrenamiento = [m for m in mercados if m.fin < corte]
    print(f"{len(entrenamiento)} mercados de entrenamiento (cierran antes de {a.corte})")
    print(f"{'categoría':10} {'h':>4} {'banda':>10} {'n':>5} {'precio':>7} {'gana':>6} {'ventaja':>8}")
    for f in calibracion(entrenamiento, series):
        if f["n"] >= 30:
            print(f"{f['categoria']:10} {f['horas_antes']:>4} {f['banda']:>10} {f['n']:>5} "
                  f"{f['precio_prom']:>7} {f['gana_pct']:>6} {f['ventaja_tras_costo']:>+8.3f}")


if __name__ == "__main__":
    main()
