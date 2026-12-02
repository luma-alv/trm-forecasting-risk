# Guion de la presentación · Pulso TRM (10 minutos)

Documento vivo del equipo GitHug. La presentación dura **10 minutos** y se organiza en los **tres
momentos** que califican los tres cursos: estadística, aprendizaje profundo y MLOps. Cada bloque
indica la idea que debe quedar, qué mostrar y qué decir. El detalle está en
`docs/methodology.md` (en español, para explicar) y en `docs/technical-notes.md` (números por
experimento).

Datos: train 2008–2022 (15 años, 3.674 días hábiles), validación 2023–2024 (2 años, 489) y test
2025 → 2026-10-19 (≈ 1,8 años, 438), este último usado una sola vez.

| Min. | Bloque | Momento | Idea que debe quedar |
|---|---|---|---|
| 0:00–1:00 | 1. Problema | — | Un importador/exportador debe elegir día y aceptar un riesgo |
| 1:00–2:00 | 2. Datos | Estadística | 6 fuentes, alineadas por fecha de publicación |
| 2:00–3:30 | 3. Profiling | Estadística | La dirección es ruido; la volatilidad tiene memoria |
| 3:30–4:00 | 4. Baseline | Estadística | La caminata aleatoria es la referencia |
| 4:00–5:30 | 5–6. Iteración 1 | Estadística + DL | Nadie le gana a la caminata aleatoria; la CNN calibra el riesgo |
| 5:30–7:00 | 7–8. Iteración 2 | DL | El ensamble gana en validación y empata en el test; el forward reduce el peor caso |
| 7:00–9:00 | 9. Pipeline y app | MLOps | El sistema corre solo cada día, con o sin buen modelo |
| 9:00–10:00 | Conclusiones | — | El valor está en medir y cubrir el riesgo |

---

## 1. El problema (1 min)

- **Decir.** "Una empresa debe pagar o recibir USD 100.000 en los próximos 10 días hábiles. Entre
  el mejor y el peor día de esa ventana hay en promedio unos COP 7 millones. ¿Qué día liquida y
  cuánto arriesga?"
- **Hipótesis.** Un modelo con la historia de la TRM, su volatilidad y variables de Colombia y EE.
  UU. elige un día mejor que liquidar siempre el primero.
- **Por qué trayectorias.** Para saber qué día será el más barato hay que simular el camino
  completo de los 10 días (2.000 escenarios), no un pronóstico por día.

## 2. Datos (1 min) · momento estadístico

- **Fuentes.**
  - TRM de SUAMECA (BanRep): la variable objetivo, verificada contra datos.gov.co (100 % de
    coincidencia).
  - BanRep: curva TES, IBR, tasa de política y comercio exterior.
  - FRED: 13 series de EE. UU. y globales (tasas, VIX, petróleo, Nasdaq, peso mexicano, real
    brasileño, índices del dólar).
- **Por qué más fuentes.** La TRM sola no anticipa su dirección. Combinamos variables muy volátiles
  (otras monedas, VIX, petróleo) con otras más estables (tasas, comercio) que podrían anticipar la
  tendencia.
- **Mostrar el hallazgo de fuga.** Con la regla ingenua, el peso mexicano "predice" la TRM
  (correlación de 0,42–0,56). Con la fecha real de publicación, la correlación cae a 0,02–0,04.
  **Mensaje: sin este cuidado, cualquier modelo parece funcionar.**

## 3. Profiling (1,5 min) · momento estadístico

| Medida | Valor | Qué significa | Qué decidimos |
|---|---|---|---|
| ADF del nivel | p = 0,97 | No hay un "precio justo" al que vuelva | Modelar retornos, no niveles |
| Autocorrelación | 0,167 a 1 día | Casi sin memoria, y la que hay viene de que la TRM es un promedio diario | La dirección es casi impredecible |
| Efectos ARCH | p ≈ 1e-119, α + β = 0,997 | La volatilidad se agrupa y dura | **El riesgo sí se puede pronosticar** |
| Curtosis en exceso | 4,8 | Más movimientos extremos que en una normal | Simular con choques históricos, no con la normal |
| Volatilidad anual | 6 % a 20 % | Regímenes muy distintos | Volatilidad adaptativa (EWMA) |

**Decir:** "La estadística nos dijo desde el principio dónde está el valor: no en adivinar si sube
o baja, sino en medir cuánto se puede mover."

## 4. Baseline (0,5 min)

- **Pronóstico:** la caminata aleatoria (la TRM de mañana es la de hoy). Su error medio va de 27
  COP/USD a 1 día a 95 a 10 días.
- **Decisión:** liquidar el día 1, fraccionar y el oráculo como techo (70 COP/USD).
- **Mensaje.** Desde Meese y Rogoff (1983), la caminata aleatoria es muy difícil de vencer en tipos
  de cambio. "No ganarle" es un resultado válido.

## 5–6. Iteración 1 y sus resultados (1,5 min) · estadística + deep learning

- **Cómo entrenamos (walk-forward).**
  - En cada día de validación el modelo solo ve lo que existía hasta ese día.
  - Los estadísticos se reajustan cada 10 días con ventana creciente desde 2008.
  - Las redes se entrenan con 2008–2020 y se detienen con 2021–2022.
  - Toda elección se hace en validación.
