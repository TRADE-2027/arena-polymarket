# Arena de bots Polymarket — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Simulador de bots que apuestan con dinero ficticio en Polymarket. Tiene una fase con historial (entrenamiento + examen), evolución, una barra de suerte o habilidad, una fase en vivo cada 6 h en GitHub Actions hasta el 2-ene-2027 y un panel en GitHub Pages.

**Architecture:** Paquete Python `arena/` sin estado global.
- Los datos públicos se bajan y se guardan en caché (`data/cache/`).
- Un simulador por pasos de tiempo expone a los bots solo una `VistaMercado` con precios ≤ t.
- La evolución y la barra de suerte son módulos puros sobre resultados.
- `historial.py` (Fase 1) y `en_vivo.py` (Fase 2) orquestan y escriben `panel/estado.json`, que lee un HTML estático.

**Tech Stack:** Python 3.12, `requests`, `openpyxl` (bitácora), `pytest`. HTML/JS sin framework. GitHub Actions + Pages.

**Spec:** `docs/2026-12-12-arena-polymarket-design.md`

## Global Constraints

- Solo APIs públicas de lectura: `https://gamma-api.polymarket.com/markets` y `https://data-api.polymarket.com/v2/prices-history?token_id=…&interval=max&bucket_seconds=10800`. **Cero claves, wallets, secrets ni firmas.** Ningún módulo importa librerías de órdenes o firma (py-clob-client, web3, eth_account).
- Capital inicial por bot: **500.0**. Muerte: valor a mercado **< 150.0** (−70%), revisado en cada paso.
- Calidad de vida: **< 300 "apretado"** (tamaño de apuesta ×0.5), **300–750 "normal"**, **> 750 "próspero"** (puede reproducirse).
- Costo: **0.02** de precio en cada operación (compra a p+0.02, venta a p−0.02, recortado a [0.01, 0.99]). Ninguna orden mayor al **5%** del volumen proxy del mercado en t.
- Una sola posición por evento (`event_id`) por bot.
- Generación: muere el **25%** de abajo más los < 150. Los hijos nacen con **500.0**. Población tope: **20**.
- Suerte o habilidad: **100** bots aleatorios emparejados. Rojo < p80, amarillo p80–95, verde > p95. Gris si hay **< 30** apuestas cerradas.
- Graduación: **solo el 2027-01-02** (UTC), con ganancia en vivo después de costos, barra verde y **≥ 30** apuestas cerradas en vivo. Si no, el estado es "sin datos suficientes".
- Textos visibles en español.

## Review Focus

1. **Mercado anulado o resuelto 50/50** (`outcomePrices` no es 1/0): se excluye del lote de historial. En vivo, la posición se liquida al precio final que dé la API, sin error.
2. **Serie de precios vacía o con huecos grandes** (mercado sin operaciones): la vista devuelve `None` y el bot no opera ni vende en ese paso. No hay excepción.
3. **Caída de la API o error 429 durante el job de 6 h:** reintento con espera. Si falla, el job termina sin modificar `estado.json` (sin estado a medias) y con código de salida distinto de 0.
4. **Bot sin dinero para el tamaño mínimo** (< 5 USD, el `orderMinSize` de Polymarket): no hace la orden. No queda efectivo negativo.
5. **Panel abierto antes de la primera corrida o con estado.json viejo:** el panel muestra "Sin datos todavía" o la fecha de la última actualización, nunca una pantalla en blanco.

---

## File Structure

```
arena/__init__.py
arena/modelos.py      # dataclasses: Mercado, Punto, Orden, Posicion, Bot, Resultado
arena/api.py          # descarga + caché de Gamma y Data API
arena/vista.py        # VistaMercado: precios ≤ t, actividad (proxy de volumen)
arena/estrategias.py  # familias de estrategia: entradas y salidas
arena/simulador.py    # libro de cada bot, costos, muerte, liquidación
arena/evolucion.py    # matar, reproducir, mutar, cruzar
arena/suerte.py       # percentil vs aleatorios, prueba sin top-3, color
arena/historial.py    # Fase 1: lote, entrenamiento por generaciones, examen
arena/en_vivo.py      # Fase 2: paso de 6 h, graduación 2-ene
arena/salida.py       # estado.json + bitácora .xlsx
panel/index.html, panel/app.js
.github/workflows/en_vivo.yml, .github/workflows/pages.yml
tests/…  (fixtures sintéticos, sin red)
```

