# 05-deployment · Infraestructura AWS de Pulso TRM

Arquitectura de datos y ML en AWS, escrita en CloudFormation. Sigue lo que vimos en SI7002
(Sistemas de Aprendizaje Automático):
- DataOps con capas **Raw → Curated → Features**, watermarks y metadatos de cada corrida.
- Responsabilidades separadas: *cuándo*, *en qué orden*, *cómo* y *dónde*.
- Evidencia de calidad: SUCCEEDED no basta.
- Idempotencia.
- MLOps nivel 1 (entrenamiento continuo con compuerta) y nivel 2 (CI/CD con GitHub OIDC).
- Inferencia batch con resultado precalculado.

Local sigue igual: `docker-compose.yml` en la raíz.

> **Estado (2026-12-02):** **desplegado en `us-east-2`**: cinco de los seis stacks (falta `cicd`)
> y una primera corrida del pipeline diario exitosa con datos reales. La app está en
> <https://dni7t9roffpvb.cloudfront.net>. Detalle y pendientes en la sección 8; el resumen para
> la presentación está en `docs/presentation-context.md`.

## 1. Arquitectura

```mermaid
flowchart LR
  subgraph Fuentes
    T[datos.gov.co<br/>TRM ceyp-9c7c]
    S[SUAMECA BanRep<br/>TRM, IBR]
    F[FRED / ALFRED]
  end
  subgraph Orquestación
    EB[EventBridge Scheduler<br/>06:00 Bogotá] --> SF[Step Functions<br/>pipeline diario]
    EB2[Scheduler mensual] --> ST[Step Functions<br/>entrenamiento continuo]
  end
  subgraph Procesamiento
    ECS[ECS Fargate<br/>imagen 02-industrialization]
  end
  subgraph Lago S3
    R[raw/] --> C[curated/] --> FE[features/] --> P[predictions/]
    M[monitoring/]
  end
  subgraph ML
    A[artifacts: datasets/, models/, registry/]
    SSM[SSM: watermarks,<br/>champion, FRED key]
  end
  subgraph Serving
    CF[CloudFront] -->|/| W[S3 web Vue]
    CF -->|/api/*| API[HTTP API → Lambda FastAPI]
  end
  T & S & F --> ECS
  SF --> ECS
  ST --> ECS
  ECS --> R & C & FE & P & M & A
  ECS <--> SSM
  API -->|lee predictions/latest| P
  P & M --> G[Glue Catalog + Athena]
  M --> CW[CloudWatch métricas<br/>alarmas → SNS]
```

| Responsabilidad (clase) | Servicio | Por qué |
|---|---|---|
| ¿Cuándo? Scheduler | EventBridge Scheduler (zona America/Bogota) | La TRM se certifica en días hábiles colombianos; la hora no cambia con DST |
| ¿En qué orden? Orquestador | Step Functions | Reintentos, ramas degradadas, historial auditable de cada corrida |
| ¿Cómo? Procesamiento | ECS Fargate con la imagen de 02 | Pocos MB al día: Glue/Spark costaría más sin ganar nada. Reutiliza el pandas que ya funciona |
| ¿Dónde? Almacenamiento | S3 (lago y artefactos) | Barato, versionado, consultable con Athena |
| Estado externo | SSM Parameter Store | Watermarks por fuente, puntero al modelo campeón, FRED key (SecureString) |
| Catálogo | Glue Crawler + Athena | Auditar con SQL; workgroup con tope de 1 GB por consulta |
| Registro de modelos | S3 `models/` + puntero SSM | Versiones inmutables; promover o hacer rollback es mover un puntero |
| Serving | Lambda + HTTP API + CloudFront | Patrón de resultado precalculado: la API solo lee el pronóstico publicado; sin costo en reposo |
| Observabilidad | CloudWatch + SNS (KMS) | Alarmas de falla, frescura, fuentes degradadas, deriva de cobertura y errores de la API |
| CI/CD | GitHub Actions con OIDC | Sin llaves de AWS guardadas; CI solo actualiza pipelines y serving |

## 2. Arquitectura de datos en S3

