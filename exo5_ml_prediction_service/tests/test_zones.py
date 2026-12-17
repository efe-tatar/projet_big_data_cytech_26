"""Zone names, and usual rate code in training and prediction."""

import json

import pytest

from taxi_fare import config, data
from taxi_fare.models import get_model
from taxi_fare.zones import load_zones, usual_rate_code, with_usual_rate_code

import predict as predict_script
import train as train_script


def test_zones_of_exercise_3():
    zones = load_zones().set_index("location_id")
    assert len(zones) == 265
    assert zones.loc[132, "zone_name"] == "JFK Airport"
    assert zones.loc[132, "borough"] == "Queens"


def test_truncated_zone_file_is_rejected(tmp_path):
    path = tmp_path / "insertion.sql"
    path.write_text("INSERT INTO dim_location\n    (1, 'Newark Airport', 'EWR', 'EWR')")
    with pytest.raises(ValueError, match="265"):
        load_zones(path)


@pytest.mark.parametrize("pickup, dropoff, expected", [
    (132, 161, 2),   # JFK -> Manhattan: flat fare
    (161, 132, 2),   # Manhattan -> JFK: flat fare
    (132, 25, 1),    # JFK -> Brooklyn: meter
    (161, 1, 3),     # Manhattan -> Newark airport
    (161, 236, 1),   # inside Manhattan: meter
])
def test_usual_rate_code(pickup, dropoff, expected):
    assert usual_rate_code(pickup, dropoff, load_zones()) == expected


def test_usual_rate_code_replaces_the_recorded_one(trips):
    zones = load_zones()
    changed = with_usual_rate_code(trips, zones)
    expected = [usual_rate_code(pickup, dropoff, zones) for pickup, dropoff
                in trips[["pickup_location_id", "dropoff_location_id"]].to_numpy()]
    assert changed["rate_code_id"].tolist() == expected
    assert changed.drop(columns="rate_code_id").equals(trips.drop(columns="rate_code_id"))


def test_model_trained_with_the_usual_rate_ignores_the_given_code(trips, request_rows):
    pipeline = get_model("lightgbm", {"n_estimators": 20, "min_child_samples": 5},
                         min_pair_count=2).fit(trips, trips[config.TARGET])
    first, second = (
        predict_script.predict(pipeline, {"usual_rate_code": True}, rides)
        for rides in (request_rows, request_rows.assign(rate_code_id=5)))
    assert first["rate_code_id"].tolist() == second["rate_code_id"].tolist() == [2, 1]
    assert first["predicted_price"].equals(second["predicted_price"])


def test_train_script_with_the_usual_rate(monkeypatch, tmp_path, raw_trips):
    """The option changes the evaluated trips and is written in the results file."""
    monkeypatch.setattr(data, "load_months", lambda months, refresh=False: raw_trips)
    monkeypatch.setattr(config, "RESULTS_DIR", tmp_path / "results")
    monkeypatch.setattr(config, "MODELS_DIR", tmp_path / "models")
    train_script.main(["--model", "lightgbm", "--param", "n_estimators=5", "--min-pair-count",
                       "2", "--usual-rate-code", "--run-name", "usual"])
    content = json.loads((tmp_path / "results" / "usual.json").read_text(encoding="utf-8"))
    assert content["config"]["usual_rate_code"] is True
    assert set(content["metrics"]["test"]["segments"]["rate_code_id"]) == {"1", "2"}
