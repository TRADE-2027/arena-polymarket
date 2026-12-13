# Cazador de casi-seguros — diseño

**Fecha:** 13-dic-2026 · **Pidió:** Patrick · **Estado:** pendiente de aprobación

## Por qué

Los bots actuales solo ven el historial de precios, y no encontraron ventaja: el precio de Polymarket ya refleja lo que se sabe (calibración de 2,928 mercados). Patrick no quiere adivinar la dirección del precio, y tampoco quiere cripto. Quiere **explotar casos donde el resultado ya está prácticamente decidido pero el precio todavía no lo refleja**.

Es la primera de dos piezas. La segunda, el "analista de noticias" con IA, va después y en otro diseño.

## Metas

- Construir bots que **compren el lado ya decidido** antes de que Polymarket pague. Usan información pública que el bot puede saber en ese momento, sin mirar al futuro.
- Medirlos con el mismo rigor de la arena: barra de suerte o habilidad, examen estricto (verde, costo doble, 2 de 3 tramos) y graduación en vivo el 2-ene-2027.
- Que corran solos en GitHub cada 6 h y salgan en el mismo panel, sin claves ni dinero real.

## No-metas y anti-metas

- **No-metas:** cripto (Patrick no lo quiere), noticias o IA (es la pieza 2), Kalshi, conteos de tuits u otros conteos (después).
- **Anti-meta:** que parezca "dinero seguro" sin medirlo. Cada pérdida se muestra, y el panel lo dice claro: casi seguro no es seguro.
- **Anti-meta:** información privilegiada o influir en cómo se resuelve un mercado. Solo datos públicos.

## Lo que encontramos en la revisión (datos reales)

1. **Polymarket publica el estado de sus partidos.** Cada evento deportivo trae `ended`, `finishedTimestamp` y `score` en su API pública `gamma /events`, sin clave. Esto incluye eventos ya cerrados: sabemos a qué hora terminó cada partido.
   - Fuentes externas (ESPN, TheSportsDB) responden 403 desde aquí, así que usamos la de Polymarket.
2. **Hay un hueco entre que termina el partido y que el mercado se cierra**, de ~1.5 a 5 h en los ejemplos (`closedTime`). En ese hueco el mercado sigue cotizando.
3. En los 5,000 mercados del último mes, los favoritos de 0.95–0.99 que seguían cotizando 6–12 h después de la fecha del mercado **ganaron 33 de 33** (ventaja de ~1.5–2% tras costo). La muestra es chica. Una hora después de la fecha el partido muchas veces sigue en juego, y ahí el favorito pierde a menudo. Por eso hace falta saber **cuándo terminó de verdad**: con `finishedTimestamp`, no con la fecha del mercado.
4. **Sumas distintas de 100%.** Hoy hay 213 eventos de varias opciones; algunos suman 0.92–0.97 al comprar (por ejemplo "Presidential Election Winner 2028", 60 opciones, 0.942) y otros pasan de 1.00 al vender. Pero:
   - muchos cierran en 2027–2028 (dinero detenido años);
   - los eventos "aumentados" (`negRiskAugmented`) pueden sumar opciones nuevas, así que no son exhaustivos;
   - no hay historial del libro de órdenes. **Solo se puede medir en vivo.**
5. **"Resultado propuesto".** Los mercados guardan `umaResolutionStatus`: "proposed" significa que ya se propuso el resultado y corre la ventana de 2 h para disputarlo. No hay fecha histórica de la propuesta, así que **solo se puede medir en vivo**.

## Enfoques considerados

- **A. Partido terminado, como familia de bots que evoluciona (elegido).** Se puede examinar con historial (últimos 30 días, precios cada hora) y encaja en la arena.
- **B. Fuentes externas de marcadores (ESPN).** Descartado: bloqueadas (403) y obligan a emparejar nombres de equipos. La fuente de Polymarket es la misma información, sin emparejar.
- **C. Todo en vivo, sin examen.** Descartado para partidos terminados: perderíamos la prueba con historial, que es lo que da confianza. Se usa solo para los casos que no tienen historial (sumas, propuestos).

