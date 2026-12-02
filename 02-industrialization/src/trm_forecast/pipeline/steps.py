"""The daily and training pipeline as separate steps, one per Step Functions task.

``python -m trm_forecast.pipeline.steps <step> [options]``. The orchestrator sets
``TRM_RUN_ID`` (the execution name) and ``TRM_AS_OF`` (the scheduled time); every step reads what
the previous steps wrote for that run and as-of date, so a retried step overwrites its own keys.

Daily: ``ingest --source trm|suameca|fred`` -> ``validate --stage raw`` -> ``curate`` ->
``features`` -> ``predict`` -> ``validate --stage prediction`` -> ``publish`` -> ``monitor``.
Training: ``snapshot`` -> ``train`` -> ``evaluate`` (``trm_forecast.pipeline.training``).

Extraction is a full snapshot of each source on every run: the sources are small (about 5,000
TRM certifications) and can correct past values, so re-reading them is cheaper than tracking
changes. The watermark still records the interval each run covered and ``validate`` fails if a
source goes backwards. Only ``publish`` commits watermarks, after both validations passed.
"""

from __future__ import annotations

import argparse
import json
import os
from datetime import datetime, timezone

import numpy as np
import pandas as pd

from trm_forecast.data.fred import (
    FREDDownload,
    download_fred_series,
    load_fred_api_key,
    normalize_fred_observations,
    raw_frame,
)
from trm_forecast.data.ingestion import (
    IngestionError,
    RawDownload,
    TRMSourceConfig,
    download_trm,
    normalize_download,
)
from trm_forecast.data.suameca import fetch_suameca_payload, parse_suameca_series
from trm_forecast.data.target import business_day_trm, trm_daily_from_certifications
from trm_forecast.data.validation import DataValidationError
from trm_forecast.models.registry import load_model_spec, simulate_levels
from trm_forecast.pipeline import training
from trm_forecast.pipeline.daily_run import (
    VALID_UNTIL_FIELD,
    assemble_forecast,
    forward_from_rates,
    next_business_days,
)
from trm_forecast.pipeline.lake import (
    TRM_TABLE,
    QualityError,
    QualityReport,
    RunContext,
    archive_key,
    champion_version,
    context_from_env,
    curated_key,
    features_key,
    forecast_eval_key,
    history_key,
    put_metrics,
    raw_manifest,
    raw_payload,
    read_csv,
    run_manifest_key,
    staging_key,
    watermark_name,
    write_csv,
    write_raw,
)
from trm_forecast.storage import read_json, write_json

TRM_SOURCE = ("trm_datos_gov", "certifications")
IBR_SOURCE = ("suameca", "ibr_overnight")
FRED_SOURCE = "fred"
IBR_TABLE = "ibr_overnight"
FRED_TABLE = "fred_observations"
RETURNS_TABLE = "trm_returns"
TRADING_DAYS = "trading_days_per_year"


def _fred_series(config: dict) -> list[str]:
    serving = config["serving"]
    return list(dict.fromkeys([*serving["drivers"], serving["forward"]["usd_rate_series"]]))


def _trm_source_config(config: dict) -> TRMSourceConfig:
    source = config["data"]["source"]
    return TRMSourceConfig(
        endpoint=source["endpoint"],
        source_name=source["source_name"],
        timeout_seconds=source["timeout_seconds"],
        date_field=source["date_field"],
        value_field=source["value_field"],
        page_size=source["page_size"],
        extra_params={
            "$select": f"{source['date_field']},{source['value_field']},{VALID_UNTIL_FIELD}"
        },
    )


# ---------------------------------------------------------------- ingest
def ingest_trm(ctx: RunContext) -> dict:
    """Every TRM certification since ``serving.trm_start_date`` (required source)."""
    config = _trm_source_config(ctx.config)
    download = download_trm(start_date=ctx.config["serving"]["trm_start_date"], config=config)
    upper = max(record[config.date_field] for record in download.records)
    provenance = {
        "endpoint": download.endpoint,
        "params": dict(download.params),
        "retrieved_at": download.retrieved_at.isoformat(),
        "records": len(download.records),
    }
    payload = json.dumps(download.records).encode("utf-8")
    return write_raw(ctx, *TRM_SOURCE, payload, provenance, upper[:10])


def ingest_suameca(ctx: RunContext) -> dict:
    """The IBR overnight series for the forward (optional source)."""
    settings = ctx.config["serving"]["forward"]
    payload = fetch_suameca_payload(
        settings["suameca_endpoint"], settings["cop_rate_series"], settings["timeout_seconds"]
    )
    series = parse_suameca_series(payload)
    provenance = {"endpoint": settings["suameca_endpoint"], "series": settings["cop_rate_series"]}
    return write_raw(ctx, *IBR_SOURCE, payload, provenance, series.index[-1].date().isoformat())


