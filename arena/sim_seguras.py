"""Simulación de "apuestas seguras": comprar al favorito que paga entre 2 % y 3 %
(precio 0.9709–0.9804) en mercados que cierran pronto, metiendo 20 % del capital por apuesta.

Pedida por Patrick el 13-dic-2026. Solo papel: datos públicos, sin dinero real.

  python -m arena.sim_seguras
"""
import random
from bisect import bisect_right
from datetime import date, datetime, timezone

H = 3600
P_MIN = 1 / 1.03     # paga 3 %  → 0.9709
P_MAX = 1 / 1.02     # paga 2 %  → 0.9804


def _precio(serie, ts, t):
    i = bisect_right(ts, t)
    if i == 0 or t - serie[i - 1].t > 2 * H:
        return None
    return serie[i - 1].p


def simular(mercados, series, t_ini, t_fin, capital=500.0, pct=0.20, p_min=P_MIN, p_max=P_MAX,
            horas_max=24, costo=0.0, semilla=0, paso=H):
    """Cada hora: cobra lo que cerró y compra 20 % del capital (efectivo + apostado) en cada
    mercado nuevo cuyo favorito esté en [p_min, p_max] y cierre en ≤ horas_max. Una apuesta por
    evento. Si hay más candidatos que efectivo, el orden es al azar (semilla)."""
    rng = random.Random(semilla)
    ts = {mid: [p.t for p in s] for mid, s in series.items()}
    orden = sorted((int(m.fin.timestamp()), i) for i, m in enumerate(mercados) if m.id in series)
    fins = [f for f, _ in orden]
    efectivo, abiertas, apuestas, eventos = float(capital), {}, [], set()
    curva = []
    t = t_ini
    while t <= t_fin:
        # 1) cobrar
        for mid in [k for k, a in abiertas.items() if a["fin"] <= t]:
            a = abiertas.pop(mid)
            gano = a["m"].resuelto_si == (a["lado"] == "SI")
            pago = a["contratos"] if gano else 0.0
            efectivo += pago
            a["rec"].update(gano=gano, pnl=pago - a["rec"]["monto"])
            a["rec"]["capital_despues"] = efectivo + sum(x["rec"]["monto"] for x in abiertas.values())
        # 2) entrar
        cand = []
        a_, b_ = bisect_right(fins, t), bisect_right(fins, t + horas_max * H)
        for _, i in orden[a_:b_]:          # solo los que cierran en (t, t + horas_max]
            m = mercados[i]
            if m.event_id in eventos:
                continue
            p = _precio(series[m.id], ts[m.id], t)
            if p is None:
                continue
            if p_min <= p <= p_max:
                cand.append((m, "SI", p))
            elif p_min <= 1 - p <= p_max:
                cand.append((m, "NO", 1 - p))
        rng.shuffle(cand)
        for m, lado, p in cand:
            equity = efectivo + sum(a["rec"]["monto"] for a in abiertas.values())
            monto = min(pct * equity, efectivo)
            if monto < 1:
                break
            compra = min(0.999, p + costo)
            efectivo -= monto
            eventos.add(m.event_id)
            rec = {"t": t, "mercado_id": m.id, "pregunta": m.pregunta, "categoria": m.categoria,
                   "lado": lado, "precio": round(p, 4), "precio_compra": round(compra, 4),
                   "cierra": m.fin.isoformat(), "monto": monto, "gano": None, "pnl": None}
            apuestas.append(rec)
            abiertas[m.id] = {"m": m, "lado": lado, "contratos": monto / compra, "rec": rec,
                              "fin": int(m.fin.timestamp())}
        curva.append((t, efectivo + sum(a["rec"]["monto"] for a in abiertas.values())))
        t += paso
    pendiente = sum(a["rec"]["monto"] for a in abiertas.values())
    return {"apuestas": apuestas, "curva": curva, "capital_final": efectivo + pendiente,
            "sin_cerrar": len(abiertas)}


def resumen(r, capital, t_ini, t_fin):
    cerr = [a for a in r["apuestas"] if a["gano"] is not None]
    dias = {}
    for a in r["apuestas"]:
        d = datetime.fromtimestamp(a["t"], timezone.utc).date()
        dias[d] = dias.get(d, 0) + 1
    n_dias = (t_fin - t_ini) // 86400
    pico, caida = capital, 0.0
    for _, v in r["curva"]:
        pico = max(pico, v)
        caida = max(caida, 1 - v / pico)
    return {"capital_final": round(r["capital_final"], 2),
            "rend_pct": round(100 * (r["capital_final"] / capital - 1), 2),
            "apuestas": len(r["apuestas"]), "ganadas": sum(1 for a in cerr if a["gano"]),
            "perdidas": sum(1 for a in cerr if not a["gano"]),
            "dias_con_10": sum(1 for v in dias.values() if v >= 10), "dias": n_dias,
            "prom_diario": round(len(r["apuestas"]) / max(1, n_dias), 1),
            "peor_caida_pct": round(100 * caida, 1)}


