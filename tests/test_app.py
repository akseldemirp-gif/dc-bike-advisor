"""Exercise the Flask entry points with saved data and no public API calls."""

import json
from pathlib import Path
from time import monotonic

import pytest
import requests

import app
import feeds

TRIP = {"origin": "Dupont Circle", "destination": "Union Station"}


@pytest.fixture
def client(monkeypatch):
    def offline(*args, **kwargs):
        pytest.fail("Unexpected external request")

    monkeypatch.setattr(requests, "get", offline)
    return app.app.test_client()


def test_notebook_example(client):
    response = client.get("/")
    assert response.status_code == 200
    assert "Simulated weather" in response.text
    assert "43.9 km range" in response.text
    assert "217 m" in response.text
    assert "88% on bike lanes" in response.text
    assert response.headers["Cache-Control"] == "no-store"


@pytest.mark.parametrize("destination", ["", " ", "x" * 161, "Dupont Circle"])
def test_invalid_trip(client, destination):
    result = client.post("/", data={**TRIP, "destination": destination})
    assert 'role="alert"' in result.text
    assert 'value="Dupont Circle"' in result.text
    assert "Ride options" not in result.text


def test_unmatched_place_escaped(client, monkeypatch):
    monkeypatch.setattr(feeds, "get", lambda *args, **kwargs: [])
    response = client.post(
        "/", data={**TRIP, "destination": "<script>alert(1)</script>"}
    )
    assert "confirm the destination" in response.text
    assert "<script>alert(1)" not in response.text


def test_live_form_with_lime_offline(client, monkeypatch):
    sample = json.loads(Path("sample.json").read_text())

    def timeout():
        raise requests.Timeout()

    monkeypatch.setattr(feeds, "vehicles", timeout)
    monkeypatch.setattr(feeds, "signals", timeout)
    monkeypatch.setattr(feeds, "stations", lambda: sample["Capital Bikeshare"])
    monkeypatch.setattr(feeds, "forecast", lambda p: sample["Weather"])
    monkeypatch.setattr(feeds, "air", lambda p: 35)
    monkeypatch.setattr(feeds, "alerts", lambda: [])
    monkeypatch.setattr(
        feeds,
        "route",
        lambda a, b, profile: sample[
            "Lower-Traffic Route" if profile == "safety" else "Speed-Focused Route"
        ],
    )
    page = client.post("/", data=TRIP).text
    assert "Unavailable feeds: Lime" in page
    assert "Capital Bikeshare available" in page
    assert "Simulated weather" not in page


def test_timeout_is_not_empty_supply():
    assert app.fetch({"Lime": (lambda: [],)}, monotonic() + 1) == ({"Lime": []}, [])

    def broken():
        raise requests.Timeout()

    assert app.fetch({"Lime": (broken,)}, monotonic() + 1) == ({}, ["Lime"])


def test_lane_coverage_by_distance(monkeypatch):
    feature = {
        "properties": {
            "messages": [
                ["Distance", "WayTags"],
                ["250", "cycleway:right=lane"],
                ["750", "cycleway=shared_lane"],
            ],
            "track-length": "1000",
            "total-time": "240",
        },
        "geometry": {"coordinates": [[-77, 38.9], [-77.01, 38.9]]},
    }
    monkeypatch.setattr(feeds, "get", lambda *args, **kwargs: {"features": [feature]})
    route = feeds.route(*feeds.LANDMARKS.values(), "safety")
    assert route["coverage"] == 25
    assert route["minutes"] == 4
    assert route["path"][0] == [38.9, -77]


@pytest.mark.parametrize(
    "first,second,expected",
    [
        ((25.3, 27), (24.4, 46), ([], ["Fastest", "Most bike lane coverage"])),
        ((15.3, 88), (13.8, 55), (["Most bike lane coverage"], ["Fastest"])),
        ((12, 90), (14, 60), (["Fastest", "Most bike lane coverage"], [])),
        (
            (10.01, 45.8),
            (10.02, 46.1),
            (["Same time", "Same lane coverage"], ["Same time", "Same lane coverage"]),
        ),
    ],
)
def test_route_labels(first, second, expected):
    data = {
        name: dict(minutes=t, coverage=p)
        for name, (t, p) in zip(
            ("Lower-Traffic Route", "Speed-Focused Route"), (first, second)
        )
    }
    routes = app.compare_routes(data)
    assert tuple(r["labels"] for r in routes.values()) == expected


