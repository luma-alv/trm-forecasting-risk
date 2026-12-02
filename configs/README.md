# configs/

`base.json` es la única fuente de parámetros de todas las zonas. La leen `utils.paths.load_config()`
(01), `trm_forecast.paths.load_config()` (02) y la celda de configuración de cada notebook. Las rutas
son relativas a la raíz del repo. JSON no admite comentarios, así que la explicación de cada sección
vive aquí. Si cambias una clave, actualiza este archivo en el mismo commit.

Cambiar particiones, `as_of_date`, horizontes o reglas de disponibilidad requiere preguntar antes
(CLAUDE.md, sección 5).

## `data`

- `target`: la serie objetivo de todos los modelos desde el 2026-12-01: la TRM vigente en cada día
  hábil colombiano, construida desde `banrep.trm_daily_path` por `data/target.business_day_trm`
  (decisión abierta 1, resuelta).
- `dataset_path`: una fila por origen (día hábil) con el objetivo y todas las exógenas conocidas en
  ese origen (notebook 1_2).
- `statistical_predictions_path`, `volatility_predictions_path`, `deep_learning_predictions_path`,
  `trajectory_predictions_path`: predicciones en validación que escriben 1_3 y 1_4 y que lee 1_5.
- `normalized_path`: TRM de `ceyp-9c7c`, una fila por certificación (la escribe
  `normalize_download`). Se conserva para la auditoría de datos y el cruce con SUAMECA; ya no es el
  objetivo.
- `source`: el endpoint Socrata de `ceyp-9c7c` (campos, tiempo de espera, tamaño de página).

## `features`, `ridge`, `forecast`, `backtest`

Rezagos y ventanas rodantes de las features de la TRM, la malla de `alpha` del Ridge, y los
parámetros del pronóstico y del backtest simples.

## `evaluation`

`as_of_date` fijo, horizontes 1–10 (días hábiles) y particiones: train 2008–2022, validación
2023–2024, test 2025 en adelante (`end: null` = hasta `as_of_date`). El test se usa una sola vez.

## `arima`, `garch`, `regime_switching`

Órdenes candidatos (con tendencia `t` como deriva), historia mínima, iteraciones y frecuencia de
reajuste en el walk-forward. `scale: 100` multiplica los retornos antes de ajustar GARCH y Markov.

## `diagnostics`

Propiedades estadísticas descriptivas del notebook 1_1, calculadas solo sobre train.

- `garch_distributions` y `garch_mean_lags`: las fórmulas GARCH(1,1) que se comparan
  (`mean_lags` 0 = media constante, 1 = media AR(1)); usan `garch.scale`.
- `ewma_decay`, `ewma_warmup`, `var_level`: EWMA de RiskMetrics (IGARCH sin constante) y el
  Value-at-Risk dentro de muestra.

## `sequence`

Redes de múltiples horizontes directas (notebook 1_4, PyTorch). Entrada en el origen t: los últimos
`window` retornos logarítmicos divididos por la volatilidad EWMA conocida antes de cada retorno, su
valor absoluto y el log de la volatilidad EWMA, más el día de la semana del origen. Objetivo:
retornos logarítmicos acumulados a t+1..t+10 divididos por (volatilidad EWMA a un paso en t)·√h.

`early_stopping_start`: la parada temprana usa los orígenes de train desde esa fecha; los orígenes
anteriores cuyos objetivos la alcanzan se descartan (embargo), así el conjunto de parada no se
traslapa con el de ajuste.

## `momentum`

¿La tendencia reciente de la TRM continúa? (notebook 1_3; se prueba en 1_5). La señal es el
retorno logarítmico diario promedio de los últimos `lookbacks` días hábiles, conocido en el origen.

- `modes`: `trend` extrapola el ritmo reciente (cambio a h días = h × señal); `fitted` multiplica
  la señal por una pendiente por horizonte, ajustada sin intercepto con los pares cuyo cambio ya
  terminó en el origen (ventana expansiva, sin fuga).
- `lookbacks`: ventanas de la señal en días hábiles. Modos × ventanas son las configuraciones que
  se prueban en validación (8).
- `min_pairs`: pares mínimos para estimar la pendiente de `fitted`; antes no hay pronóstico.

## `trajectories`

Trayectorias conjuntas simuladas sobre los próximos días hábiles (notebook 1_3; se califican en 1_5):
caminata aleatoria con bootstrap de retornos, simulación histórica filtrada con EWMA y simulación
GARCH(1,1) (usa `garch.refit_frequency`, `scale` y `maxiter`). P(el día d es el mejor) sale de ellas.

- `martingale: true`: trayectorias sin deriva. Choques antitéticos y una corrección de convexidad
  mantienen el nivel esperado de la TRM en el del origen (si no, las trayectorias arrastran la
  deriva alcista de 2008–2022 que 1_3 rechazó). Exige un `n_paths` par.
