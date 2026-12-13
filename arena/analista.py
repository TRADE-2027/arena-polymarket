"""Analista de noticias: paquete de entrada y cierre del análisis.

Flujo de cada corrida (tarea programada de Claude Code en la compu de Patrick, 8:00 y 20:00):
  python -m arena.analista preparar          → data/analisis/pendiente.json (mercados + noticias)
  (Claude lee el paquete y escribe data/analisis/estimaciones.json)
  python -m arena.analista cerrar data/analisis/estimaciones.json
                                             → data/analisis/AAAA-MM-DD-HHMM.json y panel/analista_hoy.json

Formato de estimaciones.json:
  {"mercados": [{"mercado_id": "...", "prob_si": 0.0-1.0, "confianza": "baja|media|alta",
                 "fuentes": [índices de noticias usadas], "razon": "...", "noticia_nueva": "..."}]}

Todo es papel: las señales son de un simulador; Patrick decide.
"""
import argparse
import json
import time
from datetime import datetime, timezone
from pathlib import Path

from . import api, noticias

DIR = Path("data/analisis")
PANEL = Path("panel/analista_hoy.json")
UMBRAL = 0.10
UMBRAL_MUY = 0.20
VOL_MUY = 10000
CONFIANZAS = ("baja", "media", "alta")


class FuenteReal:
    """Datos públicos: Gamma (mercados) y Google News (noticias). Sin claves."""

    def universo(self, ahora):
        eventos = []
        for offset in (0, 100, 200):
            eventos += api._get(None, api.EVENTOS, {"closed": "false", "limit": 100, "offset": offset,
                                                    "order": "volume24hr", "ascending": "false"}) or []
        return noticias.universo(eventos, ahora)

    def noticias(self, it, ahora):
        time.sleep(1)                       # cortesía con Google News
        return noticias.buscar_noticias(noticias.consulta_de(it["pregunta"]), ahora)


def _escribir(ruta: Path, datos):
    ruta.parent.mkdir(parents=True, exist_ok=True)
    tmp = ruta.with_suffix(".tmp")
    tmp.write_text(json.dumps(datos, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(ruta)


def preparar(ahora: datetime | None = None, fuente=None) -> Path:
    ahora = ahora or datetime.now(timezone.utc)
    fuente = fuente or FuenteReal()
    mercados = []
    for it in fuente.universo(ahora):
        ns = fuente.noticias(it, ahora)
        if ns:
            mercados.append({**it, "noticias": ns})
    ruta = DIR / "pendiente.json"
    _escribir(ruta, {"creado": ahora.isoformat(), "mercados": mercados})
    return ruta


def _valida(f: dict, base: dict | None) -> str | None:
    if base is None:
        return "mercado_id desconocido"
    p = f.get("prob_si")
    if not isinstance(p, (int, float)) or isinstance(p, bool) or not 0.0 <= p <= 1.0:
        return "prob_si fuera de 0–1"
    if f.get("confianza") not in CONFIANZAS:
        return "confianza inválida"
    if not str(f.get("razon") or "").strip():
        return "falta razon"
    fs = f.get("fuentes")
    if not isinstance(fs, list) or not all(isinstance(i, int) and 0 <= i < len(base["noticias"]) for i in fs):
        return "fuentes inválidas"
    return None


def cerrar(ruta_estimaciones: Path, ahora: datetime | None = None) -> dict:
    ahora = ahora or datetime.now(timezone.utc)
    paquete = json.loads((DIR / "pendiente.json").read_text(encoding="utf-8"))
    por_id = {m["mercado_id"]: m for m in paquete["mercados"]}
    try:
        filas = json.loads(Path(ruta_estimaciones).read_text(encoding="utf-8")).get("mercados") or []
    except (OSError, json.JSONDecodeError) as e:
        filas, error = [], str(e)
    else:
        error = None
    analisis, rechazados, alertas = [], [], []
    for f in filas:
        f = f if isinstance(f, dict) else {}
        mid = str(f.get("mercado_id"))
        base = por_id.get(mid)
        motivo = _valida(f, base)
        if motivo:
            rechazados.append({"mercado_id": mid, "motivo": motivo})
            continue
        precio = base["precio_si"]
        prob = float(f["prob_si"])
        dif = prob - precio
        senal = abs(dif) > UMBRAL + 1e-12 and f["confianza"] != "baja"
        usadas = [base["noticias"][i] for i in f["fuentes"]]
        distintas = len({u["fuente"] for u in usadas if u.get("fuente")})
        muy = (senal and abs(dif) >= UMBRAL_MUY - 1e-12 and f["confianza"] == "alta" and distintas >= 2
               and base["volumen24h"] >= VOL_MUY)
        fila = {"mercado_id": mid, "evento": base["evento"], "pregunta": base["pregunta"], "url": base["url"],
                "precio_si": precio, "bid": base["bid"], "ask": base["ask"], "tasa": base["tasa"],
                "volumen24h": base["volumen24h"], "fin": base["fin"], "prob_si": prob,
                "confianza": f["confianza"], "diferencia": round(dif, 4), "senal": senal,
                "lado": ("SI" if dif > 0 else "NO") if senal else None, "muy_buena": muy,
                "razon": str(f["razon"]).strip(), "noticia_nueva": str(f.get("noticia_nueva") or "").strip(),
                "fuentes_detalle": usadas}
        analisis.append(fila)
        if muy:
            alertas.append(fila)
    out = {"creado": ahora.isoformat(), "paquete": paquete["creado"], "analisis": analisis,
           "alertas": alertas, "rechazados": rechazados, "aviso": "Señales de un simulador en papel. Patrick decide."}
    if error:
        out["error"] = error
    _escribir(DIR / f"{ahora.strftime('%Y-%m-%d-%H%M')}.json", out)
    _escribir(PANEL, out)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description="Analista de noticias (papel)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("preparar")
    c = sub.add_parser("cerrar")
    c.add_argument("archivo")
    a = ap.parse_args(argv)
    if a.cmd == "preparar":
        r = preparar()
        n = len(json.loads(r.read_text(encoding="utf-8"))["mercados"])
        print(f"Paquete listo: {r} ({n} mercados con noticias)")
    else:
        out = cerrar(Path(a.archivo))
        print(f"Análisis: {len(out['analisis'])} mercados, {sum(x['senal'] for x in out['analisis'])} señales, "
              f"{len(out['alertas'])} muy buenas, {len(out['rechazados'])} rechazados")
        for al in out["alertas"]:
            print(f"  ★ {al['pregunta']} — precio {al['precio_si']:.2f}, estimación {al['prob_si']:.2f} ({al['lado']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