ESCENARIOS = [("Sin costo (precio de pantalla)", 0.0), ("Costo 0.5 centavos", 0.005), ("Costo 1 centavo", 0.01)]


def main():
    import pickle
    import statistics
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    from . import api
    ms = pickle.load(open(".superpowers/mercados30.pkl", "rb"))
    series = {}
    for m in ms:
        try:
            series[m.id] = api.bajar_serie(m.token_si, bucket=3600)
        except api.ApiError:
            pass
    t_ini = int(datetime(2026, 11, 13, tzinfo=timezone.utc).timestamp())
    t_fin = int(datetime(2026, 12, 13, tzinfo=timezone.utc).timestamp())
    capital = 500.0
    wb = Workbook()
    hoja = wb.active
    hoja.title = "Resumen"
    hoja.append(["Simulación: favorito que paga 2–3 %, cierra en ≤ 24 h, 20 % del capital por apuesta, "
                 "13-nov a 13-dic-2026, capital inicial 500 USD. Solo papel."])
    hoja.append([])
    hoja.append(["Escenario", "Capital final (corrida base)", "Rendimiento %", "Apuestas", "Ganadas",
                 "Perdidas", "Días con ≥10 apuestas", "Promedio diario", "Peor caída %",
                 "Mediana de 100 órdenes al azar", "Peor de 100", "Mejor de 100", "% de órdenes que pierden"])
    for c in hoja[3]:
        c.font = Font(bold=True)
        c.fill = PatternFill("solid", fgColor="FCD116")
    base = None
    for nombre, costo in ESCENARIOS:
        r = simular(ms, series, t_ini, t_fin, capital=capital, costo=costo, semilla=0)
        s = resumen(r, capital, t_ini, t_fin)
        finales = [simular(ms, series, t_ini, t_fin, capital=capital, costo=costo, semilla=k)["capital_final"]
                   for k in range(1, 101)]
        hoja.append([nombre, s["capital_final"], s["rend_pct"], s["apuestas"], s["ganadas"], s["perdidas"],
                     f'{s["dias_con_10"]} de {s["dias"]}', s["prom_diario"], s["peor_caida_pct"],
                     round(statistics.median(finales), 2), round(min(finales), 2), round(max(finales), 2),
                     round(100 * sum(1 for f in finales if f < capital) / len(finales), 1)])
        print(nombre, s, "mediana", round(statistics.median(finales), 2), "min", round(min(finales), 2),
              "max", round(max(finales), 2), flush=True)
        if costo == 0.005:
            base = r
    h2 = wb.create_sheet("Apuestas (costo 0.5 c)")
    h2.append(["Fecha (UTC)", "Mercado", "Categoría", "Lado", "Precio", "Precio pagado", "Cierra", "Monto USD",
               "¿Ganó?", "Ganancia USD", "Capital después"])
    for c in h2[1]:
        c.font = Font(bold=True)
        c.fill = PatternFill("solid", fgColor="FCD116")
    for a in base["apuestas"]:
        h2.append([datetime.fromtimestamp(a["t"], timezone.utc).strftime("%Y-%m-%d %H:%M"), a["pregunta"],
                   a["categoria"], a["lado"], a["precio"], a["precio_compra"], a["cierra"][:16].replace("T", " "),
                   round(a["monto"], 2), "" if a["gano"] is None else ("Sí" if a["gano"] else "NO"),
                   None if a["pnl"] is None else round(a["pnl"], 2),
                   None if a.get("capital_despues") is None else round(a["capital_despues"], 2)])
        if a["gano"] is False:
            for c in h2[h2.max_row]:
                c.font = Font(color="C00000", bold=True)
    h3 = wb.create_sheet("Curva diaria (costo 0.5 c)")
    h3.append(["Día", "Capital"])
    for t, v in base["curva"]:
        if (t - t_ini) % 86400 == 0:
            h3.append([datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%d"), round(v, 2)])
    for h in (hoja, h2, h3):
        for col in h.columns:
            h.column_dimensions[col[0].column_letter].width = 14
    h2.column_dimensions["B"].width = 70
    wb.save("docs/simulacion_favoritos_2a3pct.xlsx")
    print("Excel: docs/simulacion_favoritos_2a3pct.xlsx")


if __name__ == "__main__":
    main()
