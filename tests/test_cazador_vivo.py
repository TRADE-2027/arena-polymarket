import json
from datetime import datetime, timedelta, timezone
import pytest
from arena import cazador_vivo as cv
from arena import api

AHORA = datetime(2026, 12, 14, 12, tzinfo=timezone.utc)
P = {"tam_pct": 0.1, "max_abiertas": 10, "tomar_ganancia": 5.0, "cortar_perdida": 0.99, "horas_max": 2000,
     "p_min": 0.90, "p_max": 0.99, "min_horas_desde_fin": 0.0, "horas_max_desde_fin": 6.0}


@pytest.fixture
def rutas(tmp_path, monkeypatch):
    monkeypatch.setattr(cv, "RUTA_HIST", tmp_path / "hist.json")
    monkeypatch.setattr(cv, "RUTA", tmp_path / "vivo.json")
    monkeypatch.setattr(cv, "RUTA_PANEL", tmp_path / "panel.json")
    return tmp_path


def hist(aprobados):
    bots = [{"id": f"c{i}", "familia": "cazador_final", "generacion": 1, "padres": [], "nacido": "",
             "params": P, "valor": 520 - i} for i in range(5)]
    return {"bots": bots, "aprobados": aprobados}


def mraw(id, p, closed=False, precios=None):
    return {"id": id, "question": f"¿{id}?", "closed": closed, "active": not closed,
            "clobTokenIds": f'["s{id}", "n{id}"]', "endDate": "2026-12-14T08:00:00Z",
            "outcomePrices": precios or f'["{p}", "{1 - p:.3f}"]', "bestBid": p - 0.005, "bestAsk": p + 0.005,
            "volumeNum": 10**8, "events": [{"id": "e1"}]}


class FuenteFalsa:
    def __init__(self, eventos=(), mercados=None, sumas=(), falla=()):
        self.eventos, self.mercados, self.sumas, self.falla = list(eventos), mercados or {}, list(sumas), set(falla)

    def eventos_terminados(self, ahora):
        return self.eventos

    def mercados_vencidos(self, ahora):
        return []

    def eventos_sumas(self, ahora):
        return self.sumas

    def mercado(self, mid):
        if mid in self.falla:
            raise api.ApiError("caída")
        return self.mercados[mid]


def evento(fin, ms):
    return {"id": "e1", "finishedTimestamp": fin.isoformat().replace("+00:00", "Z"), "ended": True, "markets": ms}


def test_iniciar_sin_aprobados_toma_3(rutas):
    cv.RUTA_HIST.write_text(json.dumps(hist([])), encoding="utf-8")
    est = cv.iniciar(AHORA)
    assert [b["id"] for b in est["bots"]] == ["c0", "c1", "c2"]
    assert all("en prueba" in b["etiqueta"] for b in est["bots"]) and len(est["azar"]) == cv.N_AZAR


def test_paso_entra_tras_el_final_y_liquida(rutas):
    cv.RUTA_HIST.write_text(json.dumps(hist(["c0"])), encoding="utf-8")
    cv.iniciar(AHORA)
    f = FuenteFalsa(eventos=[evento(AHORA - timedelta(hours=2), [mraw("m1", 0.96)])])
    est = cv.paso(AHORA, f)
    lib = est["libros"]["c0"]
    assert "m1" in lib["posiciones"] and lib["posiciones"]["m1"]["lado"] == "SI"
    assert any(s["bot"] == "c0" and s["accion"] == "COMPRAR" for s in est["senales"])
    # una hora después, el mercado ya no está en el universo y Polymarket lo cerró: gana el SÍ
    f2 = FuenteFalsa(mercados={"m1": mraw("m1", 1.0, closed=True, precios='["1", "0"]')})
    est = cv.paso(AHORA + timedelta(hours=1), f2)
    lib = est["libros"]["c0"]
    assert not lib["posiciones"] and lib["cerradas"][0]["salida"] == 1.0 and lib["cerradas"][0]["pnl"] > 0
    panel = json.loads(cv.RUTA_PANEL.read_text(encoding="utf-8"))
    assert panel["bots"][0]["cerradas"] == 1


def test_no_entra_si_el_partido_no_ha_terminado_o_es_viejo(rutas):
    cv.RUTA_HIST.write_text(json.dumps(hist(["c0"])), encoding="utf-8")
    cv.iniciar(AHORA)
    f = FuenteFalsa(eventos=[evento(AHORA + timedelta(hours=1), [mraw("m1", 0.96)]),
                             evento(AHORA - timedelta(hours=30), [mraw("m2", 0.96)])])
    est = cv.paso(AHORA, f)
    assert est["libros"]["c0"]["posiciones"] == {}


def test_falla_mercado_retenido_no_rompe_ni_inventa(rutas):
    cv.RUTA_HIST.write_text(json.dumps(hist(["c0"])), encoding="utf-8")
    cv.iniciar(AHORA)
    cv.paso(AHORA, FuenteFalsa(eventos=[evento(AHORA - timedelta(hours=2), [mraw("m1", 0.96)])]))
    est = cv.paso(AHORA + timedelta(hours=1), FuenteFalsa(falla={"m1"}))
    assert "m1" in est["libros"]["c0"]["posiciones"] and est["libros"]["c0"]["cerradas"] == []


def test_radar_abre_canasta_en_paso(rutas):
    cv.RUTA_HIST.write_text(json.dumps(hist(["c0"])), encoding="utf-8")
    cv.iniciar(AHORA)
    ms = [{**mraw(x, 0.3), "bestAsk": 0.30, "bestBid": 0.28, "feesEnabled": False} for x in "abc"]
    ev = {"id": "e9", "title": "¿Quién?", "negRisk": True, "negRiskAugmented": False,
          "endDate": (AHORA + timedelta(days=3)).isoformat().replace("+00:00", "Z"), "markets": ms}
    est = cv.paso(AHORA, FuenteFalsa(sumas=[ev]))
    assert len(est["radar"]["abiertas"]) == 1 and est["radar"]["abiertas"][0]["tipo"] == "canasta_si"


def test_paso_sin_iniciar_sale_limpio(rutas, capsys):
    assert cv.main(["--paso"]) == 0
    assert "todavía no" in capsys.readouterr().out


def test_suerte_hijo_compara_desde_su_nacimiento():
    from arena.simulador import Libro
    viejo = Libro(); viejo.efectivo = 600.0; viejo.curva = [(0, 500.0), (100, 600.0)]
    hijo = Libro(); hijo.efectivo = 510.0; hijo.curva = [(100, 500.0), (200, 510.0)]
    s = cv._suerte(hijo, {"a": viejo})
    assert s["le_gano_a"] == 1                         # el azar no ganó nada desde t=100
