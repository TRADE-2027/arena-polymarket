"""Escribe el estado que lee el panel y la bitácora en Excel."""
import json
import os
from datetime import datetime, timezone
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill

AVISO_SESGOS = [
    "El lote se filtró por volumen final (sesgo conocido, igual para todos).",
    "En vivo hasta el 2-ene solo cierran mercados cortos o ventas anticipadas: favorece a bots de corto plazo.",
]

COLUMNAS = [("bot", "Bot"), ("fase", "Fase"), ("mercado", "Mercado"), ("lado", "Lado"),
            ("entrada", "Precio entrada"), ("salida", "Precio salida"), ("monto", "Monto USD"),
            ("pnl", "Ganancia USD"), ("motivo", "Motivo cierre"), ("abre", "Abre (UTC)"),
            ("cierra", "Cierra (UTC)")]


def iso(t: float) -> str:
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%d %H:%M")


def ahora_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def escribir_estado(estado: dict, ruta="panel/estado.json"):
    """Escritura atómica: nunca deja un archivo a medias."""
    ruta = Path(ruta)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    tmp = ruta.with_suffix(ruta.suffix + ".tmp")
    tmp.write_text(json.dumps(estado, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, ruta)


def filas_de_libro(bot_id: str, fase: str, libro) -> list[dict]:
    return [{"bot": bot_id, "fase": fase, "mercado": c.get("pregunta", c["mercado_id"]), "lado": c["lado"],
             "entrada": round(c["entrada"], 4), "salida": round(c["salida"], 4),
             "monto": round(c["monto"], 2), "pnl": round(c["pnl"], 2), "motivo": c["motivo"],
             "abre": iso(c["t_abre"]), "cierra": iso(c["t_cierra"])} for c in libro.cerradas]


def escribir_bitacora(filas: list[dict], ruta="panel/bitacora.xlsx"):
    ruta = Path(ruta)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    wb = Workbook()
    ws = wb.active
    ws.title = "Bitácora"
    ws.append([t for _, t in COLUMNAS])
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="111111")
    for f in filas:
        ws.append([f.get(k) for k, _ in COLUMNAS])
    for col, ancho in zip("ABCDEFGHIJK", (16, 10, 60, 6, 13, 13, 11, 13, 16, 17, 17)):
        ws.column_dimensions[col].width = ancho
    ws.freeze_panes = "A2"
    tmp = ruta.with_name(ruta.stem + "_tmp.xlsx")
    wb.save(tmp)
    os.replace(tmp, ruta)


def reducir_curva(curva: list, max_puntos: int = 200) -> list:
    if len(curva) <= max_puntos:
        return [list(x) for x in curva]
    paso = len(curva) / max_puntos
    out = [list(curva[int(i * paso)]) for i in range(max_puntos)]
    out[-1] = list(curva[-1])
    return out
