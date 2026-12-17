"""The Streamlit page, run without a browser."""

import pytest
from streamlit.testing.v1 import AppTest

from taxi_fare import config, evaluation
from taxi_fare.models import get_model

APP = str(config.PROJECT_DIR / "scripts" / "app.py")


def test_page_without_model_says_what_to_do(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "MODELS_DIR", tmp_path)
    page = AppTest.from_file(APP, default_timeout=60).run()
    assert not page.exception
    assert "train.py" in page.error[0].value


@pytest.mark.parametrize("usual_rate", [False, True])
def test_page_prices_a_ride(monkeypatch, tmp_path, trips, usual_rate):
    pipeline = get_model("route_linear", min_pair_count=2).fit(trips, trips[config.TARGET])
    evaluation.save_model(pipeline, {"train_months": ["2024-02"], "usual_rate_code": usual_rate},
                          tmp_path / "small.joblib")
    monkeypatch.setattr(config, "MODELS_DIR", tmp_path)
    page = AppTest.from_file(APP, default_timeout=60).run()
    assert not page.exception
    assert page.metric[0].value.endswith("$")
    # the rate can only be chosen for the models that use the given code
    rates = [box for box in page.selectbox if box.label.startswith("Tarif")]
    assert len(rates) == (0 if usual_rate else 1)
