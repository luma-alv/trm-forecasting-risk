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
| TRM: descarga, validación y auditoría | Hecho |
| Propiedades estadísticas: estacionariedad, autocorrelación, heterocedasticidad, colas, GARCH | Hecho (notebook 03) |
| Caminata aleatoria, ARIMA, GARCH, cambio de régimen, Ridge | Hecho (ver notas técnicas) |
| Evaluación económica (ahorro frente al primer día) | Hecho |
| Tasas TES de BanRep como variables | Hecho (notebook 10) |
| Calendario de días hábiles de Colombia | Hecho |
| Variables de EE. UU. y globales (FRED) con su rezago real de publicación | Hecho (notebook 11) |
| Pronóstico probabilístico de trayectorias y P(mejor día) | Pendiente |
| Redes (LSTM/GRU) y prototipo en AWS | Pendiente |

## Datos

Los archivos de datos no se suben a Git (`00-data/` está en `.gitignore`); cada persona los pone en
su copia local.

| Fuente | Contenido | Ubicación local |
|---|---|---|
| datos.gov.co `ceyp-9c7c` | TRM certificada, una fila por certificación | `00-data/raw/trm_full_records.json` (se descarga) |
| BanRep SUAMECA | TRM vigente por día calendario | `00-data/raw/banrep/trm_daily.csv` |
| BanRep SUAMECA | TES cero cupón, pesos y UVR, a 1, 5 y 10 años | `00-data/raw/banrep/tes_zero_coupon.csv` |
| FRED / ALFRED | Tasas de EE. UU., inflación esperada, dólar, VIX, Brent, MXN, BRL y sus fechas de publicación | `00-data/raw/fred/` (se descarga; requiere `FRED_API_KEY` en `.env`) |

Para exportar de SUAMECA: buscar la serie, descargar en CSV y guardar con el nombre de la tabla.
El archivo `.env` (también ignorado por Git) lleva la llave de FRED:

```
FRED_API_KEY=tu_llave
```

## Estructura

El repositorio sigue las zonas de Labsoft Gait (detalle en `CLAUDE.md`, sección 4):

```
configs/base.yaml        Rutas, particiones y parámetros (las rutas son relativas a la raíz)
00-data/                 Datos locales: raw, interim, processed, models (no se suben a Git)
01-experimentation/      Notebooks numerados en orden, reportes y seguimiento de MLflow
02-industrialization/    El paquete trm_forecast y sus pruebas
  src/trm_forecast/
    data/                Descarga, lectura de BanRep, validación, calendario
    features/            Variables de la TRM y alineación de variables externas
    models/              Caminata aleatoria, ARIMA, GARCH, régimen, Ridge
    evaluation/          Protocolo temporal, backtesting y métricas
    business/            Evaluación económica de la recomendación
  tests/                 Pruebas (no dependen de internet)
03-serving/              API (FastAPI)
04-application/          Tablero (Streamlit)
05-deployment/           Despliegue en AWS
docs/technical-notes.md  Detalle técnico de cada experimento y sus resultados
```

## Cómo correrlo

Todo se instala en un solo entorno con [uv](https://docs.astral.sh/uv/) desde la raíz del repo:

```bash
uv sync --all-packages --all-extras
cd 02-industrialization && uv run pytest && cd ..
uv run ruff check .
uv run jupyter nbconvert --to notebook --execute --inplace 01-experimentation/notebooks/10_banrep_tes_exogenous.ipynb
uv run python -m trm_forecast.data.fred          # descarga las series de FRED
uv run python -m trm_forecast.data.fred --lags   # fechas de primera publicación (ALFRED)
uv run jupyter nbconvert --to notebook --execute --inplace 01-experimentation/notebooks/11_fred_exogenous.ipynb
```

Los comandos de descarga de la TRM y de los demás notebooks están en
[docs/technical-notes.md](docs/technical-notes.md).

## Alcance

Es un prototipo académico. Las recomendaciones no garantizan el comportamiento de la TRM, no
reemplazan coberturas como los contratos forward y usan la TRM, no la tasa que cobra cada banco.
