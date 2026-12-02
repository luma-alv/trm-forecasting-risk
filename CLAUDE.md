# CLAUDE.md · trm-forecasting-risk

Punto de entrada para agentes (Claude Code y revisores). Léelo completo antes de crear, mover o
renombrar archivos, entrenar un modelo o hacer un commit. Si este archivo y el código vecino no
coinciden, sigue el código y dilo en el reporte.

Las convenciones vienen de Labsoft Gait (`Repos/labsoft-gait/.claude/`), adaptadas a un proyecto de
series de tiempo. Cada adaptación está marcada como **(adaptado)**. Lo que no está confirmado aparece
como `[POR CONFIRMAR]`; las decisiones de diseño que el equipo aún no toma aparecen como
`[DECISIÓN ABIERTA: opciones]` y no se resuelven sin preguntar.

---

## 1. Contexto del proyecto

**Qué es.** Proyecto Integrador de la Maestría en Ciencia de Datos y Analítica (EAFIT), equipo
GitHug: Luisa María Álvarez García y Santiago Neusa Ruiz. Se califica de forma conjunta en tres
cursos: métodos estadísticos, aprendizaje profundo y sistemas de aprendizaje automático (MLOps en AWS).

**Objetivo.** Pronosticar la TRM COP/USD a 1–10 días hábiles, con su incertidumbre, para la gestión
de la exposición cambiaria en comercio exterior. Dada una operación (importación o exportación), un
monto en USD y una ventana de liquidación de hasta 10 días hábiles, el sistema recomienda el día:

- **Importador:** el día con menor TRM esperada.
- **Exportador:** el día con mayor TRM esperada.

La pregunta de negocio es *qué día tiene más probabilidad de ser el mejor y con qué confianza*. Eso
exige **trayectorias conjuntas simuladas** que permitan estimar P(el día d es el mínimo o el máximo);
no basta con pronósticos puntuales ni con intervalos por día. Con modelos cercanos a la caminata
aleatoria, la regla argmin/argmax sobre pronósticos puntuales es degenerada: los empates siempre
llevan al día 1.

**Hipótesis.** Un modelo con la dinámica histórica de la TRM, su volatilidad y variables de Colombia
y EE. UU. elige el día de liquidación con un resultado económico mejor que liquidar siempre el
primer día.

**Alcance**
- Solo el par USD/COP, a un horizonte máximo de 10 días hábiles.
- La recomendación se basa en la TRM, no en la tasa con margen que cobra cada banco.
- Es un prototipo académico: no reemplaza coberturas (forwards) ni la gestión de riesgo de cada empresa.
- Si ningún modelo supera a la caminata aleatoria, se reporta como hallazgo y el valor del prototipo
  pasa a ser la medición del riesgo.

**Entregables** (fuente: `5. Propuesta del proyecto.pdf`, en el Project de claude.ai)

| Versión | Contenido |
|---|---|
| V1 | Problema, usuario y regla de decisión; ingesta de TRM, BanRep y FRED; EDA, estacionariedad, efectos ARCH y selección inicial de variables |
| V2 | Métrica de negocio y protocolo de backtesting fijados; conjunto final de variables; caminata aleatoria, ARIMA-GARCH y modelos de régimen; primeras redes profundas; pronósticos con intervalos |
| V3 (final) | Modelo final elegido por backtesting, resultado económico, flujo desplegado en AWS y aplicación web funcionando |

Fechas: propuesta 2026-09-25, avance 2026-10-23, entrega final y presentación 2026-11-27
`[POR CONFIRMAR: fechas vigentes y cronograma detallado que pidió el profesor; no están en el repo,
los resuelve el cronograma del curso]`.

**Estado (2026-12-01)**
- **Hecho:**
  - Datos: TRM SUAMECA por día hábil (objetivo) y `ceyp-9c7c` (cruce); BanRep TES, IBR, tasa de
    política y comercio exterior; FRED con fechas de primera publicación (ALFRED); calendario
    colombiano; dataset alineado por disponibilidad (1_2).
  - Modelos: persistencia, ARIMA, GARCH(1,1), Markov de 2 estados y Ridge (1_3); selección de
    variables y redes cuantílicas MLP, CNN, LSTM y GRU (1_4).
  - Evaluación: Diebold-Mariano, Clark-West y Pesaran-Timmermann; pinball y cobertura; baselines
    de decisión (oráculo y monto fraccionado) (1_5).
  - Resultado en validación: la persistencia queda como pronóstico puntual y
    `cnn1d_w20_h64_forward` para los intervalos.
