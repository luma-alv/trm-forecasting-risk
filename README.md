# Pronóstico de la TRM para elegir el día de liquidación

Proyecto Integrador · Maestría en Ciencia de Datos y Analítica, Universidad EAFIT
Equipo GitHug: Luisa María Álvarez García y Santiago Neusa Ruiz

## Qué estamos haciendo

Una empresa que importa o exporta tiene un pago o un cobro en dólares y puede elegir el día en
que lo liquida dentro de una ventana de hasta 10 días hábiles. Ese día define la TRM que se aplica,
y la diferencia no es menor: 20 pesos por dólar en una operación de USD 500.000 son COP 10 millones.

El proyecto pronostica la TRM COP/USD para los próximos 1 a 10 días hábiles, con su
incertidumbre, y a partir de eso recomienda un día:

- **Importador** (paga dólares): el día con la TRM esperada más baja.
- **Exportador** (recibe dólares): el día con la TRM esperada más alta.

La recomendación se evalúa en pesos: ¿cuánto se habría ahorrado frente a liquidar siempre el
primer día, sobre datos que el modelo no vio?

## Cómo lo abordamos

```
Datos públicos ──► Variables sin fuga ──► Modelos ──► TRM por día + intervalo ──► Día recomendado
(TRM, tasas,       (solo lo conocido     (caminata                                       │
 FRED)              en cada fecha)        aleatoria,                                      ▼
                                          ARIMA, GARCH,            Evaluación en pesos frente a
                                          redes)                   liquidar el primer día
```

Tres reglas guían todo el trabajo:

1. **Nada del futuro.** Cada variable se usa solo desde el día en que realmente se conocía.
2. **La caminata aleatoria es la vara.** "La TRM de mañana es la de hoy" es muy difícil de
   superar en tasas de cambio; un modelo solo interesa si le gana.
3. **El test se toca una vez.** Las decisiones se toman con entrenamiento (2008–2022) y
   validación (2023–2024); el periodo de prueba (2025 en adelante) es para la comparación final.

## Estado

| Tema | Estado |
|---|---|
| TRM: descarga, validación y auditoría; objetivo SUAMECA por día hábil | Hecho (1_1) |
| Propiedades estadísticas: estacionariedad, autocorrelación, heterocedasticidad, colas, GARCH | Hecho (1_1) |
| Dataset con TES, IBR, tasa de política, comercio exterior y FRED, alineados por disponibilidad | Hecho (1_2) |
| Caminata aleatoria, ARIMA, Ridge, GARCH y cambio de régimen | Hecho (1_3) |
| Selección de variables (ruido y forward) y redes MLP, CNN, LSTM y GRU cuantílicas | Hecho (1_4) |
| Comparación con pruebas (DM, Clark–West, Pesaran–Timmermann), intervalos y valor de negocio | Hecho (1_5) |
| Pronóstico probabilístico de trayectorias y P(mejor día) | Hecho (1_3, 1_5) |
| Iteración 2: ensamble CNN + EWMA, estrategias con CVaR y la evaluación única en test | Hecho (1_6) |
| Forward indicativo y probabilidad de precio objetivo en la app | Hecho |
| Corrida diaria, API y aplicación web en Docker (local) | Hecho |
| Despliegue en AWS | Desplegado el 2026-12-02 en us-east-2 (5 de 6 stacks; falta CI/CD); app en https://dni7t9roffpvb.cloudfront.net |

**Resultado en validación (2023–2024):** ningún modelo le gana a la caminata aleatoria en el
pronóstico puntual, así que la persistencia queda como pronóstico de producción. La red
`cnn1d_w20_h64_forward` da los intervalos mejor calibrados (cubre 81,2 % frente a 80 % nominal). El
beneficio de negocio de los modelos se explica por la tendencia bajista de la TRM en esos años, no
por habilidad. Detalle en `docs/technical-notes.md`.

## Datos

Los archivos de datos no se suben a Git (`00-data/` está en `.gitignore`); cada persona los pone en
su copia local.

| Fuente | Contenido | Ubicación local |
|---|---|---|
| datos.gov.co `ceyp-9c7c` | TRM certificada, una fila por certificación | `00-data/raw/trm_full_records.json` (se descarga) |
| BanRep SUAMECA | TRM vigente por día calendario | `00-data/raw/banrep/trm_daily.csv` |
| BanRep SUAMECA | TES cero cupón, pesos y UVR, a 1, 5 y 10 años | `00-data/raw/banrep/tes_zero_coupon.csv` |
| BanRep SUAMECA (servicio REST, series 241 y 59) | IBR overnight y tasa de política monetaria, diarias | `00-data/raw/banrep/ibr_overnight.json`, `policy_rate.json` |
| BanRep `sec_ext_009` y `sec_ext_010` (.xls) | Exportaciones FOB e importaciones CIF mensuales | `00-data/raw/banrep/exports_fob.xls`, `imports_cif.xls` |
| FRED / ALFRED | Tasas de EE. UU., inflación esperada, dólar (amplio y emergentes), VIX, Brent, WTI, NASDAQ, MXN, BRL y sus fechas de publicación | `00-data/raw/fred/` (se descarga; requiere `FRED_API_KEY` en `.env`) |

