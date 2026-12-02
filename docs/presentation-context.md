# Contexto completo para la presentación · Pulso TRM

Este documento reúne **todo** el contexto del proyecto en un solo lugar, para que otra persona o
modelo de lenguaje pueda armar la presentación sin abrir el código. Está escrito el 2026-12-02.

**Cómo usarlo (para quien arme la presentación)**
- Cada número dice su **partición** (train, validación o test) y de dónde sale. No mezclar
  particiones en una misma cifra.
- La presentación dura **10 minutos** y se califica en tres cursos: métodos estadísticos,
  aprendizaje profundo y sistemas de aprendizaje automático (MLOps en AWS). El guion por minutos
  está en `docs/presentation.md`; este documento es la materia prima.
- No inventar resultados. Si algo dice "no desplegado" o "decisión abierta", así se presenta.
- Fuentes del repositorio:
  - `docs/methodology.md`: explicación pedagógica.
  - `docs/technical-notes.md`: números por experimento.
  - `docs/decisions.md`: decisiones con fecha y quién las tomó.
  - `05-deployment/README.md`: infraestructura AWS.
  - `configs/base.json`: todos los parámetros.

---

## 1. Ficha del proyecto

| Campo | Valor |
|---|---|
| Nombre del producto | **Pulso TRM** |
| Repositorio | `trm-forecasting-risk` (GitHub `luma-alv/trm-forecasting-risk`) |
| Programa | Maestría en Ciencia de Datos y Analítica, EAFIT. Proyecto Integrador |
| Equipo | GitHug: Luisa María Álvarez García y Santiago Neusa Ruiz |
| Cursos que lo califican | Métodos estadísticos · Aprendizaje profundo · Sistemas de aprendizaje automático (MLOps en AWS) |
| Pregunta | ¿Qué día de los próximos 1–10 días hábiles conviene liquidar dólares, con qué confianza y cuánto se arriesga? |
| Respuesta corta | La dirección del dólar no es predecible a 10 días; el **riesgo** sí. El valor está en medirlo y cubrirlo |
| Estado | Modelos y evaluación terminados (test usado una sola vez el 2026-12-02). App funcionando en local con Docker. Infraestructura AWS **desplegada el 2026-12-02** en us-east-2 (5 de 6 stacks) con una primera corrida exitosa; app en https://dni7t9roffpvb.cloudfront.net |

---

## 2. El problema de negocio

**Usuario.** Una empresa colombiana que importa o exporta y debe pagar o recibir dólares en una
ventana de hasta 10 días hábiles.

**Ejemplo para abrir la presentación.** Una empresa debe liquidar USD 100.000 en los próximos 10
días hábiles. Entre el mejor y el peor día de esa ventana hay en promedio unos **COP 7 millones**
(el "oráculo", que sabe el futuro, gana 70 COP/USD frente a liquidar el primer día).

**Regla de decisión.**
- **Importador** (paga USD): le conviene el día con la TRM más baja.
- **Exportador** (recibe USD): le conviene el día con la TRM más alta.

**Por qué hacen falta trayectorias y no pronósticos por día.** "¿Qué día será el más barato?"
depende del camino completo de los 10 días. Por eso el sistema simula **2.000 trayectorias
conjuntas** de la TRM y cuenta en cuántas cada día resulta ser el mínimo (o el máximo). Con un
modelo cercano a la caminata aleatoria, elegir el mínimo de los pronósticos puntuales siempre
empata y cae en el día 1, así que esa regla no sirve.

**Hipótesis.** Un modelo con la historia de la TRM, su volatilidad y variables de Colombia y EE.
UU. elige un día de liquidación con mejor resultado económico que liquidar siempre el primer día.

**Alcance.**
- Solo el par USD/COP, a un horizonte máximo de 10 días hábiles.
- Usa la TRM oficial, no la tasa con margen de cada banco: los resultados son **brutos**.
- Es un prototipo académico: no reemplaza coberturas reales ni la gestión de riesgo de la empresa.
- Si ningún modelo supera a la caminata aleatoria, se reporta como hallazgo.

**Unidad de análisis.** Un **origen** es un día hábil colombiano *t* en la mañana, con todo lo
publicado hasta ese momento. Desde cada origen se pronostican los días hábiles *t*+1 a *t*+10 (los
**horizontes** h = 1…10). La variable objetivo es la **TRM vigente en cada día hábil colombiano**
(SUAMECA, Banco de la República).

---

## 3. Datos

### 3.1 Fuentes

| Fuente | Qué aporta | Uso |
|---|---|---|
| SUAMECA (BanRep) | TRM por día hábil (variable objetivo); IBR overnight (serie 241) | Investigación y producción |
| datos.gov.co, conjunto `ceyp-9c7c` | TRM certificada (vigencia desde / hasta) | Cruce de verificación (100 % de coincidencia con SUAMECA) y fuente diaria de producción |
| BanRep (exportaciones manuales) | Curva TES (pesos y UVR, 1, 5 y 10 años), tasa de política, exportaciones FOB, importaciones CIF | Solo investigación |
| FRED / ALFRED (Reserva Federal de St. Louis) | 13 series: Fed funds (DFF), Tesoros a 3 meses, 2 y 10 años, inflación implícita, índices del dólar, VIX, Brent, WTI, peso mexicano, real brasileño, Nasdaq | Investigación (con fecha de primera publicación) y producción (7 "conductores" + DFF para el forward) |

En producción se descargan cada día: la TRM (datos.gov.co, sin llave), el IBR (SUAMECA, sin
llave) y 8 series de FRED (necesita `FRED_API_KEY`). Las 7 series que se muestran como
"conductores" son Brent, Nasdaq, índice amplio del dólar, VIX, Tesoro a 10 años, peso mexicano y
real brasileño.

### 3.2 Partición (fija, por fecha, nunca al azar)

| Partición | Fechas | Años | Orígenes (días hábiles) | Para qué |
|---|---|---|---|---|
| Train | 2008-01-02 → 2022-12-30 | 15 | 3.674 | Estimar los modelos |
| Validación | 2023-01-02 → 2024-12-31 | 2 | 489 | **Elegir**: modelo, hiperparámetros, variables, regla |
| Test | 2025-01-02 → 2026-10-19 (`as_of_date`) | ≈ 1,8 | 438 | **Confirmar una sola vez**, con todo congelado (se usó el 2026-12-02) |

Por qué así:
- **15 años de train** cubren varios regímenes: la crisis de 2008, el dólar en 1.800 (2011–2013),
  el choque petrolero de 2014–2015 (de 1.900 a 3.300), la pandemia y el pico de 5.000 en 2022.
