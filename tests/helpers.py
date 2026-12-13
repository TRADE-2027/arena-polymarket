from datetime import datetime, timezone
from arena.modelos import Mercado, Punto

H = 3600


def mercado(id="m1", ev=None, fin_t=100 * H, resuelto=True, vol=100000.0):
    return Mercado(id=id, event_id=ev or "ev_" + id, pregunta="¿" + id + "?", token_si="s" + id,
                   token_no="n" + id, fin=datetime.fromtimestamp(fin_t, timezone.utc),
                   resuelto_si=resuelto, volumen=vol)


def serie(*precios, paso=3 * H, t0=0):
    return [Punto(t0 + i * paso, p) for i, p in enumerate(precios)]
