import json
from datetime import datetime, timezone
import pytest
from arena import en_vivo
from arena.api import ApiError
from tests.helpers import mercado, serie, H


def ts(y, m, d):
    return datetime(y, m, d, tzinfo=timezone.utc)


def historial(aprobados):
    bots = [{"id": f"b{i}", "familia": "favorito", "generacion": 1, "padres": [], "nacido": "",
             "params": {"tam_pct": 0.1, "max_abiertas": 5, "tomar_ganancia": 0.5, "cortar_perdida": 0.5,
                        "horas_max": 500, "p_min": 0.45, "p_max": 0.97}, "valor": 600 - i * 20}
            for i in range(8)]
    return {"bots": bots, "aprobados": aprobados, "arbol": [], "cementerio": []}


class ApiFalsa:
    def __init__(self, mercados, falla=False):
        self.mercados = mercados
        self.falla = falla
        self.cerrados = {}

    def bajar_mercados(self, *a, **k):
        if self.falla:
            raise ApiError("caída")
        return self.mercados

    def bajar_serie(self, token, usar_cache=True, intervalo="max", sesion=None):
        return serie(0.5, 0.6, 0.7, t0=int(ts(2026, 12, 14).timestamp()) - 6 * H)

    def bajar_mercado(self, mid, sesion=None):
        return self.cerrados.get(mid)


@pytest.fixture
def rutas(tmp_path, monkeypatch):
    monkeypatch.setattr(en_vivo, "RUTA_HIST", tmp_path / "hist.json")
    monkeypatch.setattr(en_vivo, "RUTA_VIVO", tmp_path / "vivo.json")
    monkeypatch.setattr(en_vivo, "RUTA_PANEL", tmp_path / "estado.json")
    monkeypatch.setattr(en_vivo, "RUTA_BITACORA", tmp_path / "bitacora.xlsx")
    return tmp_path


def test_iniciar_toma_aprobados(rutas):
    en_vivo.RUTA_HIST.write_text(json.dumps(historial(["b2", "b5"])), encoding="utf-8")
    est = en_vivo.iniciar(ahora=ts(2026, 12, 14))
    assert [b["id"] for b in est["bots"]] == ["b2", "b5"]
    assert all(l["efectivo"] == 500 for l in est["libros"].values())


def test_iniciar_sin_aprobados_marca_en_prueba(rutas):
    en_vivo.RUTA_HIST.write_text(json.dumps(historial([])), encoding="utf-8")
    est = en_vivo.iniciar(ahora=ts(2026, 12, 14))
    assert len(est["bots"]) == 5
    assert all("no aprobó" in b["etiqueta"] for b in est["bots"])


def test_paso_no_escribe_si_api_falla(rutas):
    en_vivo.RUTA_HIST.write_text(json.dumps(historial(["b1"])), encoding="utf-8")
    en_vivo.iniciar(ahora=ts(2026, 12, 14))
    antes = en_vivo.RUTA_VIVO.read_text(encoding="utf-8")
    with pytest.raises(ApiError):
        en_vivo.paso_vivo(ahora=ts(2026, 12, 14), fuente=ApiFalsa([], falla=True))
    assert en_vivo.RUTA_VIVO.read_text(encoding="utf-8") == antes
    assert not en_vivo.RUTA_PANEL.exists()


def test_paso_registra_senales_y_panel(rutas):
    en_vivo.RUTA_HIST.write_text(json.dumps(historial(["b1"])), encoding="utf-8")
    en_vivo.iniciar(ahora=ts(2026, 12, 14))
    m = mercado(id="x1", fin_t=int(ts(2026, 12, 30).timestamp()), resuelto=None, vol=10**7)
    en_vivo.paso_vivo(ahora=ts(2026, 12, 14), fuente=ApiFalsa([m]))
    panel = json.loads(en_vivo.RUTA_PANEL.read_text(encoding="utf-8"))
    assert panel["fase"] == "en_vivo"
    assert any(s["accion"] == "COMPRAR" and s["bot"] == "b1" for s in panel["senales"])
    assert panel["bots"][0]["suerte"]["de"] == en_vivo.N_AZAR


def test_liquida_mercado_que_ya_cerro(rutas):
    en_vivo.RUTA_HIST.write_text(json.dumps(historial(["b1"])), encoding="utf-8")
    en_vivo.iniciar(ahora=ts(2026, 12, 14))
    m = mercado(id="x1", fin_t=int(ts(2026, 12, 30).timestamp()), resuelto=None, vol=10**7)
    f = ApiFalsa([m])
    en_vivo.paso_vivo(ahora=ts(2026, 12, 14), fuente=f)
    f.mercados = []
    f.cerrados["x1"] = mercado(id="x1", fin_t=int(ts(2026, 12, 15).timestamp()), resuelto=True, vol=10**7)
    est = en_vivo.paso_vivo(ahora=ts(2026, 12, 16), fuente=f)
    lib = est["libros"]["b1"]
    assert not lib["posiciones"] and lib["cerradas"][0]["motivo"] == "resolucion"


