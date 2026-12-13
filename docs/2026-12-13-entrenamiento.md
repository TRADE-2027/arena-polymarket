# Entrenamiento serio de los bots (aprobado por Patrick el 13-dic-2026)

**Meta:** que a base de práctica salgan bots realmente útiles. Si no sale ninguno, la conclusión honesta es "no hay ventaja que supere los costos".

## Cambios

1. **Más práctica.** Mercados resueltos de nov-2022 a nov-2026, unos 5,600. Pasos de 6 h, igual que en vivo.
2. **Memoria de errores por bot:**
   - `memoria` (0–1): apuesta menos, o deja de entrar, en la categoría donde perdió más de la mitad de sus últimas 10 apuestas.
   - `freno_racha` (0–1): apuesta menos tras pérdidas seguidas.
   - Ambos parámetros evolucionan con los hijos.
   - Categorías: deportes, política, economía, cripto y otros. Salen de datos conocidos desde que el mercado abre.
3. **Variedad:** 24 bots y nunca menos de 2 por familia.
   - *Decisión de Claude:* no hay cruces entre familias distintas, porque sus reglas no son compatibles. La variedad la dan el mínimo por familia y las familias nuevas.
4. **Examen estricto.** Para ser "útil", un bot debe cumplir todo esto:
   - ganar después de costos;
   - barra verde (supera al 95% de 100 bots al azar);
   - seguir ganando con **costos dobles** (0.04);
   - ganar en **al menos 2 de 3 tramos** del examen.
5. **Familias nuevas del entrenador:**
   - Salen del análisis de calibración (`arena/analisis.py`): ¿el precio del favorito acierta lo que dice, según la categoría y las horas que faltan para el cierre?
   - El análisis usa **solo** mercados que cierran antes del corte del examen.

## Regla anti-autoengaño

El examen (último tercio del periodo) no se mira para diseñar nada. La prueba final de verdad es la fase en vivo hasta el 2-ene-2027.
