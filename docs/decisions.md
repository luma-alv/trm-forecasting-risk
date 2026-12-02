# Registro de decisiones

Una entrada por decisión de diseño: fecha, decisión, alternativas, evidencia y quién la tomó
(CLAUDE.md, sección 5). Los resultados de cada experimento van en `docs/technical-notes.md`.

---

## 2026-12-01 · Variable objetivo: TRM SUAMECA por día hábil colombiano

- **Decisión.** Todos los modelos pronostican la TRM vigente en cada día hábil colombiano,
  construida desde la exportación diaria de SUAMECA (`data/target.business_day_trm`,
  `data.target: suameca_business_days`). Los días cuya TRM repite la del día hábil anterior
  (festivos de EE. UU., primer día hábil del año) se marcan `known_value`.
- **Alternativas.** Una fila por certificación de `ceyp-9c7c` (la referencia anterior).
- **Evidencia.** Notebook 1_1: 148 días `known_value` y coincidencia del 100 % entre SUAMECA y
  `ceyp-9c7c`. Las exógenas ya se alineaban a ese mismo calendario.
- **Consecuencia.** El MAE de persistencia en validación con `ceyp-9c7c` (67,448) deja de ser la
  referencia. La nueva referencia es la del notebook 1_3.
- **Quién.** Santiago.

## 2026-12-01 · Zonas independientes 01 → 02 → 03 → 04

- **Decisión.** 01 es un sandbox con su propio paquete `utils` y 02 es producción con
  `trm_forecast`. Ninguna importa a la otra. 03 solo importa `trm_forecast.predict` y 04 habla con
  03 por HTTP. La promoción va en una sola dirección (01 → 02) y las copias pueden divergir.
- **Alternativas.** `utils` idénticos en 01 y 02, como en Labsoft.
- **Quién.** Santiago.

## 2026-12-01 · WTI como diferencia, no como retorno logarítmico

- **Decisión.** `DCOILWTICO` entra en `fred.diff_series`.
- **Alternativas.** Un retorno logarítmico, como Brent. Es imposible: el WTI cerró en −37,63 USD el
  2020-04-20, y el logaritmo de un precio negativo no existe.
- **Quién.** Claude, al agregar la serie (2026-12-01).

## 2026-12-01 · Rezago de publicación del comercio exterior

- **Decisión.** El valor mensual de exportaciones FOB e importaciones CIF se usa desde el fin de
  mes + 60 días (`banrep.trade_publication_lag_days`) y se descarta después de 105 días
  (`trade_max_age_days`).
- **Alternativas.** 45 días (la publicación típica del DANE), sin margen.
- **Riesgo conocido.** No hay vintages, así que se usa la última versión revisada. El rezago limita
  la fuga por revisiones, pero no la elimina.
- **Conflicto con CLAUDE.md §6.** La regla dice que las series mensuales que se revisan solo entran
  con vintages. Estas series no los tienen, y la selección de 1_4 las elige (ruido y forward).
  `[DECISIÓN ABIERTA: excluirlas de la selección | aceptarlas como excepción documentada]`
- **Quién.** Claude, al integrar las series (2026-12-01). `[POR CONFIRMAR con el equipo]`

## 2026-12-01 · Series de FRED excluidas

- **Decisión.** `SP500` y `BAMLH0A0HYM2` no entran porque FRED solo publica 10 y 3 años de
  historia (licencias), lo que deja sin datos al train. `NASDAQCOM` reemplaza al índice
  bursátil.
- **Pendiente.** Antes de 2014-05, ALFRED no sigue a NASDAQ. Para esos años el rezago de respaldo
  (p99) es de 75 días por unas pocas vintages atípicas, aunque la mediana es 0.
  `[DECISIÓN ABIERTA: mantener el p99 | usar la mediana + use_delay_days | excluir NASDAQ antes de 2014-05]`

## 2026-12-01 · Modelo para producción (propuesta según la regla fijada en 1_5)

