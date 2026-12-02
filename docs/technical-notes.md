# TRM Forecasting & Risk · technical notes

Forecast Colombia's TRM (USD/COP) 1–10 Colombian business days ahead, with its uncertainty, and
turn the forecasts into a settlement-day decision for importers and exporters. This file records
methods, assumptions and results per experiment; design decisions live in `docs/decisions.md`.

Every result below states its partition, origins and horizons. Partitions (`configs/base.json →
evaluation`): train 2008-01-01 → 2022-12-31, validation 2023 → 2024, test 2025 → `as_of_date`
(2026-10-19). **The test partition was used once, in notebook 1_6 (2026-12-02), with every
choice frozen.**

## Quick start

```bash
uv sync --all-packages --all-extras
uv run ruff check .                          # no automated tests since 2026-12-01
uv run jupyter nbconvert --to notebook --execute --inplace 01-experimentation/notebooks/<notebook>
```

The notebooks run in order: `1_1_raw_data_profiling` → `1_2_raw_data_processing` →
`1_3_dataset_statistical_models` → `1_4_dataset_deep_learning` → `1_5_predictions_comparison` →
`1_6_predictions_ensemble` (about 1.5 minutes; it fits the chosen CNN again for the test).
1_2 writes `00-data/processed/model_dataset.csv`; 1_3 and 1_4 write the validation predictions
read by 1_5. They need the raw files in `00-data/raw/` (not versioned) and, for FRED downloads,
`FRED_API_KEY` in `.env`. On CPU, 1_4 takes about 6 minutes.

## Data sources

| Source | Reader (`01-experimentation/utils/data/`) | Content |
|---|---|---|
| SUAMECA TRM export | `banrep.load_banrep_trm` | TRM in force on every calendar day; the **target** |
| `ceyp-9c7c` (datos.gov.co) | `ingestion.download_trm` | One row per certification; kept for the cross-check only |
| SUAMECA TES zero-coupon curve | `banrep.load_banrep_tes` | COP and UVR rates at 1, 5 and 10 years |
| SUAMECA REST series 241 and 59 | `suameca.load_suameca_json` | IBR overnight and the BanRep policy rate, daily |
| BanRep `sec_ext_009` / `sec_ext_010` | `suameca.load_monthly_trade` | Exports FOB and imports CIF, monthly, USD millions |
| FRED + ALFRED | `fred.load_fred_series`, `fred.load_first_releases` | 13 US and global series and the first-release date of every observation |

Readers validate strictly: duplicate dates, non-midnight timestamps, unknown month labels and
non-numeric values raise; nothing is imputed. `SP500` and `BAMLH0A0HYM2` were tried and left out
because FRED only serves 10 and 3 years of them (no train history).

## Target: TRM per Colombian business day (decision of 2026-12-01)

`data/target.business_day_trm` keeps the TRM in force on each Colombian business day
(`data/calendar.py`, `holidays` package). Days whose TRM repeats the previous business day are
flagged `known_value`: over the full sample, 129 follow a US holiday, 16 are the first business day of a year
and 2 are unexplained (148 in total). A forecast for such a day is a value already known.

## 1_1 · Raw data profiling (train, 2008–2022)

Descriptive only; nothing is selected here.

- SUAMECA and `ceyp-9c7c` agree on 100 % of their 4,469 shared dates.
- The log level has a unit root (ADF p = 0.97); log returns are stationary.
- Lag-1 autocorrelation of returns is 0.167 (Ljung–Box p ≈ 1e-22 at lag 5): at most about 3 % of
  the one-step variance is predictable from the TRM's own past. The TRM is an average of the
  day's trades, and averaging a random walk creates exactly this autocorrelation.
- Volatility clusters strongly and for long: ARCH-LM p ≈ 1e-119, squared-return ACF 0.23 at lag 1
  and 0.09 at lag 60, GARCH α + β = 0.997. Yearly volatility ranges from 6 % (2013) to 20 % (2008).
- Tails are heavy (excess kurtosis 4.8). A GARCH with Student t shocks (ν ≈ 8.7) and an AR(1)
  mean has the lowest BIC; the skewed t adds nothing.