## Diseño

### 1. Bots "cazador de partidos terminados", familia `cazador_final`

**Dato nuevo.** `Mercado.termino_en: datetime | None` sale del `finishedTimestamp` del evento. Para eventos sin ese campo es None, y el bot no entra.

**Sin mirar al futuro.** `VistaMercado` expone `ya_termino()`, que es verdadero solo si `termino_en <= t`. Las horas desde que terminó salen de ahí.

**Regla de entrada:**
- El evento ya terminó.
- No han pasado más de `horas_max_desde_fin` horas.
- El lado favorito cotiza entre `p_min` y `p_max`.

**Salida.** Normalmente aguanta hasta que se resuelve: paga 1 o 0. Las reglas comunes (tomar ganancia y cortar pérdida) siguen activas.

**Aplica a todos los mercados del evento:** ganador, spread, totales y "more markets". Todos se deciden al terminar el partido.

**Parámetros que evolucionan:**

| Parámetro | Rango | Para qué |
|---|---|---|
| `p_min` | 0.85–0.97 | precio mínimo del favorito para entrar |
| `p_max` | 0.97–0.995 | precio máximo (más caro = menos ganancia) |
| `horas_max_desde_fin` | 1–24 | qué tan tarde puede entrar después del final |
| `min_horas_desde_fin` | 0–2 | margen para que se asiente el marcador |
| comunes | como hoy | tamaño, máximo de apuestas abiertas, memoria, etc. |

**Por qué los rangos llegan a 0.995.** El hueco es pequeño. A 0.995 la ganancia es ~0.5% menos costo, y la evolución decidirá si conviene.

**Costo.** El de la arena: 0.02 por contrato al entrar y al salir. Ojo: así un precio de 0.98 queda en 1.00 y no gana nada. Para esta familia se modela además el **costo real de Polymarket** (comisión `0.05 × p × (1−p)` + spread de 0.005). La regla general de la arena no cambia, y el examen se corre **con los dos costos**, mostrando ambos.
- *Decisión de Claude:* con 0.02 fijo, esta estrategia es imposible por construcción, porque el costo supera la ganancia máxima. Medirla solo así sería engañoso.

**Liquidez.** Se mantiene el tope de 5% de la actividad.

**Examen con historial:**
- Datos: los mercados deportivos del último mes que ya tenemos (5,000 mercados, precio cada hora) más sus eventos con `finishedTimestamp` (una consulta por evento, en caché).
- Entrenamiento: 13-nov a 3-dic (≈20 días), generaciones de 5 días.
- Examen: 3-dic a 13-dic (≈10 días), con reglas congeladas y todos reiniciados a 500.
- El examen estricto se aplica igual. Si sale aprobado, entra a la fase en vivo.

### 2. Radar en vivo: "propuestos" y "sumas distintas de 100%"

Son una cartera de papel aparte. Siguen reglas fijas y no evolucionan: tienen pocos parámetros y no hay historial para entrenarlos.

- **Propuestos.** Mercado con `umaResolutionStatus == "proposed"` cuyo lado propuesto cotiza ≤ 0.99. Compra un monto fijo de 5% del capital y espera el pago.
- **Sumas.** Eventos negRisk **no aumentados**, que cierran en ≤ 30 días, con todas las opciones activas.
  - Si `suma(bestAsk) + comisiones < 0.99`, compra una de cada opción (canasta).
  - Si `suma(bestBid) − comisiones > 1.01`, compra el NO de todas.
  - El monto de la canasta está limitado por el capital, nunca por encima del 20%.
- **Panel.** Cada caso aparece en una sección nueva, "Radar de casi-seguros", con su resultado al resolverse.
- **Graduación.** El 2-ene se reporta el resultado del radar, pero no gradúa con la barra de suerte (son reglas fijas). Se muestra su tasa de acierto, la ganancia y el peor caso.

### 3. Fase en vivo, cada 6 h