def test_one_route_cannot_win_comparison():
    assert (
        app.compare_routes({"Speed-Focused Route": {"minutes": 10, "coverage": 80}})[
            "Speed-Focused Route"
        ]["labels"]
        == []
    )


def test_route_specific_lime_and_selection():
    start, end = feeds.LANDMARKS.values()
    quiet = "Lower-Traffic Route"
    quick = "Speed-Focused Route"
    data = {
        quiet: dict(km=8.3, minutes=25.3, coverage=27),
        quick: dict(km=8, minutes=24.4, coverage=46),
        "Weather": dict(temperature=18, rain=0, wind=10),
        "DC alerts": [],
        "Air quality": 35,
        "Lime": [dict(point=start, disabled=False, reserved=False, range=10.5)],
    }
    trip = app.result(data, [], start, end)
    assert trip["selected"] == quick
    assert trip["plans"][quick]["title"] == "Ride"
    assert trip["plans"][quiet]["title"] == "No nearby option"
    assert app.result(data, [], start, end, quiet)["selected"] == quiet
    data["Lime"][0]["range"] = 18
    assert app.result(data, [], start, end)["selected"] == quick
    del data[quiet]
    assert app.result(data, [quiet], start, end, quiet)["selected"] == quick
    del data[quick]
    assert (
        app.result(data, [quiet, quick], start, end)["plans"][""]["title"]
        == "Unable to advise"
    )


def test_cards_explain_the_two_profiles(client):
    page = client.get("/").text
    assert "Favors quieter streets" in page
    assert "Prioritizes shorter ride times" in page
    assert 'data-plan="Speed-Focused Route"' in page
    assert 'data-plan="Lower-Traffic Route"' in page
    assert "Route 1" not in page and "Route 2" not in page


def test_signal_segment_matching_and_deduplication():
    path = [[38.9, -77.005], [38.9, -77.0], [38.9, -77.0], [38.9, -76.996]]
    signals = [
        dict(id=1, point=[38.9, -77.0]),
        dict(id=2, point=[38.9001, -77.002]),
        dict(id=3, point=[38.9003, -77.001]),
        dict(id=1, point=[38.9, -76.9999]),
        dict(id=4, point=[38.9, -76.995]),
    ]
    assert [s["id"] for s in app.route_signals(path, signals)] == [2, 1]


def test_signal_winner_tie_and_outage():
    a, b = "Lower-Traffic Route", "Speed-Focused Route"
    data = {
        a: dict(minutes=10, coverage=30, path=[[38.9, -77], [38.9, -77.01]]),
        b: dict(minutes=12, coverage=35, path=[[38.91, -77], [38.91, -77.01]]),
    }
    assert "signal_count" not in app.compare_routes(data)[a]
    data["Traffic lights"] = [dict(id=42, point=[38.9, -77.005])]
    routes = app.compare_routes(data)
    assert routes[b]["signal_count"] == 0
    assert "Fewest traffic lights" in routes[b]["labels"]
    assert "Fewest traffic lights" not in routes[a]["labels"]
    data[b]["path"] = data[a]["path"]
    assert "Same traffic light count" in app.compare_routes(data)[a]["labels"]
    del data[a]
    assert app.compare_routes(data)[b]["labels"] == []


@pytest.mark.parametrize(
    "payload", [{"features": []}, {"features": [{}], "exceededTransferLimit": True}]
)
def test_incomplete_signals_are_unavailable(payload, monkeypatch):
    monkeypatch.setattr(feeds, "signal_expiry", 0)
    monkeypatch.setattr(feeds, "get", lambda *args, **kwargs: payload)
    with pytest.raises(ValueError):
        feeds.signals()