def ingest_fred(ctx: RunContext) -> list[dict]:
    """The drivers and the Fed funds rate (optional source; needs FRED_API_KEY)."""
    api_key = load_fred_api_key(ctx.root / ".env")
    days = ctx.config["serving"]["driver_history_days"]
    start = (pd.Timestamp(ctx.as_of) - pd.Timedelta(days=days)).date()
    manifests = []
    for series_id in _fred_series(ctx.config):
        download = download_fred_series(series_id, api_key, start_date=start)
        dates = [item["date"] for item in download.observations]
        payload = json.dumps(download.observations).encode("utf-8")
        # metadata() carries the request parameters without the key
        manifests.append(
            write_raw(ctx, FRED_SOURCE, series_id, payload, download.metadata(), max(dates))
        )
    return manifests


# ---------------------------------------------------------------- validate raw
def _trm_download(ctx: RunContext) -> RawDownload:
    records = json.loads(raw_payload(ctx, *TRM_SOURCE))
    manifest = raw_manifest(ctx, *TRM_SOURCE) or {}
    config = _trm_source_config(ctx.config)
    retrieved = manifest.get("provenance", {}).get("retrieved_at")
    return RawDownload(
        records=records,
        retrieved_at=datetime.fromisoformat(retrieved) if retrieved else datetime.now(timezone.utc),
        endpoint=config.endpoint,
        params={},
        source=config.source_name,
    )


def validate_raw(ctx: RunContext) -> dict:
    """TRM problems are critical; a missing or broken optional source is a warning (degraded)."""
    report = QualityReport("raw")
    manifest = raw_manifest(ctx, *TRM_SOURCE)
    report.add("trm_ingested", manifest is not None, "raw TRM manifest of this run")
    if manifest is not None:
        try:
            download = _trm_download(ctx)
            certified = normalize_download(download, _trm_source_config(ctx.config))
            report.add("trm_schema", True, f"{len(certified)} certifications")
            valid_until = max(pd.Timestamp(r[VALID_UNTIL_FIELD]) for r in download.records)
            report.add(
                "trm_fresh",
                valid_until.date() >= ctx.as_of,
                f"last certification valid until {valid_until.date()}, as of {ctx.as_of}",
            )
        except (DataValidationError, KeyError, ValueError) as exc:
            report.add("trm_schema", False, f"{type(exc).__name__}: {exc}")
        previous = manifest["_watermark_from"]
        report.add(
            "trm_watermark_not_backwards",
            previous is None or manifest["_watermark_to"] >= previous,
            f"from {previous} to {manifest['_watermark_to']}",
        )
    optional = [IBR_SOURCE] + [(FRED_SOURCE, series) for series in _fred_series(ctx.config)]
    for source, dataset in optional:
        present = raw_manifest(ctx, source, dataset) is not None
        report.add(f"{source}_{dataset}_ingested", present, "optional source", "warning")
    return report.save(ctx)


# ---------------------------------------------------------------- curate and features
def curate(ctx: RunContext) -> dict:
    """Typed, validated tables: TRM per business day, the IBR and the FRED observations.

    The TRM stops at the run's ``as_of`` date (its value is certified the day before); IBR and FRED
    stop ``banrep.min_lag_days`` earlier. A rerun for a past date (a backfill) never puts later
    observations into that date's partition, but FRED comes in today's vintage.
    """
    as_of = pd.Timestamp(ctx.as_of)
    # IBR and FRED for the forward and the drivers: published by D-1 at the earliest
    # (decision taken in the morning of D, banrep.min_lag_days); the TRM of D is certified on D-1
    exogenous_cutoff = as_of - pd.Timedelta(days=ctx.config["banrep"]["min_lag_days"])
    download = _trm_download(ctx)
    certified = normalize_download(download, _trm_source_config(ctx.config))
    certified = certified.loc[pd.to_datetime(certified["date"]) <= as_of]
    last_day = max(pd.Timestamp(record[VALID_UNTIL_FIELD]) for record in download.records)
    daily = trm_daily_from_certifications(certified, min(last_day, as_of))
    trm = business_day_trm(daily).reset_index()
    write_csv(ctx, curated_key(ctx, TRM_TABLE), trm)
    written = {TRM_TABLE: len(trm)}
    if raw_manifest(ctx, *IBR_SOURCE) is not None:
        ibr = parse_suameca_series(raw_payload(ctx, *IBR_SOURCE))
        frame = (
            ibr.loc[ibr.index <= exogenous_cutoff].rename("value").rename_axis("date").reset_index()
        )
        write_csv(ctx, curated_key(ctx, IBR_TABLE), frame)
        written[IBR_TABLE] = len(frame)
    frames = []
    for series_id in _fred_series(ctx.config):
        manifest = raw_manifest(ctx, FRED_SOURCE, series_id)
        if manifest is None:
            continue
        observations = json.loads(raw_payload(ctx, FRED_SOURCE, series_id))
        download = FREDDownload(series_id, observations, datetime.now(timezone.utc), "", {})
        frame = normalize_fred_observations(raw_frame(download))[["date", "value"]]
        frames.append(frame.loc[frame["date"] <= exogenous_cutoff].assign(series_id=series_id))
    if frames:
        fred = pd.concat(frames, ignore_index=True)[["series_id", "date", "value"]]
        write_csv(ctx, curated_key(ctx, FRED_TABLE), fred)
        written[FRED_TABLE] = len(fred)
    return written