- **Hecho el 2026-12-02 (iteración 2, 1_6):** ensamble CNN + EWMA (gana en validación, empata en
    el test; no se promueve, `docs/decisions.md`), estrategias con media y CVaR, y **la única
    evaluación en el test**. Metodología para el equipo en `docs/methodology.md` y guion de 10
    minutos en `docs/presentation.md`.
- **Pendiente:**
  - MASE.
  - ARIMAX y GJR-GARCH.
  - Despliegue en AWS (`05-deployment/`): plantillas y código listos y probados en local; falta desplegar.
- **Hecho el 2026-12-01 (app):** corrida diaria (02, trayectorias EWMA sin deriva), API (03) y
  aplicación Vue (04), dockerizadas con `docker-compose.yml` en la raíz.
- **Más detalle:** `README.md` (estado) y `docs/technical-notes.md` (resultados por experimento).

---

## 2. Mapa de agentes y herramientas

### Agentes de Labsoft Gait (`Repos/labsoft-gait/.claude/agents/`)

Todos son revisores **de solo lectura**: reportan hallazgos con `archivo:línea` y nunca editan. Usan
`tools: Read, Glob, Grep, Bash` y `model: sonnet`. Como tienen `Bash`, el "solo lectura" lo impone
solo el prompt, no el harness (`django-code-reviewer.md`, sección "Commands you may run").

| Archivo | Qué hace en Labsoft | ¿Aplica aquí? |
|---|---|---|
| `agents/django-code-reviewer.md` | Revisa el Python de `03-serving`, `02-industrialization` y `01-experimentation/utils`: correctitud de punta a punta, integridad de datos, prácticas Django/DRF, seguridad (sin `.env` ni secretos en Git), rendimiento y fidelidad entre pipeline y notebooks. Reporte por severidad (High/Medium/Low), menos de 600 palabras | **Adaptar** como `python-code-reviewer`: conservar el método, el formato del reporte y las revisiones de seguridad, integridad y rendimiento; quitar Django; agregar la revisión de fuga temporal (sección 6) |
| `agents/notebook-style-reviewer.md` | Revisa notebooks contra las reglas N1–N14 (`rules/notebooks.md`) leyendo el JSON con un script; produce una tabla por notebook y regla | **Adaptar** como `notebook-style-reviewer` con las reglas de la sección 3.3 |
| `agents/ui-coherence-reviewer.md` | Coherencia visual y UX de la app Vue (`04-application`) contra `design-system.md` | **Aplica** desde el 2026-12-01: `04-application` es Vue como en Labsoft (decisión de Santiago). Revisar contra `labsoft-gait/.claude/rules/frontend/design-system.md`, sin login ni pacientes |

### Reglas de Labsoft (`Repos/labsoft-gait/.claude/rules/`)

| Archivo | ¿Aplica? |
|---|---|
| `rules/commits.md` | **Sí**, con scopes propios (sección 5). Se quita `/story`: no existe (no hay `labsoft-gait/.claude/commands/` ni `~/.claude/commands/`) |
| `rules/python.md` | **Parcial** (sección 3.1). Tampoco hay pruebas automáticas aquí desde el 2026-12-01, como en Labsoft (sección 3.2) |
| `rules/notebooks.md` | **Adaptado** (sección 3.3) |
| `rules/project-structure.md` | **Sí**: zonas `00-data` … `05-deployment` desde el 2026-12-01 (sección 4), con las adaptaciones allí marcadas |
| `rules/frontend/*.md` | No |

### Hooks y configuración

- `hooks/check-structure.mjs` (más `settings.json`, `PreToolUse` con matcher `Write`, no `Edit`)
  bloquea archivos nuevos fuera del árbol permitido de `04-application`. **No aplica** tal cual. Por
  ahora este repo no tiene hooks: la protección dura está en los permisos de `.claude/settings.json`
  (abajo). Ideas de hooks: ver "Pendientes" en el reporte del 2026-11-24.
- Referencias de Labsoft, ya revisadas:
  - `/story`: no existe (ver `rules/commits.md` arriba).
  - `PLAN.md`: plan interno de commits de una historia, no versionado (`labsoft-gait/AGENTS.md`,
    "Git workflow", y `rules/commits.md`). Se adopta (sección 5).
  - `labsoft-gait/AGENTS.md`: punto de entrada de Labsoft; declara fuera de alcance toda prueba
    automática y exige revisión por agente antes de cada PR.
  - `~/.claude/skills/impeccable` existe: es una skill de diseño de interfaces; no aplica a este repo.
  - `~/.claude/skills/gait-*` están amarradas a labsoft-gait (rutas, Django, pacientes): no se usan
    aquí. Sus equivalentes adaptados están en `.claude/skills/trm-*` (abajo).
  - `~/.claude/CLAUDE.md` es guía de usuario para AWS (región única del proyecto, límite de gasto,
    servicios disponibles): aplica a la parte de AWS del curso de MLOps.

