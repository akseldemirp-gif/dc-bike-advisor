"""Decide whether a DC ride makes sense using the investigation's limits."""

from math import asin, cos, radians, sin, sqrt


def distance(a, b):
    """Straight-line distance in meters, before display rounding."""
    lat, lon = map(radians, a)
    end_lat, end_lon = map(radians, b)
    h = (
        sin((end_lat - lat) / 2) ** 2
        + cos(lat) * cos(end_lat) * sin((end_lon - lon) / 2) ** 2
    )
    return 12742000 * asin(sqrt(h))


def nearest(rows, point, limit):
    ranked = [dict(row, meters=distance(point, row["point"])) for row in rows]
    return sorted(ranked, key=lambda row: row["meters"])[:limit]


def options(stations, vehicles, start, end, km):
    pickups = nearest(
        [s for s in stations if s["renting"] and s["bikes"] > 0], start, 5
    )
    returns = nearest(
        [s for s in stations if s["returning"] and s["docks"] > 0], end, 5
    )
    lime = nearest(
        [v for v in vehicles if not v["reserved"] and not v["disabled"]], start, 15
    )
    for item in pickups + returns:
        item["close"] = item["meters"] <= 500
    pair = bool(pickups and returns and pickups[0]["close"] and returns[0]["close"])
    for item in lime:
        item["usable"] = bool(
            km
            and item["meters"] <= 400
            and item["range"] is not None
            and item["range"] >= 1.3 * km
        )
    best = next((item for item in lime if item["usable"]), None)
    return dict(pickups=pickups, returns=returns, lime=lime, pair=pair, best=best)


def advice(weather, route, rides, missing):
    """Known weather problems take precedence over incomplete data."""
    issues = []
    checks = [
        ("temperature", lambda n: n < 3, "Temperature below 3 °C"),
        ("rain", lambda n: n > 40, "Chance of rain above 40%"),
        ("wind", lambda n: n > 32, "Wind above 32 km/h"),
        ("aqi", lambda n: n > 100, "Air quality index above 100"),
    ]
    for key, fails, message in checks:
        if weather.get(key) is not None and fails(weather[key]):
            issues.append(message)
    issues.extend(weather.get("alerts") or [])
    if issues:
        return "Don’t ride", ". ".join(issues) + ". Consider Metro or the bus."
    incomplete = [
        name
        for name in ("temperature", "rain", "wind", "aqi", "alerts")
        if weather.get(name) is None
    ]
    if not route:
        incomplete.append("cycling route")
    if not incomplete and not (rides["pair"] or rides["best"]):
        incomplete.extend(
            name for name in ("Lime", "Capital Bikeshare") if name in missing
        )
    if incomplete:
        return "Unable to advise", "Missing " + ", ".join(incomplete) + ". Try again."
    if rides["pair"] or rides["best"]:
        providers = []
        if rides["pair"]:
            providers.append("Capital Bikeshare")
        if rides["best"]:
            providers.append("Lime")
        return (
            "Ride",
            " and ".join(providers)
            + " available. Conditions are within your riding limits.",
        )
    reasons = []
    for group, label in [("pickups", "bike"), ("returns", "return dock")]:
        if not rides[group] or not rides[group][0]["close"]:
            reasons.append(f"No Bikeshare {label} within 500 m.")
    reasons.append("No Lime within 400 m with enough confirmed range.")
    return "No nearby option", " ".join(reasons)


def route_signals(path, inventory):
    """Find unique DDOT controllers within 20 m of a route segment, in ride order."""
    if len(path) < 2:
        return []
    latitude, longitude = path[0]
    east_scale = 111195 * cos(radians(latitude))

    def meters(point):
        return (point[1] - longitude) * east_scale, (point[0] - latitude) * 111195

    # Use 100 m cells so each segment checks only nearby signals.
    cells = {}
    for signal in inventory:
        x, y = meters(signal["point"])
        cells.setdefault((x // 100, y // 100), []).append((x, y, signal))
    found = {}
    radius = 20
    for start, end in zip(path, path[1:]):
        x, y = meters(start)
        u, v = meters(end)
        dx, dy = u - x, v - y
        length_squared = dx * dx + dy * dy
        if not length_squared:
            continue
        hits = []
        for i in range(
            int((min(x, u) - radius) // 100), int((max(x, u) + radius) // 100) + 1
        ):
            for j in range(
                int((min(y, v) - radius) // 100), int((max(y, v) + radius) // 100) + 1
            ):
                for px, py, signal in cells.get((i, j), ()):
                    t = max(0, min(1, ((px - x) * dx + (py - y) * dy) / length_squared))
                    if (px - x - t * dx) ** 2 + (py - y - t * dy) ** 2 <= radius**2:
                        hits.append((t, signal))
        for _, signal in sorted(hits, key=lambda hit: hit[0]):
            found.setdefault(signal["id"], signal)
    return list(found.values())