def features(ctx: RunContext) -> dict:
    """Log returns and the EWMA volatility known before each day (no look-ahead)."""
    trm = read_csv(ctx, curated_key(ctx, TRM_TABLE), parse_dates=["date"])
    decay = ctx.config["diagnostics"]["ewma_decay"]
    returns = np.log(trm["trm"]).diff()
    # the variance for day t uses returns up to t-1 only: shift(1)
    variance = (returns**2).ewm(alpha=1 - decay, adjust=False).mean().shift(1)
    trading_days = ctx.config["diagnostics"][TRADING_DAYS]
    frame = trm.assign(log_return=returns, ewma_vol_annual=np.sqrt(variance * trading_days))
    write_csv(ctx, features_key(ctx, RETURNS_TABLE), frame)
    return {RETURNS_TABLE: len(frame)}


# ---------------------------------------------------------------- predict and validate
def _trm_series(ctx: RunContext) -> pd.Series:
    frame = read_csv(ctx, features_key(ctx, RETURNS_TABLE), parse_dates=["date"])
    return frame.set_index("date")["trm"]


def _drivers(ctx: RunContext) -> tuple[dict, str]:
    key = curated_key(ctx, FRED_TABLE)
    if not ctx.stores.data.exists(key):
        return {}, "error"
    fred = read_csv(ctx, key, parse_dates=["date"])
    # the curated table is per as_of_date: keep only series this run ingested itself
    series = {
        series_id: group.set_index("date")["value"]
        for series_id, group in fred.groupby("series_id")
        if raw_manifest(ctx, FRED_SOURCE, series_id) is not None
    }
    wanted = ctx.config["serving"]["drivers"]
    drivers = {series_id: series[series_id] for series_id in wanted if series_id in series}
    return drivers, "ok" if len(drivers) == len(wanted) else "error"


def _forward(ctx: RunContext, trm: pd.Series, dates: list[pd.Timestamp]) -> dict:
    usd_id = ctx.config["serving"]["forward"]["usd_rate_series"]
    ibr_key, fred_key = curated_key(ctx, IBR_TABLE), curated_key(ctx, FRED_TABLE)
    ingested = (
        raw_manifest(ctx, *IBR_SOURCE) is not None
        and raw_manifest(ctx, FRED_SOURCE, usd_id) is not None
    )
    # an earlier run of the same day may have left the curated tables: use them only if this
    # run ingested both sources
    if not (ingested and ctx.stores.data.exists(ibr_key) and ctx.stores.data.exists(fred_key)):
        return {"status": "error"}
    cop = read_csv(ctx, ibr_key, parse_dates=["date"]).set_index("date")["value"]
    fred = read_csv(ctx, fred_key, parse_dates=["date"])
    usd = fred.loc[fred["series_id"] == usd_id].set_index("date")["value"]
    if usd.empty:
        return {"status": "error"}
    origin = trm.index[-1]
    return forward_from_rates(ctx.config, origin, float(trm.iloc[-1]), dates, cop, usd)


def predict(ctx: RunContext) -> dict:
    """Simulate the champion's paths from the features and stage the forecast file."""
    version = champion_version(ctx)
    spec = load_model_spec(ctx.stores.artifacts, version, ctx.config)
    trm = _trm_series(ctx)
    settings = ctx.config["trajectories"]
    horizon = max(ctx.config["evaluation"]["horizons"])
    levels = simulate_levels(trm, spec, horizon, settings["n_paths"], settings["seed"])
    dates = next_business_days(trm.index[-1], horizon)
    drivers, drivers_status = _drivers(ctx)
    forward = _forward(ctx, trm, dates)
    forecast = assemble_forecast(
        ctx.config, trm, levels, dates, forward, drivers, drivers_status, model=version
    )
    forecast |= {"run_id": ctx.run_id, "as_of": ctx.as_of.isoformat(), "image_tag": ctx.image_tag}
    write_json(ctx.stores.data, staging_key(ctx), forecast)
    return {"model": version, "origin": forecast["origin"], "forward": forward["status"]}