### Configuración de este repo (`.claude/`, versionada: aplica a todo el equipo)

- `.claude/settings.json`: `deny` para leer o editar `.env` (y comandos de shell que lo imprimen) y
  para editar `00-data/raw/**`; `ask` para editar `configs/base.json`. Las reglas `Bash(...)` son un
  filtro por patrón y se pueden eludir: la regla fuerte es `Read(.env)` en `deny`.
- `.claude/skills/` (adaptadas de `gait-*`; remiten a este archivo): `trm-project-structure`
  (sección 4), `trm-python-style` (3.1 y 3.2), `trm-notebook-style` (3.3) y `trm-commits` (5).

### Agentes de este repo (`.claude/agents/`)

Revisores de solo lectura con `tools: Read, Grep, Glob, Bash`; `Bash` solo para `ruff` y
comandos de Git que no cambian estado. Su primera fuente es este archivo.

| Agente | Propósito |
|---|---|
| `python-code-reviewer` | Adaptado de `django-code-reviewer` (secciones 3.1, 3.2 y 5) |
| `notebook-style-reviewer` | Adaptado de su par de Labsoft (sección 3.3) |
| `leakage-reviewer` (nuevo) | Revisa cada cambio en features, alineación, evaluación o modelos contra la sección 6: disponibilidad de datos, particiones, uso del test y baselines |

### Herramientas del repo

| Herramienta | Uso |
|---|---|
| Python ≥ 3.10, `uv sync --all-packages --all-extras` (desde la raíz) | Instalación. **(adaptado)** Un workspace de uv con un solo `uv.lock` y un solo `.venv` en la raíz para las zonas 01–04 (Labsoft tiene un lock por zona). Verificar con `uv lock --check` (decisión del 2026-12-01) |
| `ruff` | Linting y formato. `line-length = 100` en el `pyproject.toml` de la raíz; `uv run ruff check .` desde la raíz |
| `jupyter nbconvert --execute` | Ejecución de notebooks: `uv run jupyter nbconvert --to notebook --execute --inplace 01-experimentation/notebooks/<nb>` |
| PyTorch + MLflow | Redes profundas en `01-experimentation` (decisión del 2026-12-01: PyTorch reemplaza a TensorFlow, como en el curso si7011) |
| Fuentes de datos | API FRED/ALFRED (`FRED_API_KEY` en `.env`), datos.gov.co Socrata (`ceyp-9c7c`), exportaciones manuales de SUAMECA |
| AWS (cuenta del curso, créditos limitados) | EventBridge, Lambda/Glue, S3, SageMaker o MLflow, ECS o App Runner `[POR CONFIRMAR: servicios finales y si la cuenta es la del "new AWS experience" de ~/.claude/CLAUDE.md (región única, servicios según plan); lo resuelven las restricciones de la cuenta del curso]` |

---

## 3. Guía de estilo de código



- **Encabezado:** `from __future__ import annotations` y type hints en las firmas públicas.
- **Formato:** comillas dobles, líneas de hasta 100 caracteres, salida de `ruff format`.
  `ruff check` y `ruff format --check` deben pasar.
- **Estructura (adaptado):** este repo usa **módulos de funciones** agrupados por responsabilidad
  (`data/fred.py`, `features/exogenous.py`), no la regla de Labsoft de una clase por archivo con
  `*Util` estáticos. Usa `@dataclass(frozen=True)` para configuraciones y resultados
  (`FREDSourceConfig`, `ValidationReport`). No se migra a clases `*Util` como Labsoft: el repo no se
  reestructura (decisión de Santiago, 2026-11-24). Tampoco se adopta el `__all__` en cada
  `__init__.py` que pide `labsoft-gait/.claude/rules/python.md`: hoy ningún paquete de
  `src/trm_forecast/` lo usa.
- **Naming:** módulos y funciones en `snake_case`, clases en `PascalCase`, constantes en
  `UPPER_CASE`. Columnas en inglés y `snake_case`, con prefijos de familia: `tes_cop_10y`, `d_*`
  para cambios, `age_days__*` para antigüedad.
- **Docstrings:**
  - Docstring de módulo que explique la semántica de los datos: qué fila representa qué, unidades y
    qué no se hace (por ejemplo, no se imputa).
  - Docstring de función con `Parameters` estilo NumPy cuando hay más de dos argumentos no obvios.
  - Comentarios de una línea que dicen el *qué* o el *porqué*, nunca reescriben el código (igual que Labsoft).
