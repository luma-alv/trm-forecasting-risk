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