- **Decisión propuesta.** El pronóstico puntual es la persistencia (caminata aleatoria) y los
  intervalos del 10–90 % vienen de `cnn1d_w20_h64_forward`.
- **Regla, fijada antes de ver los resultados.** Un modelo reemplaza a la persistencia solo si
  Clark-West rechaza al 5 % en al menos la mitad de los horizontes *y* su beneficio bruto medio es
  positivo para importadores y exportadores. El modelo de intervalos es el de menor pinball entre
  los que cubren 80 % ± 5 puntos.
- **Evidencia.** Notebook 1_5, en validación (2023–2024), h = 1..10, 488 orígenes:
  - ningún modelo cumple la regla (mejor mejora en MAE +0,02 %; Clark-West significativo en ≤ 3 de 10
    horizontes);
  - la CNN cubre 81,2 % con pinball 21,39, contra 21,51 de la caminata aleatoria con volatilidad
    EWMA.
- **Conteo de selección.** 9 configuraciones estadísticas (5 ARIMA y 4 Ridge, 1_3) y 48 redes (1_4).
- **Alternativas.**
  - La CNN también como pronóstico puntual: pierde 0,69 % de MAE.
  - Intervalos de GARCH: su intervalo del 95 % cubre 92 %.
- **Pendiente.** Esta elección no responde aún "qué día y con qué confianza": hacen falta
  trayectorias conjuntas y P(mejor día). El test (2025+) se evalúa una sola vez y con el modelo
  congelado, cuando el equipo lo decida.
- **Quién.** `[POR CONFIRMAR: Santiago y Luisa]`

## 2026-12-01 · Dependencia `xlrd`

- **Decisión.** Se agrega `xlrd>=2.0` a `01-experimentation/pyproject.toml` (y a `uv.lock`) para
  leer los `.xls` de comercio exterior de BanRep (`sec_ext_009`, `sec_ext_010`).
- **Alternativas.** Pedir los archivos en `.xlsx` o convertirlos a mano.
- **Quién.** Santiago (aprobada en la sesión con Claude).

## 2026-12-01 · Sin pruebas automáticas

- **Decisión.** Se borran `01-experimentation/tests`, `02-industrialization/tests` y
  `03-serving/tests` (36 archivos), y `pytest` (y `httpx`, que solo usaban las pruebas de la API)
  de las dependencias. Reemplaza la regla de CLAUDE.md §3.2 que las hacía obligatorias.
- **Por qué.** Carga cognitiva: mantenerlas no es prioridad en esta etapa.
- **Riesgo.** Una fuga temporal o un error en una métrica ya no lo detecta nada automático. Se
  compensa con `leakage-reviewer` y con la ejecución completa de los notebooks. Las pruebas siguen
  en el historial de Git si se quieren recuperar.
- **Quién.** Santiago.

## 2026-12-01 · Configuración en JSON

- **Decisión.** `configs/base.yaml` pasa a `configs/base.json`, con las mismas secciones y valores;
  sus comentarios pasan a `configs/README.md`. Se quita la dependencia `PyYAML`; `load_config()` usa
  `json` de la librería estándar.
- **Alternativas.** Constantes en cada módulo (se pierde la fuente única que comparten 01, 02 y los
  notebooks) o varios JSON por tema.
- **Quién.** Santiago.

## 2026-12-01 · Aplicación: modelo servido, fuentes y frontend

- **Decisión.**
  - La app sirve las trayectorias EWMA sin deriva (`paths_ewma` de 1_3 y 1_5): 2000 escenarios
    por día, con los que la API calcula P(mejor día), el día recomendado (regla de 1_5 con
    `trajectories.min_edge`) y el rango de pesos para el monto del cliente.
  - La corrida diaria descarga la TRM de datos.gov.co (`ceyp-9c7c`, sin clave) y los indicadores
    de FRED con `FRED_API_KEY` (en tiempo de ejecución, nunca en la imagen). Sin la clave, el
    pronóstico corre igual y la app no muestra los indicadores.
  - El frontend es Vue 3 + TypeScript + Chart.js con las reglas de frontend de Labsoft, sin login.
    Reemplaza el tablero de Streamlit.