- **Validación estricta:** errores explícitos (`DataValidationError`, `DuplicateDateError`). Nada de
  imputar, deduplicar ni eliminar en silencio. Un valor faltante sigue siendo `NaN`.
- **Configuración:** parámetros, rutas, particiones, horizontes, semillas y umbrales viven en
  `configs/base.json` (Labsoft los pide como constantes con nombre; aquí la fuente es la
  configuración). Nada de números mágicos en el código. Los secretos van solo en `.env` (`FRED_API_KEY`): nunca en
  la configuración ni en los logs; los parámetros de las peticiones se redactan antes de devolverlos
  o guardarlos (`fred._redact`).
- **Logging:** como en Labsoft, sin `logging` ni `print` en el código de librería. `print` solo se
  permite en los puntos de entrada CLI (`python -m trm_forecast.data.fred ...`). Las funciones
  devuelven reportes (dataclasses o DataFrames) en vez de imprimir.
- **Rutas:** usa `pathlib`, construidas desde la raíz del proyecto (`paths.project_root()` en `utils` y en `trm_forecast`,
  que busca `configs/base.json` hacia arriba) y la configuración (`load_config()`). Las rutas de
  `configs/base.json` son relativas a la raíz. Nunca rutas absolutas ni relativas al directorio de trabajo.
- **Dependencias pesadas:** `statsmodels`, `arch` y `torch` van en el extra `models` y se
  importan dentro de la función que las usa.
- **Idioma:** código, identificadores, docstrings y notebooks en inglés. `README.md` y los documentos
  para el equipo en español.

### 3.2 Pruebas

**Sin pruebas automáticas por ahora (decisión de Santiago, 2026-12-01).** Se borraron las carpetas
`tests/` de 01, 02 y 03 y `pytest` de las dependencias para reducir la carga cognitiva; queda igual
que Labsoft (`rules/python.md`: "No automated tests (project rule)"). Mientras tanto:
- No se crean carpetas `tests/` ni se agrega `pytest` sin preguntar.
- La fuga temporal se revisa leyendo el código con `leakage-reviewer` en cada cambio de features,
  alineación, modelos o evaluación.
- Los notebooks son la verificación: corren de punta a punta (N10) e imprimen sus comparaciones
  (N12, N13).
- Si se vuelven a agregar, primero van `evaluation/metrics.py` y una prueba de fuga, sin red, por
  cada función que construya features, alinee datos o produzca pronósticos: cambiar datos
  posteriores al origen no altera el resultado en el origen.

### 3.3 Notebooks (`01-experimentation/notebooks/`), adaptado de `rules/notebooks.md`

Los ids no coinciden uno a uno con N1–N14 de Labsoft: N12 de aquí es N13 de Labsoft, y N13 de aquí
es nuevo. N4, N5, N11, N12 y N14 de Labsoft dependen de sus zonas y del espejo en
`02-industrialization`, y no se adoptan; N4, N5 y N11 de aquí son reglas propias.

| Id | Regla |
|---|---|
| N1 | Nombre `1_N_<entrada>_<acción>.ipynb` como en Labsoft, uno por etapa: `1_1_raw_data_profiling`, `1_2_raw_data_processing`, `1_3_dataset_statistical_models`, `1_4_dataset_deep_learning`, `1_5_predictions_comparison`, `1_6_predictions_ensemble` (decisión del 2026-12-01; 1_6 aprobado el 2026-12-02). Renombrar o agregar etapas requiere aprobación |
| N2 | Celda 0 (markdown): título, las preguntas que responde y una tabla `\| Artifact \| Path \|` con entradas y salidas. Los seis notebooks la tienen (2026-12-02) |
| N3 | Celda 1: única celda de configuración. Imports y luego `project_root` (el primer padre con `configs/base.json`), `config = json.loads(configs/base.json)`, semillas y umbrales. No se agregan imports ni rutas después |
| N4 | Los datos se leen de `00-data/` con rutas tomadas de la configuración. Nada absoluto |
| N5 | Solo se escribe lo que declara la celda 0, y siempre en `00-data/processed/` o `01-experimentation/reports/` |
| N6 | Una función usada por dos notebooks, o por el pipeline, va en `01-experimentation/utils/` ; a 02 solo llega al promover el modelo. En los notebooks no se define lógica reutilizable (`def`) |
| N7 | Una celda `## N. Title` por paso, que explique el método y la decisión antes del código. Cierra con una sección `## Limitations` |
| N8 | Celdas de código de ~90 líneas como máximo |
| N9 | Inglés en markdown, identificadores y columnas |
| N10 | Se ejecutan de punta a punta con `nbconvert --execute` y se versionan con salidas. Una re-ejecución que solo cambia marcas de tiempo no se versiona. Los seis corren sin errores ni stderr (2026-12-02) |
| N11 | Las correlaciones y tablas son descriptivas y se calculan sobre train. La selección se hace en validación |
| N12 | Si un resultado debe coincidir con una referencia (por ejemplo, TRM de dos fuentes o los números de un experimento anterior), se imprime la comparación |
| N13 | Todo resultado de pronóstico o de negocio imprime su comparación contra la caminata aleatoria en los mismos orígenes y horizontes, y declara partición, orígenes y horizontes (sección 6) |