- `min_edge`: beneficio esperado mínimo (COP por USD) que justifica esperar en vez de liquidar el
  día 1 (`business/settlement.choose_settlement_day`). Es un marcador por encima del ruido de
  simulación hasta que se decida el spread (decisión abierta 4); entonces debe ser el spread.

## `ensemble`

Iteración 2 (notebook 1_6): la CNN cuantílica de 1_4 da el ancho del intervalo por horizonte y las
trayectorias EWMA dan la forma conjunta; las trayectorias se reescalan para que su rango 10–90 %
iguale el de la red.

- `network`: la red elegida en 1_4 por pérdida pinball en validación, congelada aquí para
  ajustarla de nuevo para el test (pesos con train, parada temprana con validación). `exogenous` son las variables de la selección hacia
  adelante de 1_4 (hechas solo con train).
- `paths_method`: el generador de trayectorias que se reescala.
- `coverage_tolerance`: la regla de elección exige una cobertura 10–90 % a ±2 puntos del 80 %.
- `touch_pct`: distancia (en % de la TRM del origen) del nivel cuya probabilidad de tocarse se
  califica con Brier (el mismo 1,5 % que usa la app por defecto).
- `test_early_stopping_start`: inicio del conjunto de parada temprana al ajustar la red para el test
  (dos años antes del test, como `sequence.early_stopping_start` lo es para validación).

## `strategies`

Estrategias de liquidación que se comparan (paso D, notebook 1_6): liquidar el día 1, esperar,
fraccionar, forward, orden a precio objetivo y la regla del modelo.

- `target_pct`: distancia de la orden objetivo (%, a favor del cliente). Fijada de antemano.
- `cvar_level`: la cola que resume el CVaR (el promedio del peor 5 %).
- `basis_days`: base de días del forward (360, como en `serving.forward`).

## `selection`

Selección de variables solo con train (notebook 1_4): se ajusta de 2008 a `early_stopping_start` y
se califica de `early_stopping_start` al final de train. Las candidatas son cambios de las exógenas
(`r_*`, `d_*`) con a lo sumo `max_missing_share` de faltantes en train (un faltante descarta una
ventana completa).

## `business`

`scenario_usd_amount`: monto del escenario de liquidación en la evaluación de negocio (notebook 1_5);
los resultados brutos en COP escalan linealmente con él.

## `banrep`

- `trm_daily_path`, `tes_path`: exportaciones de SUAMECA copiadas de la carpeta de datos del equipo
  (ignoradas por Git).
- `min_lag_days`, `max_age_days`: una tasa observada el día d se usa desde d + `min_lag_days`; los
  valores más viejos que `max_age_days` se descartan. Aplica a TES, IBR y tasa de política.
- `ibr_path`, `policy_rate_path`: agregadas el 2026-12-01 desde el servicio REST de SUAMECA (series
  241 y 59). `exports_path`, `imports_path`: tablas de comercio de BanRep (sec_ext_009, sec_ext_010).
- `trade_publication_lag_days`, `trade_max_age_days`: el valor de un mes se usa desde fin de mes +
  `trade_publication_lag_days` (DANE publica unos 45 días después del cierre). No hay vintages, así
  que las revisiones son una fuga conocida (decisión abierta, `docs/decisions.md`). Más viejo que
  `trade_max_age_days` → faltante.

## `fred`

- `raw_dir`: descargas crudas (CSV y metadatos JSON por serie, ignoradas por Git). La clave sale de
  `FRED_API_KEY` en el entorno o en `.env`, nunca de este archivo.
- `series`: DCOILWTICO, DTWEXEMEGS y NASDAQCOM se agregaron el 2026-12-01. SP500 (FRED solo guarda
  10 años, desde 2016-12) y BAMLH0A0HYM2 (3 años, desde 2023-12) se probaron y se dejaron por fuera:
  no tienen historia en train.
- `use_delay_days`: un valor visto por primera vez en ALFRED con fecha de vintage R se usa desde
  R + `use_delay_days` (la decisión se toma en la mañana; FRED actualiza durante el día). Las
  primeras publicaciones se guardan con `python -m trm_forecast.data.fred --lags` como
  `<serie>_first_release.csv`.
- `fallback_min_lag_days`: para fechas anteriores a que ALFRED siga una serie, por día de la semana
  de la observación (lunes..domingo), el cuantil `lag_quantile` de los rezagos de primera
  publicación más `use_delay_days`. Medidos el 2026-11-09 y otra vez el 2026-12-01
  (`00-data/raw/fred/publication_lags.csv`; los diez primeros no cambiaron). NASDAQCOM: rezago
  mediano 0 pero p99 de 75 días por unos pocos vintages raros, así que sus valores antes de 2014-05
  (cuando ALFRED empieza a seguirla) se usan 75 días tarde. Volver a correr `--lags` y actualizar
  tras cada descarga.