- El universo actual suma los **eventos deportivos terminados en las últimas 24 h que aún no cierran** (`gamma /events` con `ended=true`, `closed=false`).
- Los bots `cazador_final` aprobados, o los 3 mejores del examen marcados "en prueba", entran a la arena.
- El radar corre en el mismo paso.
- **Límite real.** El paso es cada 6 h y el hueco dura ~1.5–5 h, así que muchas oportunidades se escapan entre corridas. Correr más seguido (cada hora) es posible en GitHub Actions; la cuota gratis es amplia para un repo público.
  - *Decisión de Claude:* cron cada hora solo para el cazador y el radar; la arena general se queda cada 6 h. Si Patrick prefiere no aumentar las corridas, se queda en 6 h y se pierde parte del hueco.

## Restricciones

- Solo datos públicos de Polymarket, sin claves. No se colocan apuestas ni se mueve dinero.
- Sin mirar al futuro: `termino_en`, `umaResolutionStatus` y los precios solo se usan si se conocían en t.
- Las pruebas automáticas cubren la regla anti-futuro, los dos costos, la canasta y la exclusión de eventos aumentados.

## Lo que queda al constructor

- Cómo cachear los eventos, y los nombres internos de funciones.
- Cómo se ve exactamente la sección del radar en el panel, siguiendo el estilo actual.
- El manejo de eventos sin `finishedTimestamp` (e-sports con `ended` y sin hora): se excluyen.

## Decisiones tras la revisión del constructor (Claude)

1. **Cuándo se ve y cuándo paga.** Se agrega `Mercado.cierre: datetime | None` (`closedTime`). En la simulación del cazador, el mercado sigue visible y operable mientras `t < cierre`, aunque `t > fin`. La posición se paga en `cierre`.
   - No es mirar al futuro: en vivo también se sabe que un mercado sigue abierto, y la decisión nunca usa el resultado.
   - Las series de precio sí siguen después de `fin`.
   - Los mercados sin `cierre` usan `fin`, como hoy.
2. **Paso del examen.** Para esta familia el examen avanza cada **1 h** y reutiliza la caché horaria de los 5,000 mercados del último mes. No hay que bajar los precios otra vez, solo los eventos.
3. **Qué costo decide aprobar.** Aprobar exige ganar con el **costo real** (comisión `0.05·p·(1−p)` + spread de 0.005 por lado). El "costo doble" es **2× ese costo real**. El resultado con 0.02 fijo se muestra solo como dato. La comisión se cobra al comprar y al vender, nunca al cobrar el pago final.
4. **Contra qué azar se compara.** Para esta familia, el bot al azar elige mercados y momentos **al azar dentro del mismo universo post-final**, comprando el lado favorito. Así la barra mide si las reglas del bot valen más que "comprar cualquier favorito después del final".
   - Gris (menos de 30 apuestas) cuenta como no aprobado. Si nadie aprueba, entran los 3 mejores "en prueba".
5. **Una posición por evento.** Para `cazador_final` se permite hasta **3 por evento** (ganador, spread y totales), con exposición por evento ≤ 2× `tam_pct`.
6. **Estado aparte.** El cazador y el radar viven en `data/estado_cazador.json`, con su propio workflow cada hora y su propia sección en el panel.
   - Los bots `cazador_final` evolucionan cada semana en vivo, con las mismas reglas de muerte y reproducción, y su azar es el post-final.
   - La arena general (cada 6 h) no cambia.
7. **Radar:**
   - `bestBid` y `bestAsk` vienen de la API pública de Gamma: ya están en cada mercado, sin cliente nuevo.
   - Tamaño: solo la mejor oferta visible, sin profundidad. Por eso cada canasta se limita a **$50** y el panel lo marca como "optimista".
   - Cartera propia de $500.
   - Comisión por pierna: la tasa de `feeSchedule` del mercado (0 si no cobra) × p × (1−p).
   - Anulados: pagan el último precio, como ya hace `liquidar`.
8. **Favorito en spread y totales:** el lado de cada mercado que cotiza arriba de 0.5, como hoy.
