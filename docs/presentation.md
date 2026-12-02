# Guion de la presentación · TRM Forecasting & Risk

Documento vivo del equipo GitHug para contar la historia del proyecto. Cada sección es una o dos
diapositivas: el mensaje, la evidencia (con su notebook) y qué mostrar. Los números son de
**validación (2023–2024)**, salvo que se diga otra cosa; el test (2025+) todavía no se ha usado.
Fuente de los números: `docs/technical-notes.md` y los notebooks `1_1` a `1_5`.

## 1. Definición del problema

- **Mensaje.** Un importador o exportador tiene dólares que liquidar en los próximos 10 días
  hábiles. ¿Qué día lo hace y cuánto riesgo corre?
- **Hipótesis original.** Un modelo con la dinámica de la TRM, su volatilidad y variables de
  Colombia y EE. UU. elige un día mejor que liquidar siempre el primero.
- **Por qué hacen falta trayectorias.** "¿Qué día es el mejor?" depende de todo el camino de los
  10 días, no de un pronóstico por día. Con modelos parecidos a la caminata aleatoria, elegir el
  mínimo o el máximo de pronósticos puntuales siempre da el día 1.
- **Mostrar.** Ejemplo: USD 100.000; entre el mejor y el peor día de una ventana hay en promedio
  unos COP 7 millones (el oráculo, 70 COP/USD).

## 2. Bases de datos

- TRM: SUAMECA por día hábil colombiano (el objetivo), cruzada con datos.gov.co `ceyp-9c7c`
  (coinciden en el 100 % de 4.469 fechas).
- BanRep: curva TES (pesos y UVR a 1, 5 y 10 años), IBR overnight, tasa de política,
  exportaciones FOB e importaciones CIF.
