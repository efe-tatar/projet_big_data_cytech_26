"""Names of the taxi zones, and usual rate code of a ride between two zones."""

import re

import numpy as np
import pandas as pd

from taxi_fare import config

# Reference data of exercise 3 (dim_location): no second copy of the TLC lookup file,
# and no need for a running database.
INSERTION_SQL = config.REPO_DIR / "exo3_sql_olap" / "insertion.sql"

JFK_ZONE = 132
NEWARK_ZONE = 1
STANDARD_RATE, JFK_RATE, NEWARK_RATE = 1, 2, 3

_TEXT = r"'((?:[^']|'')*)'"
_ZONE_ROW = re.compile(rf"^\s*\((\d+),\s*{_TEXT},\s*{_TEXT},\s*{_TEXT}\)", re.MULTILINE)


def load_zones(sql_path=INSERTION_SQL):
    """Read the taxi zones written in ``insertion.sql`` (exercise 3).

    Parameters
    ----------
    sql_path : pathlib.Path, optional
        ``insertion.sql`` file.

    Returns
    -------
    pandas.DataFrame
        ``location_id``, ``zone_name`` and ``borough`` of every zone, sorted by borough
        then name.

    Raises
    ------
    ValueError
        If the file does not hold the zones 1 to 265.
    """
    text = sql_path.read_text(encoding="utf-8")
    text = text[max(text.find("INSERT INTO dim_location"), 0):]
    rows = [(int(number), name.replace("''", "'"), borough.replace("''", "'"))
            for number, name, _, borough in _ZONE_ROW.findall(text)]
    zones = pd.DataFrame(rows, columns=["location_id", "zone_name", "borough"])
    expected = range(config.MIN_LOCATION_ID, config.MAX_LOCATION_ID + 1)
    if sorted(zones["location_id"]) != list(expected):
        raise ValueError(f"{sql_path}: expected the zones {config.MIN_LOCATION_ID} to "
                         f"{config.MAX_LOCATION_ID}, found {len(zones)} zones")
    return zones.sort_values(["borough", "zone_name"], ignore_index=True)


def usual_rate_code(pickup, dropoff, zones):
    """Return the rate code the taximeter normally uses between two zones.

    Rules of the TLC: flat fare between JFK and Manhattan (both ways), Newark rate for a
    ride to Newark airport, standard rate otherwise.

    Parameters
    ----------
    pickup : int
        Pickup zone.
    dropoff : int
        Dropoff zone.
    zones : pandas.DataFrame
        Output of ``load_zones``.

    Returns
    -------
    int
        1 (standard), 2 (JFK) or 3 (Newark).
    """
    manhattan = set(zones.loc[zones["borough"] == "Manhattan", "location_id"])
    if ((pickup == JFK_ZONE and dropoff in manhattan)
            or (dropoff == JFK_ZONE and pickup in manhattan)):
        return JFK_RATE
    if dropoff == NEWARK_ZONE:
        return NEWARK_RATE
    return STANDARD_RATE


def with_usual_rate_code(trips, zones):
    """Replace the rate code of each trip by the usual one between its two zones.

    The TLC records the final rate code, in effect at the end of the trip. Code 4 (Nassau or
    Westchester) is only set when the cab crosses the city limit, and code 5 is a price
    agreed with the driver: neither can be deduced from the zones when getting in the cab.

    Parameters
    ----------
    trips : pandas.DataFrame
        Trips with the pickup and dropoff zones.
    zones : pandas.DataFrame
        Output of ``load_zones``.

    Returns
    -------
    pandas.DataFrame
        Copy with ``rate_code_id`` equal to 1, 2 or 3.
    """
    pairs = pd.MultiIndex.from_frame(trips[["pickup_location_id", "dropoff_location_id"]])
    positions, unique_pairs = pairs.factorize()
    codes = np.array([usual_rate_code(*pair, zones) for pair in unique_pairs], dtype="int32")
    return trips.assign(rate_code_id=codes[positions])