- Driver levels are I(1); their changes are stationary, so drivers enter as changes.

## 1_2 · One model dataset with leakage-safe availability

`data/dataset.build_model_dataset` produces one row per business-day origin: the target, each
driver's level, its change (`r_` log return or `d_` difference, computed on the driver's own
observation rows before alignment) and `age_days__*`, the age of the value used. Result: 4,615
origins (2008-01-02 → 2026-11-09) × 110 columns, of which 28 are change candidates.

Availability (`features/exogenous.align_asof`): a value observed on *d* is used from *d* + lag;
each column takes its last non-missing value; values older than `max_age_days` become missing.

| Driver | Usable from | Dropped after |
|---|---|---|
| TES, IBR, policy rate | *d* + 1 day (`banrep.min_lag_days`, unverified) | 7 days |
| FRED | ALFRED first release + 1 day (`use_delay_days`: the decision is taken in the morning) | largest fallback lag + 7 days |
| FRED before ALFRED tracks the series | *d* + the 99th-percentile lag by weekday (`fallback_min_lag_days`) | same |
| Exports and imports | month end + 60 days (DANE publishes about 45 days after) | 105 days |

WTI enters as a difference because it closed at −37.63 USD on 2020-04-20. Trade adds a
month-on-month and a year-on-year log change. Its median age at the origin is 75 days, and it has
no vintages, so revisions are a known leak that the lag only limits.

Why release dates matter (train origins, Spearman correlation with the TRM return *into* the
origin): under a naive "everything dated D−1 is known on D" rule, MXN, BRL and the dollar
indices correlate 0.42–0.56 with a move the model could not have known. Under the release-based
rule the same correlations are 0.02–0.04.

## Evaluation protocol

`evaluation/protocol.TemporalEvaluationProtocol`: walk-forward over origins; at each origin a
model sees only observations available up to it. Horizons count the next 1–10 Colombian business
days. Statistical models refit every `refit_frequency` (10) origins and update their state in
between. Selection happens on validation only.

## 1_3 · Statistical models (validation, 2023–2024, 4,835 origin–horizon pairs)

- **Persistence** (the reference): mean MAE 66.84 COP/USD across horizons, from 27.1 at h = 1 to
  94.8 at h = 10 (pooled 66.72).
- **ARIMA**: candidates (0,1,0), (1,1,0), (0,1,1), (1,1,1), chosen by validation MAE. The winner
  is (0,1,0), which is persistence. ARIMA(0,1,0) with drift (`trend="t"`, a constant in first
  differences) worsens MAE by 0.6 %.
- **Ridge** on TRM-derived features (`features/build_features.py`; α chosen on validation):
  α = 0.1 worsens MAE by 1.3 %.
- **Volatility (QLIKE)**: expanding historical variance 2.333, GARCH(1,1) 2.376 and a two-state
  Markov-switching model 2.383. GARCH wins only at h = 1–2. Realised variance is proxied by the
  squared cumulative return, a noisy proxy.
- **GARCH 95 % plug-in interval** covers 92 % (91–94 % by horizon): too narrow for the heavy
  tails seen in 1_1.

## 1_4 · Deep learning (train-only selection, validation evaluation)

Models (`models/sequence.py`, PyTorch): MLP, 1-D CNN, LSTM and GRU. They are direct
multi-horizon networks with a quantile head (0.1, 0.5, 0.9) trained with pinball loss.

- **Inputs** at origin *t*: the last 20 or 60 returns scaled by the EWMA volatility known before
  each return, their absolute value, the log EWMA volatility, the origin weekday and, optionally,
  selected driver changes.
- **Target**: cumulative log returns to *t*+1…*t*+10, divided by σ_t·√h.
- **Early stopping** on train origins from 2021, with an embargo so that the stopping set never
  overlaps the fitting set.
- **Tracking**: MLflow (sqlite in `01-experimentation/mlruns`).

**Feature selection** (`features/selection.py`; fit 2008–2020, score 2021–2022, gradient-boosting
proxy on 1- and 5-day returns):

