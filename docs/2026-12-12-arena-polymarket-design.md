# Arena de bots para Polymarket — Diseño

Fecha: 12-dic-2026 · Dueño: Patrick (DESNIVEL) · Estado: aprobado por Patrick el 12-dic-2026, con el cambio de graduación en vivo

## 1. Intención y por qué

Patrick quiere lo mismo que la "arena de trading" de su otra sesión, pero con mercados de predicción de Polymarket:
varios bots con estrategias distintas compiten con **dinero ficticio**, su "calidad de vida" depende de lo que ganan,
**mueren** si pierden demasiado, y **crean y mejoran sus propias estrategias** conforme avanza el juego.
El fin último: después de una limpia de los bots que no sirven, **usar las estrategias sobrevivientes con dinero real**.

## 2. Metas, no-metas y anti-metas

**Metas**
- Simular bots con 500 USD ficticios cada uno, usando precios y resultados reales y públicos de Polymarket.
- Fase 1, historial: probar los bots con mercados ya resueltos. Da resultados en horas, no meses.
- Fase 2, en vivo: los sobrevivientes apuestan "de mentira" en mercados abiertos y esperan su resolución.
- Evolución: los peores mueren y los mejores se reproducen con variaciones. Además, Claude agrega estrategias nuevas en sesiones de "entrenador".
- Correr solo en la nube (GitHub), con un panel web que se abre desde el celular.
- Al final, un panel de **señales**: qué apostaría cada bot graduado, para que Patrick decida y apueste a mano.

**No-metas**
- Conectar una wallet, firmar órdenes o apostar automáticamente con dinero real. **Las apuestas reales las coloca Patrick a mano.**
- Guardar claves de API, claves privadas o seed phrases en cualquier archivo o en el repositorio. Este sistema no necesita ninguna.
- Dar consejos de inversión personalizados. El sistema muestra datos y resultados, y Patrick decide.

**Anti-metas** (sería un fracaso aunque "funcione")
- Que un bot se vea genial en el historial porque "vio el futuro" (fuga de información) o porque se ajustó demasiado a los datos viejos.
- Que la simulación ignore costos reales (comisiones, diferencia entre precio de compra y de venta, liquidez) y prometa ganancias que no existen.
- Que algo del sistema pueda mover dinero o necesite credenciales de Polymarket.

## 3. Restricciones y datos

- **Datos 100% públicos, sin cuenta ni claves:**
  - Gamma API (`gamma-api.polymarket.com/markets`): lista de mercados, preguntas, fechas, volumen, tokens por resultado y, en los cerrados, el resultado final (`outcomePrices` 1/0).
  - Data API v2 (`data-api.polymarket.com/v2/prices-history?token_id=…&interval=max`): historial de precios por token. Las series de 3 h y 12 h se conservan desde nov-2022; las finas (1 a 30 min) solo unos días o semanas.
  - El endpoint viejo de historial del CLOB **ya se retiró** (comprobado el 12-dic-2026).
- **Nube:** GitHub. Un repositorio y una tarea programada (GitHub Actions) que corre cada 6 h. El panel se publica en GitHub Pages.
  - **Mi decisión:** repositorio **público** mientras todo sea simulación, porque no hay secretos ni dinero (gratis). Antes de la fase con dinero real se pasa a **privado** (~4 USD/mes) o el panel se mueve a otro lado.
  - Patrick abre su cuenta de GitHub. La contraseña y la verificación las pone él.
- **Sin secretos:** el workflow solo usa el permiso interno que GitHub le da para guardar resultados en el mismo repositorio. No se agregan "secrets".
- **Legal:** México no aparece en las listas de países bloqueados por Polymarket según fuentes secundarias (nov-2026), y su situación legal se describe como zona gris. **Antes de la fase con dinero real** hay que confirmarlo en la página oficial de Polymarket y revisar el tema fiscal con el contador.
- Lenguaje: Python 3.12, solo con librerías estándar y `requests`. Panel: un HTML estático que lee un `estado.json`.

## 4. Enfoques considerados

| Enfoque | Qué cambia | Por qué sí o no |
|---|---|---|
| A. En la PC de Patrick con tarea programada de Windows | Gratis y privado, pero solo corre con la PC prendida | Descartado por Patrick: quiere que corra solo |
| **B. Nube con GitHub Actions + Pages** | Corre siempre, gratis, historial de cambios | **Elegido por Patrick** |
| B'. Nube con Firebase | Ya lo conoce, pero pide plan de pago con tarjeta y habría que separarlo de su app de obras | Descartado: GitHub es más simple y gratis |
| C. Cada bot es una IA que decide leyendo noticias | Cuesta tokens por decisión, es lento y el historial no sirve como prueba (la IA ya conoce los resultados) | Descartado |

## 5. Cómo funciona (lo decidido)