---

### Task 1: Modelos, caché y cliente de API

**Files:** Create `arena/modelos.py`, `arena/api.py`, `tests/test_api.py`, `tests/fixtures/gamma_markets.json`, `tests/fixtures/prices.json`, `.gitignore` (excluye `data/cache/`), `requirements.txt` (`requests`, `openpyxl`, `pytest`). Ejecutar `git init` en la raíz.

**Interfaces — Produces:**
- `@dataclass Mercado(id:str, event_id:str, pregunta:str, token_si:str, token_no:str, fin:datetime, resuelto_si:bool|None, volumen:float, categoria:str)`
- `@dataclass Punto(t:int, p:float)` (t = epoch en segundos; p = precio del token SÍ)
- `parse_mercado(raw:dict) -> Mercado|None`: `outcomes`, `outcomePrices` y `clobTokenIds` vienen como strings JSON. `resuelto_si` vale True con ["1","0"], False con ["0","1"] y None en cualquier otro caso. Devuelve None si no hay 2 tokens.
- `bajar_mercados(cerrados:bool, desde:date, hasta:date, vol_min:float, limite:int, sesion=None) -> list[Mercado]`: pagina con `limit`/`offset` y caché por página en `data/cache/`.
- `bajar_serie(token_id:str, sesion=None) -> list[Punto]`: usa `interval=max&bucket_seconds=10800` y caché en `data/cache/series/{token}.json`. Reintenta 3 veces con espera exponencial en 429/5xx; después lanza `ApiError`.

- [ ] Step 1: tests `test_parse_resuelto_si`, `test_parse_anulado_devuelve_none_en_resuelto` (outcomePrices ["0.5","0.5"] → `resuelto_si is None`), `test_bajar_serie_usa_cache` (segunda llamada sin red: sesión falsa que cuenta llamadas == 1), `test_reintenta_429_y_falla` (3 respuestas 429 → `ApiError`). Usan una sesión falsa con `.get()`.
- [ ] Step 2: `pytest tests/test_api.py -v` → FAIL (import).
- [ ] Step 3: implementar.
- [ ] Step 4: `pytest tests/test_api.py -v` → PASS. Prueba manual con red: `python -c "from arena.api import bajar_mercados; print(len(bajar_mercados(True, date(2025,6,1), date(2025,7,1), 50000, 50)))"` imprime > 0.
- [ ] Step 5: commit `feat: cliente de API pública con caché`.

### Task 2: VistaMercado (regla anti-trampa)

**Files:** Create `arena/vista.py`, `tests/test_vista.py`.

**Interfaces — Produces:** `VistaMercado(mercado:Mercado, serie:list[Punto], t:int)` con:
- `.precio() -> float|None`: último punto con `t_punto ≤ t`. Si el último punto tiene más de 24 h de antigüedad, devuelve None.
- `.historia(horas:int) -> list[Punto]`: solo los puntos ≤ t.
- `.actividad(horas:int=72) -> float`: proxy de volumen = suma de |Δp| en la ventana ≤ t × `mercado.volumen` ÷ suma de |Δp| de toda la serie. **Única excepción documentada:** usa el volumen final como escala. Lo que varía con t es solo la forma.
- `.horas_para_cierre() -> float`

- [ ] Step 1: tests `test_no_ve_futuro` (serie con un punto en t+1 con p=0.99; `precio()` y `historia()` no lo incluyen), `test_hueco_devuelve_none`, `test_actividad_crece_con_movimiento`.
- [ ] Step 2: correr → FAIL. Step 3: implementar. Step 4: correr → PASS.
- [ ] Step 5: commit `feat: vista de mercado sin acceso al futuro`.

### Task 3: Estrategias (entradas y salidas)

**Files:** Create `arena/estrategias.py`, `tests/test_estrategias.py`.

**Interfaces:**
- **Consumes:** `VistaMercado`.
- **Produces:**
  - `@dataclass Orden(mercado_id:str, event_id:str, lado:str  # "SI"|"NO", accion:str  # "COMPRAR"|"VENDER", monto:float, motivo:str)`.
  - `FAMILIAS: dict[str, Callable[[dict, VistaMercado], str|None]]`: devuelve el lado a comprar o None. Claves: `favorito`, `sorpresa`, `impulso`, `reversion`, `cierre_cercano`, `volumen`, `aleatorio`.
  - `PARAMS_BASE: dict[str, dict]`: rangos por familia. Todos incluyen `tam_pct` (0.02–0.15), `max_abiertas` (3–15), `tomar_ganancia` (0.05–0.50 o None), `cortar_perdida` (0.05–0.60 o None) y `horas_max` (12–720 o None).
  - `debe_vender(params:dict, pos_precio_entrada:float, precio_actual:float, horas_abierta:float) -> str|None`: devuelve el motivo o None.

