import json
from datetime import datetime, timezone
import pytest
from arena import analista as an

AHORA = datetime(2026, 12, 13, 14, tzinfo=timezone.utc)


def item(id, p=0.25, vol=50000, n_noticias=3):
    return {"mercado_id": id, "evento": "e" + id, "pregunta": f"¿{id}?", "reglas": "", "precio_si": p,
            "bid": p - 0.01, "ask": p + 0.01, "volumen24h": vol, "fin": "2027-01-31T00:00:00+00:00", "tasa": 0.0,
            "url": "https://polymarket.com/event/x",
            "noticias": [{"titulo": f"t{i}", "fuente": f"F{i}", "hora_iso": "2026-12-13T10:00:00+00:00",
                          "url": f"https://n/{i}"} for i in range(n_noticias)]}


class Fuente:
    def __init__(self, items):
        self.items = items

    def universo(self, ahora):
        return [{k: v for k, v in it.items() if k != "noticias"} for it in self.items]

    def noticias(self, it, ahora):
        return next(x["noticias"] for x in self.items if x["mercado_id"] == it["mercado_id"])


@pytest.fixture
def carpeta(tmp_path, monkeypatch):
    monkeypatch.setattr(an, "DIR", tmp_path / "analisis")
    monkeypatch.setattr(an, "PANEL", tmp_path / "analista_hoy.json")
    return tmp_path


def est(filas, carpeta):
    r = carpeta / "estimaciones.json"
    r.write_text(json.dumps({"mercados": filas}), encoding="utf-8")
    return r


def fila(id, prob, conf="media", fuentes=(0, 1), razon="porque sí"):
    return {"mercado_id": id, "prob_si": prob, "confianza": conf, "fuentes": list(fuentes), "razon": razon,
            "noticia_nueva": "algo"}


def test_preparar_salta_sin_noticias(carpeta):
    r = an.preparar(AHORA, Fuente([item("a"), item("b", n_noticias=0)]))
    d = json.loads(r.read_text(encoding="utf-8"))
    assert [m["mercado_id"] for m in d["mercados"]] == ["a"] and len(d["mercados"][0]["noticias"]) == 3


def test_cerrar_marca_senal_y_lado(carpeta):
    an.preparar(AHORA, Fuente([item("a", p=0.25)]))
    out = an.cerrar(est([fila("a", 0.45)], carpeta), AHORA)
    a = out["analisis"][0]
    assert a["senal"] and a["lado"] == "SI" and abs(a["diferencia"] - 0.20) < 1e-9 and not a["muy_buena"]
    assert out["alertas"] == [] and an.PANEL.exists()
    assert list(an.DIR.glob("2026-12-13-1400.json"))


def test_cerrar_senal_no(carpeta):
    an.preparar(AHORA, Fuente([item("a", p=0.70)]))
    a = an.cerrar(est([fila("a", 0.50)], carpeta), AHORA)["analisis"][0]
    assert a["senal"] and a["lado"] == "NO"


def test_sin_senal_si_confianza_baja_o_poca_diferencia(carpeta):
    an.preparar(AHORA, Fuente([item("a", p=0.25), item("b", p=0.25)]))
    out = an.cerrar(est([fila("a", 0.60, conf="baja"), fila("b", 0.33)], carpeta), AHORA)
    assert [x["senal"] for x in out["analisis"]] == [False, False]


def test_cerrar_muy_buena(carpeta):
    an.preparar(AHORA, Fuente([item("a", p=0.25), item("b", p=0.25), item("c", p=0.25, vol=5000)]))
    out = an.cerrar(est([fila("a", 0.50, conf="alta"), fila("b", 0.50, conf="alta", fuentes=(0,)),
                         fila("c", 0.50, conf="alta")], carpeta), AHORA)
    assert [x["mercado_id"] for x in out["alertas"]] == ["a"]
    al = out["alertas"][0]
    assert {"pregunta", "precio_si", "prob_si", "lado", "razon", "url", "fuentes_detalle"} <= set(al)


def test_cerrar_rechaza_filas_malas(carpeta):
    an.preparar(AHORA, Fuente([item("a"), item("b"), item("c")]))
    malas = [fila("a", 1.4), fila("zz", 0.5), {"mercado_id": "b", "prob_si": 0.5, "confianza": "media"},
             fila("c", 0.40)]
    out = an.cerrar(est(malas, carpeta), AHORA)
    assert [x["mercado_id"] for x in out["analisis"]] == ["c"]
    assert {r["mercado_id"] for r in out["rechazados"]} == {"a", "zz", "b"}