- FRED: 13 series de EE. UU. y globales (tasas, VIX, petróleo, Nasdaq, monedas de la región, índices del dólar).
- **Mensaje clave: la fecha de publicación importa.** Con la regla ingenua ("lo fechado en D−1 se
  conoce en D"), el peso mexicano, el real y los índices del dólar correlacionan 0,42–0,56 con un
  movimiento de la TRM que todavía no se conocía. Con la fecha real de publicación (ALFRED), la
  correlación baja a 0,02–0,04. Sin este cuidado, todo modelo parece funcionar.
- Resultado: 4.615 orígenes (2008–2026) × 110 columnas (notebook 1_2).

## 3. Profiling de los datos (train 2008–2022, notebook 1_1)

| Medida | Valor | Qué significa para el negocio |
|---|---|---|
| ADF del nivel | p = 0,97 | El nivel no vuelve a una media: no se pronostica "el precio justo", se modelan cambios |
| Autocorrelación de los retornos | 0,167 a 1 día | Muy poca memoria; sale de que la TRM es un promedio del día. Como mucho, ~3 % de la varianza a 1 día es predecible |
| Efectos ARCH | p ≈ 1e-119; α + β = 0,997 | La volatilidad se agrupa y dura: días agitados traen días agitados. Esto **sí** se puede pronosticar |
| Volatilidad anual | 6 % (2013) a 20 % (2008) | El riesgo cambia mucho según el periodo |
| Curtosis en exceso | 4,8 (t de Student, ν ≈ 8,7) | Colas pesadas: los movimientos grandes son más frecuentes que en una normal |
| Días con TRM ya conocida | 148 (festivos de EE. UU., primer día del año) | Pronosticar esos días no tiene mérito; se marcan `known_value` |

## 4. Baselines

- **Nivel.** Persistencia (caminata aleatoria): MAE de 27 COP/USD a 1 día y de 95 a 10 días.
- **Probabilístico.** Caminatas aleatorias simuladas: bootstrap de retornos, EWMA y GARCH.
- **Decisión.**
  - Liquidar el día 1.
  - Fraccionar el monto en partes iguales.
  - El oráculo, como techo: 70 COP/USD.
- **Mensaje.** La caminata aleatoria es la referencia. "No le gana" es un resultado válido (Meese
  y Rogoff, 1983), no una razón para seguir ajustando.

## 5. Iteración 1 de modelos

- **Estadísticos** (1_3): ARIMA (5 variantes), Ridge (4 penalizaciones), GARCH(1,1), Markov de 2
  estados y momentum (8 configuraciones: ¿la tendencia reciente continúa?).
- **Deep learning** (1_4):
  - Arquitecturas: MLP, CNN 1-D, LSTM y GRU.
  - Salida: cuantiles (10, 50, 90 %) entrenados con pérdida pinball, para 10 horizontes a la vez.
  - Configuraciones: 48 (4 arquitecturas × 2 ventanas × 2 anchos × 3 conjuntos de variables).
  - Selección de variables con probes de ruido y selección hacia adelante.
- **Protocolo.**
  - Walk-forward: en cada origen el modelo solo ve lo publicado hasta ese día.
  - Toda selección se hace en validación; el test se reserva para una sola corrida final.
  - En total se probaron 65 configuraciones; el conteo se declara.

## 6. Resultados de la iteración 1

- **Pronóstico puntual: nadie le gana a la caminata aleatoria.**
  - La mejor mejora es de +0,02 %.
  - Clark-West rechaza como máximo en 3 de 10 horizontes; Diebold-Mariano nunca favorece a un modelo.
  - Seguir la tendencia empeora el MAE entre 5 % y 45 %.
- **Dirección.** Acertar si sube o baja: como máximo 51,8 % (CNN), demasiado poco para notarse en pesos.
- **Intervalos: aquí sí hay diferencias.**
  - CNN cuantílica: cubre 81,2 % (nominal 80 %).
  - Trayectorias EWMA: cubren 76,5 %.
  - GARCH: su intervalo del 95 % cubre 92 % (demasiado estrecho).
- **Negocio.** La "ganancia" de los modelos es la tendencia de 2023–2024 (la TRM cayó de 4.810 a
  3.763): todos ganan importando y pierden exportando.
- **P(mejor día).** Tiene la forma de U de una caminata aleatoria (día 1 y día 10, ~18 % cada
  uno) y no sabe más que el calendario (skill de Brier ≈ 0).
- **Conclusión.** A 10 días la dirección no es predecible; el riesgo sí. La recomendación honesta
  de "qué día" es liquidar ya, porque esperar no mejora el precio esperado y sí aumenta el riesgo.

## 7. Iteración 2: del "qué día" al "cuánto riesgo y cómo cubrirlo"

- **Ensamble de 2 modelos.**
  - La CNN cuantílica da el tamaño del riesgo por horizonte (mejor calibrada).
  - Las trayectorias EWMA dan la forma conjunta día a día y las colas.
  - Las trayectorias se reescalan para que su rango coincida con el de la red.
- **Por qué no ensamblar pronósticos puntuales.** Promediar modelos que ya son casi la caminata
  aleatoria da otra caminata aleatoria.
- **Herramientas que usa un tesorero.**
  - **Forward indicativo** por paridad de intereses (IBR vs. tasa Fed): lo que puedes fijar hoy.
  - **Precio objetivo**: probabilidad de que la TRM toque un nivel en N días. Con corrección de
    puente browniano, porque una orden se ejecuta durante el día y la TRM es un dato diario.
  - **Fraccionar el monto.**
- **Regla de elección, fijada antes de ver resultados.** El ensamble reemplaza a EWMA si:
  - tiene menor pinball que ambos modelos;
  - su cobertura del 10–90 % queda a ±2 puntos del 80 %;
  - y la probabilidad de alcanzar un objetivo no queda peor calibrada (Brier).

## 8. Resultados de la iteración 2 y decisiones

*(Pendiente: se llena al correr la iteración 2.)*

- Qué se descartó y por qué: deriva, momentum, la regla de mín/máx sobre pronósticos puntuales.
- Qué se quedó y por qué, con la regla de elección.
- Evaluación de negocio por estrategia (liquidar ya, forward, orden objetivo, fraccionar):
  resultado medio **y peor 5 %** (CVaR).
- Test 2025+: una sola corrida con el modelo congelado.

## 9. Pipelines y AWS

*(Pendiente: se define después de 7 y 8.)*

- Hoy, en local con Docker: corrida diaria (descarga, simula, escribe el pronóstico), API
  (FastAPI) y app (Vue).
- Para AWS, por definir: corrida programada, almacenamiento en S3, API y frontend publicados,
  seguimiento con MLflow y monitoreo de la calibración (cobertura real de las bandas).

## Decisiones abiertas que afectan la historia

- "Día 1": hoy (D) o el siguiente día hábil. Hoy se usa el siguiente día hábil.
- Spread del banco (beneficio neto). Hoy `min_edge` es 1 COP/USD, un marcador.
- Exportaciones e importaciones sin vintages: ¿se excluyen o se aceptan como excepción?