- **2 años de validación** dan unos 4.800 pares origen × horizonte, suficientes para pruebas
  formales, e incluyen una caída fuerte (de 4.810 a 3.760).
- **El test** se usó una sola vez. Si se usara para elegir, dejaría de medir lo que pasa fuera de
  muestra.

### 3.3 El hallazgo de fuga de información (diapositiva fuerte)

Un dato de FRED fechado ayer puede publicarse hoy en la tarde, cuando la decisión ya se tomó en la
mañana.
- Con la regla ingenua ("lo fechado en D−1 se conoce en D"), el peso mexicano y los índices del
  dólar se correlacionan **0,42–0,56** con la TRM: parece que predicen.
- Con la fecha real de primera publicación (ALFRED), la correlación cae a **0,02–0,04**.

**Mensaje: sin este cuidado, cualquier modelo parece funcionar.** Toda variable externa se alinea
por fecha de publicación más un rezago (`align_asof`). Los valores demasiado viejos se descartan;
nada se imputa.

### 3.4 Lo que dijo la estadística (notebook 1_1, train)

| Medida | Valor | Qué significa | Decisión |
|---|---|---|---|
| ADF del nivel | p = 0,97 | Raíz unitaria: no hay un "precio justo" al que vuelva | Modelar retornos logarítmicos, no niveles |
| Autocorrelación de retornos | 0,167 a 1 día | Casi sin memoria; la poca que hay sale de que la TRM es un promedio diario | La dirección es casi impredecible (~3 % de la varianza a 1 día) |
| Efectos ARCH | p ≈ 1e-119; α + β = 0,997 | La volatilidad se agrupa y persiste | **El riesgo sí se puede pronosticar** |
| Curtosis en exceso | 4,8 | Colas pesadas | Simular con choques históricos, no con la normal |
| Volatilidad anual | 6 % (2013) a 20 % (2008) | Regímenes muy distintos | Volatilidad adaptativa (EWMA) |

Frase para la diapositiva: *"La estadística nos dijo desde el principio dónde está el valor: no en
adivinar si sube o baja, sino en medir cuánto se puede mover."*

Calendario: los festivos de EE. UU. y el primer día hábil del año **repiten** la TRM del día
anterior (marcados `known_value`).

---

## 4. Modelos y resultados de investigación

### 4.1 Protocolo: walk-forward

En cada origen el modelo solo ve lo que existía hasta ese día; el pronóstico se compara después con
lo que realmente pasó.
- **Estadísticos** (ARIMA, GARCH, Markov): ventana creciente desde 2008, reajuste cada 10 orígenes.
- **Redes:** pesos con 2008–2020 y parada temprana con 2021–2022. Para el test: pesos con
  2008–2022 y parada temprana con 2023–2024. Tienen embargo de 10 días entre ambos bloques.
- **Escalado y selección de variables:** solo con train.
- **Baselines obligatorios:**
  - persistencia (caminata aleatoria) y caminata aleatoria con deriva;
  - para probabilidades, bootstrap y GARCH simulado;
  - para la decisión, liquidar el día 1, un día al azar, fraccionar, y el oráculo como techo.

### 4.2 Iteración 1 (notebooks 1_3, 1_4, 1_5; validación)

**Baseline: caminata aleatoria** (la TRM de mañana es la de hoy). Su error medio (MAE) va de **27
COP/USD a 1 día a 95 COP/USD a 10 días**. Desde Meese y Rogoff (1983), es muy difícil de vencer en
tipos de cambio.

**Estadísticos (1_3):**
- ARIMA: el mejor de 4 órdenes es (0,1,0), que es exactamente la caminata aleatoria.
- Ridge con rezagos: empeora el MAE en 1,3 %.
- GARCH(1,1) y Markov de 2 estados: pronostican volatilidad. GARCH gana solo a 1–2 días, y su
  intervalo del 95 % cubre 92 %.
- Momentum (seguir la tendencia): empeora el MAE entre 5 % y 45 %.

**Aprendizaje profundo (1_4):**
- **Objetivo:** el retorno acumulado a 1…10 días dividido por la volatilidad esperada (σ·√h). Así
  la red aprende la forma del movimiento, no su tamaño.
- **Salida:** cuantiles 10, 50 y 90 % por horizonte, entrenados con pérdida pinball.
- **Configuraciones:** 48 = 4 arquitecturas (MLP, CNN 1-D, LSTM, GRU) × ventanas de 20 o 60 días
  × 32 o 64 neuronas × 3 conjuntos de variables. La elección fue por pinball en validación, con la
  regla fijada antes de ver resultados.
- **Ganadora: `cnn1d_w20_h64_forward`.**
  - Arquitectura: 20 días × 9 canales → Conv1D(64, k=3) → Conv1D(64, k=3) → [promedio; último
    día] + día de la semana → Dense(64) → 30 salidas.
  - ≈ 24.800 parámetros.
  - Entrenamiento: Adam con lr 0,001, lotes de 256, hasta 200 épocas, paciencia 15, semilla 2026.
- **Por qué ganó:** es la mejor calibrada (cubre **81,2 %** con un nominal de 80 %). Con unos 3.600
  orígenes, una LSTM sobreajusta más.
- **Su límite:** la mediana no le gana a la caminata aleatoria (−0,7 % en MAE).

**Resultado de la iteración 1 (1_5):**
- Ningún modelo le gana a la caminata aleatoria en la mediana (la mejor mejora es +0,02 %).
  Clark-West rechaza en 3 de 10 horizontes como máximo.
- Las variables externas no ayudan: la información llega al precio el mismo día en que se conoce.
- P(mejor día) tiene forma de U (día 1 o día 10) y no sabe más que el calendario.

Pruebas formales usadas: Diebold-Mariano (con HAC y corrección HLN), Clark-West (modelos anidados),
Pesaran-Timmermann (dirección), pinball y cobertura.

### 4.3 Iteración 2 (notebook 1_6): ensamble, estrategias y el único test

**Ensamble.** La CNN dice **cuánto** se puede mover la TRM y las trayectorias EWMA dicen
**cómo**: qué día es el más bajo y las colas pesadas. Cada día de las 2.000 trayectorias se
reescala al rango 10–90 % de la CNN y se recentra.

**Regla fijada antes de correr.** El ensamble reemplaza a EWMA si, en validación:
1. tiene menor pinball que ambos;
2. su cobertura queda a ±2 puntos del 80 %;
3. su Brier para "tocar ±1,5 %" no es peor que el de EWMA.