- **Noise probes** (5 normal and 5 uniform noise columns, 5 seeds; a driver is kept if its
  permutation importance beats the best noise column in ≥ 60 % of seeds) keep `r_exports_fob`, `r_imports_cif`, `d_tes_cop_10y`,
  `r_DTWEXEMEGS` and `d_tes_uvr_5y`.
- **Greedy forward selection** (stops below a 0.2 % gain or at 6 drivers) keeps
  `r_exports_fob_yoy`, `r_imports_cif`, `r_DEXMXUS`, `d_DGS3MO`, `r_exports_fob` and
  `d_tes_cop_10y`.

The two sets share only three drivers, and every gain is under 2.5 % of a small MAE.

**Results** (validation, 488 origins, h = 1..10, 48 configurations = 4 architectures × 2
windows × 2 widths × 3 feature sets, chosen by pinball loss):

| Best per feature set | MAE | Improvement vs persistence | Pinball | 10–90 % coverage |
|---|---|---|---|---|
| `cnn1d_w20_h64_forward` (selected) | 67.30 | −0.69 % | 21.43 | 81.2 % |
| `cnn1d_w20_h64_noise_probe` | 66.81 | +0.04 % | 21.47 | 78.6 % |
| `cnn1d_w60_h64` (TRM only) | 67.02 | −0.27 % | 21.49 | 80.7 % |

Re-running the notebook reproduces the predictions exactly (fixed seeds).

## 1_5 · Comparison and the production choice (validation)

Common grid: 4,835 origin–horizon pairs, 488 origins; 479 origins have all ten horizons for every
model.

**Tests** (`evaluation/comparison.py`):

- Diebold–Mariano with absolute loss, HAC variance and the Harvey–Leybourne–Newbold correction.
- Clark–West for models that nest persistence.
- Pesaran–Timmermann on the direction of change.

The long-run variances use a rectangular kernel up to lag h − 1, with a Bartlett fallback when
the rectangular one is not positive.

**Choice rule, fixed before the results.** A model replaces persistence only if (a) Clark–West
rejects at 5 % in at least half of the horizons *and* (b) its mean gross benefit is positive for
both importers and exporters. The interval model is the one with the lowest pinball loss among
those whose 10–90 % coverage is within 5 points of 80 %.

**Results**

- **Point forecasts: persistence.** No model meets the rule. The best improvement is +0.02 %. Clark–West
  rejects in at most 3 of 10 horizons, and Diebold–Mariano never favours a model. Excluding the
  3.1 % of targets on `known_value` days changes nothing.
- **Direction.** The noise-probe CNN is significant in 6 horizons (Pesaran–Timmermann), with a mean
  hit rate of 51.8 %.
- **Intervals: `cnn1d_w20_h64_forward`.** It covers 81.2 % with pinball 21.39. A random walk with
  EWMA volatility covers 76.5 % with pinball 21.51, and GARCH 95 % covers 92 %.
- **Business value is mostly the trend.** Over validation the TRM fell from 4,810 to a low of 3,763
  (2024-04-10) and closed at 4,409. Splitting the amount equally over ten days earns importers
  +4.5 COP/USD and costs exporters the same. Every network wins for importers (+3.4 to
  +11.8 COP/USD) and loses for exporters. Averaging both sides leaves at most +5.5 COP/USD, untested.
- **Ceiling.** The oracle earns 70.1 COP/USD for importers and 66.4 for exporters, about COP 7
  million per USD 100,000. The best realised day is horizon 1 or 10 in 39 % (importer) and 41 %
  (exporter) of origins, against 20 % for uniform days: the arcsine-law U shape of a random walk.

## Joint trajectories and P(best day) (1_3 and 1_5, validation)

**Paths.** `models/trajectories.py` simulates 2,000 joint paths of the next ten business days at
every origin, from the returns known at that origin. All three generators are random walks in the
mean:

- `bootstrap`: i.i.d. resampling of past returns.
- `ewma`: filtered historical simulation. Past shocks are standardized by the EWMA volatility and
  rescaled by a variance that updates along each path.
