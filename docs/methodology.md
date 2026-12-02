# Metodología · TRM Forecasting & Risk

Cómo se construyó el sistema, paso a paso, y por qué. Es el soporte de la presentación
(`docs/presentation.md`). Los números por experimento están en `docs/technical-notes.md`, y las
decisiones de diseño, en `docs/decisions.md`. Todo resultado dice su partición, sus orígenes y sus
horizontes.

## 1. El problema, en términos de datos

Un importador o un exportador debe liquidar dólares en los próximos 1 a 10 días hábiles. El
sistema responde tres preguntas:

1. **¿Cuánto se puede mover la TRM?** Es el riesgo: intervalos por día.
2. **¿Qué día conviene?** Es la decisión: la probabilidad de que cada día sea el mejor.
3. **¿Cómo me cubro?** Son las herramientas: forward, orden a precio objetivo o fraccionar el monto.

La pregunta 2 depende de todo el camino de los 10 días, no de un pronóstico por día. Por eso el
sistema produce **trayectorias conjuntas simuladas** (2.000 escenarios por día de origen) y no
solo un número por horizonte.

**Unidad de análisis.** Un *origen* es un día hábil colombiano *t* en la mañana, con todo lo
publicado hasta ese momento. Desde cada origen se pronostican los días hábiles *t*+1 a *t*+10 (los
*horizontes* h = 1…10). La variable objetivo es la TRM vigente en cada día hábil colombiano
(SUAMECA, BanRep).

## 2. Partición de los datos: cuántos años para qué

Los datos van de 2008-01-02 a 2026-10-19 (`as_of_date`). Se parten **por fecha, nunca al azar**,
porque en series de tiempo mezclar el futuro con el pasado infla los resultados:

| Partición | Fechas | Años | Orígenes (días hábiles) | Para qué |
|---|---|---|---|---|
| Train | 2008-01-02 → 2022-12-30 | 15 | 3.674 | Estimar los modelos |
| Validación | 2023-01-02 → 2024-12-31 | 2 | 489 | **Elegir**: modelo, hiperparámetros, variables, regla de decisión |
| Test | 2025-01-02 → 2026-10-19 | ≈ 1,8 | 438 | **Confirmar una sola vez**, con todo congelado |

¿Por qué así?

- **15 años de train** cubren varios regímenes: la crisis de 2008, el auge minero-energético con el
  dólar a 1.800 (2011–2013), el choque petrolero de 2014–2015 (el dólar pasa de 1.900 a 3.300), la
  pandemia de 2020 y la subida de 2022 hasta 5.000. Un modelo que solo viera un régimen no
  generalizaría.
- **2 años de validación** (2023–2024) son unos 490 orígenes × 10 horizontes ≈ 4.800 pares, que
  bastan para las pruebas estadísticas (Diebold-Mariano, Clark-West), e incluyen un periodo
  difícil: la TRM cae de 4.810 a 3.760.
- **El test (2025+)** se usó una sola vez, al final (notebook 1_6), con todas las decisiones
  congeladas. Si se usara para elegir, dejaría de medir el desempeño fuera de muestra.

## 3. Cómo se entrena cada modelo: walk-forward

No se entrena "una vez con todo" ni "un modelo por año". El protocolo es **walk-forward**, u origen
móvil (`evaluation/protocol.py`): en cada origen el modelo solo ve lo disponible hasta ese día, y
el pronóstico se compara después con lo que realmente pasó.

| Modelo | Ventana de entrenamiento | Reentrenamiento | Notebook |
|---|---|---|---|
| Persistencia (caminata aleatoria) | No entrena: pronostica la TRM de hoy | — | 1_3 |
| ARIMA, GARCH, Markov | Expansiva: todo desde 2008 hasta el origen | Cada 10 orígenes; entre reajustes se actualiza el estado con los datos nuevos | 1_3 |
| Ridge | Train completo (para validación); train + validación (para test) | Una vez por partición | 1_3 |
| Momentum `fitted` | Expansiva: pares cuyo cambio ya terminó en el origen | En cada origen | 1_3 |
| Redes (MLP, CNN, LSTM, GRU) | Pesos con 2008–2020 y parada temprana con 2021–2022 (validación); pesos con 2008–2022 y parada con 2023–2024 (test) | Una vez por partición | 1_4, 1_6 |
| Trayectorias EWMA | No se ajustan: volatilidad EWMA (λ = 0,94) de los retornos hasta el origen | En cada origen | 1_3, 1_6 |