| | Validación (2023–2024, 479 orígenes) | Test (2025–2026, 428 orígenes, una sola vez) |
|---|---|---|
| Pinball CNN / EWMA / ensamble | 21,50 / 21,57 / **21,34** | 17,02 / **16,66** / 16,69 |
| Cobertura del 80 % | 81,1 % / 76,6 % / 81,7 % | 71,4 % / 76,8 % / 73,4 % |
| MAE de la CNN frente a la caminata aleatoria | −0,7 % | −0,8 % |

- En validación el ensamble cumple la regla; **en el test empata con EWMA**. Los intervalos de la
  CNN quedaron estrechos para 2025, cuando la TRM cayó de 4.409 a 3.175.
- **No se promueve:** además, dos de sus seis variables (TES a 10 años y comercio exterior) salen
  de exportaciones manuales que el batch diario no puede descargar.
- **Producción usa trayectorias EWMA** (sección 5).

**Estrategias de liquidación** (COP por USD frente a liquidar el día 1; validación / test):

| Estrategia | Exportador, media | Importador, media | Peor 5 % (CVaR) |
|---|---|---|---|
| Esperar al día 10 | −8 / −24 | +8 / +24 | −166 a −254 |
| Fraccionar en 10 partes | −5 / −12 | +5 / +12 | −99 a −134 |
| Orden a ±1,5 % | −21 / −28 | −9 / +11 | −166 a −254 |
| Forward a 10 días | **+12 / +11** | −12 / −11 | **−54 a −87** |
| Regla del modelo | 0 (siempre el día 1) | 0 | 0 |

- **Esperar es apostar:** el resultado sigue la tendencia del periodo, no un pronóstico.
- **Fraccionar** reduce el peor caso a la mitad sin pronosticar nada.
- **El forward** es el que menos duele en el peor caso. Para el exportador suma el diferencial de
  tasas (IBR > Fed); para el importador ese diferencial es el costo del seguro (≈ 12 COP/USD, unos
  COP 1,2 millones por USD 100.000).

### 4.4 Conclusiones de investigación

1. A 10 días, la dirección del dólar no es predecible: ni la estadística, ni 48 redes, ni 28
   variables externas le ganan a la caminata aleatoria.
2. El riesgo sí es medible y pronosticable: intervalos calibrados y escenarios.
3. Para el cliente, la pregunta cambia de "qué día" a "cuánto riesgo y cómo cubrirlo": liquidar ya,
   fraccionar o usar un forward.
4. "No le ganamos a la caminata aleatoria" es un resultado válido, con pruebas formales y sin
   ajustar hasta ganarle.

---

## 5. Cómo se hace una predicción en producción (paso a paso)

**Modelo en producción:** trayectorias EWMA con **simulación histórica filtrada**, campeón
`paths_ewma/v1`. Parámetros en `configs/base.json → trajectories`: λ = 0,94, calentamiento de 20
días, 2.000 trayectorias, semilla 2026, sin deriva.

1. **Serie de entrada:** la TRM vigente por día hábil colombiano desde 2007-01-01 hasta el origen
   (unas 4.870 observaciones).
2. **Retornos:** r_t = log(TRM_t / TRM_{t−1}).
3. **Volatilidad EWMA:** σ²_t = λ·σ²_{t−1} + (1 − λ)·r²_{t−1}, con λ = 0,94. Cada día usa solo los
   retornos hasta el día anterior.
4. **Choques estandarizados:** z_t = r_t / σ_t sobre toda la historia. Conservan las colas pesadas
   reales sin suponer una distribución normal.
5. **Simulación de 10 días, 2.000 veces:**
   - en cada día simulado se toma al azar un choque histórico z;
   - el retorno simulado es σ·z;
   - la varianza se actualiza con ese retorno, así que un día simulado agitado hace más agitados
     los siguientes (el agrupamiento de volatilidad de la sección 3.4).
6. **Sin deriva (martingala):**
   - la mitad de las trayectorias es el espejo de la otra mitad (choques antitéticos);
   - se resta la corrección de convexidad;
   - así el nivel esperado se queda en la TRM de hoy, y el modelo no "apuesta" a una tendencia.
7. **Semilla por origen:** `[2026, ordinal de la fecha]`. El mismo día produce siempre las mismas
   trayectorias, y un rerun no cambia el pronóstico.
8. **Niveles:** TRM_origen × exp(retorno acumulado). Resultado: una matriz de 2.000 × 10.

**Qué se calcula a partir de las trayectorias:**
- **Cuantiles por día:** 5, 25, 50, 75 y 95 %. Son las "velas" del gráfico y el rango de riesgo.
- **P(cada día sea el mínimo)** y **P(cada día sea el máximo):** se cuenta en qué día cae el
  mínimo (o el máximo) de cada trayectoria.
- **Beneficio esperado de esperar al día d** frente al día 1: para el importador es monto × (TRM_1
  − TRM_d); para el exportador, al revés.
- **Regla de liquidación** (`choose_settlement_day`): se elige el día de mayor beneficio esperado,
  y solo se espera si ese beneficio supera `min_edge` = 1 COP/USD (un marcador, porque el spread
  real es una decisión abierta). P(mejor día) solo desempata. Con un modelo sin deriva, **la
  recomendación casi siempre es liquidar ya**: esperar no mejora el precio esperado y sí aumenta
  el riesgo.
- **Forward indicativo** por paridad de intereses: F = S·(1 + i_COP·d/360) / (1 + i_USD·d/360).
  i_COP es el IBR overnight, i_USD la tasa de fondos federales (DFF) y d los días calendario hasta
  cada día hábil. No incluye el margen del banco.
- **Precio objetivo:** la probabilidad de que la TRM toque un precio dado dentro de la ventana
  (máximo a ±20 % de la TRM vigente).
- **Estrategias:** liquidar el siguiente día hábil, fraccionar, esperar al último día y forward.
  Para cada una se calcula la ganancia esperada, los percentiles 5 y 95 % y la probabilidad de
  ganar frente a la TRM de hoy.
- **Contexto descriptivo (no entra al modelo):** cambio reciente de la TRM y de los 7 conductores,
  y su correlación con la TRM en los últimos 500 días.

**Ejemplo real (corrida del 2026-12-02, origen 2026-12-02):**
- TRM de origen: **3.490,60**.
- Día 1 (2026-12-03): rango 5–95 % de 3.411,90 a 3.570,44, mediana 3.490,27.
- Día 3: rango de 3.360,98 a 3.623,13. El abanico se abre con el horizonte.
- Forward y conductores: "ok".

---

## 6. La aplicación y la API

**API (FastAPI, `03-serving/api.py`).** Solo lee el pronóstico precalculado; nunca descarga ni
simula.

