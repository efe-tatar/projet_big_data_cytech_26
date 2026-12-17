"""Metrics, results files and model files shared by every model."""

import json
from datetime import datetime, timezone

import joblib
import numpy as np
import pandas as pd
from sklearn.metrics import mean_absolute_error, r2_score, root_mean_squared_error

from taxi_fare import config

# Airports: 1 Newark (EWR), 132 JFK, 138 LaGuardia.
AIRPORT_ZONES = {1, 132, 138}
DISTANCE_BANDS = [0, 1, 3, 10, 20, float("inf")]


def regression_metrics(y_true, y_pred):
    """Compute the regression metrics of a set of predictions.

    Parameters
    ----------
    y_true : array-like
        Real prices.
    y_pred : array-like
        Predicted prices.

    Returns
    -------
    dict
        ``rmse``, ``mae``, ``r2`` and ``n`` (number of trips).
    """
    return {
        "rmse": float(root_mean_squared_error(y_true, y_pred)),
        "mae": float(mean_absolute_error(y_true, y_pred)),
        "r2": float(r2_score(y_true, y_pred)),
        "n": int(len(y_true)),
    }


def segment_metrics(trips, y_pred):
    """Compute the metrics on groups of trips, to see where a model makes its errors.

    The groups use the real trips (real distance included): this is evaluation,
    not prediction.

    Parameters
    ----------
    trips : pandas.DataFrame
        Evaluated trips with the target.
    y_pred : array-like
        Predicted prices, in the same order.

    Returns
    -------
    dict
        For each grouping (``airport``, ``distance_band``, ``rate_code_id``), the metrics
        of each group.
    """
    y_true = trips[config.TARGET].to_numpy()
    y_pred = np.asarray(y_pred)
    airport = (trips["pickup_location_id"].isin(AIRPORT_ZONES)
               | trips["dropoff_location_id"].isin(AIRPORT_ZONES))
    groupings = {
        "airport": airport.map({True: "airport", False: "no_airport"}),
        "distance_band": pd.cut(trips["trip_distance"], DISTANCE_BANDS).astype(str),
        "rate_code_id": trips["rate_code_id"].astype(str),
    }
    result = {}
    for name, labels in groupings.items():
        result[name] = {
            str(label): regression_metrics(y_true[mask], y_pred[mask])
            for label, mask in ((lb, (labels == lb).to_numpy()) for lb in sorted(labels.unique()))
            if mask.sum() >= 2
        }
    return result


def evaluate(pipeline, trips):
    """Evaluate a fitted pipeline on some trips.

    Parameters
    ----------
    pipeline : sklearn.pipeline.Pipeline
        Fitted model.
    trips : pandas.DataFrame
        Trips with the target (``data.prepare``).

    Returns
    -------
    dict
        ``overall`` metrics and ``segments`` metrics.
    """
    y_pred = pipeline.predict(trips)
    return {
        "overall": regression_metrics(trips[config.TARGET], y_pred),
        "segments": segment_metrics(trips, y_pred),
    }


def run_name(model_name):
    """Build a unique run name from the model name and the current time.

    Parameters
    ----------
    model_name : str
        Name of the model.

    Returns
    -------
    str
        For example ``route_linear_20241213-153000``.
    """
    return f"{model_name}_{datetime.now():%Y%m%d-%H%M%S}"


def save_results(name, run_config, metrics, results_dir=None):
    """Write the configuration and the metrics of a run to ``results/<name>.json``.

    Parameters
    ----------
    name : str
        Run name.
    run_config : dict
        Everything needed to reproduce the run (model, parameters, months, filters, ...).
    metrics : dict
        Metrics of the run.
    results_dir : pathlib.Path, optional
        Folder of the results files (default: ``config.RESULTS_DIR``).

    Returns
    -------
    pathlib.Path
        The written file.
    """
    results_dir = results_dir or config.RESULTS_DIR
    results_dir.mkdir(parents=True, exist_ok=True)
    path = results_dir / f"{name}.json"
    content = {
        "run": name,
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "config": run_config,
        "metrics": metrics,
    }
    path.write_text(json.dumps(content, indent=2), encoding="utf-8")
    return path


def load_results(results_dir=None):
    """Read every results file into a table.

    Parameters
    ----------
    results_dir : pathlib.Path, optional
        Folder of the results files (default: ``config.RESULTS_DIR``).

    Returns
    -------
    pandas.DataFrame
        One row per run: name, model, main settings, test and train metrics.
    """
    results_dir = results_dir or config.RESULTS_DIR
    rows = []
    for path in sorted(results_dir.glob("*.json")):
        content = json.loads(path.read_text(encoding="utf-8"))
        run_config = content["config"]
        test = content["metrics"]["test"]["overall"]
        train = content["metrics"].get("train", {}).get("overall", {})
        rows.append({
            "run": content["run"],
            "model": run_config["model"],
            "params": json.dumps(run_config.get("params", {})),
            "train_rows": train.get("n"),
            "actual_distance": run_config.get("use_actual_distance", False),
            "usual_rate_code": run_config.get("usual_rate_code", False),
            "train_rmse": train.get("rmse"),
            "test_rmse": test["rmse"],
            "test_mae": test["mae"],
            "test_r2": test["r2"],
            "fit_seconds": run_config.get("fit_seconds"),
        })
    return pd.DataFrame(rows)


def save_model(pipeline, run_config, path):
    """Save a fitted pipeline with the configuration it was trained with.

    Parameters
    ----------
    pipeline : sklearn.pipeline.Pipeline
        Fitted model.
    run_config : dict
        Configuration of the run.
    path : pathlib.Path
        Destination ``.joblib`` file.

    Returns
    -------
    pathlib.Path
        The written file.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump({"pipeline": pipeline, "config": run_config}, path)
    return path


def load_model(path):
    """Load a model saved by ``save_model``.

    Parameters
    ----------
    path : pathlib.Path or str
        ``.joblib`` file.

    Returns
    -------
    tuple
        ``(pipeline, run_config)``.
    """
    bundle = joblib.load(path)
    return bundle["pipeline"], bundle["config"]