---

## 4. Estructura del repo

Zonas de Labsoft adoptadas el 2026-12-01 (decisión de Santiago; reemplaza la del 2026-11-24 de no
reestructurar).

```text
trm-forecasting-risk/
├── CLAUDE.md                 # este archivo
├── README.md                 # mapa en español: qué hacemos, estado, datos, cómo correr
├── pyproject.toml            # workspace de uv (miembros 01–04) y configuración de ruff
├── uv.lock                   # dependencias fijadas de todo el workspace
├── configs/                  # base.json: única fuente de parámetros (rutas relativas a la raíz); README.md: qué es cada clave
├── .claude/                  # settings.json (permisos), agents/ (revisores), skills/ (trm-*); versionado
├── .env                      # FRED_API_KEY (IGNORADO)
├── 00-data/                  # IGNORADO salvo .gitkeep (equivale al almacén de objetos, S3)
│   ├── raw/                  # datos tal como llegan: trm_full_records.json, banrep/*.csv, fred/*.csv|json
│   ├── interim/              # normalizados (trm_normalized.csv)
│   ├── processed/            # features alineadas por origen (banrep_tes_features.csv, fred_features.csv)
│   └── models/               # modelos entrenados para servir
├── 01-experimentation/       # SANDBOX: no importa nada de 02 (paquete `utils`, su pyproject)
│   ├── utils/                # data, features, models, evaluation, business, paths (lógica de los notebooks)
│   ├── notebooks/            # 1_1 … 1_6 (sección 3.3)
│   ├── reports/              # reportes versionados de los experimentos
│   └── mlruns/               # seguimiento de MLflow (IGNORADO)
├── 02-industrialization/     # PRODUCCIÓN: no importa nada de 01 (paquete `trm_forecast`)
│   ├── src/trm_forecast/
│   │   ├── paths.py          # project_root() y load_config()
│   │   ├── data/             # ingesta, validación, lectores BanRep/FRED, calendario, target.py
│   │   ├── features/         # exógenas al origen (as-of) e insights descriptivos (insights.py)
│   │   ├── models/           # promovidos desde 01: trajectories.py, settlement.py; baseline
│   │   ├── predict.py        # lee el pronóstico diario (local o S3): la única interfaz que usa 03
│   │   ├── storage.py        # almacenamiento local o S3/SSM (TRM_STORAGE)
│   │   └── pipeline/         # daily_run.py (docker-compose); steps.py y training.py (pasos en AWS)
│   └── Dockerfile            # servicio batch
├── 03-serving/               # API (FastAPI, api.py + Dockerfile); solo importa trm_forecast.predict
├── 04-application/           # app Vue 3 + TS + Chart.js (como Labsoft); habla con 03 por HTTP
├── docker-compose.yml        # batch (02), api (03, :8000) y frontend (04, :8090)
├── 05-deployment/            # despliegue AWS: cloudformation/ (6 stacks), scripts/deploy.sh, README (arquitectura y S3)
└── docs/
    ├── technical-notes.md    # resultados y supuestos por experimento
    ├── presentation-context.md  # todo el contexto para la presentación (resultados, AWS, datos)
    └── decisions.md          # registro de decisiones (sección 5)
```

`[POR CONFIRMAR: reportes]` `docs/technical-notes.md` cita `reports/10_ridge_economic_robustness.md`,
`experiment_inventory.md`, `master_results.md` y CSV vecinos, que no están en el repo (posiblemente
los de Luisa). Su lugar es `01-experimentation/reports/`; `.gitignore` ignora todo `*.csv`.

**Zonas independientes (decisión de Santiago, 2026-12-01)**
- 01 es un sandbox: allí se prueba todo con su propio paquete `utils`. Nunca importa `trm_forecast`.
- 02 es producción: solo lo que necesita el pronóstico diario (ingesta, target, features al origen,
  el modelo promovido y `predict`). Nunca importa `utils`.
- Promoción en una sola dirección, 01 → 02: cuando el notebook 1_5 elige un modelo, su código se
  copia a 02. Las copias pueden divergir; 02 no se sincroniza con 01 (a diferencia
  de Labsoft, donde `utils/` de 01 y 02 son idénticos).