Para exportar de SUAMECA: buscar la serie, descargar en CSV y guardar con el nombre de la tabla.
Las series diarias se guardan tal como las devuelve
`https://suameca.banrep.gov.co/estadisticas-economicas-back/rest/estadisticaEconomicaRestService/consultaInformacionSerie?idSerie=<id>`,
y el comercio exterior desde
`https://suameca.banrep.gov.co/archivos/sector_externo_tasas_cambio_derivados/comercio_exterior/`.
El archivo `.env` (también ignorado por Git) lleva la llave de FRED:

```
FRED_API_KEY=tu_llave
```

## Estructura

El repositorio sigue las zonas de Labsoft Gait (detalle en `CLAUDE.md`, sección 4). 01 y 02 son
independientes: 01 es el sandbox donde se prueba todo y 02 tiene solo lo que va a producción.

```
configs/base.json        Rutas, particiones y parámetros (las rutas son relativas a la raíz)
configs/README.md        Qué significa cada sección y clave de base.json
00-data/                 Datos locales: raw, interim, processed, models (no se suben a Git)
01-experimentation/      Sandbox: paquete utils y los cinco notebooks
  notebooks/
    1_1_raw_data_profiling          Fuentes, objetivo y propiedades estadísticas
    1_2_raw_data_processing         Dataset del modelo: cada variable como se conocía en cada origen
    1_3_dataset_statistical_models  Persistencia, ARIMA, Ridge, GARCH y régimen en validación
    1_4_dataset_deep_learning       Selección de variables y redes (MLP, CNN, LSTM, GRU)
    1_5_predictions_comparison      Pruebas, intervalos, valor de negocio y modelo para producción
    1_6_predictions_ensemble        Iteración 2: ensamble, estrategias y la única evaluación en test
02-industrialization/    Producción: paquete trm_forecast (ingesta, objetivo, predict)
03-serving/              API (FastAPI); solo usa trm_forecast.predict
04-application/          Aplicación web (Vue, como Labsoft); habla con la API por HTTP
docker-compose.yml       Corrida diaria, API y aplicación web en local
05-deployment/           Despliegue en AWS
docs/technical-notes.md  Detalle técnico de cada experimento y sus resultados
docs/presentation-context.md  Todo el contexto para la presentación: resultados, predicción, AWS y datos
```

## Cómo correrlo

Todo se instala en un solo entorno con [uv](https://docs.astral.sh/uv/) desde la raíz del repo:

```bash
uv sync --all-packages --all-extras
uv run ruff check .
uv run python -m trm_forecast.data.fred          # descarga las series de FRED (FRED_API_KEY en .env)
uv run python -m trm_forecast.data.fred --lags   # fechas de primera publicación (ALFRED)
```

Los notebooks se corren en orden, porque cada uno lee lo que escribe el anterior:

```bash
for nb in 1_1_raw_data_profiling 1_2_raw_data_processing 1_3_dataset_statistical_models 1_4_dataset_deep_learning 1_5_predictions_comparison 1_6_predictions_ensemble; do
  uv run jupyter nbconvert --to notebook --execute --inplace 01-experimentation/notebooks/$nb.ipynb
done
```

La aplicación completa en local, con Docker (Docker Desktop encendido):

```bash
docker compose up --build
```

Abre http://localhost:8090. Al arrancar, el servicio `batch` descarga la TRM (datos.gov.co) y los
indicadores de FRED (con `FRED_API_KEY` de `.env`, que nunca entra a la imagen), simula los
próximos 10 días hábiles y escribe `00-data/processed/daily_forecast.json`; luego repite cada día a
las 6:00 (hora de Colombia). La API queda en http://localhost:8000/api/forecast.

Sin Docker, por partes:

```bash
uv run python -m trm_forecast.pipeline.daily_run   # una corrida del batch
uv run uvicorn api:app --app-dir 03-serving        # API en :8000
cd 04-application && npm ci && npm run dev          # app en :5173
```

## Alcance

Es un prototipo académico. Las recomendaciones no garantizan el comportamiento de la TRM, no
reemplazan coberturas como los contratos forward y usan la TRM, no la tasa que cobra cada banco.