Hay tres buckets, que crea `00-foundation.yaml`, más el bucket web de `30-serving.yaml`. Todos
son privados, cifrados (SSE-S3) y solo aceptan HTTPS. Las particiones usan el estilo Hive
(`clave=valor`). La carpeta del nivel 3 (`bucket/zona/tabla`) es la tabla de Glue.

### 2.1 Lago de datos (`<project>-<env>-foundation-datalakebucket-…`)

Las tablas son CSV con encabezado. La imagen de producción no trae pyarrow; con estos volúmenes,
unos miles de filas por tabla, Parquet no ahorraría nada medible. Glue y Athena leen CSV
igual.

```text
raw/                                    # lo que devolvió cada fuente, sin tocar (solo se agrega)
  trm_datos_gov/certifications/ingestion_date=2026-12-02/run_id=<exec>/
      data.json                         # respuesta tal cual
      _manifest.json                    # _run_id, _ingested_at, _source_system, _watermark_from/to,
                                        # bytes, sha256, endpoint y parámetros sin secretos
  suameca/ibr_overnight/ingestion_date=…/run_id=…/
  fred/<series_id>/ingestion_date=…/run_id=…/   # conductores de serving.drivers + DFF (forward)

curated/                                # limpio, tipado y validado; corta en as_of_date
  trm_business_day/as_of_date=2026-12-02/part.csv   # date, trm, known_value (TRM SUAMECA por día hábil)
  ibr_overnight/as_of_date=…/part.csv               # date, value
  fred_observations/as_of_date=…/part.csv           # series_id, date, value

features/                               # solo lo conocido antes de cada día
  trm_returns/version=v1/as_of_date=…/part.csv      # log_return y ewma_vol_annual con shift(1)

predictions/
  staging/run_id=<exec>/daily_forecast.json         # escrito por predict; expira a los 30 días
  archive/model=paths_ewma/forecast_date=2026-12-02/daily_forecast.json   # validado, completo
  history/model=paths_ewma/forecast_date=…/part.csv # tabla: target_date, horizon, cuantiles
  latest/daily_forecast.json                        # lo único que lee la API

monitoring/
  quality/stage=raw|prediction/date=…/run_id=…/report.json
  forecast_eval/date=…/part.csv         # pronósticos maduros vs TRM real: cobertura, pinball,
                                        # MAE de la mediana vs caminata aleatoria

_control/runs/run_id=<exec>/manifest.json   # qué publicó cada corrida, watermarks, fuentes degradadas
_athena/                                # resultados de Athena (expiran a los 7 días)
```

El crawler cataloga `curated/`, `features/`, `predictions/history/` y `monitoring/`. `archive/`
guarda el JSON completo de cada día (2000 trayectorias); `history/` guarda la misma información
resumida en una tabla consultable con Athena.

### 2.2 Artefactos de ML (`…-artifactsbucket-…`)

```text
datasets/training/run_id=<exec>/
    train.csv, validation.csv
    manifest.json                       # clave y VersionId de S3 de la tabla curada que se leyó
models/model_name=paths_ewma/version=<run_id>/model.json   # ewma_decay, warmup, selección (QLIKE)
registry/candidates/run_id=<exec>/evaluation.json   # métricas + {"promote": bool, "candidate_version": …}
cfn/                                    # plantillas empaquetadas por deploy.sh (expiran a los 90 días)
```

El campeón inicial, `paths_ewma/v1`, no tiene archivo: es la configuración de `trajectories` en
`configs/base.json`, la misma con la que el notebook 1_6 eligió el modelo.

### 2.3 Reglas del lago

- **Raw no se borra.** Una política del bucket niega `DeleteObject` en `raw/` a todos menos a la
  cuenta raíz. Además, ningún rol del pipeline tiene permiso de borrar.
- **Idempotencia.**
  - Cada escritura va a una clave determinística (`run_id`, `as_of_date`); reintentar
    sobrescribe la misma clave.
  - El versionado de S3 conserva lo anterior (las versiones no actuales expiran a los 180 días).