- **Estadísticos.** ARIMA (el mejor es la caminata aleatoria), Ridge (−1,3 %), GARCH y Markov
  (pronostican la volatilidad) y momentum (seguir la tendencia empeora hasta 45 %).
- **Deep learning.**
  - 48 redes: MLP, CNN, LSTM y GRU, con salida en cuantiles (10, 50 y 90 %) y pérdida pinball.
  - Gana la **CNN 1-D**: 2 capas convolucionales de 64 filtros sobre 20 días, ≈ 25.000 parámetros.
  - Ganó por intervalo, no por dirección: cubre 81 % con un nominal de 80 %. Detecta patrones
    locales de volatilidad y, con pocos datos, sobreajusta menos que una LSTM.
- **Resultado.**
  - Ningún modelo le gana a la caminata aleatoria en la mediana (el mejor, +0,02 %).
  - Las variables exógenas no ayudan: la información llega al precio el mismo día en que se conoce.

## 7–8. Iteración 2 y decisiones (1,5 min) · deep learning

- **Ensamble.** La CNN dice **cuánto** se puede mover la TRM, y las trayectorias EWMA dicen
  **cómo** (qué día es el más bajo, colas pesadas). Reescalamos los 2.000 escenarios al ancho de
  la CNN.
- **Regla fijada antes de correr, y su resultado:**

| | Validación | Test (una sola vez) |
|---|---|---|
| Pinball CNN / EWMA / ensamble | 21,50 / 21,57 / **21,34** | 17,02 / **16,66** / 16,69 |
| Cobertura del 80 % | 81 % / 77 % / 82 % | 71 % / 77 % / 73 % |

- **Decir:** "El ensamble ganó en validación y empató en el test: los intervalos de la red fueron
  demasiado estrechos para 2025, cuando la TRM cayó de 4.409 a 3.175. No lo promovimos: además,
  dos de sus variables no se pueden descargar a diario."
- **Estrategias (por USD, frente a liquidar el día 1):**
  - Esperar al día 10: peor caso de −166 a −254 COP/USD; el resultado depende de la tendencia.
  - Fraccionar: reduce el riesgo a la mitad.
  - **Forward:** el peor caso más corto (−54 a −87). El exportador gana el diferencial de tasas
    (+12); para el importador es el costo del seguro.
  - Regla del modelo: siempre recomienda el día 1.

## 9. Pipeline, app y AWS (2 min) · momento MLOps

- **Mostrar la app en vivo (Pulso TRM):** recomendación, rango de riesgo, forward y precio objetivo.
- **Arquitectura por zonas:**
  - 00-data: datos.
  - 01: experimentación con notebooks, MLflow y walk-forward.
  - 02: producción. Un batch diario descarga TRM, FRED e IBR, valida, simula y escribe el
    pronóstico.
  - 03: API FastAPI.
  - 04: app Vue.
  - Corre en AWS y también en local con Docker Compose.
- **Mensaje clave para el curso:** el pipeline funciona de punta a punta, todos los días y con
  datos reales, **sin importar qué tan bueno sea el modelo**. Cambiar de modelo es cambiar un
  módulo de 02.
- **AWS** (desplegado el 2026-12-02 en us-east-2; la primera corrida pasó los 12 pasos en 7 min
  18 s; app en https://dni7t9roffpvb.cloudfront.net). Detalle, diagrama y
  cifras en `docs/presentation-context.md`, secciones 8 y 9:
  - EventBridge Scheduler arranca el pipeline todos los días a las 06:00 hora de Bogotá.
  - Step Functions corre 9 pasos en Fargate: ingesta, validación, curado, features, predicción,
    validación, publicación, catálogo y monitoreo.
  - El lago S3 tiene capas raw → curated → features → predictions → monitoring.
  - La app se sirve por CloudFront, y la API por Lambda, que solo lee el pronóstico publicado.
  - El primer domingo de cada mes se reentrena con una compuerta de promoción y rollback por
    puntero.
  - Una alarma avisa si la cobertura de las bandas baja de 70 %, que es la lección del test.

## Conclusiones (1 min)

1. A 10 días, la dirección del dólar no es predecible: ni la estadística, ni 48 redes, ni 28
   variables externas le ganan a la caminata aleatoria. El dólar responde a choques globales que
   llegan al precio el mismo día.
2. El riesgo sí es medible y pronosticable, y ahí está el valor: rangos calibrados y escenarios.
3. Para el cliente, la pregunta cambia de "qué día" a "cuánto riesgo y cómo cubrirlo": liquidar
   ya, fraccionar o usar un forward.
4. El sistema completo (datos, modelo, API, app) corre solo y está listo para AWS.

## Decisiones abiertas que afectan la historia

- "Día 1": hoy (D) o el siguiente día hábil. Hoy se usa el siguiente día hábil.
- Spread del banco: los resultados son brutos; `min_edge` es 1 COP/USD, un marcador.
- Exportaciones e importaciones sin vintages: hoy se aceptan con un rezago de 60 días.