Valores de referencia:
- `favorito`: lado con p en [p_min 0.80, p_max 0.95].
- `sorpresa`: lado con p < 0.15 y `actividad` > umbral.
- `impulso`: Δp en N h > +x → compra ese lado.
- `reversion`: Δp en N h < −x y `horas_para_cierre` > 48 → compra el lado que cayó.
- `cierre_cercano`: `horas_para_cierre` < N, combinado con favorito.
- `volumen`: `actividad` > umbral, combinado con favorito.
- `aleatorio`: usa un `random.Random` con semilla en `params["semilla"]` y una probabilidad de entrada `params["p_entrada"]`.

- [ ] Step 1: un test por familia con una serie sintética que dispara y otra que no. Además `test_debe_vender_tomar_ganancia` (entrada 0.40, actual 0.62, tomar_ganancia 0.50 → "tomar_ganancia") y `test_aleatorio_reproducible` (misma semilla → misma secuencia).
- [ ] Steps 2–4: FAIL → implementar → PASS.
- [ ] Step 5: commit `feat: familias de estrategia y reglas de salida`.

### Task 4: Simulador (libro, costos, muerte)

**Files:** Create `arena/simulador.py`, `tests/test_simulador.py`.

**Interfaces:**
- **Consumes:** Tasks 2–3.
- **Produces:**
  - `@dataclass Bot(id:str, familia:str, params:dict, padres:list[str], generacion:int, nacido:str)`.
  - `@dataclass Libro(efectivo:float=500.0, posiciones:dict, cerradas:list[dict], curva:list[tuple[int,float]], muerto:str|None)`. Cada elemento de `cerradas` es `{mercado_id, lado, entrada, salida, monto, pnl, motivo, t_abre, t_cierra}`.
  - `nivel_vida(valor:float) -> str`.
  - `paso(bot, libro, vistas:dict[str,VistaMercado], t:int) -> list[Orden]`: primero salidas, después entradas. Aplica el costo de 0.02, el mínimo de 5 USD, el tope de 5% de `actividad`, una posición por evento, `max_abiertas` y el ×0.5 si está "apretado". Al final revisa la muerte (< 150 → `libro.muerto = "capital < 150 en t=…"`).
  - `liquidar(libro, mercado:Mercado, t:int)`: paga 1.0 por acción del lado ganador. Si `resuelto_si is None`, usa el último precio.
  - `correr(bots:list[Bot], mercados, series, t_ini:int, t_fin:int, paso_seg:int=10800, libros:dict|None=None) -> dict[str, Libro]`.

- [ ] Step 1: tests:
  - `test_costo_en_compra_y_venta`: compra 100 a 0.50 → acciones = 100/0.52; vende a 0.60 → recibe acciones×0.58.
  - `test_muere_bajo_150`.
  - `test_una_posicion_por_evento`.
  - `test_no_efectivo_negativo_y_minimo_5`.
  - `test_liquidacion_ganador_paga_1`.
  - `test_correr_es_deterministico`.
- [ ] Steps 2–4: FAIL → implementar → PASS.
- [ ] Step 5: commit `feat: simulador con costos, muerte y liquidación`.

### Task 5: Evolución

**Files:** Create `arena/evolucion.py`, `tests/test_evolucion.py`.

**Interfaces — Produces:**
- `poblacion_inicial(rng) -> list[Bot]`: 12 bots, al menos 1 por familia excepto `aleatorio`, que **no compite** (solo sirve de referencia).
- `mutar(bot, rng, fuerza=0.15) -> Bot`: cambia cada número ±15% dentro de los rangos de `PARAMS_BASE`.
- `cruzar(a, b, rng) -> Bot`: solo entre bots de la misma familia; si no, muta.
- `siguiente_generacion(bots, libros, rng, tope=20) -> tuple[list[Bot], list[dict]]`:
  - Ordena por valor final.
  - Mata a los muertos y al 25% de abajo.
  - Los "prósperos" (> 750) se reproducen, por orden de valor, hasta llenar el tope. Si no hay prósperos, el mejor vivo se reproduce una vez.
  - Hijos con `padres` y `generacion+1`.
  - Devuelve `(vivos+hijos, registros_cementerio)`.