- **Watermarks.**
  - Están en SSM, en `/trm/<env>/watermarks/<fuente>/<dataset>`, como `{upper, run_id, as_of}`.
  - Cada ingesta extrae la fuente completa (son series pequeñas) y anota en el manifiesto
    `_watermark_from` (la marca vigente) y `_watermark_to` (la última fecha recibida).
  - `validate raw` falla si una fuente retrocede (`to < from`): eso indica datos borrados o una
    respuesta incompleta.
  - **Solo `publish` los avanza**, después de validar la predicción.
- **Backfills.** Relanzar con un `as_of_date` pasado reconstruye esa fecha. Las tablas curadas
  se cortan en `as_of_date`, pero los datos se descargan hoy: FRED trae su vintage actual, no el
  de esa fecha. El backfill llena `archive/` y `history/`, pero nunca reemplaza un `latest/` más
  nuevo (`replaced_latest` en el manifiesto).
- **Reproducibilidad.** El manifiesto de cada snapshot de entrenamiento guarda el `VersionId` de
  la tabla que leyó. Con el mismo código (tag de imagen = SHA de git), la misma configuración y la
  misma semilla se obtiene el mismo modelo.
- **En local** (`TRM_STORAGE=local` o sin definir) las mismas claves se escriben en
  `00-data/lake/` y `00-data/artifacts/`, y el estado en `00-data/lake/_control/state/`. Ambas
  carpetas están en `.gitignore`.

## 3. Pipeline diario (inferencia batch)

Lo dispara EventBridge Scheduler a las 06:00 hora de Bogotá con
`{"as_of_date": <hora programada>}`. Para relanzar una fecha se pasa otra `as_of_date`.

1. **Ingest** (en paralelo):
   - **TRM:** si falla, falla la corrida.
   - **SUAMECA y FRED:** si fallan, la corrida queda *degradada* y sigue sin conductores ni
     forward, como hoy.
   - Tienen 2 reintentos con backoff.
2. **ValidateRaw:** esquema, fechas duplicadas, rangos y frescura. Escribe el reporte de calidad
   y falla la corrida si encuentra algo crítico.
3. **Curate → BuildFeatures:** TRM por día hábil y alineación as-of (sin fuga, sección 6 del
   CLAUDE.md).
4. **Predict:** lee el puntero campeón de SSM, simula las trayectorias y escribe en
   `predictions/staging/`.
5. **ValidatePrediction:** controla número de trayectorias, cuantiles monótonos, origen igual a la
   última TRM y rangos razonables.
6. **Publish:**
   - copia a `archive/` y a la tabla `history/`, y a `latest/` si no hay uno más nuevo;
   - escribe el manifiesto de la corrida en `_control/runs/`;
   - avanza los watermarks;
   - publica las métricas `ForecastsPublished` y `DegradedSources`.
7. **UpdateCatalog:** arranca el Glue Crawler.
8. **Monitor:** califica los pronósticos que ya maduraron (cobertura de la banda 10–90 %, pinball
   y MAE de la mediana contra la caminata aleatoria) y publica `Coverage80Rolling`. Si falla, no
   invalida la corrida.

Cada paso es `python -m trm_forecast.pipeline.steps <paso>` en la imagen de 02, con
`TRM_RUN_ID` (el nombre de la ejecución de Step Functions) y `TRM_AS_OF`. Para correrlo en local:

```bash
export TRM_RUN_ID=local-1 TRM_AS_OF=2026-12-02
uv run python -m trm_forecast.pipeline.steps ingest --source trm   # y suameca, fred
uv run python -m trm_forecast.pipeline.steps validate --stage raw
uv run python -m trm_forecast.pipeline.steps curate    # features, predict, validate --stage prediction, publish, monitor
```

## 4. Entrenamiento continuo (MLOps nivel 1)

Lo dispara el Scheduler el primer domingo de cada mes.

1. **BuildSnapshot:** congela la TRM curada más reciente en train y validación (los últimos
   `continuous_training.validation_business_days` días hábiles), con su manifiesto.
2. **Train:** elige el decaimiento EWMA del candidato entre `ewma_decays` por QLIKE, **solo en
   train**.