- `garch`: the same, with GARCH(1,1) parameters refitted every 10 origins.

`evaluation/trajectories.py` turns the paths into, per horizon: P(lowest), P(highest), the expected
benefit against day 1, and level quantiles. The baseline is `climatological_best_day`, the
best-day frequencies of ten-day windows on train. Scoring uses the multi-class Brier score.

**Settlement rule.** `business/settlement.choose_settlement_day` waits for the day with the
highest expected benefit only if that benefit exceeds `trajectories.min_edge` COP/USD, otherwise
it settles on day 1; `p_best` breaks ties.

**Driftless paths** (`trajectories.martingale: true`):

- Antithetic shocks: every path has a mirror with the opposite shocks.
- A convexity correction of σ²·E[z²]/2 per step.

Together they keep the expected TRM level at the origin, consistent with persistence as the
point forecast. With the raw historical shocks, the paths carried the 2008–2022 rise: the
expected benefit reached +8.5 to +13 COP/USD at day 10 for exporters, and the rule made them
wait everywhere and lose 8.2–8.6 COP/USD.

**Results** (479 complete origins, driftless paths):

- **Coverage.** The 10–90 % path intervals cover 74–77 % (nominal 80 %); EWMA is the closest.
- **P(best day).** It has the U shape (about 18–19 % on day 1 and on day 10). Its Brier skill
  over the train frequencies is +0.06 % to +0.24 %, so it is roughly calibrated but adds almost
  nothing beyond the calendar.
- **Settlement.** The largest expected benefit is 0.02 COP/USD, below `min_edge` (1 COP/USD, a
  placeholder for the spread), so the rule settles on day 1 at every origin, like persistence.
- **Product implication.** Without a predictable mean, the value is risk measurement (ten-day
  ranges, P(best day)), not a recommendation to wait.

## Momentum: does the recent trend carry on? (1_3 §7, 1_5)

Asked after the app showed a flat expected TRM over ten days while the TRM had risen 5.5 % in
two weeks. `models/momentum.py`, configuration `momentum`:

- **Signal.** The mean daily log return of the last 5, 10, 20 or 60 business days, known at the
  origin.
- **`trend`.** The change to day h is h × signal: the recent pace continues unchanged.
- **`fitted`.** One slope per horizon, without intercept, fitted on an expanding window of the
  pairs whose h-day change had ended by the origin (no look-ahead), re-estimated at every
  origin. Persistence is slope 0, so `fitted` nests it (Clark–West); `trend` has no free
  parameter (Diebold–Mariano).

Eight configurations were tried; the best of each mode went to 1_5. Validation, 4,835
origin–horizon pairs (479 complete origins for the business rules), h = 1..10:

- **Accuracy.** `trend` is worse than persistence at every lookback: MAE +5.1 % (60 days) to
  +45 % (5 days). `fitted` ties: −0.05 % (60 days) to −0.6 %. Clark–West rejects in no horizon,
  and the hit rate is 48.6–48.8 %.
- **Carry at the end of train.** The fitted slope / h is 0.10–0.17 of the daily pace on day 1
  and 0.06 or less by day 10: the trend fades within a couple of days.
- **Point rule (argmin/argmax).**
  - `fitted_60` earns +1.2 COP/USD for exporters and +7.6 for importers. The median is 0, and
    the importer gain is the 2023–2024 fall that every model collects.
  - `trend_60` loses on both sides: −10.5 COP/USD for exporters, −2.2 for importers.
- **Paths re-centred on momentum** (EWMA shocks plus the forecast drift).
  - `fitted_60` makes the rule wait at 17–18 % of the origins and lose 1.1–1.8 COP/USD.
  - `trend_60` makes it wait at 40–57 % and lose 2.3–10.1 COP/USD.
  - The trend paths' P(best day) is worse than the train calendar (Brier skill −0.9 % to
    −1.3 %).
- **Decision.** No change: the driftless EWMA paths stay in production. The recent trend is
  shown in the app as context (insights), not projected into the forecast.

## 1_6 · Iteration 2: ensemble, strategies and the single test evaluation