- **Alternativas.** Persistencia + intervalos de `cnn1d_w20_h64_forward` (necesita torch y los
  pesos en producción, y no da P(mejor día)); solo la TRM, sin indicadores; mantener Streamlit.
- **Evidencia.** Notebooks 1_3 y 1_5 en validación (2023–2024): las trayectorias sin deriva cubren
  74–77 % del rango del 80 %, y la regla de liquidación siempre elige el día 1 (ningún modelo
  supera a la caminata aleatoria).
- **Pendiente.** Los insights son correlaciones descriptivas de los últimos 500 días emparejados,
  no causas, y la app lo dice. "Día 1" sigue siendo el siguiente día hábil (decisión abierta 3).
- **Quién.** Santiago.

## 2026-12-02 · Iteración 2: el ensamble gana en validación, pero no se promueve

- **Decisión.** Las trayectorias EWMA sin deriva siguen en producción. El ensamble (ancho de la
  CNN `cnn1d_w20_h64_forward` + forma de las trayectorias EWMA, notebook 1_6) queda como elección
  de la iteración 2 en 01, sin promoverse a 02.
- **Evidencia.** En validación (2023–2024, 479 orígenes, h = 1..10) cumple la regla fijada antes
  de correr: pinball 21,34 (CNN 21,50; EWMA 21,57), cobertura 81,7 % y Brier de toque 0,1827
  (EWMA 0,1847). En el test (2025–2026-10-19, 428 orígenes, una sola evaluación) empata con EWMA
  (pinball 16,69 contra 16,66) y cubre 73,4 % contra 76,8 %.
- **Por qué no se promueve.** Dos de las seis variables de la red (TES a 10 años y comercio
  exterior mensual) vienen de exportaciones manuales de SUAMECA y BanRep que la corrida diaria
  no puede descargar, y la imagen del batch no tiene PyTorch. El resultado del test se reporta y
  no se usó para decidir (CLAUDE.md §6): la decisión sería la misma si el test hubiera favorecido
  al ensamble.
- **Alternativas.** Promover la red con esas variables (exige automatizar la curva TES y el
  comercio) o reemplazarla por la CNN solo con la TRM (`cnn1d_w60_h64`). Esta última sería una
  configuración nueva elegida después de usar el test, y por eso no se hace.
- **Quién.** Claude, con la aprobación de Santiago para completar los pasos C a F (2026-12-02).
  `[POR CONFIRMAR con el equipo]`

## 2026-12-02 · Estrategias de liquidación que se comparan

- **Decisión.** El valor para el cliente se mide por estrategia, frente a liquidar el día 1: esperar
  al último día, fraccionar en partes iguales, forward por paridad de intereses (IBR overnight y
  fed funds conocidos en el origen, base 360), orden a ±1,5 % y la regla del modelo. Se reportan
  la media y el CVaR 5 % (`strategies` en la configuración).
- **Evidencia.** Notebook 1_6. El forward tiene la cola más corta de las estrategias que liquidan
  después del día 1 (CVaR de −54 a −87 COP/USD). Esperar al día 10 tiene la más larga (−166 a −254).
- **Quién.** Claude, con la aprobación de Santiago (2026-12-02).

## 2026-12-02 · Arquitectura AWS: lago S3 por capas, Step Functions + Fargate y serving serverless

- **Decisión.** El despliegue (`05-deployment/`, seis stacks de CloudFormation):
  - un lago S3 `raw/ → curated/ → features/ → predictions/ → monitoring/` y un bucket de
    artefactos con el registro de modelos;
  - EventBridge Scheduler decide cuándo, Step Functions en qué orden y ECS Fargate (la imagen de
    02) hace el trabajo;
  - en SSM Parameter Store, los watermarks, el puntero al campeón y la FRED key;
  - la API FastAPI en Lambda detrás de HTTP API y la app en S3, ambas detrás de CloudFront;
  - entrenamiento continuo mensual con una compuerta fijada antes de correr, y CI/CD con GitHub
    OIDC.
