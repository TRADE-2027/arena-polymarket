"""¿Suerte o habilidad? Compara a cada bot contra 100 bots que apuestan al azar
en los mismos mercados, fechas, costos y con el mismo ritmo y tamaño de apuesta."""
from .simulador import CAPITAL_INICIAL, Bot, correr, valor

N_MIN = 30
COMUNES = ("tam_pct", "max_abiertas", "tomar_ganancia", "cortar_perdida", "horas_max", "memoria", "freno_racha")


def color(percentil: float, n_cerradas: int) -> str:
    if n_cerradas < N_MIN:
        return "gris"
    if percentil > 0.95:
        return "verde"
    if percentil >= 0.80:
        return "amarillo"
    return "rojo"


def prueba_sin_top3(cerradas: list[dict]) -> tuple[float, bool]:
    pnls = sorted((c["pnl"] for c in cerradas), reverse=True)
    resto = sum(pnls[3:])
    return round(resto, 2), resto > 0


def _pasos_mercado(mercados, series, t_ini, t_fin, paso_seg) -> int:
    total = 0
    for m in mercados:
        s = series.get(m.id) or []
        if not s:
            continue
        a, b = max(t_ini, s[0].t), min(t_fin, m.fin.timestamp())
        if b > a:
            total += int((b - a) // paso_seg) + 1
    return total


def _pnls_aleatorios(bot: Bot, libro, mercados, series, t_ini, t_fin, n=100,
                     paso_seg=10800) -> list[float]:
    oportunidades = max(1, _pasos_mercado(mercados, series, t_ini, t_fin, paso_seg))
    p_entrada = min(1.0, max(1e-6, libro.n_entradas / oportunidades))
    base = {k: bot.params.get(k, 0.0) for k in COMUNES}
    azar = [Bot(f"azar{k}", "aleatorio", {**base, "p_entrada": p_entrada, "semilla": k}, [], 0, "")
            for k in range(n)]
    libros = correr(azar, mercados, series, t_ini, t_fin, paso_seg)
    return [valor(libros[b.id]) - CAPITAL_INICIAL for b in azar]


def evaluar(bot: Bot, libro, mercados, series, t_ini, t_fin, n_aleatorios=100, paso_seg=10800) -> dict:
    pnl = valor(libro) - CAPITAL_INICIAL
    azar = _pnls_aleatorios(bot, libro, mercados, series, t_ini, t_fin, n=n_aleatorios, paso_seg=paso_seg)
    percentil = sum(1 for x in azar if x < pnl) / len(azar) if azar else 0.0
    n = len(libro.cerradas)
    sin3, sigue = prueba_sin_top3(libro.cerradas)
    return {"percentil": round(percentil, 4), "color": color(percentil, n), "n_cerradas": n,
            "pnl": round(pnl, 2), "pnl_sin_top3": sin3, "sigue_ganando_sin_top3": sigue,
            "le_gano_a": sum(1 for x in azar if x < pnl), "de": len(azar)}
