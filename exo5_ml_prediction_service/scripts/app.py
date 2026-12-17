"""Streamlit page: price of a taxi ride when getting in the cab.

Example
-------
    uv run streamlit run scripts/app.py
"""

from datetime import date, time

import pandas as pd
import streamlit as st

from taxi_fare import config, evaluation
from taxi_fare.zones import load_zones, usual_rate_code

from predict import predict

RATE_CODES = {
    1: "1 - Standard (compteur)",
    2: "2 - JFK (forfait)",
    3: "3 - Newark",
    4: "4 - Nassau ou Westchester",
    5: "5 - Prix négocié",
}
# First of these runs found in models/ is selected at first.
DEFAULT_MODELS = ("lightgbm_usual_rate", "lightgbm")
DEFAULT_PICKUP, DEFAULT_DROPOFF = 132, 161  # JFK Airport, Midtown Center


@st.cache_resource
def get_model(path, modified_at):
    """Load a model once, and again when ``modified_at`` shows that the file has changed.

    Parameters
    ----------
    path : pathlib.Path
        ``.joblib`` file of ``train.py``.
    modified_at : float
        Modification time of the file.

    Returns
    -------
    tuple
        ``(pipeline, run_config)``.
    """
    return evaluation.load_model(path)


def pick_zone(label, zones, default):
    """Show the list of zones and return the chosen one.

    Parameters
    ----------
    label : str
        Label of the list.
    zones : pandas.DataFrame
        Output of ``zones.load_zones``.
    default : int
        Zone selected at first.

    Returns
    -------
    int
        ``location_id`` of the chosen zone.
    """
    names = dict(zip(zones["location_id"], zones["borough"] + " - " + zones["zone_name"]))
    ids = list(names)
    return st.selectbox(label, ids, index=ids.index(default), format_func=names.get)


def main():
    """Draw the page."""
    st.set_page_config(page_title="Prix d'une course de taxi", page_icon="🚕")
    st.title("Prix d'une course de taxi jaune à New York")
    st.caption("Estimation au moment de monter dans le taxi, pourboire non compris.")

    paths = sorted(config.MODELS_DIR.glob("*.joblib"))
    if not paths:
        st.error("Aucun modèle dans models/ : lancer d'abord "
                 "`uv run python scripts/train.py --model lightgbm --usual-rate-code "
                 "--run-name lightgbm_usual_rate`.")
        return
    names = [path.stem for path in paths]
    default = next((names.index(name) for name in DEFAULT_MODELS if name in names), 0)
    path = st.sidebar.selectbox("Modèle", paths, index=default, format_func=lambda p: p.stem)
    pipeline, run_config = get_model(path, path.stat().st_mtime)
    if run_config.get("use_actual_distance"):
        st.error("Ce modèle a besoin de la vraie distance, inconnue avant la course.")
        return

    zones = load_zones()
    pickup = pick_zone("Départ", zones, DEFAULT_PICKUP)
    dropoff = pick_zone("Arrivée", zones, DEFAULT_DROPOFF)
    left, right = st.columns(2)
    day = left.date_input("Date", value=date(2024, 4, 10))
    hour = right.time_input("Heure", value=time(8, 30))
    passengers = left.number_input("Passagers", min_value=1, max_value=config.MAX_PASSENGERS)
    rate = usual_rate_code(pickup, dropoff, zones)
    if run_config.get("usual_rate_code"):
        right.text_input("Tarif (d'après les zones)", RATE_CODES[rate], disabled=True,
                         key=f"usual-{rate}")
    else:
        # the key changes with the zones, so that the usual rate is proposed again
        rate = right.selectbox("Tarif (proposé d'après les zones)", list(RATE_CODES),
                               index=list(RATE_CODES).index(rate), format_func=RATE_CODES.get,
                               key=f"rate-{pickup}-{dropoff}")

    ride = pd.DataFrame([{
        "pickup_location_id": pickup,
        "dropoff_location_id": dropoff,
        "pickup_datetime": pd.Timestamp.combine(day, hour).isoformat(),
        "passenger_count": passengers,
        "rate_code_id": rate,
        "vendor_id": 2,
    }])
    price = predict(pipeline, run_config, ride)["predicted_price"].iloc[0]
    st.metric("Prix estimé", f"{price:.2f} $")
    st.caption(f"Modèle `{path.stem}`, entraîné sur {', '.join(run_config['train_months'])}.")


if __name__ == "__main__":
    main()