- **Alternativas.**
  - Glue/Spark para procesar: descartado, porque son pocos MB al día y obligaría a reescribir el
    pandas.
  - Lambda para cada paso: descartado por los límites de 15 minutos y de tamaño de imagen con
    PyTorch.
  - Servir con ECS + ALB o App Runner: descartado; cuesta más y la API solo lee un archivo
    precalculado.
  - SageMaker Endpoints y MLflow gestionado: descartados por su costo fijo para un modelo que se
    corre una vez al día.
  - NAT Gateway: descartado; se usan subredes públicas sin reglas de entrada.
- **Evidencia.** Clases SI7002 (DataOps BookStore, Understanding ML Production) y la actividad
  final:
  - capas del lago, watermarks con límites inferior y superior, metadatos de corrida;
  - "SUCCEEDED no es evidencia", idempotencia y patrones de inferencia.

  `cfn-lint` 1.61 pasa sin hallazgos. Desplegado el 2026-12-02 en `us-east-2` (cinco stacks;
  falta `cicd`), con una primera corrida exitosa; detalle en `05-deployment/README.md`, sección 8.
- **Quién.** Pedido de Santiago (2026-12-02). Diseño propuesto por Claude
  `[POR CONFIRMAR con el equipo]`.

## 2026-12-02 · Pipeline en producción: disponibilidad, ventana de validación y regla de promoción

- **Decisión.**
  - **Disponibilidad.** El pipeline por pasos (`trm_forecast.pipeline.steps`) corta la TRM en
    `as_of` (la de D se certifica en D−1). El IBR y FRED se cortan en `as_of − banrep.min_lag_days`
    (decisión en la mañana de D). En un backfill, FRED llega con su vintage actual, no con el de esa
    fecha: el forward y los conductores de un backfill son indicativos. Las trayectorias usan solo
    la TRM, así que no se ven afectadas.
  - **Ventana de validación.** El entrenamiento continuo valida en los últimos 500 días hábiles
    (hoy desde 2024-11-15), que se cruzan con el test de investigación (2025+).
    - Es validación de producción, no test. El número del test de 1_6 queda congelado y no es la
      evidencia de la regla.
    - El campeón `paths_ewma/v1` (decaimiento 0,94) se eligió en investigación con 2023–2024,
      nunca con 2025+.
    - Cada corrida prueba 6 decaimientos (`configurations_tried`). Las corridas mensuales reusan
      casi los mismos días, así que el conteo acumulado es 6 × número de corridas, y una
      promoción es optimista en esa proporción (sección 6 del CLAUDE.md).
  - **Número de trayectorias.** La evaluación usa `eval_paths` (500) para candidato y campeón con
    las mismas semillas. Por eso la comparación es justa, pero no reproduce las 2000
    trayectorias publicadas.
- **Abierto** `[DECISIÓN ABIERTA]`. Lo señaló `leakage-reviewer`:
  1. La regla de promoción (pinball menor y cobertura 80 % ± 2) no exige significancia, así que
     una mejora mínima con orígenes traslapados promueve por ruido. Opciones:
     - una mejora relativa mínima;
     - Diebold-Mariano con HAC y la corrección de Harvey-Leybourne-Newbold sobre el pinball por
       origen;
     - dejarla como está.
  2. Los días `known_value` (festivos de EE. UU., primer día hábil del año) entran en `evaluate` y
     `monitor` y favorecen a todos los modelos. Opciones:
     - excluirlos;
     - reportar con y sin ellos.
- **Evidencia.** Corrida local del 2026-12-02 de punta a punta, más un backfill del 2026-11-18.
  `daily_run` y los pasos publican trayectorias idénticas. Entrenamiento: 98 orígenes, candidato
  0,92 no promovido (pinball 16,577 frente a 16,575).
- **Quién.** Claude, a partir de las revisiones `leakage-reviewer` y `python-code-reviewer`
  `[POR CONFIRMAR con Santiago]`.