def validate_prediction(ctx: RunContext) -> dict:
    """Shape, origin, monotone quantiles and plausible levels before anything is published."""
    report = QualityReport("prediction")
    forecast = read_json(ctx.stores.data, staging_key(ctx))
    trm = _trm_series(ctx)
    settings, lake = ctx.config["trajectories"], ctx.config["lake"]
    horizon = max(ctx.config["evaluation"]["horizons"])
    paths = np.asarray(forecast["paths"], dtype=float)
    report.add(
        "paths_shape",
        paths.shape == (settings["n_paths"], horizon),
        f"{paths.shape}, expected {(settings['n_paths'], horizon)}",
    )
    report.add("paths_finite", bool(np.isfinite(paths).all()), "no NaN or infinite levels")
    origin = trm.index[-1].date().isoformat()
    report.add("origin_is_last_trm", forecast["origin"] == origin, f"{forecast['origin']}")
    report.add(
        "dates_after_origin",
        all(day > forecast["origin"] for day in forecast["dates"]),
        f"first {forecast['dates'][0]}",
    )
    quantiles = np.array(
        [forecast["quantiles"][k] for k in sorted(forecast["quantiles"], key=float)]
    )
    report.add(
        "quantiles_monotone", bool((np.diff(quantiles, axis=0) >= 0).all()), "per settlement day"
    )
    move = np.abs(paths / forecast["origin_trm"] - 1).max() if paths.size else np.inf
    report.add(
        "levels_plausible",
        move <= lake["max_path_move_ratio"],
        f"largest move {move:.1%} of the origin TRM",
    )
    return report.save(ctx)


# ---------------------------------------------------------------- publish and monitor
def _history_rows(forecast: dict, quantiles: list[float]) -> pd.DataFrame:
    paths = np.asarray(forecast["paths"], dtype=float)
    frame = pd.DataFrame(
        {
            "forecast_origin": forecast["origin"],
            "target_date": forecast["dates"],
            "horizon": np.arange(1, paths.shape[1] + 1),
            "origin_trm": forecast["origin_trm"],
            "mean": paths.mean(axis=0),
            "model_version": forecast["model"],
            "run_id": forecast["run_id"],
        }
    )
    for level in quantiles:
        frame[f"q{level:g}"] = np.quantile(paths, level, axis=0)
    return frame


def publish(ctx: RunContext) -> dict:
    """Archive, history and latest forecast, the run manifest, watermarks and metrics."""
    forecast = read_json(ctx.stores.data, staging_key(ctx))
    model = forecast["model"].split("/")[0]
    write_json(ctx.stores.data, archive_key(model, forecast["origin"]), forecast)
    history = _history_rows(forecast, ctx.config["lake"]["history_quantiles"])
    write_csv(ctx, history_key(model, forecast["origin"]), history)
    latest_key = ctx.config["lake"]["forecast_key"]
    # a backfill fills archive and history but never replaces a newer forecast in latest/
    current = read_json(ctx.stores.data, latest_key) if ctx.stores.data.exists(latest_key) else None
    replaced_latest = current is None or forecast["origin"] >= current["origin"]
    if replaced_latest:
        write_json(ctx.stores.data, latest_key, forecast)
    datasets = [TRM_SOURCE, IBR_SOURCE] + [(FRED_SOURCE, s) for s in _fred_series(ctx.config)]
    committed, degraded = {}, []
    for source, dataset in datasets:
        manifest = raw_manifest(ctx, source, dataset)
        if manifest is None:
            degraded.append(f"{source}/{dataset}")
            continue
        value = {"upper": manifest["_watermark_to"], "run_id": ctx.run_id, "as_of": str(ctx.as_of)}
        ctx.stores.state.put(watermark_name(source, dataset), json.dumps(value))
        committed[f"{source}/{dataset}"] = manifest["_watermark_to"]
    manifest = {
        "run_id": ctx.run_id,
        "as_of": ctx.as_of.isoformat(),
        "published_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "model_version": forecast["model"],
        "image_tag": ctx.image_tag,
        "origin": forecast["origin"],
        "replaced_latest": replaced_latest,
        "ingest_status": json.loads(os.environ.get("TRM_INGEST_STATUS", "null")),
        "watermarks_committed": committed,
        "degraded_sources": degraded,
        "drivers_status": forecast["drivers_status"],
        "forward_status": forecast["forward"]["status"],
    }
    write_json(ctx.stores.data, run_manifest_key(ctx), manifest)
    put_metrics(ctx, "TRM/Pipeline", {"ForecastsPublished": 1, "DegradedSources": len(degraded)})
    return manifest