**Ensemble.** The quantile CNN of 1_4 gives the width of the 10–90 % interval per origin and
horizon (`log(q_0.9 / q_0.1)`, known at the origin); the EWMA filtered-simulation paths give the
joint shape. Each day's cumulative log returns are multiplied by `CNN width / paths width` and
re-centred (`evaluation/trajectories.rescale_paths`), so ranks across paths and the dependence
between days are kept and no drift is added.

**Choice rule (fixed before running).** The ensemble replaces the EWMA paths only if, on
validation, its mean pinball is lower than both models', its coverage is within ±2 points of 80 %
and its Brier score for touching ±1.5 % by each horizon is not worse than the paths'.

| Validation, 479 origins × h = 1..10 (4,790 pairs) | MAE | Pinball | Coverage 10–90 % | Touch Brier |
|---|---|---|---|---|
| Persistence (random walk) | 67.05 | — | — | — |
| CNN `cnn1d_w20_h64_forward` | 67.53 | 21.50 | 81.1 % | — |
| EWMA paths | 66.91 | 21.57 | 76.6 % | 0.1847 |
| Ensemble | 66.84 | **21.34** | 81.7 % | **0.1827** |

| Test, 2025-01-02 → 2026-10-19, 428 origins × h = 1..10 (4,280 pairs), run once | MAE | Pinball | Coverage | Touch Brier |
|---|---|---|---|---|
| Persistence | 52.69 | — | — | — |
| CNN, weights fitted on train, early-stopped on validation (best epoch 10) | 53.12 | 17.02 | 71.4 % | — |
| EWMA paths | 52.48 | **16.66** | 76.8 % | **0.1728** |
| Ensemble | 52.49 | 16.69 | 73.4 % | 0.1734 |

- The ensemble meets the rule on validation; on test it ties the paths and under-covers, because
  the CNN's intervals are too narrow for 2025–2026 (TRM 4,409 → 3,175). The test network follows
  the 1_4 recipe moved forward: weights and scaling fitted on train (to 2022), early stopping on
  2023–2024. It was not refitted on train + validation, so it is staler than the period it
  forecasts.
- About 3 % of the pairs (3.2 % validation, 3.3 % test) land on a day whose TRM was known in
  advance; they stay in every score.
- The CNN median does not beat persistence on test either (−0.8 % MAE; +0.4 % to −1.7 % by
  horizon).
- P(best day) Brier skill against the train calendar is between −0.02 % and +0.9 % on both
  partitions; both path models settle on day 1 at every origin (`min_edge` 1 COP/USD).
- Not promoted to production: two of the network's inputs (10-year TES, monthly trade) come from
  manual exports the daily run cannot download (`docs/decisions.md`, 2026-12-02).

**Strategies** (`business/strategies.py`), COP per USD against settling on day 1 (positive is
better for the client), 479 validation and 428 test origins:

| Strategy | Exporter mean (val / test) | Importer mean (val / test) | Std (val / test) | CVaR 5 % exporter (val / test) | CVaR 5 % importer (val / test) |
|---|---|---|---|---|---|
| Wait to day 10 | −8.3 / −23.9 | +8.3 / +23.9 | 116 / 86 | −233 / −166 | −254 / −191 |
| Split equally | −4.5 / −12.0 | +4.5 / +12.0 | 65 / 49 | −134 / −99 | −133 / −105 |
| Target order ±1.5 % | −20.5 / −28.4 | −8.9 / +11.2 | 87–89 / 68 | −232 / −166 | −254 / −191 |
| Forward to day 10 | +12.0 / +11.2 | −12.0 / −11.2 | 37 / 29 | −74 / −54 | −87 / −69 |
| Model rule (either path model) | 0 / 0 | 0 / 0 | 0 | 0 | 0 |

- Means of waiting follow each period's trend (the TRM fell in both), not a forecast.
- The forward is the strategy with the smallest tail among those that settle after day 1. Its
  mean is the interest differential (IBR above the fed funds rate): exporters receive it, importers
  pay it as the price of insurance. Day 1 settles earlier, and these gross numbers ignore the
  interest earned in between.
