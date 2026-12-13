import json
import random
import pytest
from arena.historial import correr_historial
from arena import salida
from tests.helpers import mercado, serie, H

D = 24 * H


def lote(n=10):
    ms, ss = [], {}
    rng = random.Random(0)
    for i in range(n):
        ini = i * 6 * D
        fin = ini + 20 * D
        m = mercado(id=f"m{i}", fin_t=fin, resuelto=rng.random() < 0.5, vol=500000)
        p = 0.5
        pts = []
        for k in range(20 * 8):
            p = min(0.97, max(0.03, p + rng.uniform(-0.04, 0.04)))
            pts.append(p)
        ms.append(m)
        ss[m.id] = serie(*pts, t0=ini)
    return ms, ss


def test_historial_con_fixture(monkeypatch):
    monkeypatch.setattr("arena.suerte._pnls_aleatorios", lambda *a, **k: [0.0] * 100)
    ms, ss = lote()
    t_fin = max(m.fin.timestamp() for m in ms)
    est = correr_historial(ms, ss, 0, int(t_fin), generacion_dias=15, rng=random.Random(1))
    for k in ("actualizado", "fase", "aviso_sesgos", "bots", "cementerio", "senales", "graduacion", "arbol", "aprobados"):
        assert k in est
    assert est["fase"] == "historial" and est["graduacion"]["fecha"] == "2027-01-02"
    assert len(est["aviso_sesgos"]) == 2
    for b in est["bots"]:
        assert b["curva"][0][1] == pytest.approx(500, abs=60)   # el examen arranca en 500
        assert b["suerte"]["color"] in ("gris", "rojo", "amarillo", "verde")
    ids_arbol = {a["id"] for a in est["arbol"]}
    assert {b["id"] for b in est["bots"]} <= ids_arbol
    assert {c["id"] for c in est["cementerio"]} <= ids_arbol


def test_escritura_atomica(tmp_path):
    ruta = tmp_path / "estado.json"
    salida.escribir_estado({"a": 1}, ruta)
    assert json.loads(ruta.read_text(encoding="utf-8")) == {"a": 1}
    assert not list(tmp_path.glob("*.tmp"))


def test_bitacora_xlsx(tmp_path):
    ruta = tmp_path / "b.xlsx"
    salida.escribir_bitacora([{"bot": "x", "fase": "examen", "mercado": "¿m?", "lado": "SI", "entrada": 0.5,
                               "salida": 1.0, "monto": 10, "pnl": 9.2, "motivo": "resolucion",
                               "abre": "2025-01-01", "cierra": "2025-01-02"}], ruta)
    import openpyxl
    ws = openpyxl.load_workbook(ruta).active
    assert ws["A1"].value == "Bot" and ws["A2"].value == "x"


def test_periodos_ganados_por_curva():
    from arena.historial import periodos_ganados
    curva = [(0, 500), (10, 520), (20, 510), (30, 530)]
    assert periodos_ganados(curva, 0, 30) == 2       # +20, -10, +20


def test_costo_doble_cuesta_mas():
    from arena.simulador import Bot, correr, valor
    ms, ss = lote(4)
    b = Bot("f", "favorito", {"tam_pct": 0.1, "max_abiertas": 5, "tomar_ganancia": 0.1, "cortar_perdida": 0.1,
                               "horas_max": 48, "p_min": 0.3, "p_max": 0.97}, [], 0, "")
    t_fin = int(max(m.fin.timestamp() for m in ms))
    normal = valor(correr([b], ms, ss, 0, t_fin)["f"])
    doble = valor(correr([b], ms, ss, 0, t_fin, costo=0.04)["f"])
    assert doble < normal


def test_aprobar_exige_todo(monkeypatch):
    from arena.historial import aprueba
    ok = {"pnl": 30, "color": "verde"}
    assert aprueba(ok, vivo=True, pnl_doble=5, ganados=2)
    assert not aprueba(ok, vivo=True, pnl_doble=-1, ganados=3)
    assert not aprueba(ok, vivo=True, pnl_doble=5, ganados=1)
    assert not aprueba({"pnl": 30, "color": "amarillo"}, vivo=True, pnl_doble=5, ganados=3)
