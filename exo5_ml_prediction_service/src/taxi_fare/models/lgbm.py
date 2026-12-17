"""LightGBM: gradient boosting on trees, with the zones and codes as real categories."""

from lightgbm import LGBMRegressor

from taxi_fare import config
from taxi_fare.features import CATEGORICAL_FEATURES, NUMERIC_FEATURES

# Columns of the "ordinal" preprocessing: numbers, passenger count (plus one "is missing"
# column when some counts are empty in the training data), then the categories.
_MIN_ORDINAL_COLUMNS = len(NUMERIC_FEATURES) + 1 + len(CATEGORICAL_FEATURES)
_ORDINAL_WIDTHS = (_MIN_ORDINAL_COLUMNS, _MIN_ORDINAL_COLUMNS + 1)


def categorical_positions(n_columns):
    """Return the positions of the categories in the preprocessed matrix.

    Parameters
    ----------
    n_columns : int
        Number of columns given to the estimator.

    Returns
    -------
    list of int
        Positions of ``CATEGORICAL_FEATURES``, the last columns of the ``ordinal``
        encoding. Empty for the other encodings, which have no integer category.
    """
    if n_columns not in _ORDINAL_WIDTHS:
        return []
    return list(range(n_columns - len(CATEGORICAL_FEATURES), n_columns))


class CategoryLGBMRegressor(LGBMRegressor):
    """``LGBMRegressor`` told which columns are categories.

    The ``ordinal`` encoding replaces each zone by an integer. Without this, LightGBM
    would read zone 132 as "greater than" zone 48, and split the zones by number.
    """

    def fit(self, X, y, **fit_params):
        """Fit the model, with the zones and codes as categories.

        Parameters
        ----------
        X : array-like
            Output of ``features.build_preprocessor``.
        y : array-like
            Prices.
        **fit_params
            Other options of ``LGBMRegressor.fit``.

        Returns
        -------
        CategoryLGBMRegressor
            The fitted model.
        """
        positions = categorical_positions(X.shape[1])
        if positions:
            fit_params.setdefault("categorical_feature", positions)
        return super().fit(X, y, **fit_params)


class LightGBM:
    """Gradient boosting on every feature known when getting in the cab."""

    ENCODING = "ordinal"

    # Chosen on March 2024 after training on February 2024 (see the README).
    DEFAULTS = {
        "n_estimators": 300,
        "learning_rate": 0.1,
        "num_leaves": 255,
        "min_child_samples": 500,
        "subsample": 0.8,
        "subsample_freq": 1,
        "random_state": config.DEFAULT_SEED,
        "verbose": -1,
    }

    @staticmethod
    def build_estimator(params):
        """Build the estimator.

        Parameters
        ----------
        params : dict
            Hyperparameters of ``LGBMRegressor``, replacing those of ``DEFAULTS``.

        Returns
        -------
        CategoryLGBMRegressor
            The estimator.
        """
        return CategoryLGBMRegressor(**{**LightGBM.DEFAULTS, **params})
