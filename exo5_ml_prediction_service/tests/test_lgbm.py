"""LightGBM: categories, hyperparameters, unseen zones."""

import numpy as np
import pytest

from taxi_fare import config
from taxi_fare.features import CATEGORICAL_FEATURES, NUMERIC_FEATURES, build_preprocessor
from taxi_fare.models import get_model
from taxi_fare.models.lgbm import LightGBM, categorical_positions

import predict as predict_script

# The default leaves need 500 trips, more than the fake trips hold.
SMALL = {"n_estimators": 20, "min_child_samples": 5}


@pytest.mark.parametrize("missing_passengers", [True, False])
def test_positions_point_to_the_categories(trips, missing_passengers):
    """The positions must follow the real order of the ``ordinal`` preprocessing."""
    trips["passenger_count"] = 1.0
    if missing_passengers:
        trips.loc[0, "passenger_count"] = np.nan
    for column in NUMERIC_FEATURES + CATEGORICAL_FEATURES:
        if column not in trips.columns:
            trips[column] = 0
    preprocessor = build_preprocessor("ordinal").fit(trips)
    names = preprocessor.get_feature_names_out()
    found = [names[i].removeprefix("categories__") for i in categorical_positions(len(names))]
    assert found == CATEGORICAL_FEATURES


@pytest.mark.parametrize("n_columns", [2, 600])
def test_other_encodings_have_no_category(n_columns):
    assert categorical_positions(n_columns) == []


def test_categories_reach_lightgbm(trips):
    pipeline = get_model("lightgbm", SMALL, min_pair_count=2)
    pipeline.fit(trips, trips[config.TARGET])
    booster = pipeline.named_steps["model"].booster_
    n = booster.num_feature()
    assert booster.params["categorical_column"] == list(range(n - len(CATEGORICAL_FEATURES), n))


def test_params_replace_the_defaults():
    estimator = LightGBM.build_estimator({"num_leaves": 31})
    assert estimator.get_params()["num_leaves"] == 31
    assert estimator.get_params()["n_estimators"] == LightGBM.DEFAULTS["n_estimators"]


@pytest.mark.parametrize("encoding", ["onehot", "route"])
def test_other_encodings_still_train(trips, encoding):
    pipeline = get_model("lightgbm", SMALL, encoding=encoding, min_pair_count=2)
    pipeline.fit(trips, trips[config.TARGET])
    assert np.isfinite(pipeline.predict(trips)).all()


def test_a_zone_never_seen_in_training_gets_a_price(trips, request_rows):
    pipeline = get_model("lightgbm", SMALL, min_pair_count=2)
    pipeline.fit(trips, trips[config.TARGET])
    request_rows.loc[0, "pickup_location_id"] = 265
    prices = predict_script.predict(pipeline, {}, request_rows)["predicted_price"]
    assert prices.between(trips[config.TARGET].min(), trips[config.TARGET].max()).all()


def test_beats_the_mean_on_the_training_trips(trips):
    pipeline = get_model("lightgbm", SMALL, min_pair_count=2).fit(trips, trips[config.TARGET])
    error = trips[config.TARGET] - pipeline.predict(trips)
    assert error.std() < 0.95 * trips[config.TARGET].std()
