# Cazador de casi-seguros: resultado con el último mes (13-nov → 13-dic-2026)

Datos: los 5,000 mercados con más volumen. De ellos, 2,850 son de partidos y traen la hora real en que terminó el partido (finishedTimestamp).

## Hallazgo principal

- **Polymarket cierra muy rápido después del final.** Del fin del partido al cierre del mercado pasan en mediana **16 minutos** (la mitad central está entre 14 y 31 min). Solo 355 de 2,850 mercados (12 %) siguen abiertos más de 1 hora.
- **El precio se ajusta antes de que nadie llegue.** Se revisaron cada hora las ventanas entre el fin y el cierre, 1,812 revisiones en total. En 1,585 (87 %) el favorito ya valía más de 0.995, así que no quedaba nada que ganar. Solo 130 revisiones tenían al favorito entre 0.85 y 0.995.
- **Un bot sin ninguna restricción** (compra cualquier favorito de 0.85 a 0.995, hasta 24 h después del final) hizo en 30 días **11 apuestas** y ganó **+$3.85** sobre $500. Las 11 fueron ganadoras.
- **Los 12 bots entrenados no hicieron ninguna apuesta en el examen** (3 → 13 dic): ninguno encontró una oportunidad dentro de sus reglas. Resultado: nadie aprueba.

## Lectura

La ventaja de "ya se sabe el resultado pero el precio no se ha movido" existe, pero en los partidos de Polymarket dura minutos. Revisando cada hora no se alcanza, y aunque se alcance, el premio es de centavos por apuesta.

El reconocimiento anterior medía contra `endDate`, que es la hora programada del partido y no la hora en que terminó, y por eso parecía haber más espacio.

Para capturarla haría falta revisar cada minuto o menos, y el bot competiría contra bots profesionales que ya hacen exactamente eso.

El radar (resultados ya propuestos y canastas que no suman 100 %) no se pudo probar con historial, porque Gamma no guarda cómo estaban esos datos en el pasado. Solo se puede medir en vivo.