- `stale_after_days`: los valores más viejos que el mayor rezago de respaldo + este número se
  descartan.
- `log_return_series`, `diff_series`: retornos logarítmicos para precios e índices, diferencias para
  tasas. DCOILWTICO es diferencia, no retorno: el WTI cerró en −37,63 USD el 2020-04-20.

## `serving`

La corrida diaria (`trm_forecast.pipeline.daily_run`, servicio `batch` de `docker-compose.yml`) y
la API.

- `trm_start_date`, `certified_trm_path`: la TRM se descarga cada día de datos.gov.co
  (`data.source`, `ceyp-9c7c`, sin clave) desde esa fecha, y la copia normalizada queda en esa
  ruta. Cada certificación rige desde su `vigenciadesde` hasta la siguiente; la última, hasta su
  `vigenciahasta`.
- `forecast_path`: el único archivo que lee la API (trayectorias, historia e insights). Se
  reemplaza de forma atómica.
- `run_at_hour`, `utc_offset_hours`: hora diaria de la corrida en Colombia (UTC−5, sin horario de
  verano).
- `history_business_days`: días hábiles de historia que se envían al frontend (velas semanales).
- `quantiles`: niveles de la TRM simulada que se guardan por día (velas del pronóstico).
- `insight_window_days`, `correlation_days`, `driver_history_days`: ventana del cambio reciente
  (TRM y exógenas), días emparejados para la correlación con la TRM y días calendario de historia
  que se descargan de FRED.
- `drivers`: series de FRED que se describen en la app. Sin `FRED_API_KEY` el pronóstico corre
  igual y `drivers_status` lo dice.
- `max_usd_amount`: monto máximo que acepta la API.
- `sample_paths`: escenarios de ejemplo que la API envía al frontend para dibujarlos (verdes si
  terminan por encima de la TRM vigente, rojos si terminan por debajo).
- `forward`: forward indicativo por paridad de intereses, `F = S·(1 + i_COP·d/360)/(1 + i_USD·d/360)`
  con `d` días calendario hasta cada día hábil. `i_COP` es el IBR overnight de BanRep
  (`cop_rate_series` 241 del servicio REST de SUAMECA, `suameca_endpoint`, sin clave) e `i_USD` la
  tasa de fondos federales (`usd_rate_series`, FRED, necesita `FRED_API_KEY`); ambas en base
  `basis_days`. Una tasa más vieja que `max_rate_age_days` no se usa. Es indicativo: no incluye
  el margen del banco ni la base del mercado NDF.
- `max_target_distance_pct`: distancia máxima (en % de la TRM vigente) del precio objetivo que
  acepta la API.

Las trayectorias usan `trajectories` (EWMA sin deriva: `ewma_decay`, `warmup`, `n_paths`, `seed`,
`martingale`) y la regla de liquidación usa `trajectories.min_edge`.

## `lake`

Los pasos del pipeline en AWS (`trm_forecast.pipeline.steps`; distribución de S3 en
`05-deployment/README.md`, sección 2).

- `local_data_root`, `local_artifacts_root`: dónde se escriben el lago y los artefactos cuando
  `TRM_STORAGE` no es `s3` (ignorados por Git).
- `forecast_key`: clave del pronóstico vigente en el lago; la API la lee de S3 con
  `TRM_STORAGE=s3`.
- `forecast_cache_seconds`: cada cuánto la API consulta el ETag de ese objeto. Solo lo vuelve a
  descargar si cambió.
- `default_model_version`: campeón cuando no hay puntero en SSM; `paths_ewma/v1` es la
  configuración de `trajectories`.
- `history_quantiles`: cuantiles que se guardan en la tabla `predictions/history/`.
- `coverage_band`: banda cuya cobertura mide el monitor (10–90 %, nominal 80 %).
- `monitor_window_origins`: últimos orígenes maduros que califica el monitor.
- `max_path_move_ratio`: movimiento máximo de una trayectoria frente a la TRM de origen, como
  fracción, antes de rechazar la predicción.

## `continuous_training`

Entrenamiento continuo (`trm_forecast.pipeline.training`), cada mes.

- `validation_business_days`: los últimos días hábiles que se apartan para validar.
- `ewma_decays`: candidatos del decaimiento; se elige uno por QLIKE en train. Es el conteo de
  configuraciones que reporta la evaluación.
- `eval_paths`, `eval_origin_step`, `eval_quantiles`: trayectorias por origen, separación entre
  orígenes del walk-forward y cuantiles del pinball.
- `coverage_target`, `coverage_tolerance`: la regla de promoción exige pinball menor que el
  campeón y la cobertura de la banda 10–90 % dentro de `target ± tolerance`.
