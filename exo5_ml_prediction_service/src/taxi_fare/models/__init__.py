"""Registry of the models that ``scripts/train.py`` can train.

To add a model, write a class with:

- ``ENCODING``: ``"onehot"``, ``"ordinal"`` or ``"route"`` (see ``features.build_preprocessor``);
- ``build_estimator(params)``: returns an unfitted scikit-learn regressor built with the
  hyperparameters given by ``--param key=value``;

then add it to ``REGISTRY`` below. The tests train every registered model automatically.
"""

from taxi_fare.features import build_pipeline
from taxi_fare.models.baseline import Mean, RouteLinear
from taxi_fare.models.lgbm import LightGBM

REGISTRY = {
    "mean": Mean,
    "route_linear": RouteLinear,
    "lightgbm": LightGBM,
}


def get_model(name, params=None, encoding=None, **route_options):
    """Build the full pipeline of a registered model.

    Parameters
    ----------
    name : str
        Key of ``REGISTRY``.
    params : dict, optional
        Hyperparameters of the estimator.
    encoding : str, optional
        Override of the model's default encoding.
    **route_options
        ``min_pair_count`` and ``use_actual_distance``, see ``features.RouteStats``.

    Returns
    -------
    sklearn.pipeline.Pipeline
        Unfitted pipeline.

    Raises
    ------
    KeyError
        If the model is not registered.
    """
    if name not in REGISTRY:
        raise KeyError(f"unknown model {name!r}, available: {sorted(REGISTRY)}")
    model = REGISTRY[name]
    estimator = model.build_estimator(params or {})
    return build_pipeline(estimator, encoding or model.ENCODING, **route_options)