- 03 solo importa `trm_forecast.predict`; nada de entrenamiento ni evaluación. 04 solo habla con 03
  por HTTP (`/api/`, `VITE_API_URL`).
- Verificación: `grep -r "from utils" 02-industrialization 03-serving` y
  `grep -r trm_forecast 01-experimentation` deben salir vacíos.

**(adaptado) Diferencias con Labsoft**
- No hay un paso `2_N_<notebook>.py` por notebook; 02 tiene solo el pipeline del modelo promovido.
- `configs/`, `docs/` y `.claude/` viven en la raíz porque los usan todas las zonas.
- Un solo `uv.lock` para el workspace, no uno por zona.

**Principios de `rules/project-structure.md` que sí aplican**
- *Un clon nuevo corre de punta a punta, y correrlo deja `git status` limpio.* Aquí solo se cumple
  en parte: `00-data/` no se versiona y FRED exige `FRED_API_KEY`, así que un clon nuevo corre `ruff`,
  pero no los notebooks, hasta descargar o copiar los datos.
- Exploración y código reutilizable separados: los notebooks orquestan y muestran; la lógica vive en
  `01-experimentation/utils/` (y la del modelo promovido, en `02-industrialization/src/`).
- Un cambio de ruta, comando o salida actualiza el README que corresponda en el mismo PR.
- Nada de legado: no se guardan archivos solo por historia.

**Limpieza pendiente** (no se borra nada sin preguntar)
- `00-data/interim/_tmp/fig.png` es basura temporal (ignorada por `00-data/interim/*` en `.gitignore`).
- `02-industrialization/src/trm_forecasting_risk.egg-info/` es un artefacto; ya está ignorado (`*.egg-info/`).
- `00-data/raw/banrep/tes_zero_coupon.csv` hay que volver a exportarlo de SUAMECA.
- `05-deployment/`: plantillas validadas con cfn-lint y código adaptado a S3 (pasos en `pipeline/steps.py`, probados en local); falta desplegar con credenciales válidas (README, sección 8).

---

## 5. Reglas de trabajo para agentes

**Lo que puedes modificar sin preguntar**
- `01-experimentation/` (utils, tests, notebooks) y `02-industrialization/` (src, tests)
  dentro de la tarea pedida.
- `docs/technical-notes.md` y `README.md` cuando el cambio lo exige.

**Pregunta antes de**
- Cambiar particiones, `as_of_date`, horizontes o reglas de disponibilidad en `configs/base.json`.
- **Evaluar en el test** (2025+). Es una sola vez, con el modelo congelado.
- Crear, mover o renombrar carpetas o notebooks, o cambiar la estructura de la sección 4.
- Agregar dependencias.
- Borrar archivos.
- Cualquier operación de Git que cambie estado remoto (`push`).
- Tomar decisiones de negocio: spread, hora de decisión, definición del "día 1".

**Nunca**
- Imprimir, versionar ni copiar la `FRED_API_KEY`.
- Versionar `00-data/` (salvo `.gitkeep`) o `01-experimentation/mlruns/`.
- Imputar en silencio.
- Seleccionar con datos del test.
- Reportar como hecho algo que no se ejecutó.

**Commits** (`rules/commits.md`)
- Formato `<type>(<scope>): <resumen en inglés, imperativo, minúsculas, sin punto>`, más un cuerpo
  con el porqué (líneas de 72 caracteres) y `Co-Authored-By`.
- Tipos: `feat`, `fix`, `refactor`, `style`, `chore`, `docs`.
- Scopes de este repo: `data`, `features`, `models`, `evaluation`, `business`, `analysis`
  (notebooks), `pipeline`, `app`, `infra`, `docs`.
- Un tema por commit. La salida de `ruff format` o `--fix` va sola en un commit `style`, con el
  comando en el cuerpo. Los renombres van solos en `refactor`. Cada commit pasa `ruff` por sí
  mismo.
- Antes de cada commit, `git status` debe mostrar solo los archivos del cambio: sin `00-data/`, sin
  `.env`, sin `mlruns/`, sin artefactos.

**Cómo reportar**
- Al terminar una tarea: qué cambió (archivos), qué se ejecutó y con qué resultado
  (notebooks, métricas con su partición) y qué quedó pendiente o supuesto.
- Los revisores reportan con el formato de Labsoft: High/Medium/Low, `archivo:línea`, escenario
  concreto de falla y arreglo mínimo, seguido de "Checked, no issues". Menos de 600 palabras.