### 5.1 Un bot
Un bot es un archivo de reglas (JSON) que hereda de una **familia de estrategia**, más sus números ajustables. Familias iniciales (mi decisión, 10–12 bots):
- **Favorito:** compra el resultado que va arriba cuando su precio está entre un mínimo y un máximo (ej. 0.80–0.95).
- **Sorpresa:** compra resultados baratos (ej. < 0.15) en mercados con mucho volumen.
- **Impulso:** compra cuando el precio subió más de X puntos en las últimas N horas.
- **Reversión:** compra cuando el precio cayó bruscamente sin noticia de cierre cercana.
- **Cierre cercano:** solo entra a mercados que resuelven en menos de N días.
- **Volumen:** solo mercados con volumen o liquidez arriba de un umbral.
- **Aleatorio (control):** apuesta al azar. Si un bot no le gana a este, no sirve.

Números de cada bot: tamaño de apuesta (% del capital, tope por apuesta), máximo de apuestas abiertas y filtros de categoría.

### 5.2 Dinero, calidad de vida y muerte
- Arranca con **500 USD ficticios**.
- **Costos simulados:** se compra al precio observado más un castigo por diferencia y comisión (por defecto 2 puntos de precio, ajustable). No se permite comprar más que un % del volumen de ese mercado.
- **Calidad de vida** por niveles de capital: < 300 "apretado" (apuestas más chicas), 300–750 "normal", > 750 "próspero" (puede reproducirse).
- **Muerte:** si su capital (efectivo + posiciones abiertas a precio de mercado) baja de **150 USD (−70%)**, muere y se archiva con su historia. Patrick lo puso en 70% para que los bots puedan ser agresivos.

### 5.3 Fase 1 — Historial
- Se baja un lote de mercados ya resueltos con volumen mínimo, de unos 12–18 meses atrás, con su serie de precios cada 3 h.
- El simulador avanza en el tiempo paso a paso. **En cada paso el bot solo ve precios hasta ese momento** (regla anti-trampa, con prueba automática).
- **Separación entrenamiento / examen:** los primeros ~2/3 del periodo sirven para la evolución. El último ~1/3 es un **examen** que los bots nunca vieron. Solo pasa a la Fase 2 quien gana en entrenamiento **y** en examen, y además le gana al bot aleatorio.

### 5.4 Evolución ("crean sus propias skills")
- **Automática**, en cada generación (en el historial, por bloque de tiempo; en vivo, semanal):
  - Mueren los de abajo.
  - Los "prósperos" tienen hijos: copias con números ligeramente cambiados, o mezclas de dos padres.
  - La población se mantiene en un tope (~20).
- **Con entrenador:** cuando Patrick abre una sesión con Claude, Claude lee el ranking y la bitácora y escribe **familias de estrategia nuevas**, que entran al torneo como bots nuevos. Cada familia nueva se prueba primero en el historial.
- Cada bot guarda su "árbol genealógico" y la fecha de cada cambio, para ver qué aprendió.

### 5.5 Fase 2 — En vivo
- La tarea programada corre cada 6 h:
  1. Baja los mercados abiertos.
  2. Cada bot vivo decide.
  3. Se registran sus apuestas ficticias al precio de ese momento.
  4. Se cobran los mercados que ya se resolvieron.
  5. Se actualiza `estado.json` y el panel.
- **Graduación (decidida por Patrick): nadie se gradúa solo con el historial.** Los bots que pasan el examen del historial apuestan en vivo **desde que arranca la Fase 2 hasta el 2 de enero de 2027**. Ese día se decide quién se gradúa.
  - Requisitos:
    - Ganancia después de costos en el periodo en vivo.
    - Barra de suerte o habilidad en verde.
    - Al menos 30 apuestas cerradas en vivo. Cuentan las vendidas antes y las resueltas.
  - Si un bot tiene menos de 30 cerradas al 2 de enero, se marca como **"sin datos suficientes"** y sigue en prueba. No se gradúa por default.
  - Aviso: en 3 semanas solo se cierran las apuestas en mercados cortos o las que se venden antes. El resultado en vivo favorecerá a los bots de corto plazo, y el panel lo debe decir.

### 5.6 Panel (GitHub Pages)
- **Ranking:** capital, calidad de vida, % de aciertos y ganancia por apuesta.
- **Curva de capital** de cada bot.
- **Cementerio** con la causa de muerte de cada bot.
- **Árbol genealógico.**
- **Apuestas abiertas.**
- **Barra "¿Suerte o habilidad?"** para cada bot, pedida por Patrick:
  - Se corren **100 bots aleatorios** en los mismos mercados, fechas y costos, con la misma frecuencia y tamaño de apuesta que ese bot. Así la comparación es justa.
  - La barra va de "Suerte" a "Habilidad" y marca en qué percentil queda el bot. Ejemplo: "le ganó a 97 de 100 bots al azar".
  - Debajo de la barra se muestra cuántas apuestas resueltas lleva el bot. Con menos de 30, la barra aparece gris con la leyenda "aún no hay datos suficientes".
  - Colores: rojo debajo del percentil 80, amarillo entre 80 y 95, verde arriba de 95. Solo verde, junto con las demás reglas, cuenta para graduarse.
  - Una segunda medida, también visible: si a un bot le quitas sus 3 mejores apuestas, ¿sigue ganando? Si no, depende de pocos golpes de suerte.