| Ruta | Parámetros | Devuelve |
|---|---|---|
| `GET /api/health` | — | Estado |
| `GET /api/forecast` | — | Resumen del mercado: historia de 120 días hábiles, cuantiles por día, escenarios de ejemplo (60), forward, conductores |
| `GET /api/settlement` | operación (importar/exportar), monto en USD (hasta 100 millones), ventana de 1 a 10 días | Día recomendado, P(mejor día), beneficio esperado por día con rango, estrategias comparadas |
| `GET /api/target` | precio objetivo, monto, ventana | Probabilidad de alcanzar el precio dentro de la ventana |

Si todavía no hay pronóstico publicado, la API responde **503**, no un error.

**App (Vue 3 + TypeScript + Chart.js, `04-application`):** un tablero de decisión en español.
- Tira de indicadores: TRM de hoy, rango, forward, volatilidad, sube o baja.
- Gráfico de velas: historia y pronóstico por día.
- Panel de decisión: la recomendación en lenguaje claro y las estrategias comparadas por ganancia
  esperada, peor caso y mejor caso.
- Paneles compactos: escenarios simulados (verdes si terminan arriba, rojos si abajo), P(mejor
  día), ganancia por día y probabilidad del precio objetivo.
- Tabla día a día bajo demanda.
- Ejemplo de mensaje cuando conviene liquidar ya: "Cualquier otro día te deja en promedio igual o
  peor y sí aumenta tu riesgo."

**Local hoy:** `docker-compose.yml` levanta tres servicios: `batch` (02, la corrida diaria), `api`
(03, puerto 8000) y `frontend` (04, puerto 8090).

---

## 7. Organización del repositorio (zonas)

| Zona | Qué es | Regla |
|---|---|---|
| `00-data/` | Datos (no versionados). En local equivale al lago S3 | Nunca se versiona |
| `01-experimentation/` | Sandbox: notebooks 1_1 a 1_6, MLflow, paquete `utils` | No importa nada de 02 |
| `02-industrialization/` | Producción: paquete `trm_forecast` (ingesta, objetivo, modelo promovido, pipeline) | No importa nada de 01 |
| `03-serving/` | API FastAPI | Solo importa `trm_forecast.predict` |
| `04-application/` | App Vue | Solo habla con 03 por HTTP |
| `05-deployment/` | AWS: 6 plantillas CloudFormation, `deploy.sh`, README | — |

**Promoción en una sola dirección:** cuando un notebook elige un modelo, su código se copia de 01
a 02. Cambiar de modelo es cambiar un módulo de 02, no el sistema.

---

## 8. Arquitectura en AWS

**Estado:** **desplegada el 2026-12-02** en us-east-2: foundation, network, pipelines, serving y
monitoring en `CREATE_COMPLETE` (falta `cicd`). La primera corrida del pipeline diario
(`manual-20261202T192942`) pasó los 12 pasos en 7 min 18 s con TRM, SUAMECA y FRED en `ok`, y
publicó el pronóstico que sirve la app en https://dni7t9roffpvb.cloudfront.net. Capturas de la consola en
`docs/presentacion_2026-12-02/figuras/aws/`.
- **Región del proyecto:** `us-east-2` (Ohio). La política de la organización niega las demás.
- **Plan de la cuenta:** FREE, con unos 97 USD de crédito. Todos los servicios usados están
  disponibles en ese plan (comprobado el 2026-12-02).

### 8.1 Principio de diseño (de la clase SI7002)

Cada responsabilidad la tiene un servicio distinto:

| Pregunta | Responsabilidad | Servicio | Por qué |
|---|---|---|---|
| ¿Cuándo? | Programador | **EventBridge Scheduler** (zona America/Bogota) | La TRM sigue el calendario colombiano; la hora no cambia con horario de verano |
| ¿En qué orden? | Orquestador | **AWS Step Functions** | Reintentos, ramas degradadas, historial auditable de cada corrida |
| ¿Cómo? | Procesamiento | **ECS Fargate** con la imagen de 02 | Son pocos MB al día: Glue o Spark costarían más sin ganar nada. Reutiliza el código pandas probado |
| ¿Dónde? | Almacenamiento | **S3** (lago y artefactos) | Barato, versionado, consultable con SQL |
| Estado | Marcas de agua, modelo campeón, llave FRED | **SSM Parameter Store** | La llave va cifrada (SecureString) |
| Catálogo | Tablas consultables | **Glue Crawler + Athena** | Auditar con SQL; tope de 1 GB por consulta |
| Registro de modelos | Versiones y campeón | S3 `models/` + puntero en SSM | Promover o revertir es mover un puntero |
| Serving | API y web | **Lambda + API Gateway HTTP + CloudFront** | Resultado precalculado: sin costo en reposo |
| Observabilidad | Alarmas y tablero | **CloudWatch + SNS** (cifrado con KMS) | Falla, frescura, fuentes degradadas, deriva de cobertura, errores de la API |
| CI/CD | Despliegue automático | **GitHub Actions con OIDC** | Sin llaves de AWS guardadas |

### 8.2 Diagrama de infraestructura

Diagrama para redibujar en la diapositiva (Mermaid):

```mermaid
flowchart LR
  subgraph Fuentes["Fuentes externas (internet)"]
    T["datos.gov.co<br/>TRM certificada"]
    S["SUAMECA BanRep<br/>IBR overnight"]
    F["FRED<br/>8 series EE. UU."]
  end
  subgraph Cuándo["¿Cuándo?"]
    EB1["EventBridge Scheduler<br/>diario 06:00 Bogotá"]
    EB2["EventBridge Scheduler<br/>1er domingo del mes 03:00"]
  end
  subgraph Orden["¿En qué orden?"]
    SF1["Step Functions<br/>pipeline diario"]
    SF2["Step Functions<br/>entrenamiento continuo"]
  end
  subgraph Cómo["¿Cómo? (VPC, subredes públicas, sin NAT)"]
    ECS["ECS Fargate<br/>imagen 02 · un paso por tarea"]
  end
  subgraph Dónde["¿Dónde? S3"]
    L["Lago de datos<br/>raw → curated → features<br/>→ predictions · monitoring"]
    A["Artefactos ML<br/>datasets · models · registry"]
  end
  SSM["SSM Parameter Store<br/>watermarks · champion · FRED key"]
  G["Glue Catalog + Athena"]
  CW["CloudWatch métricas<br/>alarmas · dashboard"]
  SNS["SNS (KMS) → correo"]
  subgraph Serving["Serving"]
    CF["CloudFront<br/>HTTPS"] -->|"/"| W["S3 web<br/>app Vue"]
    CF -->|"/api/*"| API["API Gateway HTTP<br/>→ Lambda FastAPI"]
  end
  U["Usuario"] --> CF
  EB1 --> SF1 --> ECS
  EB2 --> SF2 --> ECS
  T & S & F --> ECS
  ECS --> L & A
  ECS <--> SSM
  SF2 -->|"mueve el puntero"| SSM
  API -->|"lee predictions/latest"| L
  L --> G
  ECS --> CW --> SNS
  SF1 & SF2 -->|"falla"| SNS
  GH["GitHub Actions (OIDC)"] -->|"CloudFormation"| SF1
```

