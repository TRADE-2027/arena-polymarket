# Analista de noticias con IA: diseño

Fecha: 13-dic-2026 · Proyecto: arena Polymarket (TRADE-2027/arena-polymarket) · Todo en papel.

## Intención

Patrick quiere **encontrar discrepancias entre lo que dicen las noticias y lo que dice el precio del mercado**, en temas de política, geopolítica y economía. Por ejemplo: sale una noticia fuerte sobre Irán y el mercado "¿Irán cierra su espacio aéreo…?" no se ha movido.

Lo más importante, en sus palabras: *"buscar esas discrepancias entre el mercado y las noticias"*.

Las apuestas reales las coloca Patrick, nunca el sistema. El analista solo da señales en papel, con sus razones y las noticias que leyó.

## Metas

- Cada 6 horas, encontrar los mercados donde la probabilidad que estima Claude, con noticias recientes en mano, difiere del precio en más de 10 puntos.
- Cada señal trae:
  - la pregunta del mercado;
  - el precio del mercado y la estimación del analista;
  - las 3–5 noticias que la sustentan, con fuente, hora y enlace;
  - el razonamiento en 3–4 líneas de español simple.
- Medir si sirve de dos formas (Patrick eligió las dos):
  - **(A) Acierto final**, en los mercados que se resuelven antes del 2-ene-2027.
  - **(B) Adelanto:** si a las 24 h y a los 7 días el precio se movió hacia la estimación del analista. Da datos desde la primera semana.
- Apuestas en papel con $500, mismo costo real de Polymarket que el cazador. Esto permite compararlo con la arena y con bots al azar.

## No-metas

- Cripto: queda excluida.
- Deportes: los cubre el cazador.
- Mercados de redes sociales tipo "¿cuántos tweets…?".
- Mercados a más de 6 meses (p. ej., la elección de 2028): no se van a resolver ni a mover lo suficiente para medir nada antes del 2 de enero.
- Apostar con dinero real o conectarse a una cartera.
- Leer X/Twitter u otras fuentes de pago.

## Anti-metas (sería un fracaso aunque "funcione")

- **Señales circulares:** el analista "descubre" lo que dice un artículo que solo repite los momios de Polymarket, como el de RG.org: "Polymarket Odds Today…". Hay que descartar noticias que citan los precios del propio mercado.
- **Gasto descontrolado en la API:** se necesita un tope duro diario.
- **Señales que no se pueden auditar:** si no se guarda qué noticias vio, no se sabe si acertó por buena razón.
- **Una clave en archivos o en el chat:** solo puede estar como GitHub Secret.

## Restricciones

- La clave de Anthropic la crea Patrick y la guarda como GitHub Secret `ANTHROPIC_API_KEY`. Nunca va en archivos ni en el chat.
- Corre en GitHub Actions, igual que la arena y el cazador, con Python y el SDK oficial `anthropic`.
- **Fuentes gratis y con hora exacta:**
  - Google News RSS: probado, responde y trae fuente y hora.
  - GDELT doc API: probado, pide ≥5 s entre consultas, si no devuelve 429.
- Si una fuente falla, el paso sigue con la otra. Si fallan las dos, ese mercado se salta en esa corrida.

## Enfoques considerados

1. **Noticias gratis + Claude (elegido por Patrick).** El código baja titulares y resúmenes con su hora, y Claude estima. Es barato y auditable, porque se guarda exactamente lo que vio. Su límite es que solo ve lo que llega por esas fuentes.
2. **Claude busca solo en la web** (herramienta de búsqueda de la API). Encuentra fuentes más variadas, pero cada búsqueda se cobra aparte y es más difícil auditar qué vio y cuándo.
3. **Mezcla:** la opción 1 de base, y búsqueda web solo para confirmar las discrepancias grandes. Queda como mejora futura si la opción 1 muestra señales.

## Cómo funciona (lo decidido)

1. **Universo:** los ~40 eventos con más volumen de 24 h que no son cripto ni deportes, que cierran en ≤ 6 meses y tienen libro de órdenes. En eventos de varias opciones, solo las 3 opciones más probables.
2. **Noticias:** por cada mercado se arma una búsqueda corta a partir de la pregunta y se bajan las noticias de las últimas 48 h.
   - Se descartan las que citan momios o precios de Polymarket, Kalshi o similares.
   - Se guarda un "hash" del conjunto de titulares.
3. **Solo se analiza si hay algo nuevo** (clave para la idea de Patrick y para el costo). Se llama a Claude cuando:
   - aparecieron noticias nuevas desde el último análisis de ese mercado, o
   - el precio se movió más de 5 puntos, o
   - pasaron más de 24 h.
4. **Claude:**
   - Recibe la pregunta, las reglas de resolución, la fecha de cierre, el precio actual y las noticias numeradas.
   - Devuelve JSON con salida estructurada: probabilidad, confianza (baja/media/alta), las noticias que usó y su razonamiento en español.
   - **Prompt clave:** se le pide estimar sin dejarse llevar por el precio, que se le muestra al final como dato de contraste. También debe decir explícitamente qué noticia nueva cree que el mercado no ha incorporado.
5. **Señal:** se da cuando la diferencia es de más de 10 puntos y la confianza no es "baja". Se compra en papel el lado que el analista cree barato.
   - Tamaño: 5 % del capital (10 % con confianza alta).
   - Costo: el costo real de Polymarket.
   - Tope: una posición por mercado.
6. **Salida:** el analista vende si su nueva estimación cruza el precio, o al resolverse el mercado.
7. **Medición:**
   - En cada señal se guarda el precio. A las 24 h y a los 7 días se revisa si el precio se acercó a la estimación (B).
   - Al resolverse se registra acierto o error y la puntuación de Brier del analista frente a la del mercado (A).
   - **Comparación justa:** un control al azar que en los mismos mercados y momentos elige un lado al azar con el mismo tamaño.
