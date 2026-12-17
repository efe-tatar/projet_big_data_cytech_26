"""Train a model, evaluate it on the test months and save the model and its results.

Example
-------
    uv run python scripts/train.py --model route_linear
    uv run python scripts/train.py --model mean --param strategy=median --sample-frac 0.1
"""

import argparse
import ast
import time

from taxi_fare import config, data, evaluation
from taxi_fare.features import ENCODINGS
from taxi_fare.models import REGISTRY, get_model
from taxi_fare.validation import validate_training_frame
from taxi_fare.zones import load_zones, with_usual_rate_code


def parse_param(text):
    """Parse one ``--param key=value`` into a pair.

    The value is read as a Python literal when possible (``0.05``, ``500``, ``True``,
    ``None``, ``(1, 2)``), otherwise kept as a string.

    Parameters
    ----------
    text : str
        ``key=value``.

    Returns
    -------
    tuple
        ``(key, value)``.

    Raises
    ------
    argparse.ArgumentTypeError
        If there is no ``=``.
    """
    if "=" not in text:
        raise argparse.ArgumentTypeError(f"expected key=value, got {text!r}")
    key, value = text.split("=", 1)
    try:
        return key.strip(), ast.literal_eval(value)
    except (ValueError, SyntaxError):
        return key.strip(), value


def parse_args(argv=None):
    """Read the command line.

    Parameters
    ----------
    argv : list of str, optional
        Arguments (default: the real command line).

    Returns
    -------
    argparse.Namespace
        Parsed arguments.
    """
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--model", required=True, choices=sorted(REGISTRY),
                        help="model to train")
    parser.add_argument("--param", action="append", type=parse_param, default=[],
                        metavar="KEY=VALUE", help="hyperparameter of the model (repeatable)")
    parser.add_argument("--encoding", choices=ENCODINGS,
                        help="override the preprocessing of the model")
    parser.add_argument("--train-months", nargs="+", default=["2024-02", "2024-03"],
                        metavar="YYYY-MM")
    parser.add_argument("--test-months", nargs="+", default=["2024-04"], metavar="YYYY-MM")
    parser.add_argument("--sample-frac", type=float, default=1.0,
                        help="fraction of the training trips used (default 1, all)")
    parser.add_argument("--test-sample-frac", type=float, default=1.0,
                        help="fraction of the test trips used (default 1, all)")
    parser.add_argument("--payment-types", nargs="+", type=int,
                        default=list(config.DEFAULT_PAYMENT_TYPES),
                        help="payment types kept (default: 1 card, 2 cash)")
    parser.add_argument("--max-price", type=float, default=config.DEFAULT_MAX_PRICE)
    parser.add_argument("--min-pair-count", type=int, default=config.DEFAULT_MIN_PAIR_COUNT,
                        help="training trips needed to trust a zone pair in RouteStats")
    parser.add_argument("--use-actual-distance", action="store_true",
                        help="use the real trip distance (comparison only, not a real use case)")
    parser.add_argument("--usual-rate-code", action="store_true",
                        help="deduce the rate code from the zones instead of using the recorded "
                             "one, which is the code at the end of the trip")
    parser.add_argument("--seed", type=int, default=config.DEFAULT_SEED)
    parser.add_argument("--run-name", help="name of the run (default: model and time)")
    parser.add_argument("--no-save-model", action="store_true",
                        help="only write the results file, not the model")
    parser.add_argument("--refresh", action="store_true",
                        help="read the data lake again even if the months are cached")
    return parser.parse_args(argv)


def main(argv=None):
    """Run the whole training: data, fit, evaluation, results and model files.

    Parameters
    ----------
    argv : list of str, optional
        Arguments (default: the real command line).
    """
    args = parse_args(argv)
    params = dict(args.param)
    name = args.run_name or evaluation.run_name(args.model)
    rules = data.FilterConfig(payment_types=tuple(args.payment_types), max_price=args.max_price)

    print(f"[{name}] loading train {args.train_months} and test {args.test_months} ...")
    train = data.prepare(args.train_months, rules, args.sample_frac, args.seed, args.refresh)
    test = data.prepare(args.test_months, rules, args.test_sample_frac, args.seed, args.refresh)
    validate_training_frame(train)
    validate_training_frame(test)
    if args.usual_rate_code:
        zones = load_zones()
        train, test = with_usual_rate_code(train, zones), with_usual_rate_code(test, zones)
    print(f"[{name}] {len(train):,} training trips, {len(test):,} test trips")

    pipeline = get_model(args.model, params, encoding=args.encoding,
                         min_pair_count=args.min_pair_count,
                         use_actual_distance=args.use_actual_distance)
    start = time.perf_counter()
    pipeline.fit(train, train[config.TARGET])
    fit_seconds = round(time.perf_counter() - start, 1)
    print(f"[{name}] fitted in {fit_seconds} s, evaluating ...")

    metrics = {"train": evaluation.evaluate(pipeline, train),
               "test": evaluation.evaluate(pipeline, test)}
    run_config = {
        "model": args.model,
        "params": params,
        "encoding": args.encoding or REGISTRY[args.model].ENCODING,
        "train_months": args.train_months,
        "test_months": args.test_months,
        "sample_frac": args.sample_frac,
        "test_sample_frac": args.test_sample_frac,
        "filters": rules.to_dict(),
        "min_pair_count": args.min_pair_count,
        "use_actual_distance": args.use_actual_distance,
        "usual_rate_code": args.usual_rate_code,
        "seed": args.seed,
        "fit_seconds": fit_seconds,
    }
    results_path = evaluation.save_results(name, run_config, metrics)
    if not args.no_save_model:
        model_path = evaluation.save_model(pipeline, run_config,
                                           config.MODELS_DIR / f"{name}.joblib")
        print(f"[{name}] model   -> {model_path}")
    print(f"[{name}] results -> {results_path}")
    for split in ("train", "test"):
        m = metrics[split]["overall"]
        print(f"[{name}] {split:<5} RMSE {m['rmse']:7.3f}  MAE {m['mae']:7.3f}  R2 {m['r2']:.4f}")


if __name__ == "__main__":
    main()