**Cómo leer el diagrama, flecha por flecha:**
1. A las **06:00 hora de Bogotá, todos los días**, EventBridge Scheduler arranca la máquina de
   estados del pipeline diario y le pasa la fecha (`as_of_date`).
2. Step Functions lanza cada paso como una **tarea de Fargate**: la misma imagen de Docker de 02,
   con un comando distinto por paso.
3. Las tareas salen a internet por **subredes públicas**: descargan de datos.gov.co, SUAMECA y
   FRED, y no aceptan tráfico de entrada. No hay NAT Gateway, que costaría unos 32 USD al mes. El
   acceso a S3 va por un endpoint de VPC.
4. Cada paso lee y escribe en el **lago S3** y guarda su estado en **SSM**: marcas de agua de cada
   fuente y qué modelo es el campeón.
5. Al publicar, el pronóstico queda en `predictions/latest/daily_forecast.json`.
6. El usuario entra por **CloudFront**: `/` sirve la app Vue desde un bucket privado y `/api/*`
   va a **API Gateway → Lambda**. Lambda corre la misma API FastAPI en un contenedor con el
   *Lambda Web Adapter*.
7. La Lambda **solo lee** el archivo publicado (con caché de 60 s por ETag): responde en
   milisegundos y no cuesta nada cuando nadie la usa.
8. El **Glue Crawler** cataloga las tablas del lago para consultarlas con **Athena** (SQL).
9. Los pasos publican **métricas en CloudWatch**. Las alarmas y cualquier corrida fallida avisan
   por **SNS** al correo del equipo.
10. El **primer domingo de cada mes a las 03:00**, otra máquina de estados reentrena el modelo y
    decide si lo promueve (sección 8.5).
11. **GitHub Actions**, con identidad federada OIDC y sin llaves guardadas, actualiza los stacks
    de pipelines y serving. El workflow todavía no está escrito; el rol sí.

### 8.3 Frecuencia (¿es batch? ¿cada cuánto?)

| Proceso | Tipo | Frecuencia | Duración esperada |
|---|---|---|---|
| Pipeline diario (ingesta → pronóstico → publicación → monitoreo) | **Batch**, inferencia precalculada | **Todos los días a las 06:00 hora de Bogotá** (`cron(0 6 * * ? *)`) | Unos minutos (9 tareas de unos 2 min, 0,5 vCPU / 1 GB) |
| Entrenamiento continuo (snapshot → entrenamiento → evaluación → compuerta) | **Batch** | **Primer domingo de cada mes a las 03:00** (`cron(0 3 ? * SUN#1 *)`) | Menos de 1 minuto por paso en local (1 vCPU / 2 GB) |
| API | **En línea**, bajo demanda | Cada visita del usuario | Milisegundos; lee un archivo ya calculado |
| Catálogo (Glue Crawler) | Batch | Al final de cada corrida diaria | — |

Detalles de la frecuencia:
- **Fines de semana y festivos:** el pipeline también corre, pero el origen es el último día hábil
  con TRM. Como la semilla depende de la fecha de origen, el pronóstico es el mismo del día hábil
  anterior (la clave en S3 es la misma y se sobrescribe sin duplicar).
- **Por qué a las 06:00:** la TRM del día D la certifica la Superintendencia Financiera en la
  tarde de D−1, así que en la mañana de D ya se conoce. La decisión se toma en la mañana (decisión
  abierta 2 del proyecto, asumida así en la configuración).
- **Relanzar una fecha pasada (backfill):** se inicia la máquina de estados con otro
  `as_of_date`. Las tablas se cortan en esa fecha y nunca se reemplaza un pronóstico más nuevo.
- **Apagar para no gastar:** el parámetro `SchedulesState=DISABLED` detiene los dos programadores
  sin borrar nada.

### 8.4 Pipeline diario (Step Functions), estado por estado

```text
HasAsOfDate? ── no ──> SetAsOfDate (usa la hora programada)
     │
Ingest (en paralelo, 2 reintentos con espera de 60 s y backoff ×2)
  ├─ TRM (datos.gov.co)   obligatoria: si falla, falla la corrida
  ├─ SUAMECA (IBR)        opcional: si falla, la corrida sigue "degradada"
  └─ FRED (8 series)      opcional: si falla, la corrida sigue "degradada"
     │
ValidateRaw      esquema, frescura (TRM vigente hasta el as_of), marca de agua que no retrocede
     │           → escribe monitoring/quality/stage=raw/...; si algo crítico falla, se detiene
Curate           tablas limpias y tipadas: TRM por día hábil, IBR, FRED (cortadas en as_of; IBR y FRED en as_of − 1)
     │
BuildFeatures    retornos log y volatilidad EWMA anualizada con shift(1) (sin mirar el futuro)
     │
Predict          lee el campeón en SSM, simula 2.000 trayectorias, arma el JSON → predictions/staging/
     │
ValidatePrediction  forma (2000×10), valores finitos, origen = última TRM, fechas posteriores,
     │              cuantiles monótonos, ningún camino se mueve más de 50 %
Publish          archive/ + tabla history/ + latest/ (si no hay uno más nuevo), manifiesto de corrida,
     │           avanza las marcas de agua, métricas ForecastsPublished y DegradedSources
UpdateCatalog    arranca el Glue Crawler (si ya corre, sigue)
     │
Monitor          califica los pronósticos que ya maduraron contra la TRM real: cobertura 10–90 %,
     │           pinball y MAE de la mediana vs. caminata aleatoria; métrica Coverage80Rolling
     │           (si falla, avisa por SNS pero no invalida la corrida)
Done
```

Tiempo máximo de la corrida: 2 horas; cada tarea, 30 minutos.

Ideas de la clase que se ven aquí:
- **"SUCCEEDED no es evidencia de calidad":** por eso hay dos validaciones explícitas, con reporte
  escrito, antes de publicar.
- **Idempotencia:** cada escritura va a una clave determinística (`run_id`, `as_of_date`), así que
  reintentar sobrescribe y no duplica.
- **Ramas degradadas:** si FRED o SUAMECA fallan, el pronóstico sale igual (solo depende de la
  TRM), sin forward ni conductores, y queda marcado en el manifiesto y en una métrica.