def test_graduacion_solo_desde_2_enero(rutas):
    en_vivo.RUTA_HIST.write_text(json.dumps(historial(["b1"])), encoding="utf-8")
    en_vivo.iniciar(ahora=ts(2026, 12, 14))
    est = en_vivo.paso_vivo(ahora=ts(2027, 1, 1), fuente=ApiFalsa([]))
    assert est["graduacion"]["resultado"] is None
    est = en_vivo.paso_vivo(ahora=ts(2027, 1, 2), fuente=ApiFalsa([]))
    assert est["graduacion"]["resultado"] is not None


def test_sin_datos_suficientes():
    r = en_vivo.decidir_graduacion({"pnl": 50, "color": "gris", "n_cerradas": 12}, vivo=True)
    assert r[0] == "sin datos suficientes"
    assert en_vivo.decidir_graduacion({"pnl": 50, "color": "verde", "n_cerradas": 31}, vivo=True)[0] == "GRADUADO"
    assert en_vivo.decidir_graduacion({"pnl": -5, "color": "verde", "n_cerradas": 31}, vivo=True)[0] == "no se gradúa"


def test_vencido_sin_resolver_no_se_liquida(rutas):
    en_vivo.RUTA_HIST.write_text(json.dumps(historial(["b1"])), encoding="utf-8")
    en_vivo.iniciar(ahora=ts(2026, 12, 14))
    m = mercado(id="x1", fin_t=int(ts(2026, 12, 30).timestamp()), resuelto=None, vol=10**7)
    f = ApiFalsa([m])
    en_vivo.paso_vivo(ahora=ts(2026, 12, 14), fuente=f)
    f.mercados = []
    f.cerrados["x1"] = mercado(id="x1", fin_t=int(ts(2026, 12, 15).timestamp()), resuelto=None, vol=10**7)  # cerrado=False
    est = en_vivo.paso_vivo(ahora=ts(2026, 12, 16), fuente=f)
    assert "x1" in est["libros"]["b1"]["posiciones"]


def test_anulado_cerrado_se_liquida_al_ultimo_precio(rutas):
    from dataclasses import replace
    en_vivo.RUTA_HIST.write_text(json.dumps(historial(["b1"])), encoding="utf-8")
    en_vivo.iniciar(ahora=ts(2026, 12, 14))
    m = mercado(id="x1", fin_t=int(ts(2026, 12, 30).timestamp()), resuelto=None, vol=10**7)
    f = ApiFalsa([m])
    en_vivo.paso_vivo(ahora=ts(2026, 12, 14), fuente=f)
    f.mercados = []
    f.cerrados["x1"] = replace(m, cerrado=True)
    est = en_vivo.paso_vivo(ahora=ts(2026, 12, 16), fuente=f)
    assert not est["libros"]["b1"]["posiciones"]


def test_posicion_fuera_del_top_sigue_revisandose(rutas):
    en_vivo.RUTA_HIST.write_text(json.dumps(historial(["b1"])), encoding="utf-8")
    en_vivo.iniciar(ahora=ts(2026, 12, 14))
    m = mercado(id="x1", fin_t=int(ts(2026, 12, 30).timestamp()), resuelto=None, vol=10**7)
    f = ApiFalsa([m])
    en_vivo.paso_vivo(ahora=ts(2026, 12, 14), fuente=f)
    f.mercados = []                 # ya no está en el top
    f.cerrados["x1"] = m            # sigue abierto
    f.bajar_serie = lambda *a, **k: serie(0.5, 0.6, 0.7, 0.20, t0=int(ts(2026, 12, 16).timestamp()) - 9 * H)
    est = en_vivo.paso_vivo(ahora=ts(2026, 12, 16), fuente=f)
    lib = est["libros"]["b1"]
    assert not lib["posiciones"] and lib["cerradas"][0]["motivo"] != "resolucion"