- Splitting roughly halves the risk of waiting. The target order keeps the tail of waiting,
  because its worst cases are the unfilled orders.
- Day 1 is the next business day (open decision 3). Results are gross (open decision 4), and the
  interest between day 1 and day 10 is not netted, so the forward's mean is carry, not skill.
- The network's inputs include exports and imports without vintages (open decision); its numbers,
  test included, carry that caveat.
- Selection count: 65 configurations in iteration 1 (17 statistical, 48 networks, plus the
  train-only selection of the network's six drivers) and one more here (the ensemble). Fixed in
  advance, not tuned: the six strategies, `target_pct` and `touch_pct` (1.5 % each), `min_edge`
  and the three thresholds of the choice rule.

## Business-value evaluation (method)

`business/evaluation.evaluate_business_value` selects, per origin and model, the horizon with the
lowest (importer) or highest (exporter) forecast TRM. Actual values are read only after the
selection. Horizon 1 is the baseline:

- importer benefit = USD × (TRM_h1 − TRM_selected);
- exporter benefit = USD × (TRM_selected − TRM_h1).

Ties go to the lowest horizon, so a flat forecast settles on horizon 1. Strict mode raises on
duplicate or missing horizons and on non-finite values; nothing is fabricated. Values are gross:
no spread, fees or execution costs (open decision 4). "Día 1" is horizon 1, the next business day
(open decision 3).

Argmin and argmax over point forecasts are degenerate for random-walk-like models: persistence
and ARIMA always pick day 1, and drift always picks day 10. The business question, "which day is
most likely the best, and with what confidence", needs joint simulated trajectories, P(day d is
best) and its Brier score. The section above does this with random-walk paths.

## Hedging tools in the app: forward and target price (2026-12-02)

Since the point forecast does not beat the random walk, the app adds the two tools a treasurer
uses instead of guessing the day. Both are computed in 02 (`models/forward.py`,
`predict.target_plan`) and are indicative, not evaluated on any partition yet.

- **Indicative forward** (covered interest parity): F = S·(1 + i_COP·d/360)/(1 + i_USD·d/360),
  with d calendar days to each settlement day. i_COP is BanRep's overnight IBR (SUAMECA REST
  series 241), i_USD the fed funds rate (FRED `DFF`); a rate older than `max_rate_age_days` is not
  used. On 2026-12-02: IBR 11.407 %, DFF 3.89 %, spot 3,490.60 → forward 3,491.33 (day 1) and
  3,501.52 (day 10). Waiting unhedged beats the forward in 54 % (import) and 46 % (export) of the
  simulated paths at day 10. No bank margin and no NDF basis.
- **Target-price order**: the probability that the TRM touches a target within the window. The
  paths are daily, but an order fills during the day, so a Brownian-bridge correction gives the
  chance of crossing between two simulated days: exp(−2·(b − x0)(b − x1)/σ²) in logs, with σ² the
  cross-sectional variance of that step's log returns. Without it, the expected gain was −15
  COP/USD (filled at the target despite overshoot); with it, it is ≈ 0 (0.04 to 2 COP/USD), as a
  martingale requires. Unfilled orders settle at the last day's TRM. On 2026-12-02: export target
  3,550 → 67 %; import 3,430 → 67 %; export 3,700 → 16 %.
- **Reading.** Neither tool raises the expected result: they change the distribution (the forward
  removes it; the target order trades a likely small gain for a rare large loss). Choosing among
  them needs the strategy evaluation with CVaR (step D of `docs/presentation.md`).
- SUAMECA's server omits its intermediate certificate; `data/suameca.py` adds the public
  GeoTrust EV RSA CA G2 to the trust store so the Linux image can verify it.

## Superseded results

Results computed on `ceyp-9c7c` certifications are no longer the reference:

- the persistence validation MAE of 67.448;
- the GARCH and regime QLIKE of 2.386 against the historical 2.346;
- the test-partition numbers that earlier notebooks printed.

Notebooks 01–12 were consolidated into 1_1–1_5 on 2026-12-01.