- [ ] Step 1: tests `test_mata_25_pct`, `test_hijos_dentro_de_rangos`, `test_tope_20`, `test_hijo_registra_padres`.
- [ ] Steps 2–4. Step 5: commit `feat: evolución por generaciones`.

### Task 6: Suerte o habilidad

**Files:** Create `arena/suerte.py`, `tests/test_suerte.py`.

**Interfaces — Produces:** `evaluar(bot, libro, mercados, series, t_ini, t_fin, n_aleatorios=100) -> dict`, que devuelve `{percentil:float, color:"gris"|"rojo"|"amarillo"|"verde", n_cerradas:int, pnl:float, pnl_sin_top3:float, sigue_ganando_sin_top3:bool}`.
- Los aleatorios emparejados copian `tam_pct`, `max_abiertas` y los parámetros de salida del bot, con `p_entrada` = n_entradas_del_bot ÷ (pasos × mercados disponibles). Cada uno usa una semilla de 0 a 99.
- El percentil es la fracción de aleatorios con un pnl estrictamente menor.

- [ ] Step 1: tests `test_gris_con_menos_de_30`, `test_colores_por_percentil` (mockeando los pnl aleatorios: 0.79 → rojo, 0.90 → amarillo, 0.96 → verde), `test_sin_top3`.
- [ ] Steps 2–4. Step 5: commit `feat: barra suerte vs habilidad`.

### Task 7: Fase 1 — historial (entrenamiento + examen) y salida

**Files:** Create `arena/historial.py`, `arena/salida.py`, `tests/test_historial.py`.

**Interfaces:**
- **Consumes:** Tasks 1–6.
- **Produces:**
  - `python -m arena.historial --desde 2025-06-01 --hasta 2026-11-30 --vol-min 50000 --max-mercados 2000 --generacion-dias 30`.
  - Entrenamiento en los primeros 2/3 del periodo, con generaciones cada `generacion-dias`.
  - Examen en el último 1/3, con reglas congeladas y todos reiniciados a 500.
  - `aprobados` = pnl de examen > 0 **y** color "verde".
  - Escribe `data/estado_historial.json` y llama a `salida.escribir_estado(estado:dict, ruta="panel/estado.json")` y a `salida.escribir_bitacora(libros, ruta="panel/bitacora.xlsx")`.
- Esquema de `estado.json`: `{actualizado:iso, fase:"historial"|"en_vivo", aviso_sesgos:[str], bots:[{id, familia, generacion, padres, valor, nivel_vida, vivo, curva:[[t,v]], suerte:{...}, abiertas:[...]}], cementerio:[{id, causa, generacion, valor_final}], senales:[], graduacion:{fecha:"2027-01-02", resultado:null|[...]}}`.
- `aviso_sesgos` incluye siempre estos dos textos: "El lote se filtró por volumen final (sesgo conocido, igual para todos)." y "En vivo hasta el 2-ene solo cierran mercados cortos o ventas anticipadas: favorece a bots de corto plazo."
- `escribir_estado` escribe a un `.tmp` y luego hace `os.replace` (escritura atómica).

- [ ] Step 1: test `test_historial_con_fixture` (10 mercados sintéticos, sin red): el estado tiene las claves del esquema, la suma de bots vivos y del cementerio cuadra y el examen arranca en 500. Test `test_escritura_atomica`.
- [ ] Steps 2–4.
- [ ] Step 5: corrida real con red, primero `--max-mercados 300` y luego 2000. Anotar tiempo y conteos.
- [ ] Step 6: commit `feat: fase historial con examen`.

### Task 8: Panel HTML

**Files:** Create `panel/index.html`, `panel/app.js`, `panel/estado.ejemplo.json`.