8. **Panel:** sección nueva `?f=analista` con:
   - las señales abiertas y sus razones y enlaces;
   - el marcador de "¿se movió el precio hacia el analista?" a 24 h y 7 días;
   - el acierto final y la comparación con el azar;
   - el gasto diario en la API.

## Costo (cifras con precios publicados de la API, nov-2026)

- **Modelo propuesto: Claude Opus 5.5** ($4 por millón de tokens de entrada, $20 de salida), con esfuerzo medio.
- **Por análisis:** ~6,000 tokens de entrada (noticias + pregunta) y ~2,000 de salida con su razonamiento. Eso da ≈ $0.06.
- **Por día:** 40 mercados × 4 corridas = 160 posibles análisis. Con la regla de "solo si hay algo nuevo" se esperan ~60–90, o sea **≈ $4–5.50 al día, ≈ $90–120 hasta el 2 de enero**.
- **Tope duro:** el código lleva la cuenta de lo gastado con lo que reporta la API. Al llegar al tope del día deja de llamar a Claude hasta el día siguiente.
- **Alternativa más barata:** Claude Sonnet 5.5, a la mitad de precio (≈ $2–3 al día), con algo menos de calidad de análisis.

## Lo que queda al constructor

- Cómo se arma la búsqueda de noticias a partir de la pregunta.
- Formato exacto del prompt y del JSON.
- Estructura de archivos, siguiendo el patrón de `cazador_vivo.py`: estado en `data/estado_analista.json`, panel en `panel/analista.json`, flujo `analista.yml` cada 6 h.
- Pruebas sin llamar a la API real, con un cliente falso.

## Decisiones tras la revisión del constructor (mis decisiones; Patrick puede corregirlas)

- **Universo = 40 mercados, no 40 eventos.** Se recorren los eventos por volumen de 24 h y se toman hasta 3 opciones de cada uno, hasta juntar 40 mercados. Así el costo estimado de arriba se mantiene.
  - Las consultas a GDELT van con 5 s de pausa y solo como respaldo de Google News, para no alargar la corrida.
  - El flujo usa su propio grupo de concurrencia para no frenar al cazador. Solo comparte el paso final de subir cambios, con reintento.
- **Temas:** solo los que `categorizar` marca como `politica` o `economia`, ampliando sus palabras para geopolítica: guerra, ataque, cese al fuego, sanciones, espacio aéreo, estrecho, etc.
  - Quedan fuera: tecnología, entretenimiento, premios, clima y "otros".
- **Costo de papel:** la comisión real de cada mercado (`feesEnabled`/`feeSchedule`, que en política suele ser 0) más 0.005 de diferencia de precios, y el doble para la prueba dura.
  - Es más fiel que la regla fija del cazador, que se usó porque los partidos sí cobran comisión.
- **Medición (A) y (B):**
  - Se guarda **cada análisis**, no solo las señales: probabilidad del analista y precio en ese momento.
  - La puntuación de Brier se calcula sobre todos los análisis de mercados ya resueltos, contra el precio del momento del análisis, y aparte solo sobre las señales.
  - (B) se mide desde el precio del momento de la señal.
- **Cuando se llega al tope diario:** primero se revisan los mercados con posición abierta, para que siempre se pueda decidir la salida. Después siguen los que tienen noticias nuevas, ordenados por volumen.
  - Las revisiones de posiciones abiertas pueden pasar el tope hasta en un 20 %. De ahí no pasa nada.

## CAMBIO DE ARQUITECTURA (13-dic, decidido por Patrick) — reemplaza "Costo" y la parte de la API

**Ya no se usa la API de Anthropic ni ninguna clave.** El analista es Claude Code, usado como uso normal del plan mensual de Patrick:

1. **Tarea programada de la app de Claude** en la compu de Patrick, **2 veces al día: 8:00 y 20:00 de Mérida**. Si la compu está apagada, esa corrida se salta y los bots siguen con el último análisis. Patrick también puede pedir una corrida a mano ("analiza Irán").
2. **En cada corrida:**
   - Un script del repositorio baja los **~25 mercados** del universo y sus noticias, quitando las circulares.
   - Claude lee y escribe su análisis en `data/analisis/AAAA-MM-DD-HHMM.json`. Por mercado incluye: probabilidad, confianza, noticias usadas (fuente, hora, enlace), razón en español y la noticia que cree que el mercado no ha incorporado.
   - Después hace commit y push.
3. **Bots en GitHub** (flujo `analista.yml`, cada hora): leen el análisis más reciente de menos de 24 h.
   - Abren y cierran apuestas en papel con las reglas de "Cómo funciona" (diferencia > 10 puntos, confianza ≠ baja).
   - Miden (A) y (B) contra el control al azar.
   - Publican la sección del panel.
4. **WhatsApp por la conexión de Minion** (API oficial de WhatsApp de Meta, la ya configurada en la compu de Patrick): lo manda la corrida local, solo si la oportunidad es **muy buena**:
   - diferencia ≥ 20 puntos;
   - confianza alta;
   - ≥ 2 fuentes independientes;
   - mercado con libro de órdenes y volumen.

   El mensaje lleva pregunta, precio, estimación, lado, fuentes y enlace.
   - La clave de Meta se lee de la variable de entorno que ya existe; nunca se imprime ni se escribe.
   - **Por verificar al construir:** la ventana de 24 h de Meta. Fuera de ella se necesita una plantilla aprobada; si es así, se pide a Patrick que la apruebe en Meta.
5. **Costo:** $0 extra. Consume límites del plan de Patrick, por eso son solo 2 corridas y ~25 mercados.