### 8.5 Entrenamiento continuo (MLOps nivel 1)

```text
BuildSnapshot  congela la TRM curada más reciente: train (todo menos los últimos 500 días hábiles)
     │         y validación (los últimos 500), con el VersionId de S3 que leyó
Train          elige el decaimiento λ entre {0,90; 0,92; 0,94; 0,96; 0,97; 0,98} por pérdida QLIKE,
     │         solo en train → candidato paths_ewma/<run_id> en models/
Evaluate       walk-forward en validación cada 5 orígenes: candidato vs. campeón con las mismas
     │         semillas (500 trayectorias), más la caminata aleatoria → registry/candidates/.../evaluation.json
PassesGate?    regla fijada antes de correr: pinball menor que el campeón y cobertura del 10–90 %
     │         a ±2 puntos del 80 %
  ├─ sí → guarda el campeón actual en champion-previous, mueve champion al candidato, avisa por SNS
  └─ no → avisa que el campeón se queda
```

- **Rollback:** se copia `champion-previous` a `champion`. La siguiente corrida diaria ya usa el
  modelo anterior.
- **Separación de poderes:** la tarea de entrenamiento **no puede** mover el campeón. Solo la
  máquina de estados lo hace, después de la compuerta.
- **Prueba local del 2026-12-02** (98 orígenes de validación desde 2024-11-15):
  - el candidato con λ = 0,92 tuvo pinball **16,577** frente a **16,575** del campeón (0,94), así
    que **no se promovió**;
  - la MAE de la mediana fue 51,9 frente a 52,1 de la caminata aleatoria (otra vez empate con la
    caminata aleatoria).
- **Cuidado al presentarlo:** esta ventana de validación de producción se cruza con el test de
  investigación (2025+). Es **monitoreo de producción**, no un nuevo test. El número del test es
  el de 1_6 y quedó congelado.

### 8.6 Monitoreo y alarmas

| Alarma | Métrica | Dispara cuando |
|---|---|---|
| Pronóstico viejo | `TRM/Pipeline ForecastsPublished` | No se publica nada en 30 horas (5 periodos de 6 h; la falta de datos cuenta como falla) |
| Fuentes degradadas | `DegradedSources` | Una corrida publicó sin alguna fuente opcional |
| Deriva de cobertura | `TRM/Model Coverage80Rolling` | La cobertura de la banda nominal de 80 % cae por debajo de 70 %: la lección del test de 2025 |
| Errores de la API | Errores de Lambda | 5 o más en 5 minutos |
| Corrida fallida | Evento de Step Functions | Cualquier ejecución FAILED, TIMED_OUT o ABORTED |

Tablero de CloudWatch: corridas del pipeline, pronósticos publicados y fuentes degradadas,
cobertura móvil, pinball frente a la caminata aleatoria, solicitudes y errores de la API, y
latencia p90.

### 8.7 Seguridad

- **Llave FRED** en SSM como SecureString. ECS la inyecta como variable de entorno; nunca está en
  plantillas, imágenes, logs ni Git. La guarda una persona con un comando, no el script.
- **Un rol IAM por función**, cada uno con lo mínimo:
  - la API solo lee `predictions/latest/`;
  - el pipeline no puede borrar;
  - el entrenamiento no mueve el campeón;
  - CI solo actualiza pipelines y serving a través de un rol de servicio de CloudFormation.
- **Buckets privados** con HTTPS obligatorio y versionado. Una política niega borrar en `raw/`. La
  web solo se lee por CloudFront (Origin Access Control).
- **Red:** las tareas no tienen puertos de entrada y solo salen por 443.
- **Alertas cifradas con KMS** (llave con rotación).
- **CI/CD sin llaves:** OIDC limitado al repositorio y a la rama `main`.

### 8.8 Costos estimados (dev, us-east-2)

| Componente | Estimado mensual |
|---|---|
| Fargate (9 tareas diarias de ~2 min + 3 mensuales) | < 1 USD |
| Step Functions estándar (~400 transiciones) | 0 (capa gratuita) |
| S3, ECR, Athena | 1–3 USD |
| Lambda + API Gateway + CloudFront | 0–1 USD |
| KMS (llave de alertas) | 1 USD |
| CloudWatch | 0–2 USD |
| **Total** | **unos 3–8 USD al mes** |

Lo que se evitó a propósito: NAT Gateway (~32 USD al mes), balanceador ALB (~16 USD) y endpoint
de SageMaker (costo fijo por hora para un modelo que corre una vez al día).

### 8.9 Despliegue (6 stacks, en orden)

| Stack | Plantilla | Qué crea |
|---|---|---|
| foundation | `00-foundation.yaml` | Buckets (lago, artefactos, logs), 2 repositorios ECR, llave KMS, tema SNS, base de Glue, workgroup de Athena |
| network | `10-network.yaml` | VPC 10.40.0.0/16, 2 subredes públicas, internet gateway, endpoint S3, security group solo de salida |
| pipelines | `20-pipelines.yaml` | Cluster ECS, 2 definiciones de tarea, 6 roles, 2 máquinas de estados, 2 programadores, crawler, logs |
| serving | `30-serving.yaml` | Bucket web, Lambda, API HTTP, CloudFront con OAC y función de reescritura SPA |
| monitoring | `40-monitoring.yaml` | Regla de fallas, 4 alarmas, tablero |
| cicd | `50-cicd.yaml` | Proveedor OIDC de GitHub, rol de despliegue, rol de servicio de CloudFormation |

Un script (`05-deployment/scripts/deploy.sh`) los despliega por etapas:

```text
foundation → network → init → images → pipelines → serving → web → monitoring → cicd → run
```

- `init` crea el puntero del campeón inicial.
- `images` construye y sube las imágenes etiquetadas con el SHA de git.
- `web` construye la app y la sube con invalidación de CloudFront.
- `run` es la prueba de humo.

---

## 9. Arquitectura de datos (lago S3)

### 9.1 Capas

```text
Fuentes ──> raw/ ──> curated/ ──> features/ ──> predictions/ ──> API / app
                                                   │
                                             monitoring/ <── TRM real (cuando madura)
```