def _pinball(actual: np.ndarray, predicted: np.ndarray, level: float) -> np.ndarray:
    error = actual - predicted
    return np.maximum(level * error, (level - 1) * error)


def monitor(ctx: RunContext) -> dict:
    """Score every published forecast whose target dates have passed, against the real TRM.

    Coverage of the ``lake.coverage_band`` interval, pinball over that band and the median, and
    the MAE of the median against persistence (the random walk), over the last
    ``lake.monitor_window_origins`` origins with matured horizons.
    """
    lake = ctx.config["lake"]
    keys = [k for k in ctx.stores.data.list_keys("predictions/history/") if k.endswith(".csv")]
    if not keys:
        return {"status": "no_history"}
    history = pd.concat([read_csv(ctx, key) for key in keys], ignore_index=True)
    trm = read_csv(ctx, curated_key(ctx, TRM_TABLE), parse_dates=["date"])
    actual = trm.set_index(trm["date"].dt.date.astype(str))["trm"]
    matured = history.assign(actual=history["target_date"].map(actual)).dropna(subset=["actual"])
    if matured.empty:
        return {"status": "no_matured_forecasts"}
    origins = sorted(matured["forecast_origin"].unique())[-lake["monitor_window_origins"] :]
    window = matured.loc[matured["forecast_origin"].isin(origins)].copy()
    low, high = lake["coverage_band"]
    levels = [low, 0.5, high]
    window["covered"] = window["actual"].between(window[f"q{low:g}"], window[f"q{high:g}"])
    window["pinball"] = np.mean(
        [_pinball(window["actual"], window[f"q{level:g}"], level) for level in levels], axis=0
    )
    window["abs_error_median"] = (window["actual"] - window["q0.5"]).abs()
    window["abs_error_persistence"] = (window["actual"] - window["origin_trm"]).abs()
    write_csv(ctx, forecast_eval_key(ctx), window)
    summary = {
        "origins": len(origins),
        "pairs": len(window),
        "coverage": float(window["covered"].mean()),
        "pinball": float(window["pinball"].mean()),
        "mae_median": float(window["abs_error_median"].mean()),
        "mae_persistence": float(window["abs_error_persistence"].mean()),
    }
    put_metrics(
        ctx,
        "TRM/Model",
        {
            "Coverage80Rolling": summary["coverage"],
            "PinballRolling": summary["pinball"],
            "MedianMaeRolling": summary["mae_median"],
            "PersistenceMaeRolling": summary["mae_persistence"],
            "MaturedOrigins": summary["origins"],
        },
    )
    return summary


# ---------------------------------------------------------------- CLI
def _ingest(ctx: RunContext, source: str) -> object:
    return {"trm": ingest_trm, "suameca": ingest_suameca, "fred": ingest_fred}[source](ctx)


def _validate(ctx: RunContext, stage: str) -> dict:
    return {"raw": validate_raw, "prediction": validate_prediction}[stage](ctx)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Run one Pulso TRM pipeline step")
    commands = parser.add_subparsers(dest="step", required=True)
    commands.add_parser("ingest").add_argument(
        "--source", required=True, choices=["trm", "suameca", "fred"]
    )
    commands.add_parser("validate").add_argument(
        "--stage", required=True, choices=["raw", "prediction"]
    )
    for name in ["curate", "features", "predict", "publish", "monitor", *training.STEPS]:
        commands.add_parser(name)
    args = parser.parse_args(argv)
    ctx = context_from_env()
    steps = {
        "curate": curate,
        "features": features,
        "predict": predict,
        "publish": publish,
        "monitor": monitor,
        **training.STEPS,
    }
    try:
        if args.step == "ingest":
            result = _ingest(ctx, args.source)
        elif args.step == "validate":
            result = _validate(ctx, args.stage)
        else:
            result = steps[args.step](ctx)
    except (QualityError, IngestionError, DataValidationError) as exc:
        print(f"{args.step} failed ({ctx.run_id}): {type(exc).__name__}: {exc}", flush=True)
        raise SystemExit(1) from exc
    summary = json.dumps(result, default=str)
    print(f"{args.step} ok ({ctx.run_id}, as of {ctx.as_of}): {summary[:1000]}", flush=True)


if __name__ == "__main__":
    main()