Detalles que evitan la fuga de información:

- **Ventana expansiva** en los modelos estadísticos: en 2023-06-15 el modelo usa 2008 → 2023-06-14.
  Se reajusta cada 10 orígenes porque reajustar cada día cuesta mucho y cambia poco (los parámetros
  de 15 años no se mueven con un día más).
- **Redes con embargo:** la parada temprana usa los orígenes de 2021–2022. Los orígenes de
  entrenamiento cuyo objetivo (hasta 10 días después) cae en 2021 se descartan, para que ningún
  dato se use para ajustar y para detenerse a la vez.
- **Escalado y selección de variables solo con train.**
- **Variables exógenas por fecha de publicación,** no por la fecha del dato (sección 5).

## 4. Qué nos dijo la estadística (notebook 1_1, train)

| Lo que encontramos | Qué significa | Consecuencia para el modelo |
|---|---|---|
| El nivel de la TRM tiene raíz unitaria (ADF p = 0,97) | No vuelve a un "precio justo": cada choque es permanente | Se modelan **cambios** (retornos logarítmicos), no niveles. Ver la TRM alta no anticipa que bajará |
| Los retornos son estacionarios | Su distribución es estable en el tiempo | Se pueden modelar con ARIMA o redes |
| Autocorrelación de los retornos de 0,167 a 1 día | Casi no hay memoria. Además sale de que la TRM es un **promedio** del día: promediar una caminata aleatoria crea esa autocorrelación | Como mucho, ~3 % de la varianza a 1 día es predecible; a 10 días, casi nada |
| Efectos ARCH muy fuertes (p ≈ 1e-119; α + β = 0,997) | La volatilidad se agrupa y persiste: tras un día agitado vienen días agitados | **La volatilidad sí se puede pronosticar** (GARCH, EWMA). Ahí está el valor |
| Colas pesadas (curtosis en exceso de 4,8) | Los movimientos grandes son más frecuentes que en una normal | Los intervalos normales se quedan cortos. Se usan escenarios con choques históricos (simulación filtrada) |
| Volatilidad anual de 6 % (2013) a 20 % (2008) | El riesgo cambia mucho por régimen | El modelo debe adaptarse: EWMA pondera más lo reciente |

**¿Se puede modelar?** El **riesgo** sí: la volatilidad tiene memoria. La **dirección**, casi no:
los retornos se comportan como ruido. Esa es la conclusión clásica de Meese y Rogoff (1983) para
tipos de cambio, y aquí se confirmó con los datos.

## 5. Por qué se agregaron más fuentes de datos (notebook 1_2)

Con solo su propia historia, la TRM no anticipa su dirección. La hipótesis fue que variables que
mueven el dólar en Colombia sí podrían hacerlo:

| Grupo | Variables | Por qué podrían ayudar | Propiedad estadística |
|---|---|---|---|
| Tasas locales | TES a 1, 5 y 10 años (pesos y UVR), IBR, tasa de política | Diferencial de tasas, flujos de portafolio | Niveles I(1), cambios estacionarios y menos volátiles |
| Tasas de EE. UU. | Fed funds, Tesoros a 3 meses, 2 y 10 años, inflación implícita | Atractivo relativo del dólar | Igual |
| Dólar global y región | Índices del dólar, peso mexicano, real brasileño | Choques comunes a emergentes | Muy volátiles, como la TRM |
| Riesgo y materias primas | VIX, Brent, WTI, Nasdaq | Apetito de riesgo; Colombia exporta petróleo | Muy volátiles |
| Comercio exterior | Exportaciones FOB, importaciones CIF | Oferta y demanda de dólares | Mensuales, con 45–60 días de rezago |