- **Señales de los graduados:** mercado, lado, precio y monto sugerido proporcional. Patrick decide y apuesta a mano en Polymarket.
- Además, una **bitácora en Excel** que se puede descargar, para comparar las apuestas reales de Patrick con lo que hizo el bot.

## 5.7 Reglas finas (decisiones de Claude, revisables)

- **Qué mercados cuentan:** cada mercado de Polymarket es de dos lados, Sí/No. Las elecciones con varios candidatos son grupos de mercados Sí/No.
  - Se simula cada mercado por separado.
  - Un bot puede tener **una sola posición por evento**, para no hacer apuestas que en el fondo son la misma.
  - "Favorito" es el lado con mayor precio en ese mercado.
- **Cuándo vende un bot (decidido por Patrick): sí puede vender antes de la resolución.**
  - Cada bot tiene sus parámetros de salida: tomar ganancia, cortar pérdida y tiempo máximo. También puede dejar la apuesta hasta el final.
  - Esos parámetros evolucionan igual que los demás.
  - En la Fase 2, las ventas de los graduados aparecen en el panel como señales de **VENDER**, con fecha y hora, porque Patrick tendría que venderlas a mano.
  - El costo de 2 puntos se cobra en cada operación, al comprar y al vender.
- **Muerte:** el capital se calcula a precio de mercado en cada paso. Un bot muere si baja de 150, en cualquier momento.
- **Generaciones:**
  - Al cerrar cada generación muere el **25% de abajo**, además de los que ya cayeron debajo de 150.
  - Los hijos nacen con **500 USD nuevos**; no heredan dinero, solo reglas.
  - La población se mantiene en un tope de ~20.
- **Examen:** las reglas de cada bot se congelan, todos arrancan con 500 USD y no hay evolución durante el examen. Así los resultados se pueden comparar entre bots.
- **Qué es "pasar":**
  - Termina el examen con ganancia después de costos.
  - Y su resultado supera el percentil 95 de **100 bots aleatorios**: no uno solo, para que no gane por suerte.
- **Tamaño del lote:** el objetivo es ~2,000 mercados resueltos (no 200–500), guardados en caché local para no repetir descargas. 200–500 es solo para la primera prueba.
- **Trampa por volumen:** Gamma solo da el volumen *final* de cada mercado.
  - **Universo:** se acepta filtrar por volumen final como sesgo conocido. Afecta a todos los bots por igual y se parece a lo que Patrick operaría (mercados con liquidez), y queda anotado en el panel.
  - **Decisiones de los bots en la Fase 1:** las reglas de volumen y el tope por volumen usan solo lo observable hasta el momento t. Se aproxima con la actividad de la serie de precios: cuántas veces y cuánto cambió el precio.
  - **Fase 2:** se usa el volumen real del momento.

## 6. Prototipo inicial (primer entregable)

Solo Fase 1, corriendo en la carpeta de esta sesión (todavía sin GitHub):
- Un script que baja ~200–500 mercados resueltos y sus precios con la API pública.
- 10–12 bots con las familias de arriba, simulación con costos y la regla anti-trampa.
- Evolución automática en el periodo de entrenamiento y examen en el periodo final.
- Un panel HTML con ranking, curvas y cementerio.
- **Sin wallet, sin claves, sin cuenta.**

Como la prueba en vivo debe durar hasta el 2 de enero, la subida a GitHub (repositorio, Actions y Pages) y la Fase 2 en vivo van **inmediatamente después** del prototipo, para que la Fase 2 arranque lo antes posible (meta: antes del 16 de diciembre).

## 7. Riesgos a vigilar

- **Sobreajuste:** que algo funcione en el pasado y no en el futuro. Por eso el examen aparte, el bot aleatorio como control y las 30 apuestas en vivo.
- **Liquidez:** en mercados chicos el precio que se ve no es el que te dan al comprar. Por eso el castigo de costo y el tope por volumen.
- **Resoluciones disputadas o anuladas:** el mercado puede cancelarse o resolverse de forma rara. Esos mercados se excluyen o se devuelve la apuesta.
- **Legal y fiscal en México:** zona gris; hay que confirmarlo antes de usar dinero real.
- **Riesgo de pérdida:** aun los graduados pueden perder. Recomendación general (no consejo personalizado): arrancar con dinero real chico y que se pueda perder.

## 8. Lo que decide el constructor
- Estructura interna del código, formato exacto de los JSON y nombres de archivos.
- Cuántos mercados exactos bajar, dentro de los límites de la API, y cómo guardar en caché para no repetir descargas.
- Detalles visuales del panel (sencillo, legible en celular).
