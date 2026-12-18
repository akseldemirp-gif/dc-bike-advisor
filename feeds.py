"""Adapters for the public feeds tested in the DC Bike Advisor notebook."""

import os
import threading
import time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import requests

DC = ZoneInfo("America/New_York")
CABI = "https://gbfs.lyft.com/gbfs/2.3/dca-cabi/en/"
LIME = "https://data.lime.bike/api/partners/v2/gbfs/washington_dc/"
lock = threading.Lock()
last_search = 0
LANDMARKS = {
    "dupont circle": (38.9109436, -77.0427259),
    "union station": (38.897766, -77.0074143),
}


def get(url, **params):
    headers = {
        "User-Agent": os.getenv(
            "BIKE_USER_AGENT", "DCBikeAdvisor/1.0 (student project)"
        )
    }
    response = requests.get(url, params=params, headers=headers, timeout=(3, 5))
    response.raise_for_status()
    return response.json()


def geocode(place):
    """Space public Nominatim queries at least one second apart in this process."""
    global last_search
    key = place.lower().split(",")[0].strip()
    if key in LANDMARKS and place.lower() in (
        key,
        key + ", washington, dc",
        key + ", dc",
    ):
        return LANDMARKS[key]
    with lock:
        time.sleep(max(0, last_search + 1.1 - time.monotonic()))
        last_search = time.monotonic()
        hits = get(
            "https://nominatim.openstreetmap.org/search",
            q=place,
            viewbox="-77.12,38.996,-76.908,38.79",
            bounded=1,
            format="json",
            addressdetails=1,
            limit=5,
            countrycodes="us",
        )
    points = [
        (float(h["lat"]), float(h["lon"]))
        for h in hits
        if h["address"].get("state") in ("District of Columbia", "Washington, D.C.")
        or h["address"].get("ISO3166-2-lvl4") == "US-DC"
    ]
    if not points or any(
        max(abs(a - b) for a, b in zip(points[0], p)) > 0.004 for p in points
    ):
        raise ValueError("Enter a more specific DC address or landmark.")
    return points[0]


def stations():
    info = get(CABI + "station_information.json")["data"]["stations"]
    status = get(CABI + "station_status.json")["data"]["stations"]
    lookup = {r["station_id"]: r for r in status}
    result = []
    for row in info:
        live = lookup.get(row["station_id"])
        if live and live.get("is_installed", 1):
            result.append(
                dict(
                    name=row["name"],
                    point=[row["lat"], row["lon"]],
                    bikes=live["num_bikes_available"],
                    docks=live["num_docks_available"],
                    ebikes=live.get("num_ebikes_available"),
                    renting=live["is_renting"],
                    returning=live["is_returning"],
                )
            )
    if not result:
        raise ValueError("Incomplete station data")
    return result


def vehicles():
    types = {
        r["vehicle_type_id"]: r["form_factor"]
        for r in get(LIME + "vehicle_types")["data"]["vehicle_types"]
    }
    rows = get(LIME + "free_bike_status")["data"]["bikes"]
    return [
        dict(
            kind=types.get(r["vehicle_type_id"], "vehicle"),
            point=[r["lat"], r["lon"]],
            reserved=r["is_reserved"],
            disabled=r["is_disabled"],
            range=(
                r["current_range_meters"] / 1000
                if r.get("current_range_meters") is not None
                else None
            ),
        )
        for r in rows
    ]


def forecast(point):
    hours = get(
        "https://api.open-meteo.com/v1/forecast",
        latitude=point[0],
        longitude=point[1],
        hourly="temperature_2m,precipitation_probability,wind_speed_10m",
        timezone="America/New_York",
        forecast_days=2,
    )["hourly"]
    now = datetime.now(DC)
    indexes = [
        hours["time"].index((now + timedelta(hours=i)).strftime("%Y-%m-%dT%H:00"))
        for i in (0, 1)
    ]
    return dict(
        temperature=min(hours["temperature_2m"][i] for i in indexes),
        rain=max(hours["precipitation_probability"][i] for i in indexes),
        wind=max(hours["wind_speed_10m"][i] for i in indexes),
    )


def air(point):
    return get(
        "https://air-quality-api.open-meteo.com/v1/air-quality",
        latitude=point[0],
        longitude=point[1],
        current="us_aqi",
    )["current"]["us_aqi"]


def alerts():
    return sorted(
        {
            r["properties"]["event"]
            for r in get("https://api.weather.gov/alerts/active", area="DC")["features"]
        }
    )


def has_lane(tags):
    fields = dict(item.split("=", 1) for item in tags.split() if "=" in item)
    keys = ("cycleway", "cycleway:left", "cycleway:right", "cycleway:both")
    return fields.get("highway") == "cycleway" or any(
        fields.get(k) in {"lane", "track", "opposite_lane", "opposite_track"}
        for k in keys
    )


def route(start, end, profile):
    coords = "|".join(f"{lon},{lat}" for lat, lon in (start, end))
    feature = get(
        "https://brouter.de/brouter",
        lonlats=coords,
        profile=profile,
        alternativeidx=0,
        format="geojson",
    )["features"][0]
    props = feature["properties"]
    header, *rows = props["messages"]
    total = lanes = 0
    for row in rows:
        segment = dict(zip(header, row))
        length = float(segment["Distance"])
        total += length
        if has_lane(segment["WayTags"]):
            lanes += length
    if not total:
        raise ValueError("Empty route")
    return dict(
        km=float(props["track-length"]) / 1000,
        minutes=float(props["total-time"]) / 60,
        coverage=100 * lanes / total,
        path=[[p[1], p[0]] for p in feature["geometry"]["coordinates"]],
    )


SIGNAL_URL = (
    "https://maps2.dcgis.dc.gov/arcgis/rest/services/DCGIS_DATA/"
    "Transportation_Signs_Signals_Lights_WebMercator/MapServer/170/query"
)
signal_lock = threading.Lock()
signal_cache = None
signal_expiry = 0


def signals():
    """Cache only the public city inventory. Never send trip coordinates to DDOT."""
    global signal_cache, signal_expiry
    with signal_lock:
        if time.monotonic() < signal_expiry:
            return signal_cache
        data = get(
            SIGNAL_URL,
            where="STATUS = 'Active'",
            outFields="ACISA,INTERSECTIONNAME",
            outSR=4326,
            f="geojson",
        )
        if (
            not data.get("features")
            or data.get("exceededTransferLimit")
            or data.get("properties", {}).get("exceededTransferLimit")
        ):
            raise ValueError("Incomplete DDOT traffic signal inventory")
        rows = []
        for feature in data["features"]:
            props = feature["properties"]
            lon, lat = feature["geometry"]["coordinates"][:2]
            if props["ACISA"] is None or not (-180 <= lon <= 180 and -90 <= lat <= 90):
                raise ValueError("Invalid traffic signal")
            rows.append(
                dict(
                    id=props["ACISA"],
                    name=props["INTERSECTIONNAME"] or "Signalized crossing",
                    point=[lat, lon],
                )
            )
        signal_cache = rows
        signal_expiry = time.monotonic() + 3600
        return rows