| Capa | Qué contiene | Regla |
|---|---|---|
| **raw/** | La respuesta de cada fuente tal cual llegó (JSON), más un manifiesto | **Solo se agrega, nunca se borra** (política del bucket) |
| **curated/** | Tablas limpias, tipadas y validadas: una fila = un hecho | Cortadas en la fecha de la corrida; sin imputar |
| **features/** | Lo que el modelo puede usar en el origen | Solo información pasada (`shift(1)`) |
| **predictions/** | Pronósticos: staging, archivo, tabla histórica y el vigente | Solo se publica lo validado |
| **monitoring/** | Reportes de calidad y evaluación de pronósticos maduros | Evidencia de cada corrida |
| **_control/** | Manifiesto de cada corrida | Auditoría |

### 9.2 Distribución de claves (particiones estilo Hive, `clave=valor`)

```text
s3://<lago>/
  raw/trm_datos_gov/certifications/ingestion_date=2026-12-02/run_id=<ejecución>/data.json
                                                                               /_manifest.json
  raw/suameca/ibr_overnight/ingestion_date=…/run_id=…/
  raw/fred/<serie>/ingestion_date=…/run_id=…/          (8 series)

  curated/trm_business_day/as_of_date=2026-12-02/part.csv     date, trm, known_value
  curated/ibr_overnight/as_of_date=…/part.csv                 date, value
  curated/fred_observations/as_of_date=…/part.csv             series_id, date, value

  features/trm_returns/version=v1/as_of_date=…/part.csv       + log_return, ewma_vol_annual

  predictions/staging/run_id=…/daily_forecast.json            (expira a los 30 días)
  predictions/archive/model=paths_ewma/forecast_date=…/daily_forecast.json   (completo, 2.000 trayectorias)
  predictions/history/model=paths_ewma/forecast_date=…/part.csv               (tabla: fecha objetivo, horizonte, cuantiles)
  predictions/latest/daily_forecast.json                      ← lo único que lee la API

  monitoring/quality/stage=raw|prediction/date=…/run_id=…/report.json
  monitoring/forecast_eval/date=…/part.csv                    (cobertura, pinball, MAE vs. caminata aleatoria)

  _control/runs/run_id=…/manifest.json

s3://<artefactos>/
  datasets/training/run_id=…/train.csv, validation.csv, manifest.json
  models/model_name=paths_ewma/version=<run_id>/model.json    (λ, calentamiento, pérdidas QLIKE)
  registry/candidates/run_id=…/evaluation.json                ({"promote": true|false, métricas})
```

**Cifras de una corrida real (local, 2026-12-02):**
- TRM curada: 4.874 días hábiles.
- IBR: 4.612 observaciones.
- FRED: 6.578 observaciones de 8 series.
- Pronóstico: 2.000 × 10 niveles.
- Respuesta cruda de la TRM: 518.582 bytes, 4.719 certificaciones.

### 9.3 Metadatos y marcas de agua

Cada `_manifest.json` de raw guarda:
- `_run_id` (la ejecución de Step Functions), `_ingested_at`, `_source_system`, `_dataset` y
  `_as_of`;
- la etiqueta de la imagen (SHA de git);
- `_watermark_from` (la marca vigente) y `_watermark_to` (la última fecha recibida);
- el tamaño y el **sha256** del archivo;
- el endpoint y los parámetros de la petición, **sin la llave**.

**Marcas de agua** (en SSM, una por fuente y serie):
- **Por qué extracción completa:** las fuentes son series pequeñas, así que se descargan completas
  cada día. La marca sirve como evidencia y como control.
- **Control:** la validación falla si una fuente **retrocede** (por ejemplo, una respuesta
  incompleta).
- **Cuándo avanza:** solo `publish` la mueve, y solo después de validar la predicción. Si algo
  falla antes, la marca no se mueve.

### 9.4 Reglas del lago

- **Idempotencia:** las claves son determinísticas, y el versionado de S3 conserva lo anterior (las
  versiones viejas expiran a los 180 días).
- **Raw inmutable:** ningún rol del pipeline puede borrar.
- **Disponibilidad sin fuga:**
  - la TRM se corta en `as_of`, porque la de D se certifica en D−1;
  - el IBR y FRED se cortan un día antes;
  - un backfill nunca ve datos posteriores a su fecha, aunque FRED llegue con su revisión actual.
- **Reproducibilidad:** cada snapshot de entrenamiento guarda el VersionId del objeto que leyó.
  Con la misma imagen (SHA), configuración y semilla, se obtiene el mismo modelo.
- **Consulta con SQL:** Glue cataloga `curated/`, `features/`, `predictions/history/` y
  `monitoring/`, y Athena las consulta con un tope de 1 GB por consulta. Por ejemplo: "cobertura
  real de los últimos 60 pronósticos".
- **Formato CSV:** con unos miles de filas por tabla, Parquet no ahorra nada medible, y la imagen
  de producción no necesita pyarrow.
- **Mismo código en local y en AWS:** con `TRM_STORAGE=local` las mismas claves se escriben en
  `00-data/lake/`. Así se probó todo sin cuenta de AWS.

---

## 10. Qué está probado y qué no (honestidad para la presentación)

| Componente | Estado | Evidencia |
|---|---|---|
| Notebooks 1_1 a 1_6 | Ejecutados de punta a punta, versionados con salidas | `01-experimentation/notebooks/` |
| Test (2025+) | Usado **una sola vez**, el 2026-12-02 | `docs/decisions.md` |
| App local (Docker Compose) | Funcionando con datos reales | Corrida diaria del 2026-12-02 |
| Pipeline por pasos (los 9 diarios + 3 de entrenamiento) | Probado en local de punta a punta, incluido un backfill del 2026-11-18 | Publica trayectorias **idénticas** a las de la corrida de Docker |
| API leyendo de S3 | Probada con respuestas simuladas de S3 y en AWS: `/api/health` y `/api/forecast` responden 200 por CloudFront | 2026-12-02 |
| Plantillas CloudFormation | Validadas con cfn-lint 1.61, sin hallazgos | — |
| Cuenta AWS | Sesión activa (`aws login`), Región us-east-2, plan FREE, servicios disponibles | Comprobado el 2026-12-02 |
| Despliegue en AWS | **Hecho** el 2026-12-02: 5 stacks en `CREATE_COMPLETE` y primera corrida exitosa (12 pasos, 7 min 18 s) | `05-deployment/README.md` §8; capturas en `docs/presentacion_2026-12-02/figuras/aws/` |
| Workflow de GitHub Actions | **Pendiente** (el stack `cicd` con el rol OIDC está escrito, sin desplegar) | — |
| Revisión de código | `python-code-reviewer` y `leakage-reviewer`: sin hallazgos High; los Medium se corrigieron o quedaron como decisión abierta | — |

---

## 11. Decisiones abiertas y limitaciones

- **"Día 1":** hoy (D) o el siguiente día hábil. Hoy el código usa el siguiente día hábil como
  base.
- **Hora de la decisión:** se asume la mañana de D con lo publicado hasta D−1.
- **Spread del banco:** los resultados son brutos; `min_edge` = 1 COP/USD es un marcador.
- **Exportaciones e importaciones sin vintages** (investigación): se aceptan con un rezago de 60
  días.
- **Denominador de MASE:** pendiente, y por eso MASE no se reporta todavía.
- **Regla de promoción en producción:**
  - no exige significancia estadística, así que una mejora mínima podría promover por ruido;
  - los días `known_value` entran en la evaluación;
  - ambos puntos están abiertos en `docs/decisions.md`.
- **Pendientes de investigación:** ARIMAX y GJR-GARCH.

---

## 12. Relación con los temas del curso de MLOps (SI7002)

| Tema de clase | Dónde aparece en el proyecto |
|---|---|
| Capas Raw → Curated → Features | Lago S3 (sección 9) |
| Watermarks con límites inferior y superior | `_watermark_from` / `_watermark_to` en cada manifiesto; avanzan solo al publicar |
| Metadatos de corrida | `_run_id`, `_ingested_at`, `_source_system`, sha256, etiqueta de imagen |
| "SUCCEEDED no es evidencia de calidad" | ValidateRaw y ValidatePrediction con reportes escritos |
| Idempotencia | Claves determinísticas, versionado S3, semilla por origen |
| Programador ≠ orquestador ≠ procesamiento ≠ almacenamiento | EventBridge / Step Functions / Fargate / S3 |
| Patrones de inferencia | Batch con resultado precalculado, servido por una API sin estado |
| MLOps nivel 1 | Entrenamiento continuo con compuerta y rollback por puntero |
| MLOps nivel 2 | CI/CD con GitHub OIDC (rol listo, workflow pendiente) |
| Monitoreo de modelo | Cobertura móvil frente a la caminata aleatoria, con alarma de deriva |

---

## 13. Diapositivas y visuales sugeridos

1. **Portada:** "Pulso TRM: no adivinamos el dólar, medimos su riesgo."
2. **El problema:** USD 100.000, 10 días, COP 7 millones entre el mejor y el peor día.
3. **Datos y fuga:** barras de correlación 0,42–0,56 (regla ingenua) frente a 0,02–0,04 (fecha
   real de publicación).
4. **Hallazgos estadísticos:** la tabla de la sección 3.4 con iconos: dirección = ruido;
   volatilidad = memoria.
5. **Modelos:** embudo de 48 redes → CNN; tabla validación frente a test del ensamble.
6. **Estrategias:** barras de media y peor 5 % por estrategia; el forward con el peor caso más
   corto.
7. **Cómo se predice:** un abanico de 2.000 trayectorias saliendo de 3.490,60, con las bandas 5–95 %
   y un histograma de "día del mínimo" con forma de U.
8. **Arquitectura AWS:** el diagrama de la sección 8.2, agrupado por las 4 preguntas (¿cuándo?,
   ¿en qué orden?, ¿cómo?, ¿dónde?), con los íconos oficiales de AWS.
9. **Pipeline diario:** una línea de tiempo de las 06:00 con los 9 pasos, dos controles de calidad
   marcados y las ramas degradadas.
10. **Lago de datos:** las capas raw → curated → features → predictions → monitoring con un
    ejemplo real de clave S3.
11. **MLOps nivel 1:** el ciclo mensual snapshot → train → evaluate → compuerta → campeón o
    rollback, con el resultado real (candidato no promovido por 0,002 de pinball).
12. **Demo de la app:** recomendación, rango, forward y precio objetivo.
13. **Conclusiones:** las 4 de la sección 4.4 y "el sistema corre solo cada día, con o sin buen
    modelo".

---

## 14. Hoja de cifras clave

| Cifra | Valor | Partición o fuente |
|---|---|---|
| Años de datos | 2008 → 2026-10-19 | — |
| Orígenes train / validación / test | 3.674 / 489 / 438 | 1_1–1_6 |
| MAE caminata aleatoria a 1 y 10 días | 27 y 95 COP/USD | Validación |
| Oráculo (techo de ganancia) | 70 COP/USD (≈ COP 7 millones por USD 100.000) | Validación |
| Mejor mejora sobre la caminata aleatoria | +0,02 % | Validación |
| Redes probadas | 48 | Validación |
| Cobertura de la CNN | 81,2 % (nominal 80 %) | Validación |
| Pinball del ensamble, validación / test | 21,34 / 16,69 (EWMA en test: 16,66) | 1_6 |
| Cobertura en test CNN / EWMA / ensamble | 71,4 % / 76,8 % / 73,4 % | Test |
| CVaR 5 % del forward | −54 a −87 COP/USD | Validación y test |
| Costo del forward para el importador | ≈ 12 COP/USD | Validación y test |
| Trayectorias por pronóstico | 2.000 × 10 días | Producción |
| λ de EWMA | 0,94 | Producción |
| Hora del batch diario | 06:00 America/Bogota, todos los días | Producción |
| Reentrenamiento | Primer domingo del mes, 03:00 | Producción |
| Costo AWS estimado | 3–8 USD al mes | Estimación |
| Región AWS | us-east-2 | Cuenta del proyecto |

---

## 15. Glosario

- **TRM:** Tasa Representativa del Mercado, el precio oficial del dólar en Colombia para cada día.
- **Origen / horizonte:** el día desde el que se pronostica / cuántos días hábiles adelante.
- **Caminata aleatoria (persistencia):** pronosticar que mañana será igual a hoy.
- **Walk-forward:** evaluar como en la vida real, día por día, viendo solo el pasado.
- **Pinball:** pérdida que evalúa cuantiles; castiga quedar del lado equivocado del intervalo.
- **Cobertura:** el % de veces que el valor real cae dentro del intervalo; el ideal es el nominal
  (80 %).
- **CVaR 5 %:** el promedio del peor 5 % de los resultados.
- **EWMA:** promedio móvil con pesos exponenciales; aquí, de la volatilidad.
- **Simulación histórica filtrada:** simular con choques históricos reescalados a la volatilidad
  actual.
- **Forward:** contrato para fijar hoy la tasa de una fecha futura.
- **Watermark (marca de agua):** hasta dónde llegó la última carga válida de una fuente.
- **Idempotente:** correr dos veces da el mismo resultado sin duplicar.
- **Campeón / candidato:** el modelo en producción / el recién entrenado que aspira a
  reemplazarlo.
- **Fargate:** contenedores en AWS sin administrar servidores.
- **Step Functions:** orquestador de pasos con reintentos e historial.
- **Lambda Web Adapter:** permite correr una API web normal (FastAPI) dentro de Lambda.
- **OIDC:** identidad federada; GitHub obtiene permisos temporales sin llaves guardadas.
