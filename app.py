"""DC Bike Advisor web interface. No trip history or accounts."""

import json
from concurrent.futures import ThreadPoolExecutor, wait
from datetime import datetime
from pathlib import Path
from time import monotonic

import requests
from flask import Flask, render_template, request

import feeds
from advisor import advice, distance, options, route_signals

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 8192
pool = ThreadPoolExecutor(max_workers=16)
ERRORS = (requests.RequestException, ValueError, KeyError, IndexError, TypeError)


def fetch(tasks, deadline):
    """Keep working results if another provider times out."""
    jobs = {key: pool.submit(fn, *args) for key, (fn, *args) in tasks.items()}
    done, pending = wait(jobs.values(), timeout=max(0, deadline - monotonic()))
    for job in pending:
        job.cancel()
    data = {}
    for name, job in jobs.items():
        if job in done:
            try:
                data[name] = job.result()
            except ERRORS:
                pass
    return data, [key for key in tasks if key not in data]


def compare_routes(data):
    """Compare the displayed values so rounding never creates a false winner."""
    routes = {
        name: dict(data[name], labels=[])
        for name in ("Lower-Traffic Route", "Speed-Focused Route")
        if name in data
    }
    for route in routes.values():
        if data.get("Traffic lights") is not None and len(route.get("path", [])) >= 2:
            route["signals"] = route_signals(route["path"], data["Traffic lights"])
            route["signal_count"] = len(route["signals"])
    if len(routes) < 2:
        return routes
    for field, digits, best, label, tie in [
        ("minutes", 1, min, "Fastest", "Same time"),
        ("coverage", 0, max, "Most bike lane coverage", "Same lane coverage"),
        ("signal_count", 0, min, "Fewest traffic lights", "Same traffic light count"),
    ]:
        if any(field not in route for route in routes.values()):
            continue
        values = {name: round(route[field], digits) for name, route in routes.items()}
        if len(set(values.values())) == 1:
            for route in routes.values():
                route["labels"].append(tie)
        else:
            winner = best(values, key=values.get)
            routes[winner]["labels"].append(label)
    return routes


def result(data, missing, start, end, preferred=None):
    weather = dict(
        data.get("Weather", {}),
        aqi=data.get("Air quality"),
        alerts=data.get("DC alerts"),
    )
    routes = compare_routes(data)
    plans = {}
    for name, route in (routes or {"": None}).items():
        rides = options(
            data.get("Capital Bikeshare", []),
            data.get("Lime", []),
            start,
            end,
            route and route["km"],
        )
        title, reason = advice(weather, route, rides, missing)
        plans[name] = dict(title=title, reason=reason, rides=rides)

    # Prefer a usable ride, then a route that wins both comparisons.
    def priority(name):
        plan = plans[name]
        labels = routes.get(name, {}).get("labels", [])
        return (
            plan["title"] == "Ride",
            "Fastest" in labels and "Most bike lane coverage" in labels,
        )

    selected = preferred if preferred in plans else max(plans, key=priority)
    return dict(
        weather=weather,
        plans=plans,
        selected=selected,
        rides=plans[selected]["rides"],
        missing=missing,
        routes=routes,
        start=start,
        end=end,
        checked=datetime.now(feeds.DC).strftime("%I:%M %p %Z"),
    )


@app.after_request
def privacy(response):
    response.headers["Cache-Control"] = "no-store"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


@app.route("/", methods=["GET", "POST"])
def index():
    if request.method == "GET":
        sample = json.loads(Path(__file__).with_name("sample.json").read_text())
        return render_template(
            "index.html",
            origin="Dupont Circle",
            destination="Union Station",
            sample=True,
            **result(sample, [], *feeds.LANDMARKS.values()),
        )
    origin = request.form.get("origin", "").strip()
    destination = request.form.get("destination", "").strip()
    form = dict(origin=origin, destination=destination)
    deadline = monotonic() + 11
    for field, place in form.items():
        if not 1 <= len(place) <= 160:
            return render_template(
                "index.html", **form, error=f"Enter a {field} of 1 to 160 characters."
            )
    points, missing = fetch(
        {key: (feeds.geocode, value) for key, value in form.items()}, deadline
    )
    if missing:
        return render_template(
            "index.html",
            **form,
            error="Couldn’t confirm the "
            + " and ".join(missing)
            + ". Try a more specific DC address or retry.",
        )
    a, b = points["origin"], points["destination"]
    if distance(a, b) < 1:
        return render_template(
            "index.html", **form, error="Choose two different places in DC."
        )
    data, missing = fetch(
        {
            "Capital Bikeshare": (feeds.stations,),
            "Lime": (feeds.vehicles,),
            "Traffic lights": (feeds.signals,),
            "Weather": (feeds.forecast, a),
            "DC alerts": (feeds.alerts,),
            "Air quality": (feeds.air, a),
            "Lower-Traffic Route": (feeds.route, a, b, "safety"),
            "Speed-Focused Route": (feeds.route, a, b, "fastbike"),
        },
        deadline,
    )
    return render_template(
        "index.html",
        **form,
        **result(data, missing, a, b, request.form.get("preferred")),
    )


if __name__ == "__main__":
    app.run()