Una sola página, legible en celular, que lee `estado.json` con fetch. Si no existe, muestra "Sin datos todavía". Secciones:
- Encabezado con fase y "actualizado hace X".
- Avisos de sesgos.
- **Ranking:** valor, nivel de vida y la barra Suerte←→Habilidad (gris/rojo/amarillo/verde, con texto "le ganó a N de 100 al azar" y "sin sus 3 mejores: sigue ganando sí/no").
- Curvas de capital en SVG simple.
- Cementerio.
- Árbol genealógico como lista indentada por padres.
- Apuestas abiertas.
- **Señales** COMPRAR/VENDER con fecha y hora.
- Enlace a `bitacora.xlsx`.
- Pie fijo: "Simulación con dinero ficticio. No es consejo de inversión. Las apuestas reales las decides y colocas tú."

- [ ] Step 1: abrir con `python -m http.server -d panel 8000` usando `estado.ejemplo.json` copiado como `estado.json` y verificar visualmente en el navegador (en escritorio y a 375 px de ancho) que aparecen todas las secciones.
- [ ] Step 2: repetir sin `estado.json` y verificar que sale "Sin datos todavía".
- [ ] Step 3: commit `feat: panel`.

**→ Punto de revisión con Patrick:** mostrarle el panel con la corrida real del historial antes de seguir.

### Task 9: Fase 2 — en vivo y graduación

**Files:** Create `arena/en_vivo.py`, `tests/test_en_vivo.py`.

**Interfaces:**
- **Consumes:** Tasks 1, 4, 6, 7 (salida).
- **Produces:** `python -m arena.en_vivo --iniciar` y `python -m arena.en_vivo --paso`.
  - `--iniciar`: toma los `aprobados` de `data/estado_historial.json`, los reinicia a 500 y guarda `data/estado_vivo.json`. **Si no hay aprobados**, toma los 5 mejores del examen y los marca "en prueba (no aprobó historial)", y el panel lo dice.
  - `--paso`:
    1. Baja los mercados abiertos (vol_min 50000; `fin` dentro de 60 días).
    2. Toma para cada uno un punto de precio actual (el último de `bajar_serie` sin caché, o el campo de precio de Gamma).
    3. Corre `simulador.paso`, liquida los cerrados y aplica la evolución semanal (domingo 00:00 UTC).
    4. Registra las señales COMPRAR/VENDER con hora UTC.
    5. Si `hoy >= 2027-01-02` y la graduación no se ha hecho, gradúa según las Global Constraints.
    6. Escribe el estado de forma atómica.
  - Ante un `ApiError`: sale con código 1 sin escribir nada.

- [ ] Step 1: tests con API falsa:
  - `test_iniciar_toma_aprobados`.
  - `test_iniciar_sin_aprobados_marca_en_prueba`.
  - `test_paso_no_escribe_si_api_falla`.
  - `test_graduacion_solo_desde_2_enero` (fecha inyectada 2027-01-01 → resultado null; 2027-01-02 → lista).
  - `test_sin_datos_suficientes` (bot con 12 cerradas → "sin datos suficientes").
- [ ] Steps 2–4.
- [ ] Step 5: commit `feat: fase en vivo y graduación`.

### Task 10: GitHub (Actions cada 6 h + Pages)

**Files:** Create `.github/workflows/en_vivo.yml`, `.github/workflows/pages.yml`, `README.md` (en español: qué es, cómo ver el panel, avisos).

- **`en_vivo.yml`:**
  - `on: schedule: cron "17 */6 * * *"` + `workflow_dispatch`.
  - `permissions: contents: write`. **Sin `secrets`**.
  - Pasos: checkout → setup-python 3.12 → `pip install -r requirements.txt` → `python -m arena.en_vivo --paso` → commit de `data/estado_vivo.json` y `panel/` si hubo cambios, con el autor `arena-bot`.
- **`pages.yml`:** publica `panel/` con `actions/deploy-pages` al hacer push a main.
- Patrick crea la cuenta y el repositorio público **él mismo** (Claude no escribe contraseñas ni códigos). Claude le da los pasos y los comandos `git remote add` / `git push`. Patrick hace el primer push e inicia sesión cuando Git se lo pida en el navegador.

- [ ] Step 1: `grep -rn "secrets\.\|private_key\|PRIVATE\|mnemonic" .` → sin resultados.
- [ ] Step 2: verificar que `python -m arena.en_vivo --iniciar` corre localmente y luego hacer commit.
- [ ] Step 3: con Patrick, después del push: correr el workflow a mano (workflow_dispatch) y confirmar que aparece un commit de `arena-bot` y que el panel abre en `https://<usuario>.github.io/<repo>/`.
- [ ] Step 4: commit `chore: workflows de GitHub`.