3. **Evaluate:** hace walk-forward en validación (cada `eval_origin_step` orígenes) contra el
   campeón, con los mismos números aleatorios, y reporta también la caminata aleatoria. La
   **regla se fija antes de correr**: pinball menor que el campeón y cobertura de la banda
   10–90 % a ±2 puntos del 80 %.
4. **PassesGate:**
   - si pasa, guarda el campeón actual en `champion-previous`, mueve `champion` al candidato y
     avisa por SNS;
   - si no pasa, avisa que el campeón se queda.
5. **Rollback:** se copia `champion-previous` a `champion`. La siguiente corrida diaria ya usa el
   modelo anterior.

La ventana de validación de producción son los días más recientes, así que se cruza con el test
de investigación (2025+). Ese test se evaluó una sola vez el 2026-12-02 (notebook 1_6). Lo que
pasa en producción es monitoreo del modelo ya elegido, no una nueva selección de investigación.

Prueba local (2026-12-02, 98 orígenes desde 2024-11-15): el candidato con decaimiento 0,92 tuvo
pinball 16,577 frente a 16,575 del campeón (0,94), así que la regla no lo promovió. La MAE de la
mediana fue 51,9 frente a 52,1 de la caminata aleatoria.

## 5. Despliegue

Requisitos:
- AWS CLI con credenciales válidas.
- Docker.
- Node para el build web.

**Confirma la Región del proyecto** en AWS Settings › View all projects › Overview › Additional
info › Region. La del proyecto es `us-east-2` (Ohio): la política de la organización niega las demás (comprobado el 2026-12-02). Las credenciales salen de `aws login --profile trm`, y el perfil `trm` tiene `region = us-east-2`; despliega con `AWS_PROFILE=trm`. Con el "new AWS experience",
todo se crea en la Región del proyecto; solo CloudFront es global.

```bash
# solo en una cuenta que nunca usó ECS (sección 8)
aws iam create-service-linked-role --aws-service-name ecs.amazonaws.com
ALERT_EMAIL=tu@correo 05-deployment/scripts/deploy.sh foundation dev
05-deployment/scripts/deploy.sh network dev
05-deployment/scripts/deploy.sh init dev        # puntero campeón; imprime cómo guardar la FRED key
aws ssm put-parameter --name /trm/dev/secrets/fred-api-key --type SecureString --value <key>  # lo hace una persona
05-deployment/scripts/deploy.sh images dev
05-deployment/scripts/deploy.sh pipelines dev
05-deployment/scripts/deploy.sh serving dev
05-deployment/scripts/deploy.sh web dev
05-deployment/scripts/deploy.sh monitoring dev
05-deployment/scripts/deploy.sh cicd dev        # opcional: GitHub Actions por OIDC
05-deployment/scripts/deploy.sh run dev         # prueba de humo del pipeline diario
```

| Stack | Plantilla | Depende de | Quién lo actualiza |
|---|---|---|---|
| `trm-dev-foundation` | `00-foundation.yaml` | — | Persona |
| `trm-dev-network` | `10-network.yaml` | — | Persona |
| `trm-dev-pipelines` | `20-pipelines.yaml` | foundation, network | CI o persona |
| `trm-dev-serving` | `30-serving.yaml` | foundation e imagen de la API | CI o persona |
| `trm-dev-monitoring` | `40-monitoring.yaml` | foundation, pipelines, serving | Persona |
| `trm-dev-cicd` | `50-cicd.yaml` | foundation, pipelines, serving | Persona |

Para validar las plantillas: `uvx cfn-lint -- 05-deployment/cloudformation/*.yaml`.

**Para no gastar:**
- `SchedulesState=DISABLED` en el stack de pipelines apaga los dos schedules sin borrar nada.
- Los buckets, el ECR y la llave KMS tienen `DeletionPolicy: Retain`: borrar un stack no borra
  los datos. Para limpiarlos hay que vaciarlos y borrarlos a mano.

## 6. Costos aproximados (dev, us-east-2)

