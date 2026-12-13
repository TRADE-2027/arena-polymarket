import json
from datetime import datetime, timedelta, timezone
import pytest
from arena import analista_bots as ab

T0 = datetime(2026, 12, 13, 14, tzinfo=timezone.utc)


@pytest.fixture
def rutas(tmp_path, monkeypatch):
    monkeypatch.setattr(ab, "DIR", tmp_path / "analisis")
    monkeypatch.setattr(ab, "RUTA", tmp_path / "estado.json")
    monkeypatch.setattr(ab, "RUTA_PANEL", tmp_path / "panel.json")
    (tmp_path / "analisis").mkdir()
    return tmp_path


def fila(mid, precio=0.25, prob=0.45, conf="media", senal=True, tasa=0.0):
    dif = prob - precio
    return {"mercado_id": mid, "pregunta": f"¿{mid}?", "url": "u", "precio_si": precio, "prob_si": prob,
            "confianza": conf, "diferencia": dif, "senal": senal, "lado": ("SI" if dif > 0 else "NO") if senal else None,
            "tasa": tasa, "razon": "r", "fuentes_detalle": []}


def analisis(rutas, t, filas):
    (ab.DIR / f"{t.strftime('%Y-%m-%d-%H%M')}.json").write_text(
        json.dumps({"creado": t.isoformat(), "analisis": filas, "alertas": []}), encoding="utf-8")


def raw(p, closed=False, precios=None):
    return {"id": "x", "question": "q", "closed": closed, "active": not closed, "clobTokenIds": '["s","n"]',
            "outcomePrices": precios or f'["{p}", "{1 - p:.4f}"]', "bestBid": None if closed else p - 0.005,
            "bestAsk": None if closed else p + 0.005, "endDate": "2027-01-31T00:00:00Z", "events": [{"id": "e"}]}


class Fuente:
    def __init__(self, mercados):
        self.m = mercados

    def mercado(self, mid):
        return self.m[mid]


def test_bots_abren_senal(rutas):
    analisis(rutas, T0, [fila("a"), fila("b", conf="alta"), fila("c", senal=False), fila("d", tasa=0.05)])
    est = ab.paso(T0 + timedelta(minutes=30), Fuente({k: raw(0.25) for k in "abcd"}))
    pos = est["libro"]["posiciones"]
    assert set(pos) == {"a", "b", "d"}
    assert abs(pos["a"]["monto"] - 25.0) < 1e-9 and abs(pos["b"]["monto"] - 50.0) < 1e-6
    assert abs(pos["a"]["entrada"] - (0.25 + 0.005)) < 1e-9
    assert abs(pos["d"]["entrada"] - (0.25 + 0.05 * 0.25 * 0.75 + 0.005)) < 1e-9
    assert set(est["seguimiento"]) == {"a", "b", "c", "d"}          # se miden todos los análisis


def test_bots_no_repiten_el_mismo_analisis(rutas):
    analisis(rutas, T0, [fila("a")])
    f = Fuente({"a": raw(0.25)})
    ab.paso(T0 + timedelta(minutes=30), f)
    est = ab.paso(T0 + timedelta(hours=1, minutes=30), f)
    assert len(est["libro"]["posiciones"]) == 1 and len(est["seguimiento"]["a"]) == 1


def test_bots_ignoran_analisis_viejo(rutas):
    analisis(rutas, T0, [fila("a")])
    est = ab.paso(T0 + timedelta(hours=30), Fuente({"a": raw(0.25)}))
    assert est["libro"]["posiciones"] == {}


def test_bots_cierran_al_resolver(rutas):
    analisis(rutas, T0, [fila("a")])
    ab.paso(T0 + timedelta(minutes=30), Fuente({"a": raw(0.25)}))
    est = ab.paso(T0 + timedelta(days=2), Fuente({"a": raw(1.0, closed=True, precios='["1", "0"]')}))
    c = est["libro"]["cerradas"][0]
    assert est["libro"]["posiciones"] == {} and c["motivo"] == "resolucion" and c["pnl"] > 0


def test_bots_pago_50_50(rutas):
    analisis(rutas, T0, [fila("a")])
    ab.paso(T0 + timedelta(minutes=30), Fuente({"a": raw(0.25)}))
    est = ab.paso(T0 + timedelta(days=2), Fuente({"a": raw(0.5, closed=True, precios='["0.5", "0.5"]')}))
    c = est["libro"]["cerradas"][0]
    assert abs(c["cobro"] - c["acciones"] * 0.5) < 1e-3 and c["salida"] == 0.5


def test_bots_cierran_si_estimacion_cruza(rutas):
    analisis(rutas, T0, [fila("a", precio=0.25, prob=0.45)])
    ab.paso(T0 + timedelta(minutes=30), Fuente({"a": raw(0.25)}))
    t1 = T0 + timedelta(hours=12)
    analisis(rutas, t1, [fila("a", precio=0.40, prob=0.35, senal=False)])     # ahora cree que vale menos
    est = ab.paso(t1 + timedelta(minutes=30), Fuente({"a": raw(0.40)}))
    assert est["libro"]["posiciones"] == {} and est["libro"]["cerradas"][0]["motivo"] == "estimacion_cruzo"


def test_mov_24h(rutas):
    analisis(rutas, T0, [fila("a", precio=0.25, prob=0.45), fila("b", precio=0.25, prob=0.45)])
    ab.paso(T0 + timedelta(minutes=30), Fuente({"a": raw(0.25), "b": raw(0.25)}))
    est = ab.paso(T0 + timedelta(hours=25), Fuente({"a": raw(0.33), "b": raw(0.20)}))
    assert est["seguimiento"]["a"][0]["mov_24h"] is True and est["seguimiento"]["b"][0]["mov_24h"] is False
    assert est["seguimiento"]["a"][0]["mov_7d"] is None


def test_brier(rutas):
    analisis(rutas, T0, [fila("a", precio=0.6, prob=0.8, senal=False)])
    ab.paso(T0 + timedelta(minutes=30), Fuente({"a": raw(0.6)}))
    est = ab.paso(T0 + timedelta(days=3), Fuente({"a": raw(1.0, closed=True, precios='["1", "0"]')}))
    b = est["brier"][0]
    assert abs(b["b_analista"] - 0.04) < 1e-9 and abs(b["b_mercado"] - 0.16) < 1e-9
    assert "a" not in est["seguimiento"]


def test_control_azar_mismo_tamano(rutas):
    analisis(rutas, T0, [fila(m) for m in "abcdef"])
    est = ab.paso(T0 + timedelta(minutes=30), Fuente({m: raw(0.25) for m in "abcdef"}))
    assert len(est["azar"]) == ab.N_AZAR
    lados = set()
    for lib in est["azar"]:
        assert len(lib["posiciones"]) == 6
        assert all(abs(p["monto"] - 25.0) < 1e-9 for p in lib["posiciones"].values())
        lados |= {p["lado"] for p in lib["posiciones"].values()}
    assert lados == {"SI", "NO"}