**Cómo documentar decisiones**
- Las decisiones de diseño (variable objetivo, disponibilidad, particiones, modelo elegido, spread)
  van en `docs/decisions.md`, una entrada por decisión: fecha, decisión, alternativas, evidencia
  (notebook o partición) y quién la tomó.
- Los resultados de cada experimento van en `docs/technical-notes.md`.
- El plan de commits de una historia va en `PLAN.md`, que no se versiona, como en Labsoft
  (`labsoft-gait/AGENTS.md`, "Git workflow"). Sin comando `/story`: no existe.

**Decisiones abiertas** (confirmar antes de entrenar los modelos finales; también en la sección 6)
1. Variable objetivo: **resuelta el 2026-12-01 (Santiago)**. Todos los modelos usan la TRM vigente
   por día hábil colombiano (SUAMECA, `data/target.business_day_trm`, `data.target` en la
   configuración), el mismo calendario al que se alinean las exógenas. Los días cuya TRM repite la
   del día hábil anterior se marcan `known_value`. Los resultados anteriores con `ceyp-9c7c`
   (persistencia, validación, MAE 67,448) dejan de ser la referencia.
2. Hora de la decisión `[DECISIÓN ABIERTA: mañana de D con lo publicado hasta D−1 | otra]`. La
   configuración ya asume la primera: `fred.use_delay_days: 1` ("the decision is taken in the
   morning") y `banrep.min_lag_days: 1`.
3. "Día 1" `[DECISIÓN ABIERTA: hoy (D) | siguiente día hábil (D+1)]`. **Inconsistencia:** este
   archivo decía "liquidar el primer día = liquidar hoy (D)" como si estuviera decidido, pero el
   código usa `horizon == 1` (la observación siguiente al origen) como base de comparación
   (`src/trm_forecast/business/evaluation.py`, línea ~127; `docs/technical-notes.md`, "Horizon 1 is
   the execution baseline"). Si se elige D, la ventana y la base de comparación cambian.
4. Spread en COP/USD para el beneficio neto `[DECISIÓN ABIERTA: valor y fuente]`. Hoy el beneficio
   es solo bruto (`docs/technical-notes.md`, "Business-value evaluation").
5. Denominador de MASE `[DECISIÓN ABIERTA: ver sección 6, Métricas]`.

---

## 6. Estándares de rigor para series de tiempo

**Decisiones abiertas que cambian esta sección** (detalle y evidencia en la sección 5; no se
resuelven sin preguntar)
- Objetivo: resuelto (TRM SUAMECA por día hábil colombiano, 2026-12-01).
- Hora de la decisión `[DECISIÓN ABIERTA: mañana de D con lo publicado hasta D−1 | otra]`.
- "Día 1" `[DECISIÓN ABIERTA: hoy (D) | siguiente día hábil]`; el código hoy usa `horizon == 1`.
- Spread `[DECISIÓN ABIERTA: valor en COP/USD]`.
- Denominador de MASE `[DECISIÓN ABIERTA: ver Métricas]`.

**Particiones** (`configs/base.json → evaluation`)
- Train 2008-01-01 → 2022-12-31, validación 2023 → 2024, test 2025 → `as_of_date`.
- Toda selección (orden, hiperparámetros, variables, regla de decisión) se hace en validación.
- Para el test se vuelve a ajustar con train + validación y se evalúa una sola vez, con el modelo congelado.
- **Conteo de selección:** todo reporte dice cuántas configuraciones de modelo y reglas de decisión se
  probaron en validación. El resultado de negocio del elegido es optimista en proporción a ese número
  (sobreajuste del backtest: Bailey y López de Prado 2014, *The Deflated Sharpe Ratio*; Bailey,
  Borwein, López de Prado y Zhu 2017, *The Probability of Backtest Overfitting*). La elección final
  se hace en validación, nunca en test.

**Walk-forward**
- Validación de origen móvil (`evaluation/protocol.py`): en cada origen el modelo solo ve
  observaciones disponibles hasta ese origen. Se reajusta cada `refit_frequency` orígenes y el
  estado se actualiza entre reajustes.
- Los horizontes h = 1…10 se cuentan como días hábiles colombianos siguientes al origen (las
  observaciones de la serie objetivo), nunca como días calendario.

**Disponibilidad de datos (sin fuga)**
- Toda exógena se alinea con `features/exogenous.align_asof`: un valor observado en *d* se usa
  desde *d* + rezago. Cada columna toma su último valor no faltante; los valores más viejos que
  `max_age_days` se descartan (BanRep: `banrep.max_age_days`; FRED: el mayor rezago de respaldo de
  la serie + `fred.stale_after_days`, en `align_fred`).
- **BanRep TES, IBR y tasa de política:** `min_lag_days = 1` (supuesto sin verificar sobre la hora
  de publicación).
- **FRED:** fecha de primera publicación según ALFRED + `use_delay_days`. Antes de que exista
  ALFRED se usan rezagos por día de la semana (`fallback_min_lag_days`, cuantil 0,99, medidos el
  2026-11-09).
- Las series mensuales que se revisan solo entran con vintages. ISE y PIB quedan excluidos.
  **Inconsistencia (2026-12-01):** las exportaciones FOB y las importaciones CIF entraron sin
  vintages, con un rezago de fin de mes + 60 días (`banrep.trade_publication_lag_days`), y la
  selección de 1_4 las elige. `[DECISIÓN ABIERTA: excluirlas | aceptarlas como excepción
  documentada]` (`docs/decisions.md`).
- Las features rodantes usan `shift(1)`. El escalado y la selección se ajustan solo con train.
- Calendario: los festivos de EE. UU. y el primer día hábil del año repiten la TRM (notebook 1_1).
  Un pronóstico para esos días es un valor ya conocido y debe tratarse así.

**Baselines obligatorios**: todo modelo se reporta contra ellos, en los mismos orígenes y horizontes.

La caminata aleatoria es la referencia, y "no supera a la caminata aleatoria" es un resultado válido
y reportable (Meese y Rogoff 1983, *Empirical exchange rate models of the seventies*, J. Int.
Econ.: fuera de muestra, la caminata aleatoria pronostica tipos de cambio tan bien como los modelos
estructurales y de series de tiempo). Nunca es razón para seguir ajustando hasta ganarle.

| Tipo | Baseline |
|---|---|
| Nivel | Persistencia (caminata aleatoria) y caminata aleatoria con deriva |
| Probabilístico | Caminata aleatoria con bootstrap de retornos históricos (trayectorias) y caminata aleatoria + GARCH simulado |
| Decisión | Liquidar el primer día, un día aleatorio, fraccionar el monto en partes iguales y el oráculo (techo, no competidor) |

**Métricas**
- **Nivel:** MAE, RMSE y MASE por horizonte, más el acierto direccional. No se usan MAPE ni sMAPE
  (hoy `evaluation/metrics.py` define `mape` y `evaluation/backtesting.py` lo importa).
  - Denominador de MASE `[DECISIÓN ABIERTA: MAE en train del ingenuo a 1 paso, la definición de
    Hyndman y Koehler 2006 | MAE en train de la persistencia a h pasos, la propuesta de este archivo]`.
    Las dos son defendibles; se elige una y se escribe en `docs/decisions.md` antes de reportar MASE.
  - **Acierto direccional** con prueba, no solo la tasa: Pesaran y Timmermann (1992), *A simple
    nonparametric test of predictive performance*, JBES.
- **Probabilidad:** cobertura de los intervalos, pérdida pinball y Brier para P(mejor día).
- **Volatilidad:** QLIKE contra el benchmark de varianza histórica.
- **Comparación:**
  - Modelos anidados (la persistencia está anidada en todo modelo que le agrega términos: ARIMA con
    deriva, Ridge, ARIMAX): **Clark y West (2007)**, *Approximately normal tests for equal predictive
    accuracy in nested models*, J. Econometrics. Diebold-Mariano simple está sesgado a favor del
    modelo pequeño en este caso.
  - Pares no anidados: Diebold-Mariano con errores HAC (los horizontes se traslapan) y la corrección
    de muestra pequeña de Harvey, Leybourne y Newbold (1997).
- **Negocio:** ahorro bruto y neto en COP por USD frente al primer día (media, mediana y % positivo)
  y el % de veces que se acierta el mejor día. El modelo final es el de mejor resultado de negocio
  con intervalos bien calibrados.

**Reproducibilidad**
- Semillas en la configuración o en la celda de configuración del notebook.
- `as_of_date` fijo. Los datos crudos se guardan con `retrieved_at` y los metadatos de la petición.
- Notebooks ejecutados y versionados con salidas.
- Dependencias fijadas en `uv.lock` (workspace de uv, desde el 2026-12-01).
- Script de verificación de clon nuevo `[POR CONFIRMAR: equivalente de
  labsoft-gait/scripts/verify_fresh_clone.sh]`. Ese script clona en una carpeta vacía, verifica los
  locks, corre cada zona, `ruff` y los notebooks, y termina exigiendo `git status` limpio. Aquí solo
  podría cubrir `uv lock --check`, instalación, `ruff` y `git status`, porque `00-data/`
  no se versiona.
- Un resultado sin partición, orígenes y horizontes declarados no es un resultado.