| Componente | Estimado mensual |
|---|---|
| Fargate: 9 tareas diarias de unos 2 min (0,5 vCPU) + 3 tareas mensuales de unos 2 min (1 vCPU) | < 1 USD |
| Step Functions estándar (unas 400 transiciones al mes) | 0 (capa gratuita) |
| S3 (pocos GB), ECR (2 imágenes × 20 versiones), Athena | 1–3 USD |
| Lambda + HTTP API + CloudFront con tráfico de clase | 0–1 USD |
| KMS (llave de alertas) | 1 USD |
| CloudWatch (logs a 30 días, 5 alarmas, 1 dashboard) | 0–2 USD |
| **Total** | **unos 3–8 USD** |

No hay NAT Gateway (unos 32 USD/mes), ni ALB (unos 16 USD), ni endpoint de SageMaker. Las tareas
salen a internet por subredes públicas con un security group que no permite tráfico de entrada.

## 7. Seguridad

- FRED key en SSM SecureString. La inyecta ECS como variable y nunca pasa por plantillas,
  imágenes, logs ni este script.
- Roles separados (pipeline, entrenamiento, orquestador, crawler, API y CI), cada uno con lo
  mínimo:
  - la API solo lee `predictions/latest/`;
  - el entrenamiento no puede mover el campeón;
  - solo el orquestador lo mueve.
- Buckets privados con HTTPS obligatorio. La app se lee solo a través de CloudFront (OAC).
- CI sin llaves guardadas: OIDC limitado al repositorio y a la rama `main`. Actualiza solo
  pipelines y serving, a través de un rol de servicio de CloudFormation.

## 8. Despliegue del 2026-12-02 y lo que falta

Desplegado en `us-east-2` con `AWS_PROFILE=trm`: `foundation`, `network`, `pipelines`, `serving`
y `monitoring`, los cinco en `CREATE_COMPLETE`. La app está en
<https://dni7t9roffpvb.cloudfront.net>.

Prueba de humo (`deploy.sh run dev`, ejecución `manual-20261202T192942`):
- los 12 pasos del pipeline diario en `Succeeded`, en 7 min 18 s;
- TRM, SUAMECA y FRED con estado `ok` (ninguna fuente degradada);
- publicó `predictions/latest/daily_forecast.json`: origen 2026-12-02, TRM 3.490,60, 2.000
  trayectorias, modelo `paths_ewma/v1`;
- `/api/health` y `/api/forecast` responden 200 por CloudFront; la app carga sin errores.

Lo que apareció al desplegar por primera vez:
- **`ResultPath: null`.** CloudFormation no acepta valores nulos dentro de `Definition`; los pasos
  que descartan su resultado lo escriben en `$.last_step`, que cada paso sobrescribe.
- **Imagen de Lambda.** Lambda rechaza el índice OCI que `buildx` sube por defecto (atestaciones
  de procedencia); `deploy.sh` construye con `--provenance=false --sbom=false`. Como los tags de
  ECR son inmutables, la API quedó con `810f3aa0f563-r2`.
- **Rol vinculado de ECS.** En una cuenta que nunca usó ECS, el clúster falla si el rol
  `AWSServiceRoleForECS` aún no existe. Se creó una vez con
  `aws iam create-service-linked-role --aws-service-name ecs.amazonaws.com`. Un stack que falla
  al crearse queda en `ROLLBACK_COMPLETE` y hay que borrarlo antes de reintentar.
- **`docker login` en Windows.** El token de ECR no cabe en el almacén de credenciales de
  Windows. Se usó un `DOCKER_CONFIG` temporal con una entrada en `auths` para que Docker no
  detecte `wincred`.
- **La FRED key debe existir antes de correr.** La definición de tarea la inyecta desde SSM: sin
  el parámetro no arranca ningún paso, no solo la ingesta de FRED.
- El primer intento de `serving` dejó un bucket web vacío y retenido
  (`trm-dev-serving-webbucket-dchphxzm7clq`); no afecta nada.

Falta:
1. **CI/CD:** el stack `cicd` y el workflow de GitHub Actions (`.github/workflows/deploy.yml`):
   build, push con el SHA y `cloudformation deploy --role-arn <CloudFormationDeployRoleArn>`.
2. **Correo de alertas:** `ALERT_EMAIL` quedó vacío; volver a desplegar `foundation` con él.
