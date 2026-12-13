# Arena Polymarket

Unos bots compiten apostando con **dinero ficticio** (500 USD cada uno) en mercados de Polymarket. Usan precios y resultados reales y públicos.

- Los bots **mueren** si pierden el 70%.
- Los que ganan **tienen hijos** con reglas parecidas.
- Una barra indica si el éxito de cada bot parece **suerte o habilidad**: se le compara con 100 bots que apuestan al azar.

**Nada de este proyecto coloca apuestas reales ni usa claves, wallets ni cuentas de Polymarket.**
Las apuestas reales, si las hay, las decide y coloca Patrick a mano.

## Fases

1. **Historial:** los bots entrenan con mercados ya resueltos y luego presentan un examen con fechas que nunca vieron.
   ```
   python -m arena.historial --desde 2025-06-01 --hasta 2026-11-30 --max-mercados 2000
   ```
2. **En vivo:** los que aprueban apuestan "de mentira" en mercados abiertos cada 6 horas, en GitHub Actions.
   ```
   python -m arena.en_vivo --iniciar    # una sola vez
   python -m arena.en_vivo --paso       # lo corre GitHub cada 6 h
   ```
3. **Graduación, el 2 de enero de 2027.** Un bot se gradúa solo si cumple todo esto en vivo:
   - ganó después de costos;
   - su barra está en verde (le ganó a más del 95% de los bots al azar);
   - tiene al menos 30 apuestas cerradas.

## Panel

Ábrelo en `https://<tu-usuario>.github.io/<repositorio>/`.
Para verlo en tu computadora:
```
python -m http.server -d panel 8000
```
y después abre `http://localhost:8000`.

## Entrenador (Claude)

En cualquier sesión, pídele a Claude: *"revisa el ranking de la arena y propón estrategias nuevas"*.
Claude agrega familias nuevas en `arena/estrategias.py`, las prueba primero con el historial y las suma al torneo.

## Avisos

- **Es una simulación.** Los resultados pasados no garantizan nada. No es consejo de inversión.
- **Legalidad en México:** según fuentes secundarias (nov-2026), México no aparece entre los países bloqueados, pero su situación es una zona gris. Antes de usar dinero real, confírmalo en la página oficial de Polymarket y revisa el tema fiscal con tu contador.
- **Sesgos conocidos:**
  - el lote del historial se filtró por volumen final;
  - la prueba en vivo de 3 semanas favorece a los bots de corto plazo.

## Pruebas

```
python -m pytest -q
```