Se combinaron a propósito variables **volátiles** (que se mueven con la TRM el mismo día) con
variables **más estables** (tasas, comercio), que podrían anticipar la tendencia.

**El cuidado clave es la fecha de publicación.** Un dato de FRED fechado ayer puede publicarse
hoy en la tarde, cuando la decisión ya se tomó en la mañana. Con la regla ingenua ("lo fechado en
D−1 se conoce en D"), el peso mexicano y los índices del dólar se correlacionan 0,42–0,56 con la
TRM: parece que predicen, pero es fuga. Con la fecha real de publicación (ALFRED), la correlación
baja a 0,02–0,04. **Sin este cuidado, cualquier modelo parece funcionar.**

**Resultado:** las variables exógenas no mejoraron el pronóstico. La selección con *probes* de
ruido y la selección hacia adelante eligieron conjuntos distintos (solo 3 coinciden), y ninguna
mejoró el MAE de validación de forma confiable. La información relevante llega al mercado y a la
TRM el mismo día; cuando ya se conoce, la TRM ya se movió.

## 6. Iteración 1: modelos estadísticos y redes profundas

### 6.1 Estadísticos (1_3)

- **ARIMA** (4 órdenes y con deriva): el mejor en validación es (0,1,0), que es exactamente la
  caminata aleatoria.
- **Ridge** con rezagos y medias móviles de la TRM: empeora el MAE en 1,3 %.
- **GARCH(1,1) y Markov de 2 estados:** pronostican la volatilidad. GARCH gana solo a 1–2 días, y
  su intervalo del 95 % cubre 92 % (se queda corto en las colas).
- **Momentum** (¿la tendencia reciente continúa?): extrapolarla empeora el MAE entre 5 % y 45 %.

### 6.2 Redes profundas (1_4)

**Qué predicen.** No la TRM, sino el retorno acumulado a 1…10 días **dividido por la volatilidad
esperada** (σ_t·√h). Así, un día tranquilo de 2013 y uno agitado de 2020 quedan en la misma
escala, y la red aprende la forma y no el tamaño del movimiento.

**Salida cuantílica.** Para cada horizonte, la red da tres números: los cuantiles 10 %, 50 % y
90 %. Se entrena con la **pérdida pinball**, que castiga más quedar fuera del intervalo del lado
equivocado. El resultado es un intervalo del 80 % por día, no solo un punto.

**Entradas:** los últimos 20 o 60 retornos escalados, su valor absoluto (tamaño del movimiento),
el logaritmo de la volatilidad EWMA, el día de la semana y, según el conjunto, cambios de las
variables exógenas.

**Las cuatro arquitecturas y por qué probar cada una:**

| Arquitectura | Cómo lee la ventana | Por qué probarla |
|---|---|---|
| MLP | Aplana la ventana: cada día es una entrada independiente | Línea base no secuencial |
| CNN 1-D | Filtros que recorren la ventana de 3 en 3 días | Detecta patrones locales (rachas, saltos de volatilidad) en cualquier punto; pocos parámetros; estable |
| LSTM | Memoria con compuertas, día a día | Dependencias largas |
| GRU | LSTM simplificada | Igual, con menos parámetros |

Se probaron 48 configuraciones: 4 arquitecturas × ventanas de 20 o 60 días × 32 o 64 neuronas × 3
conjuntos de variables. Se eligió **por pérdida pinball en validación** (la regla se fijó antes de
ver resultados), porque el negocio necesita la distribución, no solo la mediana.

**La red elegida: `cnn1d_w20_h64_forward`.**

```text
entrada: 20 días × 9 canales (3 de la TRM + 6 exógenas)
  → Conv1D(9 → 64, kernel 3) + ReLU        # patrones de 3 días
  → Conv1D(64 → 64, kernel 3) + ReLU       # patrones de hasta 5 días
  → [promedio de la ventana ; último día]  # contexto general + estado de hoy (128)
  → concatenar día de la semana (7)        # 135
  → Dense(135 → 64) + ReLU + Dropout(0,1)
  → Dense(64 → 30)                         # 10 horizontes × 3 cuantiles
≈ 24.800 parámetros · Adam (lr 0,001) · lotes de 256 · hasta 200 épocas
parada temprana con paciencia de 15 épocas · recorte de gradiente 1,0 · semilla 2026
```

¿Por qué ganó la CNN y por qué es útil?

- **Sí:** es la mejor calibrada (cubre 81,2 % con un nominal de 80 %), entrena rápido y es estable
  con pocos datos. Unos 3.600 orígenes de entrenamiento son pocos para una LSTM; la CNN, con
  ~25.000 parámetros y filtros compartidos, sobreajusta menos.
- **No:** su mediana no le gana a la caminata aleatoria (−0,7 % en MAE). Su valor está en el
  **ancho** del intervalo, no en la dirección.
- **Limitación:** pronostica cada horizonte por separado. No dice qué día será el más bajo, porque
  eso exige saber cómo se conectan los días entre sí.

### 6.3 Resultados de la iteración 1 (1_5, validación)

- **Dirección:** ningún modelo le gana a la caminata aleatoria (la mejor mejora es de +0,02 %;
  Clark-West rechaza en 3 de 10 horizontes como máximo).
- **Riesgo:** la CNN da el intervalo mejor calibrado, y las trayectorias EWMA, los escenarios
  conjuntos.
- **Decisión:** P(mejor día) tiene forma de U (día 1 o día 10) y no sabe más que el calendario.
  Por eso la recomendación honesta es liquidar ya: esperar no mejora el precio esperado y sí
  aumenta el riesgo.

## 7. Iteración 2: ensamble y estrategias (1_6)

**Ensamble de 2 modelos.** Se toma lo mejor de cada uno:

- de la CNN, **cuánto** se puede mover la TRM por horizonte (el ancho del intervalo 10–90 %);
- de las trayectorias EWMA, **cómo** se mueve día a día (escenarios conjuntos, colas pesadas,
  qué día es el más bajo).

Cada día de las 2.000 trayectorias se reescala para que su rango 10–90 % sea el de la CNN, y se
recentra para no agregar tendencia. Así cada escenario conserva su forma.

**Regla de elección, fijada antes de correr.** El ensamble reemplaza a EWMA solo si, en
validación:

1. tiene menor pérdida pinball que los dos modelos;
2. su cobertura queda a ±2 puntos del 80 %;
3. su Brier para "tocar ±1,5 %" no es peor que el de EWMA.

**Estrategias (paso D).** Con la misma ventana, por USD y frente a liquidar el día 1: esperar al
último día, fraccionar en partes iguales, forward por paridad de intereses (IBR vs. Fed, tasas
conocidas en el origen), orden a precio objetivo (±1,5 %) y la regla del modelo. Se mide la media
(¿gana?) y el **CVaR 5 %** (el promedio del peor 5 % de los casos: ¿cuánto puede doler?).

### 7.1 Resultados de la iteración 2

| | Validación (2023–2024, 479 orígenes) | Test (2025–2026, 428 orígenes, una sola vez) |
|---|---|---|
| Pinball: CNN / EWMA / ensamble | 21,50 / 21,57 / **21,34** | 17,02 / **16,66** / 16,69 |
| Cobertura del 80 %: CNN / EWMA / ensamble | 81,1 % / 76,6 % / 81,7 % | 71,4 % / 76,8 % / 73,4 % |
| MAE de la CNN frente a la caminata aleatoria | −0,7 % | −0,8 % |

- **En validación, el ensamble cumple la regla.** Tiene la menor pérdida pinball, la mejor
  cobertura y el mejor Brier de toque.
- **En el test no se confirma.** La CNN del test (pesos con datos hasta 2022 y parada temprana con
  2023–2024) da intervalos demasiado estrechos para
  2025–2026 (la TRM cae de 4.409 a 3.175), y el ensamble queda empatado con EWMA. Esta es una
  lección clásica: lo que gana en validación por poco margen puede no sostenerse fuera de muestra.
- **No se promueve a producción.** Dos de las seis variables de la red (TES a 10 años y comercio
  exterior) salen de exportaciones manuales que la corrida diaria no puede descargar. Producción
  sigue con EWMA (`docs/decisions.md`). El resultado del test se reporta, pero no se usó para
  decidir.

**Estrategias (COP por USD frente a liquidar el día 1; validación / test):**

| Estrategia | Exportador, media | Importador, media | Peor 5 % (CVaR) |
|---|---|---|---|
| Esperar al día 10 | −8 / −24 | +8 / +24 | −166 a −254 |
| Fraccionar en 10 partes | −5 / −12 | +5 / +12 | −99 a −134 |
| Orden a ±1,5 % | −21 / −28 | −9 / +11 | −166 a −254 |
| Forward a 10 días | **+12 / +11** | −12 / −11 | **−54 a −87** |
| Regla del modelo | 0 (siempre el día 1) | 0 | 0 |

- **Esperar es apostar.** Su resultado sigue la tendencia del periodo (en ambos la TRM bajó, lo
  que favoreció al importador), no un pronóstico.
- **Fraccionar reduce el riesgo a la mitad** sin pronosticar nada: es diversificar en el tiempo.
- **El forward es el que menos duele en el peor caso.** Para el exportador además suma el
  diferencial de tasas (IBR > Fed); para el importador ese diferencial es el costo del seguro
  (unos 12 COP/USD, ≈ COP 1,2 millones por USD 100.000).
- **El modelo siempre recomienda el día 1,** y eso es coherente con todo lo anterior: no hay
  ventaja esperada en esperar.

## 8. El pipeline (MLOps)

El modelo elegido se promueve de 01 (experimentación) a 02 (producción). Desde ahí corre un flujo
que funciona sin intervención, **independientemente de qué tan bueno sea el modelo**:

```text
02 batch diario (06:00 Colombia)
  descarga TRM (datos.gov.co) + FRED + IBR (BanRep)
  → valida (sin imputar) → simula 2.000 trayectorias → forward
  → escribe daily_forecast.json (reemplazo atómico)
03 API (FastAPI): /api/forecast, /api/settlement, /api/target
04 app (Vue): recomendación, riesgo, forward, precio objetivo
```

Hoy corre con Docker en local. Para AWS, el mismo flujo está partido en pasos que orquesta Step
Functions sobre un lago S3; quedó desplegado en AWS el 2026-12-02 y su primera corrida pasó
los 12 pasos con datos reales (app en https://dni7t9roffpvb.cloudfront.net). La
arquitectura, el diagrama, la frecuencia y la distribución de los datos están en
`docs/presentation-context.md`, secciones 8 y 9. Lo importante para el curso: el pipeline es reproducible, versionado y modular.
Cambiar de modelo es cambiar un módulo de 02, no reescribir el sistema.

## 9. Conclusiones

- **La TRM a 10 días no es predecible en dirección.** Ni la estadística clásica, ni 48 redes
  profundas, ni 28 variables de Colombia y EE. UU. le ganan a la caminata aleatoria. El dólar
  responde a choques globales (la Fed, el petróleo, el apetito de riesgo, la política) que llegan
  al precio el mismo día en que se conocen.
- **El riesgo sí es medible y pronosticable.** La volatilidad se agrupa y persiste, y los
  intervalos de la CNN y los escenarios EWMA están bien calibrados.
- **Ni siquiera combinar los mejores modelos se sostiene fuera de muestra.** El ensamble gana en
  validación y empata en el test, porque el mundo de 2025–2026 no fue el de 2023–2024.
- **El valor para el cliente cambia de "qué día" a "cuánto riesgo y cómo cubrirlo".** Liquidar ya
  elimina el riesgo; si hay que esperar, el forward reduce el peor caso a un tercio y fraccionar lo
  reduce a la mitad.
- **"No le ganamos a la caminata aleatoria" es un resultado válido,** documentado con pruebas
  formales y sin ajustar hasta ganarle.
- **El pipeline funciona de punta a punta**, con datos reales que se descargan cada día, y está
  listo para desplegarse: el entregable de MLOps no depende de que el modelo prediga bien.