def test_serie_mala_de_mercado_no_tenido_se_salta(rutas):
    en_vivo.RUTA_HIST.write_text(json.dumps(historial(["b1"])), encoding="utf-8")
    en_vivo.iniciar(ahora=ts(2026, 12, 14))
    bueno = mercado(id="x1", fin_t=int(ts(2026, 12, 30).timestamp()), resuelto=None, vol=10**7)
    malo = mercado(id="x2", fin_t=int(ts(2026, 12, 30).timestamp()), resuelto=None, vol=10**7)
    f = ApiFalsa([bueno, malo])
    orig = f.bajar_serie
    def serie_falla(token, **k):
        if token == "sx2":
            raise ApiError("400")
        return orig(token, **k)
    f.bajar_serie = serie_falla
    est = en_vivo.paso_vivo(ahora=ts(2026, 12, 14), fuente=f)
    assert "x1" in est["libros"]["b1"]["posiciones"]


def test_main_paso_sin_iniciar_sale_limpio(rutas, capsys):
    assert en_vivo.main(["--paso"]) == 0
    assert "todavía no" in capsys.readouterr().out.lower()


def test_universo_incluye_cortos_sin_duplicar(rutas):
    en_vivo.RUTA_HIST.write_text(json.dumps(historial(["b1"])), encoding="utf-8")
    en_vivo.iniciar(ahora=ts(2026, 12, 14))
    largo = mercado(id="L", fin_t=int(ts(2026, 12, 31).timestamp()), resuelto=None, vol=10**7)
    corto = mercado(id="C", fin_t=int(ts(2026, 12, 16).timestamp()), resuelto=None, vol=10**6)
    llamadas = []

    class Fuente(ApiFalsa):
        def bajar_mercados(self, cerrados, desde, hasta, *a, **k):
            llamadas.append((desde, hasta, k.get("orden")))
            return [largo, corto] if (hasta - desde).days > 7 else [corto]

    est = en_vivo.paso_vivo(ahora=ts(2026, 12, 14), fuente=Fuente([]))
    assert len(llamadas) == 2
    ids = [s["mercado_id"] for s in est["senales"] if s["bot"] == "b1" and s["accion"] == "COMPRAR"]
    assert len(ids) == len(set(ids))


def test_sumar_variedad_agrega_mejor_de_cada_familia(rutas):
    h = historial(["b1"])
    base = h["bots"][0]["params"]
    h["cementerio"] = [
        {"id": "imp-a", "familia": "impulso", "generacion": 1, "padres": [], "valor_final": 300, "params": {**base, "horas": 12, "salto": 0.1}},
        {"id": "imp-b", "familia": "impulso", "generacion": 2, "padres": ["imp-a"], "valor_final": 450, "params": {**base, "horas": 24, "salto": 0.1}},
        {"id": "fav-x", "familia": "favorito", "generacion": 0, "padres": [], "valor_final": 900, "params": base},
    ]
    en_vivo.RUTA_HIST.write_text(json.dumps(h), encoding="utf-8")
    en_vivo.iniciar(ahora=ts(2026, 12, 14))       # b1 es "favorito": esa familia ya está
    est = en_vivo.sumar_variedad()
    ids = [b["id"] for b in est["bots"]]
    assert ids == ["b1", "imp-b"]
    assert est["libros"]["imp-b"]["efectivo"] == 500
    assert "variedad" in est["bots"][1]["etiqueta"]
    assert en_vivo.sumar_variedad()["bots"] == est["bots"]   # no duplica si se corre dos veces


def test_sumar_entrenados_mejor_por_familia_que_aposto(rutas):
    h = historial(["b0"])
    en_vivo.RUTA_HIST.write_text(json.dumps(h), encoding="utf-8")
    en_vivo.iniciar(ahora=ts(2026, 12, 14))                 # en vivo: b0
    base = h["bots"][0]["params"]
    h["bots"] = [
        {**h["bots"][0]},                                    # ya está en vivo: no se repite
        {"id": "imp-1", "familia": "impulso", "generacion": 3, "padres": [], "params": base, "valor": 470,
         "suerte": {"n_cerradas": 40}},
        {"id": "imp-2", "familia": "impulso", "generacion": 3, "padres": [], "params": base, "valor": 450,
         "suerte": {"n_cerradas": 40}},
        {"id": "con-1", "familia": "contra_favorito", "generacion": 2, "padres": [], "params": base,
         "valor": 500, "suerte": {"n_cerradas": 0}},         # nunca apostó: no entra
    ]
    en_vivo.RUTA_HIST.write_text(json.dumps(h), encoding="utf-8")
    est = en_vivo.sumar_entrenados()
    assert [b["id"] for b in est["bots"]] == ["b0", "imp-1"]
    assert est["libros"]["imp-1"]["efectivo"] == 500
    assert "entrenado" in est["bots"][1]["etiqueta"]
    assert en_vivo.sumar_entrenados()["bots"] == est["bots"]
